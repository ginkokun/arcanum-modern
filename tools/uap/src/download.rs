use crate::{backup::Fingerprint, uap_catalogue::Asset, Work};
use anyhow::{ensure, Context, Result};
use std::io::{Read, Write};
use std::path::Path;
use std::time::{Duration, Instant};

pub const INSTALLER: &str = "UAP2.0.2.exe";
pub fn fingerprint(asset: &Asset) -> Fingerprint {
    Fingerprint {
        size: asset.size,
        sha256: asset.sha256.clone(),
    }
}

pub fn stage_local(path: &Path, source: &Path, asset: &Asset) -> Result<()> {
    ensure!(std::fs::metadata(source)?.is_file(), "local UAP installer is not a regular file");
    let source = std::fs::File::open(source)?;
    let want = fingerprint(asset);
    let meta = source.metadata()?;
    ensure!(meta.is_file() && meta.len() == want.size, "unexpected local UAP installer size");
    verified_download(path, &want, source, |_| {}).with_context(|| {
        format!(
            "Could not stage and verify the local UAP installer. Check the file and ensure the game drive is writable and has {} MiB free for a temporary installer copy, in addition to extraction space",
            want.size.div_ceil(1024 * 1024),
        )
    })
}

fn client(seconds: u64) -> ureq::Agent {
    ureq::AgentBuilder::new()
        .https_only(true)
        .redirects(5)
        .timeout(Duration::from_secs(seconds))
        .build()
}

fn verified_download(
    path: &Path,
    want: &Fingerprint,
    mut source: impl Read,
    mut progress: impl FnMut(u64),
) -> Result<()> {
    let mut partial =
        tempfile::NamedTempFile::new_in(path.parent().context("missing target directory")?)?;
    let mut buffer = vec![0; 64 * 1024];
    let mut total = 0;
    loop {
        let n = source.read(&mut buffer)?;
        if n == 0 {
            break;
        }
        total += n as u64;
        ensure!(total <= want.size, "download too large");
        progress(total);
        partial.write_all(&buffer[..n])?;
    }
    partial.as_file().sync_all()?;
    want.verify(partial.path())
        .context("download checksum mismatch")?;
    partial.persist(path)?;
    Ok(())
}

pub fn fetch_hotfix(path: &Path, url: &str, want: &Fingerprint) -> Result<()> {
    let response = client(120).get(url).call()?;
    ensure!(
        response.status() == 200,
        "hotfix download: HTTP {}",
        response.status()
    );
    verified_download(path, want, response.into_reader(), |_| {})
}

pub fn download_installer(path: &Path, work: &Work, asset: &Asset) -> Result<()> {
    let want = fingerprint(asset);
    if want.verify(path).is_ok() {
        return Ok(());
    }
    let response = client(7200).get(&asset.url).call()?;
    ensure!(
        response.status() == 200,
        "UAP download: HTTP {}",
        response.status()
    );
    let mut last: Option<Instant> = None;
    verified_download(path, &want, response.into_reader(), |total| {
        if last.is_none_or(|t| t.elapsed() > Duration::from_secs(1)) {
            work.progress("download", (total * 100 / want.size) as usize);
            last = Some(Instant::now());
        }
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_corruption_and_cleans_partial_files() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let path = dir.path().join(INSTALLER);
        let want = Fingerprint::from_reader(&b"good"[..])?;
        for bytes in ["", "bad", "fake", "excess"] {
            assert!(verified_download(&path, &want, bytes.as_bytes(), |_| {}).is_err());
            assert_eq!(dir.path().read_dir()?.count(), 0);
        }
        let mut totals = Vec::new();
        verified_download(&path, &want, &b"good"[..], |total| totals.push(total))?;
        assert_eq!(totals, [4]);
        want.verify(&path)
    }

    #[test]
    fn interrupted_download_does_not_replace_existing_file() -> Result<()> {
        struct InterruptedBody;
        impl Read for InterruptedBody {
            fn read(&mut self, _: &mut [u8]) -> std::io::Result<usize> {
                Err(std::io::Error::other("connection closed"))
            }
        }

        let dir = tempfile::tempdir()?;
        let path = dir.path().join(INSTALLER);
        std::fs::write(&path, b"existing")?;
        let want = Fingerprint::from_reader(&b"good"[..])?;
        let source = (&b"go"[..]).chain(InterruptedBody);
        assert!(verified_download(&path, &want, source, |_| {}).is_err());
        assert_eq!(std::fs::read(path)?, b"existing");
        assert_eq!(dir.path().read_dir()?.count(), 1);
        Ok(())
    }

    #[test]
    fn local_asset_is_verified_in_the_stage_before_use() -> Result<()> {
        let directory = tempfile::tempdir()?;
        let source = directory.path().join("chosen.exe");
        let stage = directory.path().join(INSTALLER);
        let want = Fingerprint::from_reader(&b"good"[..])?;
        let asset = Asset { url: String::new(), size: want.size, sha256: want.sha256.clone() };
        std::fs::write(&source, b"fake")?;
        assert!(stage_local(&stage, &source, &asset).is_err());
        assert!(!stage.exists());
        std::fs::write(&source, b"good")?;
        stage_local(&stage, &source, &asset)?;
        std::fs::write(&source, b"fake")?;
        assert_eq!(std::fs::read(&stage)?, b"good");
        want.verify(&stage)
    }

    #[test]
    fn official_download() -> Result<()> {
        let Some(dir) = std::env::var_os("UAP_TEST_DOWNLOAD").filter(|p| !p.is_empty()) else {
            return Ok(());
        };
        let path = Path::new(&dir);
        crate::mkdir(path)?;
        let progress = tempfile::tempdir()?;
        let c = crate::uap_catalogue::Catalogue::bundled()?;
        let release = c.require_admission(&c.native_admission()?)?;
        download_installer(&path.join(INSTALLER), &Work(progress.path().to_owned()), &release.installer)
    }
}
