//! The signed source list: made-up movies, a loopback server and a key that
//! exists only in these tests.
use crate::catalogue::{Answer, Origin, Trust, LIMIT, PURPOSE};
use crate::manifest::{Component, Item, Manifest};
use crate::source::Source;
use crate::store::{Store, FAIL_NOTE, STOP_AFTER};
use crate::{run_with, status, Args, UNAVAILABLE};
use ring::signature::{Ed25519KeyPair, KeyPair};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::fs;
use std::io::{BufRead, BufReader, Write};
use std::net::TcpListener;
use std::path::PathBuf;
use std::sync::{Arc, Mutex};

const NEVER: u64 = 4_102_444_800;

fn key(seed: u8) -> Ed25519KeyPair {
    Ed25519KeyPair::from_seed_unchecked(&[seed; 32]).unwrap()
}

fn sign(seed: u8, data: &[u8]) -> Vec<u8> {
    let signature = key(seed).sign(&[PURPOSE, data].concat());
    [hex::encode(signature).as_bytes(), b"\n", data].concat()
}

type Answers = Arc<Mutex<HashMap<String, (String, Vec<u8>)>>>;

/// A game folder, and a server with two versions of one movie preset.
struct World {
    _dir: tempfile::TempDir,
    game: PathBuf,
    server: String,
    answers: Answers,
    asked: Arc<Mutex<Vec<String>>>,
    compiled: Vec<Source>,
    /// The oldest revision this build accepts.
    floor: u64,
}

const VERSIONS: [(&str, &[(&str, &str)]); 2] =
    [("v1", &[("50000.bik", "first")]), ("v2", &[("50000.bik", "second"), ("Logo.bik", "logo")])];

impl World {
    fn new() -> Self {
        let dir = tempfile::tempdir().unwrap();
        let game = dir.path().join("game");
        fs::create_dir_all(game.join("modern-ui/hd-movies")).unwrap();
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let world = Self {
            _dir: dir,
            game,
            server: format!("http://{}", listener.local_addr().unwrap()),
            answers: Arc::default(),
            asked: Arc::default(),
            compiled: Vec::new(),
            floor: 0,
        };
        let (answers, asked) = (world.answers.clone(), world.asked.clone());
        std::thread::spawn(move || {
            for stream in listener.incoming() {
                let mut stream = stream.unwrap();
                let mut lines = BufReader::new(stream.try_clone().unwrap()).lines();
                let first = lines.next().unwrap().unwrap();
                lines.map_while(|l| l.ok().filter(|l| !l.is_empty())).for_each(drop);
                let path = first.split(' ').nth(1).unwrap().to_owned();
                let (head, body) = answers.lock().unwrap().get(&path).cloned().unwrap_or(("404 Not Found\r\n".into(), vec![]));
                asked.lock().unwrap().push(path);
                let _ = write!(stream, "HTTP/1.1 {head}Content-Length: {}\r\nConnection: close\r\n\r\n", body.len());
                let _ = stream.write_all(&body);
            }
        });
        for (version, movies) in VERSIONS {
            let files = movies.iter().map(|(name, data)| {
                world.put(&format!("/{version}/800/{name}"), data.as_bytes());
                Item {
                    preset: "800".into(),
                    name: name.to_string(),
                    bytes: data.len() as u64,
                    sha256: hex::encode(Sha256::digest(data)),
                }
            });
            let list = serde_json::to_vec(&Manifest { format: 1, files: files.collect() }).unwrap();
            world.put(&format!("/{version}/manifest.json"), &list);
        }
        world
    }
    fn put(&self, path: &str, data: &[u8]) {
        self.answers.lock().unwrap().insert(path.into(), ("200 OK\r\n".into(), data.to_vec()));
    }
    fn entry(&self, version: &str) -> Value {
        let list = &self.answers.lock().unwrap()[&format!("/{version}/manifest.json")].1;
        json!({"base": format!("{}/{version}/", self.server), "manifest_sha256": hex::encode(Sha256::digest(list))})
    }
    fn catalogue(&self, revision: u64, expires: u64, movies: Value) -> Vec<u8> {
        let sources = json!({"format": 2, "components": {"movies": movies}});
        serde_json::to_vec(&json!({"format": 1, "revision": revision, "expires": expires, "sources": sources})).unwrap()
    }
    /// What the project publishes at its first address.
    fn publish(&self, revision: u64, movies: Value) {
        self.put("/a", &sign(1, &self.catalogue(revision, NEVER, movies)));
    }
    fn down(&self) {
        self.answers.lock().unwrap().retain(|path, _| path.len() > 2);
    }
    fn trust(&self) -> Trust {
        let addresses = ["a", "b", "c"].map(|name| format!("{}/{name}", self.server));
        let config = json!({"format": 1, "revision": self.floor, "keys": [hex::encode(key(1).public_key())],
            "addresses": addresses, "origins": [self.server]});
        Trust::parse(&serde_json::to_vec(&config).unwrap(), true).unwrap()
    }
    fn origin(&self) -> Origin {
        Origin::with(self.compiled.clone(), Component::Movies, Some(self.trust()))
    }
    fn store(&self) -> Store {
        Store::new(&self.game).unwrap()
    }
    fn args(&self, words: &[&str]) -> Args {
        let words = words.iter().copied().chain(["--game", self.game.to_str().unwrap()]);
        Args::parse(words.map(String::from)).unwrap().unwrap()
    }
    fn install(&self) -> u8 {
        run_with(&self.args(&["install", "--preset", "800"]), &self.store(), &self.origin()).unwrap()
    }
    /// The source state, and what is left to receive for the preset.
    fn status(&self) -> (String, u64) {
        self.seen(&["status", "--refresh"])
    }
    fn seen(&self, words: &[&str]) -> (String, u64) {
        let text = status(&self.store(), &self.origin(), &self.args(words)).unwrap().text(false).unwrap();
        let needed = text.lines().find_map(|l| l.strip_prefix("preset 800 ")).unwrap().split(' ').nth(2).unwrap();
        (text.lines().next().unwrap()["source ".len()..].to_owned(), needed.parse().unwrap())
    }
    fn movies(&self) -> Vec<(String, String)> {
        let folder = fs::read_dir(self.game.join("modern-ui/hd-movies/800")).into_iter().flatten().flatten();
        let mut movies: Vec<_> =
            folder.map(|e| (e.file_name().into_string().unwrap(), fs::read_to_string(e.path()).unwrap())).collect();
        movies.sort();
        movies
    }
    fn has(&self, version: usize) -> bool {
        let listed = VERSIONS[version - 1].1.iter().map(|(name, data)| (name.to_string(), data.to_string()));
        self.movies() == listed.collect::<Vec<_>>()
    }
    fn kept(&self) -> PathBuf {
        self.game.join("modern-ui/hd-media/catalogue")
    }
    fn log(&self) -> String {
        fs::read_to_string(self.game.join("modern-ui/hd-media/helper.log")).unwrap_or_default()
    }
    fn asked(&self) -> Vec<String> {
        std::mem::take(&mut *self.asked.lock().unwrap())
    }
}

#[test]
fn the_shipped_configuration_trusts_nobody_and_allows_no_loopback() {
    let shipped = include_bytes!("../catalogue.json");
    let trust = Trust::parse(shipped, false).unwrap();
    assert!(!Origin::with(vec![], Component::Movies, Some(trust)).possible());
    let config = |address: &str, origin: &str| {
        let config = json!({"format": 1, "revision": 0, "keys": ["a".repeat(64)], "addresses": [address], "origins": [origin]});
        serde_json::to_vec(&config).unwrap()
    };
    let (good, local) = ("https://example.org/a", "http://127.0.0.1:9/");
    assert!(Trust::parse(&config(good, good), false).is_ok());
    for (address, origin) in [(local, good), (good, local)] {
        assert!(Trust::parse(&config(address, origin), false).is_err());
        assert!(Trust::parse(&config(address, origin), true).is_ok());
    }
    for bad in ["http://example.org/", "http://localhost.example.org/", "ftp://127.0.0.1/"] {
        assert!(Trust::parse(&config(bad, good), true).is_err(), "{bad}");
    }
}

/// The game asks the network only if the first answer is not "none".
#[test]
fn the_first_catalogue_is_offered_and_nothing_starts_by_itself() {
    let w = World::new();
    assert_eq!(w.seen(&["status"]).0, "cached");
    assert!(w.asked().is_empty());
    assert_eq!(w.status().0, "offline");
    w.publish(1, json!([w.entry("v1")]));
    assert_eq!(w.status(), ("ready".into(), 5));
    assert!(w.movies().is_empty() && w.store().wanted().is_empty());
    assert_eq!(run_with(&w.args(&["install"]), &w.store(), &w.origin()).unwrap(), 0);
    assert!(w.movies().is_empty());
}

#[test]
fn versions_change_and_go_back_by_newer_catalogues_only() {
    let w = World::new();
    w.publish(1, json!([w.entry("v1")]));
    assert_eq!(w.install(), 0);
    assert!(w.has(1));
    w.publish(2, json!([w.entry("v2")]));
    // Told, but not done without the player.
    assert!(w.status().1 > 0 && w.has(1) && w.store().wanted().is_empty());
    assert_eq!(w.install(), 0);
    assert!(w.has(2));
    // The first catalogue again is a replay and changes nothing.
    w.publish(1, json!([w.entry("v1")]));
    assert_eq!(w.status(), ("ready".into(), 0));
    assert_eq!(w.install(), 0);
    assert!(w.has(2) && w.log().contains("catalogue 1 is older than 2"));
    // Its files return under a newer revision.
    w.publish(3, json!([w.entry("v1")]));
    assert!(w.status().1 > 0 && w.has(2));
    assert_eq!(w.install(), 0);
    assert!(w.has(1));
    assert_eq!(w.status(), ("ready".into(), 0));
}

/// Each of these leaves the good catalogue in force, byte for byte.
#[test]
fn whatever_is_not_a_good_newer_catalogue_is_refused() {
    let w = World::new();
    w.publish(2, json!([w.entry("v1")]));
    assert_eq!(w.install(), 0);
    let kept = fs::read(w.kept()).unwrap();
    let next = w.catalogue(3, NEVER, json!([w.entry("v2")]));
    let good = sign(1, &next);
    let change = |at: usize| {
        let mut data = good.clone();
        data[at] = if data[at] == b'0' { b'1' } else { b'0' };
        data
    };
    let with = |edit: &dyn Fn(&mut Value)| {
        let mut value = serde_json::from_slice(&next).unwrap();
        edit(&mut value);
        sign(1, &serde_json::to_vec(&value).unwrap())
    };
    let entry = |key: &'static str, value: Value| {
        with(&move |v: &mut Value| v["sources"]["components"]["movies"][0][key] = value.clone())
    };
    let plain = key(1).sign(&next);
    let port = w.server.rsplit(':').next().unwrap();
    let mut long = next.clone();
    long.resize(LIMIT as usize, b' ');
    let second = json!({"base": format!("{}/v1/", w.server), "manifest_sha256": "a".repeat(64)});
    let cases = [
        ("changed content", change(good.len() - 5), "not signed"),
        ("changed signature", change(3), "not signed"),
        ("another key", sign(2, &next), "not signed"),
        ("signed for something else", [hex::encode(plain).as_bytes(), b"\n", &next].concat(), "not signed"),
        ("without a signature", next.clone(), "not a signed"),
        ("cut", good[..good.len() - 1].to_vec(), "not signed"),
        ("empty", vec![], "not a signed"),
        ("longer than allowed", sign(1, &long), "too large"),
        ("expired", sign(1, &w.catalogue(3, 1_700_000_000, json!([w.entry("v2")]))), "has expired"),
        ("older", sign(1, &w.catalogue(1, NEVER, json!([w.entry("v2")]))), "is older"),
        ("same number, other content", sign(1, &w.catalogue(2, NEVER, json!([w.entry("v2")]))), "another catalogue 2"),
        ("newer format", with(&|v| v["format"] = 2.into()), "unsupported catalogue"),
        ("newer source format", with(&|v| v["sources"]["format"] = 3.into()), "unsupported source list"),
        ("unknown field", with(&|v| v["note"] = "x".into()), "unknown field"),
        ("unknown component", with(&|v| v["sources"]["components"]["sounds"] = json!([])), "unknown field"),
        ("unknown host", entry("base", "https://example.org/v2/".into()), "not an approved source"),
        ("other name of the host", entry("base", format!("http://localhost:{port}/v2/").into()), "not an approved source"),
        ("other port", entry("base", "http://127.0.0.1:9/v2/".into()), "not an approved source"),
        ("remote without HTTPS", entry("base", "http://example.org/v2/".into()), "HTTPS"),
        ("no pin", entry("manifest_sha256", "".into()), "pin a manifest"),
        ("unknown access", entry("access", "open".into()), "unknown access"),
        ("two versions at once", with(&|v| v["sources"]["components"]["movies"] = json!([v["sources"]["components"]["movies"][0], second])), "same manifest"),
        ("bad entry of another component",
            with(&|v| v["sources"]["components"]["slides"] = json!([{"base": "https://example.org/", "manifest_sha256": "a".repeat(64)}])),
            "not an approved source"),
    ];
    for (case, data, why) in cases {
        w.put("/a", &data);
        let before = w.log().len();
        assert_eq!(w.status(), ("ready".into(), 0), "{case}");
        assert!(w.log()[before..].contains(why), "{case}: {}", &w.log()[before..]);
        assert_eq!(w.install(), 0, "{case}");
        assert!(w.has(1) && fs::read(w.kept()).unwrap() == kept, "{case}");
    }
    w.put("/a", &good);
    assert_eq!(w.install(), 0);
    assert!(w.has(2));
}

#[test]
fn no_redirect_is_followed() {
    let w = World::new();
    w.publish(1, json!([w.entry("v1")]));
    let moved = |to: &str| (format!("302 Found\r\nLocation: {to}\r\n"), vec![]);
    let good = w.answers.lock().unwrap()["/a"].clone();
    w.answers.lock().unwrap().insert("/good".into(), good.clone());
    w.answers.lock().unwrap().insert("/a".into(), moved("/good"));
    assert_eq!(w.install(), UNAVAILABLE);
    assert!(!w.asked().contains(&"/good".into()) && !w.kept().exists());
    w.answers.lock().unwrap().insert("/a".into(), good);
    let list = w.answers.lock().unwrap().insert("/v1/manifest.json".into(), moved("/list")).unwrap();
    w.answers.lock().unwrap().insert("/list".into(), list);
    assert_eq!(w.install(), UNAVAILABLE);
    assert!(!w.asked().contains(&"/list".into()) && w.movies().is_empty());
    // Agreed to before the list was asked for, so the next start goes on.
    assert_eq!(w.store().wanted(), ["800"]);
}

/// Two copies: one may be old, broken or gone.
#[test]
fn the_newest_copy_counts() {
    let w = World::new();
    let old = sign(1, &w.catalogue(1, NEVER, json!([w.entry("v1")])));
    let new = sign(1, &w.catalogue(2, NEVER, json!([w.entry("v2")])));
    for (first, second) in [(Some(&old), Some(&new)), (Some(&new), Some(&old)), (None, Some(&new))] {
        let _ = fs::remove_file(w.kept());
        w.down();
        for (path, data) in [("/a", first), ("/b", second)] {
            if let Some(data) = data {
                w.put(path, data);
            }
        }
        assert_eq!(w.status().0, "ready");
        assert_eq!(fs::read(w.kept()).unwrap(), new);
    }
}

/// Both are signed, so neither can be preferred, whichever answers first.
#[test]
fn two_contents_under_one_revision_download_nothing() {
    for held in [false, true] {
        for turned in [false, true] {
            let w = World::new();
            if held {
                w.publish(1, json!([w.entry("v1")]));
                assert_eq!(w.install(), 0);
                w.store().want(&["800"]).unwrap();
            }
            let kept = fs::read(w.kept()).ok();
            let before = (w.movies(), w.store().wanted());
            let active = sign(1, &w.catalogue(2, NEVER, json!([w.entry("v2")])));
            let stopped = sign(1, &w.catalogue(2, NEVER, json!([])));
            let (first, second) = if turned { (&stopped, &active) } else { (&active, &stopped) };
            w.put("/a", first);
            w.put("/b", second);
            w.asked();
            let case = format!("held {held}, turned {turned}");
            assert_eq!(w.status().0, "offline", "{case}");
            let again = if held { &["install"][..] } else { &["install", "--preset", "800"] };
            assert_eq!(run_with(&w.args(again), &w.store(), &w.origin()).unwrap(), UNAVAILABLE, "{case}");
            assert!(w.asked().iter().all(|path| path.len() == 2), "{case}: only the catalogues");
            assert_eq!(w.log().matches("two different catalogues 2").count(), 2, "{case}");
            assert_eq!((w.movies(), w.store().wanted()), before, "{case}");
            assert_eq!(fs::read(w.kept()).ok(), kept, "{case}");
            // The same catalogue twice is no conflict.
            w.put("/a", &active);
            w.put("/b", &active);
            assert_eq!(w.install(), 0, "{case}");
            assert!(w.has(2), "{case}");
        }
    }
}

/// The request is not kept, unlike one without a connection.
#[test]
fn a_contradiction_leaves_the_queue_as_it_was() {
    for turned in [false, true] {
        for compiled in [false, true] {
            for (before, asked) in [(&[][..], "1080"), (&["800"], "1080"), (&["800", "1080"], "1080"), (&["800"], "800")] {
                let mut w = World::new();
                if compiled {
                    w.compiled = vec![crate::source::local(&format!("{}/v1/", w.server)).unwrap()];
                } else {
                    w.publish(1, json!([w.entry("v1")]));
                }
                assert_eq!(w.install(), 0);
                w.store().want(before).unwrap();
                let kept = fs::read(w.kept()).ok();
                assert_eq!(kept.is_none(), compiled);
                let contents = [json!([w.entry("v2")]), json!([])].map(|movies| sign(1, &w.catalogue(2, NEVER, movies)));
                w.put(["/a", "/b"][turned as usize], &contents[0]);
                w.put(["/b", "/a"][turned as usize], &contents[1]);
                w.asked();
                let case = format!("turned {turned}, compiled {compiled}, {before:?} and {asked}");
                let install = || run_with(&w.args(&["install", "--preset", asked]), &w.store(), &w.origin()).unwrap();
                assert_eq!(install(), UNAVAILABLE, "{case}");
                assert_eq!(w.store().wanted(), before, "{case}");
                assert!(w.has(1) && fs::read(w.kept()).ok() == kept, "{case}");
                assert!(w.asked().iter().all(|path| path.len() == 2), "{case}");
                // Without any answer the request is kept, the newest first.
                w.answers.lock().unwrap().clear();
                assert_eq!(install(), UNAVAILABLE, "{case}");
                let rest = before.iter().filter(|p| **p != asked);
                assert_eq!(w.store().wanted(), std::iter::once(&asked).chain(rest).copied().collect::<Vec<_>>(), "{case}");
            }
        }
    }
}

/// Three addresses: a higher revision settles a conflict below it.
#[test]
fn a_higher_revision_settles_a_conflict() {
    let w = World::new();
    let copies = [(1, json!([w.entry("v1")])), (1, json!([])), (2, json!([w.entry("v2")]))];
    let paths = ["/a", "/b", "/c"];
    for shift in 0..3 {
        let _ = fs::remove_file(w.kept());
        for (i, (revision, movies)) in copies.iter().enumerate() {
            w.put(paths[(i + shift) % 3], &sign(1, &w.catalogue(*revision, NEVER, movies.clone())));
        }
        assert_eq!(w.status().0, "ready", "{shift}");
        assert_eq!(fs::read(w.kept()).unwrap(), sign(1, &w.catalogue(2, NEVER, copies[2].1.clone())), "{shift}");
        assert!(!w.log().contains("two different"));
    }
}

#[test]
fn without_a_connection_the_kept_catalogue_and_the_movies_stay() {
    let mut w = World::new();
    w.publish(1, json!([w.entry("v1")]));
    assert_eq!(w.install(), 0);
    // The catalogue is away, its source is not.
    w.down();
    assert_eq!(w.status(), ("ready".into(), 0));
    fs::remove_file(w.game.join("modern-ui/hd-movies/800/50000.bik")).unwrap();
    assert_eq!(w.install(), 0);
    assert!(w.has(1));
    // Everything is away.
    let answers = std::mem::take(&mut *w.answers.lock().unwrap());
    assert_eq!(w.status(), ("offline".into(), 0));
    assert_eq!(w.install(), UNAVAILABLE);
    assert!(w.has(1) && w.store().wanted() == ["800"]);
    *w.answers.lock().unwrap() = answers;
    // Kept, but expired or damaged: the compiled list does not step in.
    w.compiled = Origin::with(vec![], Component::Movies, None).known(&w.store()).unwrap().unwrap();
    w.compiled.push(crate::source::local(&format!("{}/v2/", w.server)).unwrap());
    let good = fs::read(w.kept()).unwrap();
    let expired = sign(1, &w.catalogue(1, 1_700_000_000, json!([w.entry("v1")])));
    for kept in [expired, good[..good.len() - 1].to_vec(), vec![]] {
        fs::write(w.kept(), kept).unwrap();
        assert_eq!(w.status(), ("offline".into(), 0));
        assert_eq!(w.install(), UNAVAILABLE);
        assert!(w.has(1) && w.store().wanted() == ["800"]);
    }
    // An expired one still says what is too old.
    fs::write(w.kept(), sign(1, &w.catalogue(5, 1_700_000_000, json!([])))).unwrap();
    w.publish(4, json!([w.entry("v2")]));
    assert_eq!(w.install(), UNAVAILABLE);
    w.publish(6, json!([w.entry("v1")]));
    assert_eq!(w.install(), 0);
    assert!(w.has(1) && w.store().wanted().is_empty());
}

#[test]
fn the_compiled_list_serves_until_a_catalogue_that_is_not_older() {
    let mut w = World::new();
    w.compiled = vec![crate::source::local(&format!("{}/v1/", w.server)).unwrap()];
    assert_eq!(w.install(), 0);
    assert!(w.has(1) && !w.kept().exists());
    w.publish(2, json!([w.entry("v2")]));
    assert_eq!(w.install(), 0);
    assert!(w.has(2));
    // A newer build brings a list of its own; the kept catalogue is older.
    w.floor = 3;
    assert_eq!(w.install(), 0);
    assert!(w.has(1));
    assert!(w.log().contains("catalogue 2 is older than this build"));
    w.publish(3, json!([w.entry("v2")]));
    assert_eq!(w.install(), 0);
    assert!(w.has(2));
}

/// The project can stop a component. No older or compiled source brings it back.
#[test]
fn a_stopped_component_is_not_downloaded_from_anywhere() {
    let mut w = World::new();
    w.compiled = vec![crate::source::local(&format!("{}/v2/", w.server)).unwrap()];
    w.publish(1, json!([w.entry("v1")]));
    assert_eq!(w.install(), 0);
    w.publish(2, json!([]));
    assert_eq!(w.status(), ("none".into(), 0));
    w.store().want(&["800"]).unwrap();
    for online in [true, false] {
        if !online {
            w.down();
        }
        w.asked();
        assert_eq!(w.install(), UNAVAILABLE);
        let mut asked = w.asked();
        asked.sort();
        assert_eq!(asked, ["/a", "/b", "/c"], "only the catalogue");
        assert!(w.has(1) && w.store().wanted() == ["800"]);
        // The game must go on asking, or it would never hear of the end.
        assert_eq!(w.seen(&["status"]).0, "cached");
    }
    w.publish(3, json!([w.entry("v2")]));
    assert_eq!(run_with(&w.args(&["install"]), &w.store(), &w.origin()).unwrap(), 0);
    assert!(w.has(2));
}

#[test]
fn a_catalogue_that_cannot_be_kept_is_not_used_to_install() {
    let w = World::new();
    w.publish(1, json!([w.entry("v1")]));
    assert_eq!(w.install(), 0);
    let kept = fs::read(w.kept()).unwrap();
    w.publish(2, json!([w.entry("v2")]));
    let store = w.store();
    // Only this write fails: the consent before it and the list after it do not.
    FAIL_NOTE.set(Some((1, false)));
    let result = crate::install(&store, &w.origin(), &w.args(&["install", "--preset", "800"]));
    FAIL_NOTE.set(None);
    assert!(result.is_err() && w.has(1));
    assert_eq!(fs::read(w.kept()).unwrap(), kept);
    // Stopped before each change: always one whole catalogue, the old or the new.
    let new = w.answers.lock().unwrap()["/a"].1.clone();
    let mut stops = 0;
    loop {
        STOP_AFTER.set(Some(stops));
        let args = w.args(&["install", "--preset", "800"]);
        let ended = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| run_with(&args, &w.store(), &w.origin())));
        STOP_AFTER.set(None);
        let now = fs::read(w.kept()).unwrap();
        assert!(now == kept || now == new, "after {stops} steps");
        if ended.is_ok() {
            break;
        }
        stops += 1;
    }
    assert!(stops > 3 && w.has(2));
}

/// Made by tools/sign-hd-catalogue.py with OpenSSL; its private key is gone.
#[test]
fn a_catalogue_signed_by_the_tool_is_accepted() {
    let (key, signed) = include_str!("../testdata/catalogue").split_once('\n').unwrap();
    let config = json!({"format": 1, "revision": 0, "keys": [key], "addresses": ["https://example.org/a"],
        "origins": ["https://example.org"]});
    let w = World::new();
    let trust = |config: &Value| Trust::parse(&serde_json::to_vec(config).unwrap(), false).unwrap();
    fs::create_dir_all(w.kept().parent().unwrap()).unwrap();
    fs::write(w.kept(), signed).unwrap();
    let known = |trust| Origin::with(vec![], Component::Movies, Some(trust)).known(&w.store()).unwrap();
    assert!(matches!(&known(trust(&config)).unwrap()[..], [Source::Service { .. }, Source::Server { redirects: 0, .. }]));
    let mut other = config.clone();
    other["keys"][0] = hex::encode(self::key(1).public_key()).into();
    assert!(known(trust(&other)).is_none());
}

#[test]
fn several_components_ask_for_the_catalogue_once() {
    let world = World::new();
    world.publish(2, json!([world.entry("v1")]));
    let answers = std::rc::Rc::default();
    for _ in 0..3 {
        let origin = world.origin().sharing(&answers);
        assert!(matches!(origin.ask(&world.store(), std::time::Duration::from_secs(3), false).unwrap(), Answer::Known(Some(_))));
    }
    assert_eq!(world.asked().iter().filter(|p| *p == "/a").count(), 1);
}
