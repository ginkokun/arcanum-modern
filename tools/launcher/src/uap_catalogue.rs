//! Strict metadata for separately approved UAP installer releases.
use anyhow::{ensure, Context, Result};
use serde::Deserialize;
use std::collections::BTreeSet;
use std::fs::{self, File};
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};

pub const URL: &str =
    "https://raw.githubusercontent.com/adraenor/arcanum-modern/main/tools/launcher/uap-catalogue.json";
pub const MAX_BYTES: usize = 64 * 1024;
// The current engine recognizes only the existing 2.0.2 overlay receipt.
// Future metadata can be validated without authorizing an unsupported runtime.
pub const NATIVE_VERSION: &str = "2.0.2";
const BUNDLED: &[u8] = include_bytes!("../uap-catalogue.json");
const INSTALLERS: &str =
    "https://github.com/ginkokun/arcanum-uap-mirror/releases/download";
const HOTFIX_URL: &str = "https://github.com/Dergash/arcanum-uap-hotfixes/releases/download/1.2.0/uap-hotfixes-ce.zip";
const HOTFIX_SIZE: u64 = 1146317;
const HOTFIX_SHA256: &str = "4961d713f04ffb23b49ea9447f93c21e02ca5f32f40f183102f4c10ca866ff55";
const BASE_VERSION: &str = NATIVE_VERSION;
const BASE_SIZE: u64 = 508_253_841;
const BASE_SHA256: &str = "8cc3e89859a0d669910483622741180c1f60a605bbb924f65c60df18ddd8dc1c";

type CatalogueResult<T> = std::result::Result<T, CatalogueError>;

#[derive(Debug)]
pub enum CatalogueError {
    Malformed(anyhow::Error),
    Stale,
    Conflict(&'static str),
    Io(anyhow::Error),
}

impl std::fmt::Display for CatalogueError {
    fn fmt(&self, out: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Malformed(error) | Self::Io(error) => write!(out, "{error:#}"),
            Self::Stale => out.write_str("stale UAP catalogue revision"),
            Self::Conflict(reason) => out.write_str(reason),
        }
    }
}

impl std::error::Error for CatalogueError {}

impl From<io::Error> for CatalogueError {
    fn from(error: io::Error) -> Self {
        Self::Io(error.into())
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Asset {
    pub url: String,
    pub size: u64,
    pub sha256: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Hotfix {
    pub version: String,
    pub archive: Asset,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq)]
#[serde(rename_all = "lowercase")]
pub enum WithdrawalReason {
    Rights,
    Defect,
    Superseded,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Release {
    pub version: String,
    pub layout: String,
    pub withdrawn: bool,
    #[serde(default)]
    pub withdrawal_reason: Option<WithdrawalReason>,
    pub installer: Asset,
    pub hotfix: Hotfix,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Eligibility {
    Eligible,
    Withdrawn,
    Unsupported,
    Incompatible,
}

#[derive(Debug, Eq, PartialEq)]
pub enum Candidate<'a> {
    None,
    Release(&'a Release, Eligibility),
}

impl Release {
    pub fn eligibility<'p>(
        &self,
        packs: impl IntoIterator<Item = (&'p str, &'p str)>,
    ) -> Eligibility {
        if self.withdrawn {
            Eligibility::Withdrawn
        } else if self.layout != "uap-2.0.2" {
            Eligibility::Unsupported
        } else if !packs
            .into_iter()
            .all(|(uap, hotfix)| self.supports_pack(uap, hotfix))
        {
            Eligibility::Incompatible
        } else {
            Eligibility::Eligible
        }
    }

    pub fn require_installable(&self) -> Result<()> {
        match self.eligibility([]) {
            Eligibility::Eligible => Ok(()),
            Eligibility::Withdrawn => anyhow::bail!("UAP {} was withdrawn", self.version),
            Eligibility::Unsupported => anyhow::bail!(
                "Unsupported UAP {} installer layout; update the launcher before installing",
                self.version
            ),
            Eligibility::Incompatible => anyhow::bail!("UAP {} is incompatible", self.version),
        }
    }

    fn supports_pack(&self, uap: &str, hotfix: &str) -> bool {
        (uap.is_empty() || uap == self.version)
            && (hotfix.is_empty() || hotfix == self.hotfix.version)
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Catalogue {
    format: u32,
    pub revision: u64,
    pub releases: Vec<Release>,
}

fn version(value: &str) -> Option<[u16; 3]> {
    let mut parts = value.split('.');
    let mut result = [0; 3];
    for n in &mut result {
        let p = parts.next()?;
        if p.is_empty()
            || p.len() > 5
            || (p.len() > 1 && p.starts_with('0'))
            || !p.bytes().all(|c| c.is_ascii_digit())
        {
            return None;
        }
        *n = p.parse().ok()?;
    }
    parts.next().is_none().then_some(result)
}

fn digest(value: &str) -> bool {
    value.len() == 64 && value.bytes().all(|c| matches!(c, b'0'..=b'9' | b'a'..=b'f'))
}

fn validate_release(r: &Release) -> Result<()> {
    ensure!(
        r.withdrawn == r.withdrawal_reason.is_some(),
        "withdrawn UAP releases require a recognized reason"
    );
    ensure!(
        version(&r.version).is_some()
            && matches!(r.layout.len(), 1..=32)
            && r.layout
                .bytes()
                .all(|b| matches!(b, b'a'..=b'z' | b'0'..=b'9' | b'.' | b'-')),
        "invalid UAP version or layout"
    );
    // Equality to a constructed URL disallows alternate schemes, hosts, ports,
    // paths, credentials, query strings, and mutable release aliases.
    ensure!(
        r.installer.url == format!("{INSTALLERS}/uap-{0}/UAP{0}.exe", r.version)
            && (1..=2 << 30).contains(&r.installer.size)
            && digest(&r.installer.sha256),
        "invalid UAP installer asset"
    );
    ensure!(
        r.hotfix.version == "1.2.0"
            && r.hotfix.archive.url == HOTFIX_URL
            && r.hotfix.archive.size == HOTFIX_SIZE
            && r.hotfix.archive.sha256 == HOTFIX_SHA256,
        "unsupported UAP Hotfix asset"
    );
    if r.version == BASE_VERSION {
        ensure!(
            r.installer.size == BASE_SIZE
                && r.installer.sha256 == BASE_SHA256
                && r.layout == "uap-2.0.2",
            "UAP 2.0.2 installer identity changed"
        );
    }
    Ok(())
}

pub fn parse(data: &[u8]) -> CatalogueResult<Catalogue> {
    parse_inner(data).map_err(CatalogueError::Malformed)
}

fn parse_inner(data: &[u8]) -> Result<Catalogue> {
    ensure!(data.len() <= MAX_BYTES, "UAP catalogue is too large");
    let c: Catalogue = serde_json::from_slice(data).context("invalid UAP catalogue")?;
    ensure!(
        c.format == 1 && c.revision >= 1 && (1..=32).contains(&c.releases.len()),
        "unsupported UAP catalogue format, revision or release count"
    );
    let mut versions = BTreeSet::new();
    for r in &c.releases {
        validate_release(r)?;
        ensure!(versions.insert(&r.version), "duplicate UAP release");
    }
    Ok(c)
}

#[derive(Debug, Eq, PartialEq)]
pub enum Installed<'a> {
    NotRecognized,
    Active(&'a Release),
    Withdrawn(&'a Release),
    Unsupported(&'a Release),
}

impl Catalogue {
    pub fn bundled() -> CatalogueResult<Self> {
        parse(BUNDLED)
    }

    pub fn release(&self, version: &str) -> Option<&Release> {
        self.releases.iter().find(|r| r.version == version)
    }

    pub fn native_admission(&self) -> Result<Admission> {
        let release = self.release(NATIVE_VERSION).context("No supported UAP version")?;
        release.require_installable()?;
        Ok(Admission {
            revision: self.revision,
            version: release.version.clone(),
        })
    }

    pub fn require_admission(&self, admission: &Admission) -> Result<&Release> {
        ensure!(
            &self.native_admission()? == admission,
            "The UAP catalogue changed; reopen the launcher and confirm again"
        );
        self.release(&admission.version).context("No supported UAP version")
    }

    /// Versions already admitted are immutable; withdrawals remain recorded.
    pub fn accept(&self, bytes: &[u8]) -> CatalogueResult<Option<Self>> {
        let next = parse(bytes)?;
        if next == *self {
            return Ok(None);
        }
        if next.revision < self.revision {
            return Err(CatalogueError::Stale);
        }
        if next.revision == self.revision {
            return Err(CatalogueError::Conflict("UAP catalogue changed without a newer revision"));
        }
        for old in &self.releases {
            let new = next.release(&old.version).ok_or(CatalogueError::Conflict(
                "UAP catalogue removed an existing release instead of withdrawing it",
            ))?;
            if new.installer != old.installer
                || new.layout != old.layout
                || new.hotfix != old.hotfix
                || (old.withdrawn && !new.withdrawn)
            {
                return Err(CatalogueError::Conflict(
                    "UAP catalogue changed an existing release or reversed its withdrawal",
                ));
            }
        }
        Ok(Some(next))
    }

    /// Classify existing bytes without changing them. The caller decides how
    /// to label an installed release; only Active qualifies for new readiness.
    pub fn installed_marker(&self, marker: &[u8], language: &str) -> Installed<'_> {
        if marker.len() > 32 || !matches!(language, "en" | "fr") {
            return Installed::NotRecognized;
        }
        let suffix = format!("-{language}-1\n");
        let Some(version) = std::str::from_utf8(marker)
            .ok()
            .and_then(|value| value.strip_suffix(&suffix))
        else {
            return Installed::NotRecognized;
        };
        let Some(release) = self.release(version) else {
            return Installed::NotRecognized;
        };
        if release.withdrawn {
            Installed::Withdrawn(release)
        } else if release.require_installable().is_err() {
            Installed::Unsupported(release)
        } else {
            Installed::Active(release)
        }
    }

    /// Select the newest eligible update; if none can be offered, expose the
    /// status of the newest candidate so the caller can explain why.
    pub fn candidate<'c, 'p>(
        &'c self,
        installed: Option<&str>,
        packs: impl IntoIterator<Item = (&'p str, &'p str)>,
    ) -> Candidate<'c> {
        let installed = match installed {
            Some(installed) => match version(installed) {
                Some(installed) => Some(installed),
                None => return Candidate::None,
            },
            None => None,
        };
        let packs: Vec<_> = packs.into_iter().collect();
        let candidates = self
            .releases
            .iter()
            .filter(|r| installed.is_none_or(|v| version(&r.version).is_some_and(|next| next > v)))
            .map(|r| (r, r.eligibility(packs.iter().copied())));
        candidates
            .max_by_key(|(r, e)| (*e == Eligibility::Eligible, version(&r.version)))
            .map_or(Candidate::None, |(r, e)| Candidate::Release(r, e))
    }
}

/// Internal consent context. It must match current independently loaded
/// catalogue metadata, and does not by itself authorize an installer.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Admission {
    revision: u64,
    version: String,
}

impl Admission {
    pub fn encode(&self) -> String {
        format!("{}:{}", self.revision, self.version)
    }

    pub fn parse(value: &str) -> Result<Self> {
        let (revision_text, release) = value.split_once(':').context("invalid UAP admission")?;
        let revision: u64 = revision_text.parse().context("invalid UAP catalogue revision")?;
        ensure!(
            revision > 0 && revision.to_string() == revision_text && version(release).is_some(),
            "invalid UAP admission"
        );
        Ok(Self {
            revision,
            version: release.to_owned(),
        })
    }
}

/// The launcher holds its existing per-installation single-instance lock when
/// refreshing. The helper is read-only and independently loads this same cache.
pub struct Cache {
    dir: PathBuf,
}

impl Cache {
    pub fn new(game: &Path) -> Self {
        Self {
            dir: game.join("modern-ui"),
        }
    }

    fn path(&self) -> PathBuf {
        self.dir.join("uap-catalogue.json")
    }

    fn check_dir(&self) -> CatalogueResult<()> {
        match self.dir.symlink_metadata() {
            Ok(meta) if !meta.is_dir() => {
                return Err(CatalogueError::Io(anyhow::anyhow!("unsafe UAP catalogue directory")))
            }
            Ok(_) => (),
            Err(e) if e.kind() == io::ErrorKind::NotFound => (),
            Err(e) => return Err(e.into()),
        }
        Ok(())
    }

    pub fn load(&self) -> CatalogueResult<Catalogue> {
        self.load_with_seed(Catalogue::bundled()?)
    }

    fn load_with_seed(&self, seed: Catalogue) -> CatalogueResult<Catalogue> {
        self.check_dir()?;
        let path = self.path();
        let meta = match path.symlink_metadata() {
            Ok(meta) => meta,
            Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(seed),
            Err(e) => return Err(e.into()),
        };
        if !meta.is_file() {
            return Err(CatalogueError::Io(anyhow::anyhow!("unsafe cached UAP catalogue")));
        }
        if meta.len() > MAX_BYTES as u64 {
            return Err(CatalogueError::Malformed(anyhow::anyhow!("UAP catalogue is too large")));
        }
        let mut bytes = Vec::new();
        File::open(path)?
            .take(MAX_BYTES as u64 + 1)
            .read_to_end(&mut bytes)?;
        let cached = parse(&bytes)?;
        if cached.revision < seed.revision || cached == seed {
            return Ok(seed);
        }
        seed.accept(&bytes)?.ok_or(CatalogueError::Conflict("missing accepted UAP catalogue"))
    }

    pub fn accept_remote(&self, bytes: &[u8]) -> CatalogueResult<Catalogue> {
        let current = self.load()?;
        let Some(next) = current.accept(bytes)? else {
            return Ok(current);
        };
        renaissance_desktop::desktop_fs::mkdir(&self.dir).map_err(CatalogueError::Io)?;
        self.check_dir()?;
        let mut staged = tempfile::Builder::new()
            .prefix(".uap-catalogue-")
            .tempfile_in(&self.dir)?;
        staged.write_all(bytes)?;
        staged.as_file().sync_all()?;
        staged.persist(self.path()).map_err(|e| e.error)?;
        Ok(next)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::{json, Value};

    fn base() -> Value {
        serde_json::from_slice(BUNDLED).unwrap()
    }

    fn next(layout: &str) -> Value {
        let mut data = base();
        let mut r = data["releases"][0].clone();
        r["version"] = json!("2.1.0");
        r["layout"] = json!(layout);
        r["installer"]["url"] = json!(format!("{INSTALLERS}/uap-2.1.0/UAP2.1.0.exe"));
        r["installer"]["sha256"] = json!("a".repeat(64));
        data["revision"] = json!(2);
        data["releases"].as_array_mut().unwrap().push(r);
        data
    }

    fn advance(from: &Catalogue, data: &Value) -> Result<Catalogue> {
        from.accept(&serde_json::to_vec(data)?)?.context("no change")
    }

    #[test]
    fn bundle_matches_published_pin_and_keeps_language_schema_separate() -> Result<()> {
        let c = Catalogue::bundled()?;
        assert_eq!(c.revision, 1);
        assert_eq!(c.releases.len(), 1);
        let installer = &c.release(BASE_VERSION).unwrap().installer;
        assert_eq!(installer.size, BASE_SIZE);
        assert_eq!(installer.sha256, BASE_SHA256);
        assert!(URL.ends_with("/main/tools/launcher/uap-catalogue.json"));
        assert!(parse(include_bytes!("../language-packs.json")).is_err());
        Ok(())
    }

    #[test]
    fn rejects_unknown_duplicate_or_wrong_format() -> Result<()> {
        let original = std::str::from_utf8(BUNDLED)?;
        for change in [
            original.replace("\"format\": 1", "\"format\": 2"),
            original.replace("\"revision\": 1", "\"revision\": 1, \"revision\": 2"),
            original.replace("\"withdrawn\": false", "\"withdrawn\": false, \"future\": false"),
            original.replace("\"size\": 508253841", "\"size\": 508253841, \"size\": 1"),
        ] {
            assert!(parse(change.as_bytes()).is_err());
        }
        let mut duplicate = base();
        let row = duplicate["releases"][0].clone();
        duplicate["releases"].as_array_mut().unwrap().push(row);
        assert!(parse(&serde_json::to_vec(&duplicate)?).is_err());
        Ok(())
    }

    #[test]
    fn rejects_unversioned_or_unapproved_urls_and_existing_pin_replacement() -> Result<()> {
        for url in [
            "https://github.com/ginkokun/arcanum-uap-mirror/releases/latest/download/UAP2.0.2.exe",
            "http://github.com/ginkokun/arcanum-uap-mirror/releases/download/uap-2.0.2/UAP2.0.2.exe",
            "https://example.com/ginkokun/arcanum-uap-mirror/releases/download/uap-2.0.2/UAP2.0.2.exe",
            "https://github.com/ginkokun/arcanum-uap-mirror/releases/download/uap-2.0.2/UAP2.0.2.exe?x=1",
        ] {
            let mut data = base();
            data["releases"][0]["installer"]["url"] = json!(url);
            assert!(parse(&serde_json::to_vec(&data)?).is_err());
        }
        let mut data = base();
        data["releases"][0]["installer"]["size"] = json!(1);
        assert!(parse(&serde_json::to_vec(&data)?).is_err());
        Ok(())
    }

    #[test]
    fn monotonic_cache_withdrawal_and_unchanged_bundle() -> Result<()> {
        let seed = Catalogue::bundled()?;
        assert_eq!(seed.accept(BUNDLED)?, None);
        let mut remote = base();
        remote["revision"] = json!(2);
        remote["releases"][0]["withdrawn"] = json!(true);
        remote["releases"][0]["withdrawal_reason"] = json!("defect");
        let current = advance(&seed, &remote)?;
        let installed = current.release(BASE_VERSION).unwrap();
        assert!(installed.withdrawn);
        assert!(installed.require_installable().is_err());
        assert_eq!(current.candidate(None, []), Candidate::Release(installed, Eligibility::Withdrawn));
        assert!(current.accept(BUNDLED).is_err());
        remote["revision"] = json!(3);
        remote["releases"][0]["withdrawn"] = json!(false);
        remote["releases"][0].as_object_mut().unwrap().remove("withdrawal_reason");
        assert!(advance(&current, &remote).is_err());
        Ok(())
    }

    #[test]
    fn disk_cache_persists_only_new_valid_metadata_and_does_not_forget_withdrawal() -> Result<()> {
        let game = tempfile::tempdir()?;
        let cache = Cache::new(game.path());
        assert_eq!(cache.load()?, Catalogue::bundled()?);
        assert!(!cache.path().exists());
        assert!(cache.accept_remote(b"{").is_err());
        assert!(!cache.path().exists());

        let mut remote = base();
        remote["revision"] = json!(2);
        remote["releases"][0]["withdrawn"] = json!(true);
        remote["releases"][0]["withdrawal_reason"] = json!("defect");
        let bytes = serde_json::to_vec(&remote)?;
        let accepted = cache.accept_remote(&bytes)?;
        assert_eq!(Cache::new(game.path()).load()?, accepted);
        assert!(cache.accept_remote(BUNDLED).is_err());
        assert_eq!(fs::read(cache.path())?, bytes);
        assert_eq!(cache.load()?, accepted);

        // A corrupt cache is not permission to fall back and forget withdrawal.
        fs::write(cache.path(), b"{")?;
        assert!(cache.load().is_err());
        Ok(())
    }

    #[test]
    fn exact_current_markers_are_classified_without_authorizing_withdrawn_or_unknown() -> Result<()> {
        let start = Catalogue::bundled()?;
        let known = start.release(BASE_VERSION).unwrap();
        assert_eq!(start.installed_marker(b"2.0.2-en-1\n", "en"), Installed::Active(known));
        for marker in [
            &b"2.0.2-fr-1\n"[..],
            b"2.0.2-en-1",
            b"2.0.2-en-1\r\n",
            b"2.0.2-en-1\n\n",
            b"02.0.2-en-1\n",
            b"2.1.0-en-1\n",
        ] {
            assert_eq!(start.installed_marker(marker, "en"), Installed::NotRecognized);
        }
        assert_eq!(start.candidate(Some("unrecognized-installed"), []), Candidate::None);

        let mut retired = base();
        retired["revision"] = json!(2);
        retired["releases"][0]["withdrawn"] = json!(true);
        retired["releases"][0]["withdrawal_reason"] = json!("defect");
        let retired = advance(&start, &retired)?;
        assert_eq!(
            retired.installed_marker(b"2.0.2-en-1\n", "en"),
            Installed::Withdrawn(retired.release(BASE_VERSION).unwrap())
        );

        let unknown_layout = advance(&start, &next("new-extractor"))?;
        assert_eq!(
            unknown_layout.installed_marker(b"2.1.0-en-1\n", "en"),
            Installed::Unsupported(unknown_layout.release("2.1.0").unwrap())
        );
        Ok(())
    }

    #[test]
    fn refresh_categories_and_higher_bundle_floor_are_deterministic() -> Result<()> {
        let game = tempfile::tempdir()?;
        let cache = Cache::new(game.path());
        let seed = Catalogue::bundled()?;
        assert!(matches!(seed.accept(b"{"), Err(CatalogueError::Malformed(_))));
        let admission = seed.native_admission()?;
        assert_eq!(Admission::parse(&admission.encode())?, admission);
        assert!(Admission::parse("+1:2.0.2").is_err());
        assert!(Admission::parse("01:2.0.2").is_err());

        let mut retired = base();
        retired["revision"] = json!(2);
        retired["releases"][0]["withdrawn"] = json!(true);
        retired["releases"][0]["withdrawal_reason"] = json!("defect");
        let higher = advance(&seed, &retired)?;
        assert!(matches!(higher.accept(BUNDLED), Err(CatalogueError::Stale)));
        let mut different = base();
        different["revision"] = json!(2);
        assert!(matches!(
            higher.accept(&serde_json::to_vec(&different)?),
            Err(CatalogueError::Conflict(_))
        ));
        different["revision"] = json!(3);
        assert!(matches!(
            higher.accept(&serde_json::to_vec(&different)?),
            Err(CatalogueError::Conflict(_))
        ));

        fs::create_dir(&cache.dir)?;
        fs::write(cache.path(), BUNDLED)?;
        assert_eq!(cache.load_with_seed(higher.clone())?, higher);
        assert_eq!(fs::read(cache.path())?, BUNDLED);
        fs::write(cache.path(), b"{")?;
        assert!(matches!(cache.load(), Err(CatalogueError::Malformed(_))));
        fs::remove_file(cache.path())?;
        fs::create_dir(cache.path())?;
        assert!(matches!(cache.load(), Err(CatalogueError::Io(_))));
        Ok(())
    }

    #[test]
    fn synthetic_future_entry_obeys_all_pack_requirements_and_layout_gate() -> Result<()> {
        let seed = Catalogue::bundled()?;
        let current = advance(&seed, &next("uap-2.0.2"))?;
        let future = current.release("2.1.0").unwrap();
        assert_eq!(
            current.candidate(Some(BASE_VERSION), [("2.1.0", "1.2.0"), ("", "1.2.0")]),
            Candidate::Release(future, Eligibility::Eligible)
        );
        assert_eq!(
            current.candidate(Some(BASE_VERSION), [("2.1.0", "1.2.0"), (BASE_VERSION, "")]),
            Candidate::Release(future, Eligibility::Incompatible)
        );
        assert_eq!(current.candidate(Some("2.1.0"), []), Candidate::None);
        let next = advance(&seed, &next("new-extractor"))?;
        assert_eq!(
            next.candidate(Some(BASE_VERSION), []),
            Candidate::Release(next.release("2.1.0").unwrap(), Eligibility::Unsupported)
        );
        assert!(next
            .release("2.1.0")
            .unwrap()
            .require_installable()
            .unwrap_err()
            .to_string()
            .contains("update the launcher"));
        Ok(())
    }
}
