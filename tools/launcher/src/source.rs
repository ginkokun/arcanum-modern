//! Release locations come only from the project's HTTPS endpoint.
use anyhow::{ensure, Context, Result};
use serde::Deserialize;
use url::Url;

pub const LOCATION: &str = "https://cdn.arcanum-renaissance.org/launcher.json";

pub const INDEX: &str = "renaissance-update.json";
pub const SUMS: &str = "SHA256SUMS.txt";

#[cfg(test)]
pub const GITHUB_FIXTURE: &[u8] =
    br#"{"format":1,"repository":"https://github.com/adraenor/arcanum-modern"}"#;

// Keep the top level readable by launchers that predate routing. The selected
// source is complete so incompatible feeds never share an index or checksums.
#[derive(Deserialize)]
struct Routing {
    #[serde(default)]
    routes: Vec<Route>,
}

#[derive(Deserialize)]
struct Route {
    minimum: String,
    source: serde_json::Value,
}

#[derive(Deserialize)]
struct Config {
    format: u32,
    repository: String,
    updates: Option<String>,
    index: Option<String>,
    checksums: Option<String>,
    releases: Option<String>,
    catalogue: Option<String>,
}

#[derive(Debug)]
pub struct Source {
    pub repository: String,
    pub releases: String,
    pub catalogue: String,
    pub feed: Feed,
    pub index: String,
    pub checksums: String,
}

#[derive(Debug)]
pub enum Feed {
    Github { api: String },
    Directory { base: String },
}

fn endpoint(value: &str) -> Result<()> {
    let url = Url::parse(value)?;
    ensure!(
        url.scheme() == "https"
            && url.domain().is_some_and(|host| host.contains('.'))
            && url.username().is_empty()
            && url.password().is_none()
            && url.port().is_none()
            && url.query().is_none()
            && url.fragment().is_none()
            && url.as_str().trim_end_matches('/') == value.trim_end_matches('/')
            && !value.contains('\\')
            && !value.contains('%'),
        "invalid launcher endpoint"
    );
    Ok(())
}

impl Source {
    pub fn parse(bytes: &[u8]) -> Result<Self> {
        Self::for_build(bytes, crate::BUILD_VERSION)
    }

    fn for_build(bytes: &[u8], build: &str) -> Result<Self> {
        let default = Self::validated(serde_json::from_slice(bytes)?)?;
        let routing: Routing = serde_json::from_slice(bytes)?;
        let current = crate::version(build).context("invalid launcher version")?;
        let mut selected = None;
        let mut seen = std::collections::HashSet::new();
        for route in routing.routes {
            let minimum = crate::version(&route.minimum).context("invalid route minimum")?;
            ensure!(seen.insert(minimum), "duplicate launcher route");
            if minimum <= current && selected.as_ref().is_none_or(|(v, _)| minimum > *v) {
                selected = Some((minimum, route.source));
            }
        }
        // A later generation may use a source format we cannot parse.
        match selected {
            Some((_, source)) => Self::validated(serde_json::from_value(source)?),
            None => Ok(default),
        }
    }

    fn validated(config: Config) -> Result<Self> {
        ensure!(config.format == 1, "unsupported launcher configuration");
        let repository = config.repository.trim_end_matches('/').to_owned();
        endpoint(&repository)?;
        let (feed, releases, catalogue) = if let Some(directory) = config.updates {
            let base = directory.trim_end_matches('/').to_owned();
            endpoint(&base)?;
            let catalogue = format!("{base}/language-packs-2.json");
            (Feed::Directory { base }, repository.clone(), catalogue)
        } else {
            let project = repository
                .strip_prefix("https://github.com/")
                .context("a public updates directory is required for this Git host")?;
            ensure!(
                project.split('/').count() == 2
                    && project.split('/').all(|part| !part.is_empty()
                        && part
                            .bytes()
                            .all(|c| c.is_ascii_alphanumeric() || b"-_.".contains(&c))),
                "invalid GitHub project"
            );
            (Feed::Github { api: format!("https://api.github.com/repos/{project}/releases") },
                format!("{repository}/releases"),
                format!("https://raw.githubusercontent.com/{project}/main/tools/launcher/language-packs-2.json"))
        };
        let releases = config.releases.unwrap_or(releases);
        let catalogue = config.catalogue.unwrap_or(catalogue);
        endpoint(&releases)?;
        endpoint(&catalogue)?;
        let index = config.index.unwrap_or_else(|| INDEX.into());
        let checksums = config.checksums.unwrap_or_else(|| SUMS.into());
        ensure!(
            !index.eq_ignore_ascii_case(&checksums),
            "duplicate metadata file"
        );
        for name in [&index, &checksums] {
            ensure!(
                !name.is_empty()
                    && !name.starts_with('.')
                    && name.len() <= 255
                    && name
                        .bytes()
                        .all(|c| c.is_ascii_alphanumeric() || b"-_.".contains(&c)),
                "invalid metadata file"
            );
        }
        Ok(Self {
            index,
            checksums,
            repository,
            releases,
            catalogue,
            feed,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn published_configuration() -> Result<()> {
        let config = include_bytes!("../launcher.json");
        assert!(config.len() <= 8192);
        Source::parse(config)?;
        Ok(())
    }

    #[test]
    fn versioned_sources_preserve_the_bridge_for_old_launchers() -> Result<()> {
        let document = br#"{
          "format":1, "repository":"https://github.com/example/bridge",
          "updates":"https://files.example.org/bridge", "index":"bridge.json",
          "routes":[
            {"minimum":"3.0.0","source":{"format":99}},
            {"minimum":"2.10.0","source":{"format":1,"repository":"https://github.com/example/new"}},
            {"minimum":"2.8.0","source":{"format":1,"repository":"https://github.com/example/stable"}}
          ]
        }"#;
        let old = Source::for_build(document, "2.7.3")?;
        assert!(matches!(old.feed, Feed::Directory { .. }));
        assert_eq!(old.index, "bridge.json");
        for version in ["2.8.0", "2.9.9"] {
            let selected = Source::for_build(document, version)?;
            assert!(selected.repository.ends_with("/stable"));
            assert!(selected.catalogue.contains("/example/stable/"));
            assert_eq!(selected.index, INDEX);
        }
        assert!(Source::for_build(document, "2.10.0")?.repository.ends_with("/new"));
        assert!(Source::for_build(document, "3.0.0").is_err());
        Ok(())
    }

    #[test]
    fn reject_unsafe_or_incomplete_sources() {
        for json in [
            r#"{"format":1,"repository":"https://github.com/a/b","routes":[{"minimum":"0.0.0","source":{"format":1,"repository":"http://github.com/a/b"}}]}"#,
            r#"{"format":1,"repository":"https://github.com/a/b","routes":[{"minimum":"2.7","source":{}}]}"#,
            r#"{"format":1,"repository":"https://github.com/a/b","routes":[{"minimum":"2.7.4","source":{}},{"minimum":"2.7.4","source":{}}]}"#,
            r#"{"format":1,"repository":"https://github.com/a/b","index":"../index.json"}"#,
            r#"{"format":1,"repository":"https://github.com/a/b","checksums":"renaissance-update.json"}"#,
            r#"{"format":2,"repository":"https://github.com/a/b"}"#,
            r#"{"format":1,"repository":"https://github.com.evil.example/a/b"}"#,
            r#"{"format":1,"repository":"https://github.com/a/../b"}"#,
            r#"{"format":1,"repository":"https://git.example/group/project"}"#,
            r#"{"format":1,"repository":"https://git.example/project","updates":"http://mirror.example/"}"#,
            r#"{"format":1,"repository":"https://git.example/project","updates":"https://user@mirror.example/"}"#,
            r#"{"format":1,"repository":"https://github.com/a/b","releases":"file:///tmp/x"}"#,
            r#"{"format":1,"repository":"https://github.com/a/b","catalogue":"https://invalid.example/path?query"}"#,
        ] {
            assert!(Source::parse(json.as_bytes()).is_err(), "{json}");
        }
    }
}
