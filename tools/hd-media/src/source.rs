//! Where files come from: a local folder, a loopback server, or a pinned HTTPS
//! base from the project's list. The manifest checks every byte in all cases.
use crate::manifest::{digest, Item, Manifest, MANIFEST, MANIFEST_LIMIT};
use anyhow::{bail, ensure, Context, Result};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::PathBuf;
use std::time::Duration;
use url::{Host, Url};

const LIST: &[u8] = include_bytes!("../sources.json");
pub const OVERRIDE: &str = "ARCANUM_HD_MEDIA_SOURCE";

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Entry {
    base: String,
    manifest_sha256: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct List {
    format: u32,
    sources: Vec<Entry>,
}

pub enum Source {
    Folder(PathBuf),
    Server { base: Url, pin: Option<String> },
}

/// The body and the offset it starts at. A server may ignore a range request.
pub struct Body {
    pub start: u64,
    pub reader: Box<dyn Read>,
}

fn loopback(url: &Url) -> bool {
    match url.host() {
        Some(Host::Domain(name)) => name == "localhost",
        Some(Host::Ipv4(ip)) => ip.is_loopback(),
        Some(Host::Ipv6(ip)) => ip.is_loopback(),
        None => false,
    }
}

fn base_url(text: &str) -> Result<Url> {
    let mut url = Url::parse(text)?;
    ensure!(
        url.query().is_none() && url.fragment().is_none() && url.username().is_empty(),
        "a source is a plain base address"
    );
    if !url.path().ends_with('/') {
        url.set_path(&format!("{}/", url.path()));
    }
    Ok(url)
}

/// A source chosen on this computer. Remote addresses need a pinned manifest,
/// so they can only come from the project's list.
pub fn local(text: &str) -> Result<Source> {
    if text.starts_with("http://") || text.starts_with("https://") {
        let base = base_url(text)?;
        ensure!(
            loopback(&base),
            "a local source is a folder or a localhost address"
        );
        return Ok(Source::Server { base, pin: None });
    }
    let path = PathBuf::from(text);
    ensure!(path.is_absolute(), "a source folder needs an absolute path");
    Ok(Source::Folder(path))
}

fn listed(data: &[u8]) -> Result<Vec<Source>> {
    let list: List = serde_json::from_slice(data)?;
    ensure!(list.format == 1, "unsupported source list");
    list.sources
        .into_iter()
        .map(|entry| {
            let base = base_url(&entry.base)?;
            ensure!(base.scheme() == "https", "listed sources use HTTPS");
            ensure!(
                digest(&entry.manifest_sha256),
                "listed sources pin a manifest"
            );
            Ok(Source::Server {
                base,
                pin: Some(entry.manifest_sha256),
            })
        })
        .collect()
}

pub fn configured(chosen: Option<&str>) -> Result<Vec<Source>> {
    match chosen.filter(|s| !s.is_empty()) {
        Some(text) => Ok(vec![local(text)?]),
        None => listed(LIST),
    }
}

impl Source {
    fn get(&self, name: &str, offset: u64, timeout: Duration) -> Result<Body> {
        match self {
            Source::Folder(root) => {
                let mut file = File::open(root.join(name)).with_context(|| name.to_owned())?;
                file.seek(SeekFrom::Start(offset))?;
                Ok(Body {
                    start: offset,
                    reader: Box::new(file),
                })
            }
            Source::Server { base, .. } => {
                let local = loopback(base);
                let mut builder = ureq::AgentBuilder::new()
                    .https_only(!local)
                    .redirects(if local { 0 } else { 5 })
                    .timeout_connect(timeout)
                    .timeout_read(timeout)
                    .user_agent("Arcanum-Renaissance-HD");
                if !local {
                    builder = builder.try_proxy_from_env(true);
                }
                let mut request = builder.build().get(base.join(name)?.as_str());
                if offset > 0 {
                    request = request.set("Range", &format!("bytes={offset}-"));
                }
                let response = request.call()?;
                let start = match response.status() {
                    200 => 0,
                    206 => {
                        let range = response.header("Content-Range").unwrap_or_default();
                        let start = range
                            .strip_prefix("bytes ")
                            .and_then(|r| r.split('-').next()?.parse().ok());
                        ensure!(start == Some(offset), "unexpected range: {range:?}");
                        offset
                    }
                    status => bail!("HTTP {status}"),
                };
                Ok(Body {
                    start,
                    reader: Box::new(response.into_reader()),
                })
            }
        }
    }

    pub fn manifest(&self, timeout: Duration) -> Result<(Vec<u8>, Manifest)> {
        let mut data = Vec::new();
        self.get(MANIFEST, 0, timeout)?
            .reader
            .take(MANIFEST_LIMIT + 1)
            .read_to_end(&mut data)?;
        ensure!(data.len() as u64 <= MANIFEST_LIMIT, "manifest too large");
        if let Source::Server { pin: Some(pin), .. } = self {
            ensure!(
                hex::encode(Sha256::digest(&data)) == *pin,
                "manifest checksum mismatch"
            );
        }
        let manifest = source_manifest(&data, matches!(self, Source::Server { pin: Some(_), .. }))?;
        Ok((data, manifest))
    }

    pub fn open(&self, item: &Item, offset: u64) -> Result<Body> {
        self.get(
            &format!("{}/{}", item.preset, item.name),
            offset,
            Duration::from_secs(30),
        )
    }
}

fn source_manifest(data: &[u8], pinned: bool) -> Result<Manifest> {
    let manifest = Manifest::parse(data)?;
    if pinned {
        ensure!(
            manifest.files.iter().all(|i| crate::manifest::movies(&i.preset)),
            "published manifests are movie-only until picture routing is approved"
        );
    }
    Ok(manifest)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn published_lists_reject_pictures_but_local_fixtures_can_test_them() {
        let item = |preset: &str, name: &str| Item {
            preset: preset.into(),
            name: name.into(),
            bytes: 42,
            sha256: "0".repeat(64),
        };
        let mut manifest = Manifest {format: 1, files: vec![item("800", "50000.bik")]};
        assert!(source_manifest(&serde_json::to_vec(&manifest).unwrap(), true).is_ok());
        manifest.files.push(item("slides", "arcanum-test.png"));
        let mixed = serde_json::to_vec(&manifest).unwrap();
        assert!(source_manifest(&mixed, false).is_ok());
        assert!(source_manifest(&mixed, true).is_err());
    }

    #[test]
    fn only_local_sources_can_be_chosen_and_listed_ones_are_pinned() {
        for good in [
            "http://localhost:8000",
            "http://127.0.0.1:9/a",
            "http://[::1]:9/",
        ] {
            assert!(local(good).is_ok(), "{good}");
        }
        for bad in [
            "http://example.com/",
            "https://example.com/",
            "http://localhost.example.com/",
            "http://user@localhost/",
            "relative/folder",
        ] {
            assert!(local(bad).is_err(), "{bad}");
        }
        assert!(listed(LIST).is_ok());
        let pin = "a".repeat(64);
        let list = |base: &str, pin: &str| {
            listed(
                format!(
                    r#"{{"format":1,"sources":[{{"base":"{base}","manifest_sha256":"{pin}"}}]}}"#
                )
                .as_bytes(),
            )
        };
        assert!(list("https://example.com/movies", &pin).is_ok());
        assert!(list("http://example.com/movies", &pin).is_err());
        assert!(list("https://example.com/movies", "").is_err());
    }
}
