//! Where files come from: a local folder, a loopback server, or a pinned HTTPS
//! base from the project's list. The manifest checks every byte in all cases.
use crate::catalogue::Trust;
use crate::manifest::{digest, Component, Item, Manifest, MANIFEST, MANIFEST_LIMIT};
use crate::store::Stop;
use anyhow::{bail, ensure, Context, Result};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use std::time::Duration;
use url::{Host, Url};

#[cfg(not(test))]
const LIST: &[u8] = include_bytes!("../sources.json");
/// The tests ask no real service.
#[cfg(test)]
const LIST: &[u8] = br#"{"format": 2, "components": {}}"#;
pub const OVERRIDE: &str = "ARCANUM_HD_MEDIA_SOURCE";

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Entry {
    base: String,
    manifest_sha256: String,
    /// "session" for the project's delivery service; absent for plain files.
    #[serde(default)]
    access: Option<String>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct List {
    format: u32,
    components: Components,
}

#[derive(Default, Deserialize)]
#[serde(deny_unknown_fields)]
struct Components {
    #[serde(default)]
    movies: Vec<Entry>,
    #[serde(default)]
    portraits: Vec<Entry>,
    #[serde(default)]
    slides: Vec<Entry>,
}

#[derive(Clone)]
pub enum Source {
    Folder(PathBuf),
    Server { base: Url, pin: Option<String>, redirects: u32 },
    /// The project's delivery service: one short session, then parts by name.
    Service { base: Url, pin: Option<String>, token: Arc<Mutex<Option<String>>> },
}

const SERVICE: &str = "session+";

#[derive(Deserialize)]
struct Session {
    version: String,
    token: String,
}

#[derive(Deserialize)]
struct Refusal {
    error: String,
}

/// The service's own reason. A page from anything in front of it has none.
fn reason(response: ureq::Response) -> String {
    let mut body = Vec::new();
    let _ = response.into_reader().take(1024).read_to_end(&mut body);
    serde_json::from_slice::<Refusal>(&body).map_or_else(|_| "no reason given".into(), |r| r.error)
}

/// The service has decided. Asking again at once, renewing the session or going
/// to another source would work around it, so the next start asks again.
fn stopped(code: u16, response: ureq::Response) -> anyhow::Error {
    let why = format!("HTTP {code}: {}", reason(response));
    if code == 503 { Stop::Overloaded(why) } else { Stop::Network(why) }.into()
}

/// `800/A0021.bik` is the part `800-a0021.bik`; a list never has both cases.
/// The service knows names of up to 64 characters.
fn part(name: &str) -> String {
    name.replace('/', "-").to_ascii_lowercase()
}

/// The body and the offset it starts at. A server may ignore a range request.
pub struct Body {
    pub start: u64,
    pub reader: Box<dyn Read>,
}

pub fn loopback(url: &Url) -> bool {
    match url.host() {
        Some(Host::Domain(name)) => name == "localhost",
        Some(Host::Ipv4(ip)) => ip.is_loopback(),
        Some(Host::Ipv6(ip)) => ip.is_loopback(),
        None => false,
    }
}

pub(crate) fn base_url(text: &str) -> Result<Url> {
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
    if let Some(address) = text.strip_prefix(SERVICE) {
        return match local(address)? {
            Source::Server { base, pin, .. } => Ok(Source::Service { base, pin, token: Arc::default() }),
            _ => bail!("a session needs a localhost address"),
        };
    }
    if text.starts_with("http://") || text.starts_with("https://") {
        let base = base_url(text)?;
        ensure!(
            loopback(&base),
            "a local source is a folder or a localhost address"
        );
        return Ok(Source::Server { base, pin: None, redirects: 0 });
    }
    let path = PathBuf::from(text);
    ensure!(path.is_absolute(), "a source folder needs an absolute path");
    Ok(Source::Folder(path))
}

/// A signed catalogue may name only the origins that this build approves, and is
/// not led elsewhere by them.
fn mirrors(entries: &[Entry], trust: Option<&Trust>) -> Result<Vec<Source>> {
    let pin = entries.first().map(|e| e.manifest_sha256.clone());
    entries.iter().map(|entry| {
        let base = base_url(&entry.base)?;
        match trust {
            Some(trust) => trust.approve(&base)?,
            None => ensure!(base.scheme() == "https", "listed sources use HTTPS"),
        }
        ensure!(digest(&entry.manifest_sha256), "listed sources pin a manifest");
        ensure!(Some(&entry.manifest_sha256) == pin.as_ref(), "component mirrors must pin the same manifest");
        let pin = Some(entry.manifest_sha256.clone());
        match entry.access.as_deref() {
            None => Ok(Source::Server { base, pin, redirects: if trust.is_some() { 0 } else { 5 } }),
            Some("session") => Ok(Source::Service { base, pin, token: Arc::default() }),
            Some(other) => bail!("unknown access: {other:?}"),
        }
    }).collect()
}

impl List {
    pub fn of(&self, component: Component, trust: Option<&Trust>) -> Result<Vec<Source>> {
        let entries = match component {
            Component::Movies => &self.components.movies,
            Component::Portraits => &self.components.portraits,
            Component::Slides => &self.components.slides,
            Component::Textures => bail!("textures have a separate signed catalogue"),
        };
        mirrors(entries, trust)
    }

    /// One bad entry refuses the whole list, whichever component it is for.
    pub fn check(&self, trust: Option<&Trust>) -> Result<()> {
        ensure!(self.format == 2, "unsupported source list");
        let all = [Component::Movies, Component::Portraits, Component::Slides];
        all.into_iter().try_for_each(|c| self.of(c, trust).map(drop))
    }
}

pub fn listed(data: &[u8], component: Component) -> Result<Vec<Source>> {
    let list: List = serde_json::from_slice(data)?;
    list.check(None)?;
    list.of(component, None)
}

pub fn configured(chosen: Option<&str>, component: Component) -> Result<Vec<Source>> {
    match chosen.filter(|s| !s.is_empty()) {
        Some(text) => Ok(vec![local(text)?]),
        None => listed(LIST, component),
    }
}

pub fn agent(base: &Url, redirects: u32, timeout: Duration) -> ureq::Agent {
    let local = loopback(base);
    let mut builder = ureq::AgentBuilder::new()
        .https_only(!local)
        .redirects(if local { 0 } else { redirects })
        .timeout_connect(timeout)
        .timeout_read(timeout)
        .user_agent("Arcanum-Renaissance-HD");
    if !local {
        builder = builder.try_proxy_from_env(true);
    }
    builder.build()
}

fn body(response: ureq::Response, offset: u64) -> Result<Body> {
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

/// Sends a request to the service. When it says that this client is too fast,
/// waits as long as it asks, twice at most and no more than a minute in all.
/// Only a status question, which has a short timeout because a window waits for
/// it, does not wait. Once that was not enough, no later request waits
/// until the service answers again, so that the player soon reads the reason.
fn patient(timeout: Duration, send: impl Fn() -> Result<ureq::Response, ureq::Error>) -> Result<ureq::Response> {
    let mut waits = 0;
    let waits_not = timeout < Duration::from_secs(15) || GAVE_UP.get();
    let mut left = Duration::from_secs(if waits_not { 0 } else { 60 });
    loop {
        let refused = match send() {
            Err(ureq::Error::Status(429, refused)) => refused,
            Ok(answer) => {
                GAVE_UP.set(false);
                return Ok(answer);
            }
            other => return Ok(other?),
        };
        let pause = refused.header("Retry-After").and_then(|s| s.parse().ok()).map(Duration::from_secs);
        // Only the service's own answer passes soon; a daily limit does not.
        let why = reason(refused);
        match pause.filter(|p| why == "rate_limited" && *p <= left && waits < 2) {
            Some(pause) => {
                left -= pause;
                wait(pause);
            }
            None => {
                GAVE_UP.set(true);
                bail!(Stop::Overloaded(format!("HTTP 429: {why}")));
            }
        }
        waits += 1;
    }
}

thread_local! {
    /// The service stayed overloaded for as long as this run waits. All
    /// requests are made from one thread.
    static GAVE_UP: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
}

fn wait(pause: Duration) {
    #[cfg(test)]
    return WAITED.with_borrow_mut(|waited| waited.push(pause.as_secs()));
    #[cfg(not(test))]
    std::thread::sleep(pause);
}

#[cfg(test)]
thread_local! {
    /// The seconds that would have been waited.
    pub static WAITED: std::cell::RefCell<Vec<u64>> = const { std::cell::RefCell::new(Vec::new()) };
}

fn session(base: &Url, agent: &ureq::Agent, timeout: Duration) -> Result<String> {
    let address = base.join("session")?;
    let response = patient(timeout, || agent.post(address.as_str()).call()).map_err(|e| match e.downcast() {
        Ok(ureq::Error::Status(code, refused)) => stopped(code, refused),
        Ok(other) => other.into(),
        Err(e) => e,
    })?;
    // Neither a redirect nor an empty answer is an error to the HTTP library.
    if !matches!(response.status(), 200 | 201) {
        return Err(stopped(response.status(), response));
    }
    let mut data = Vec::new();
    response.into_reader().take(4096).read_to_end(&mut data)?;
    usable(base, &data).map_err(|e| Stop::Network(format!("{e:#}")).into())
}

fn usable(base: &Url, data: &[u8]) -> Result<String> {
    let session: Session = serde_json::from_slice(data).context("session")?;
    let version = base.path().trim_end_matches('/').rsplit('/').next();
    ensure!(version == Some(session.version.as_str()), "a session for another version");
    let plain = |b: u8| b.is_ascii_alphanumeric() || b"._-".contains(&b);
    ensure!((1..=512).contains(&session.token.len()) && session.token.bytes().all(plain), "unusable session");
    Ok(session.token)
}

/// One part. An expired session is renewed once; no other refusal renews it.
fn service(
    base: &Url,
    token: &Mutex<Option<String>>,
    name: &str,
    offset: u64,
    item: Option<&Item>,
    timeout: Duration,
) -> Result<Body> {
    // The session must not follow a redirect to another place.
    let agent = agent(base, 0, timeout);
    let address = base.join("parts/")?.join(&part(name))?;
    let etag = item.map(|item| format!("\"sha256-{}\"", item.sha256));
    let mut token = token.lock().unwrap_or_else(|e| e.into_inner());
    let mut renewed = false;
    loop {
        let bearer = match &*token {
            Some(token) => token.clone(),
            None => token.insert(session(base, &agent, timeout)?).clone(),
        };
        let sent = patient(timeout, || {
            let mut request = agent
                .get(address.as_str())
                .set("Authorization", &format!("Bearer {bearer}"));
            if offset > 0 {
                request = request.set("Range", &format!("bytes={offset}-"));
                if let Some(etag) = &etag {
                    request = request.set("If-Range", etag);
                }
            }
            request.call()
        });
        let response = match sent {
            Ok(response) => response,
            Err(e) => match e.downcast::<ureq::Error>()? {
                ureq::Error::Status(401, refused) => {
                    *token = None;
                    let why = reason(refused);
                    if why != "session_expired" || renewed {
                        bail!(Stop::Network(format!("HTTP 401: {why}")));
                    }
                    renewed = true;
                    continue;
                }
                // The caller starts this movie again.
                error @ ureq::Error::Status(416, _) if offset > 0 => return Err(error.into()),
                ureq::Error::Status(code, refused) => return Err(stopped(code, refused)),
                other => return Err(other.into()),
            },
        };
        if response.status() != 200 && (response.status() != 206 || offset == 0) {
            return Err(stopped(response.status(), response));
        }
        if response.status() == 206 {
            ensure!(etag.as_deref() == response.header("ETag"), "the rest is of another file");
            let whole = item.map(|i| format!("bytes {offset}-{}/{}", i.bytes - 1, i.bytes));
            ensure!(whole.as_deref() == response.header("Content-Range"), "unexpected range");
        }
        // Known before a byte is kept, so a wrong answer cannot spoil a partial file.
        if let Some(item) = item {
            let rest = item.bytes - if response.status() == 206 { offset } else { 0 };
            let length = response.header("Content-Length").and_then(|n| n.parse().ok());
            ensure!(length == Some(rest), "unexpected length: {length:?}");
        }
        return body(response, offset);
    }
}

impl Source {
    fn get(&self, name: &str, offset: u64, item: Option<&Item>, timeout: Duration) -> Result<Body> {
        match self {
            Source::Folder(root) => {
                let mut file = File::open(root.join(name)).with_context(|| name.to_owned())?;
                file.seek(SeekFrom::Start(offset))?;
                Ok(Body {
                    start: offset,
                    reader: Box::new(file),
                })
            }
            Source::Server { base, redirects, .. } => {
                let mut request = agent(base, *redirects, timeout).get(base.join(name)?.as_str());
                if offset > 0 {
                    request = request.set("Range", &format!("bytes={offset}-"));
                }
                body(request.call()?, offset)
            }
            Source::Service { base, token, .. } => service(base, token, name, offset, item, timeout),
        }
    }

    pub fn manifest(&self, timeout: Duration, component: Component) -> Result<(Vec<u8>, Manifest)> {
        let mut data = Vec::new();
        self.get(MANIFEST, 0, None, timeout)?
            .reader
            .take(MANIFEST_LIMIT + 1)
            .read_to_end(&mut data)?;
        ensure!(data.len() as u64 <= MANIFEST_LIMIT, "manifest too large");
        if let Source::Server { pin: Some(pin), .. } | Source::Service { pin: Some(pin), .. } = self {
            ensure!(
                hex::encode(Sha256::digest(&data)) == *pin,
                "manifest checksum mismatch"
            );
        }
        let manifest = Manifest::parse(&data)?;
        component.check(&manifest)?;
        Ok((data, manifest))
    }

    /// Whether this source can deliver such a list, whoever sent the list.
    pub fn suits(&self, manifest: &Manifest) -> Result<()> {
        if let Source::Service { .. } = self {
            manifest.distinct()?;
            let long = manifest.files.iter().find(|i| part(&format!("{}/{}", i.preset, i.name)).len() > 64);
            ensure!(long.is_none(), "the service has no such long name: {long:?}");
        }
        Ok(())
    }

    pub(crate) fn texture_list(&self, timeout: Duration) -> Result<Vec<u8>> {
        let mut data = Vec::new();
        self.texture_get(MANIFEST, 0, None, timeout)?.reader.take(MANIFEST_LIMIT + 1).read_to_end(&mut data)?;
        ensure!(data.len() as u64 <= MANIFEST_LIMIT, Stop::Checksum("texture list too large".into()));
        Ok(data)
    }

    pub(crate) fn texture_get(&self, name: &str, offset: u64, item: Option<&Item>, timeout: Duration) -> Result<Body> {
        ensure!(digest(name) || matches!(name, "set.json" | MANIFEST), "invalid texture transfer name");
        match self {
            Source::Service { base, token, .. } => service(base, token, name, offset, item, timeout),
            Source::Server { base, .. } => {
                let a = agent(base, 0, timeout);
                let address = base.join("parts/")?.join(name)?;
                let mut request = a.get(address.as_str());
                let etag = item.map(|i| format!("\"sha256-{}\"", i.sha256));
                if offset > 0 {
                    request = request.set("Range", &format!("bytes={offset}-"));
                    if let Some(etag) = &etag { request = request.set("If-Range", etag); }
                }
                let response = request.call()?;
                if response.status() == 206 {
                    ensure!(offset > 0 && etag.as_deref() == response.header("ETag"), "the rest is of another file");
                    let whole = item.map(|i| format!("bytes {offset}-{}/{}", i.bytes - 1, i.bytes));
                    ensure!(whole.as_deref() == response.header("Content-Range"), "unexpected range");
                }
                if let Some(item) = item {
                    let rest = item.bytes - if response.status() == 206 { offset } else { 0 };
                    ensure!(response.header("Content-Length").and_then(|n| n.parse().ok()) == Some(rest), "unexpected length");
                }
                body(response, offset)
            }
            Source::Folder(_) => bail!("textures need a signed source"),
        }
    }

    pub fn open(&self, item: &Item, offset: u64) -> Result<Body> {
        if item.preset == "textures" {
            return self.texture_get(&item.name, offset, Some(item), Duration::from_secs(30));
        }
        self.get(
            &format!("{}/{}", item.preset, item.name),
            offset,
            Some(item),
            Duration::from_secs(30),
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_waits_for_one_request_fit_into_a_minute() {
        let ask = |pauses: &[u64], timeout: u64| {
            WAITED.take();
            GAVE_UP.set(false);
            let sent = std::cell::Cell::new(0);
            let answer = patient(Duration::from_secs(timeout), || {
                let at = sent.replace(sent.get() + 1);
                let Some(pause) = pauses.get(at) else {
                    return Ok(ureq::Response::new(200, "OK", "").unwrap());
                };
                let text = format!("HTTP/1.1 429 Slow\r\nRetry-After: {pause}\r\n\r\n{{\"error\":\"rate_limited\"}}");
                Err(ureq::Error::Status(429, text.parse().unwrap()))
            });
            if let Err(e) = &answer {
                assert!(matches!(e.downcast_ref(), Some(Stop::Overloaded(_))));
            }
            (answer.is_ok(), WAITED.take())
        };
        assert_eq!(ask(&[60], 30), (true, vec![60]));
        assert_eq!(ask(&[20, 40], 30), (true, vec![20, 40]));
        assert_eq!(ask(&[60, 60], 30), (false, vec![60]));
        assert_eq!(ask(&[31, 30], 30), (false, vec![31]));
        assert_eq!(ask(&[61], 30), (false, vec![]));
        assert_eq!(ask(&[1, 1, 1], 30), (false, vec![1, 1]));
        assert_eq!(ask(&[1], 5), (false, vec![]));
        let refused = || Err(ureq::Error::Status(429, "HTTP/1.1 429 Slow\r\nRetry-After: 1\r\n\r\n{\"error\":\"rate_limited\"}".parse().unwrap()));
        assert!(patient(Duration::from_secs(30), refused).is_err());
        assert_eq!(WAITED.take(), [] as [u64; 0], "the run has given up waiting");
        assert!(patient(Duration::from_secs(30), || Ok(ureq::Response::new(200, "OK", "").unwrap())).is_ok());
        assert!(patient(Duration::from_secs(30), refused).is_err());
        assert_eq!(WAITED.take(), [1, 1], "the service had answered again");
    }

    #[test]
    fn each_component_accepts_only_its_own_list() {
        let item = |preset: &str, name: &str| Item {
            preset: preset.into(),
            name: name.into(),
            bytes: 42,
            sha256: "0".repeat(64),
        };
        let mut manifest = Manifest {format: 1, files: vec![item("800", "50000.bik")]};
        assert!(Component::Movies.check(&manifest).is_ok());
        assert!(Component::Slides.check(&manifest).is_err());
        manifest.files.push(item("slides", "arcanum-test.png"));
        assert!(Component::Movies.check(&manifest).is_err());
        assert!(Component::Slides.check(&manifest).is_err());
        manifest.files.remove(0);
        assert!(Component::Slides.check(&manifest).is_ok());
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
        for component in [Component::Movies, Component::Portraits, Component::Slides] {
            let sources = listed(include_bytes!("../sources.json"), component).unwrap();
            assert!(matches!(&sources[..], [Source::Service { base, pin: Some(_), .. }] if base.scheme() == "https"));
        }
        let pin = "a".repeat(64);
        let list = |base: &str, pin: &str| {
            listed(
                format!(
                    r#"{{"format":2,"components":{{"movies":[{{"base":"{base}","manifest_sha256":"{pin}"}}]}}}}"#
                )
                .as_bytes(), Component::Movies,
            )
        };
        assert!(list("https://example.com/movies", &pin).is_ok());
        assert!(list("http://example.com/movies", &pin).is_err());
        assert!(list("https://example.com/movies", "").is_err());
        assert!(local("session+http://127.0.0.1:9/v1/packs/1/").is_ok());
        assert!(local("session+https://example.com/v1/packs/1/").is_err());
        assert!(local("session+/absolute/folder").is_err());
        let access = |access: &str| {
            let entry = format!(
                r#"{{"format":2,"components":{{"movies":[{{"base":"https://example.com/v1/packs/1/","access":"{access}","manifest_sha256":"{pin}"}}]}}}}"#
            );
            listed(entry.as_bytes(), Component::Movies)
        };
        assert!(matches!(access("session").unwrap()[..], [Source::Service { pin: Some(_), .. }]));
        assert!(access("open").is_err());
    }

    #[test]
    fn independent_mirror_lists_pin_one_hash_per_component() {
        let item = |base: &str, pin: &str| serde_json::json!({"base":base, "manifest_sha256":pin});
        let a = "a".repeat(64);
        let b = "b".repeat(64);
        let mut data = serde_json::json!({"format":2,"components":{
            "movies":[item("https://example.com/movies-v1", &a),item("https://mirror.example.com/movies-v1", &a)],
            "slides":[item("https://example.com/slides-v1", &b)]
        }});
        let bytes = serde_json::to_vec(&data).unwrap();
        assert_eq!(listed(&bytes, Component::Movies).unwrap().len(), 2);
        assert_eq!(listed(&bytes, Component::Slides).unwrap().len(), 1);
        assert!(listed(&bytes, Component::Portraits).unwrap().is_empty());
        data["components"]["movies"][1]["manifest_sha256"] = b.into();
        assert!(listed(&serde_json::to_vec(&data).unwrap(), Component::Movies).is_err());
    }

}
