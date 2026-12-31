//! Synthetic files and a loopback server only. Nothing here uses the network.
use crate::manifest::{Component, Item, Manifest};
use crate::{run, Args, BUSY, CHECKSUM, FAILED, NO_SPACE, UNAVAILABLE};
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::fs;
use std::io::{BufRead, BufReader, Write};
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::thread;

fn movie(seed: u8, size: usize) -> Vec<u8> {
    (0..size)
        .map(|i| (i as u8).wrapping_mul(31).wrapping_add(seed) ^ (i >> 8) as u8)
        .collect()
}

fn sha(data: &[u8]) -> String {
    hex::encode(Sha256::digest(data))
}

/// These sources and no catalogue.
fn fixed(sources: &[crate::source::Source]) -> crate::catalogue::Origin {
    crate::catalogue::Origin::with(sources.to_vec(), Component::Movies, None)
}

struct Fixture {
    _dir: tempfile::TempDir,
    game: PathBuf,
    source: PathBuf,
}

const SIZES: [(&str, &str, u8, usize); 4] = [
    ("800", "50000.bik", 1, 700_000),
    ("800", "Logo.bik", 2, 40_000),
    ("1080", "50000.bik", 3, 900_000),
    ("1440", "50000.bik", 4, 1_200_000),
];

impl Fixture {
    fn new() -> Self {
        let dir = tempfile::tempdir().unwrap();
        let fixture = Self {
            game: dir.path().join("game"),
            source: dir.path().join("source"),
            _dir: dir,
        };
        fs::create_dir_all(fixture.game.join("modern-ui/hd-movies")).unwrap();
        for (preset, name, seed, size) in SIZES {
            fixture.publish(preset, name, &movie(seed, size));
        }
        fixture.manifest();
        fixture
    }
    fn publish(&self, preset: &str, name: &str, data: &[u8]) {
        let folder = self.component_source(component_of(preset)).join(preset);
        fs::create_dir_all(&folder).unwrap();
        fs::write(folder.join(name), data).unwrap();
    }
    fn component_source(&self, component: Component) -> PathBuf {
        match component {
            Component::Movies => self.source.clone(),
            other => self.source.with_file_name(format!("source-{}", other.presets()[0])),
        }
    }

    fn component_run(&self, component: Component, args: &[&str]) -> u8 {
        let path = self.component_source(component);
        if component == Component::Movies {
            return self.run_from(path.to_str().unwrap(), args);
        }
        let mut words = args.to_vec();
        words.extend(["--component", component.presets()[0]]);
        self.run_from(path.to_str().unwrap(), &words)
    }

    fn manifest(&self) {
        let files = SIZES
            .iter()
            .map(|(preset, name, ..)| {
                let data = fs::read(self.source.join(preset).join(name)).unwrap();
                Item {
                    preset: preset.to_string(),
                    name: name.to_string(),
                    bytes: data.len() as u64,
                    sha256: sha(&data),
                }
            })
            .collect();
        let manifest = Manifest { format: 1, files };
        fs::write(
            self.source.join("manifest.json"),
            serde_json::to_vec(&manifest).unwrap(),
        )
        .unwrap();
    }
    fn at(&self, path: &str) -> PathBuf {
        self.game.join("modern-ui").join(path)
    }
    fn run_from(&self, source: &str, args: &[&str]) -> u8 {
        let game = self.game.to_str().unwrap();
        let all = args
            .iter()
            .copied()
            .chain(["--game", game, "--source", source])
            .map(String::from);
        run(&Args::parse(all).unwrap().unwrap()).unwrap()
    }
    fn run(&self, args: &[&str]) -> u8 {
        let component = args.windows(2).find(|a| a[0] == "--preset").map_or(Component::Movies, |a| component_of(a[1]));
        self.component_run(component, args)
    }
    fn needed(&self, preset: &str) -> u64 {
        let store = crate::store::Store::for_component(&self.game, component_of(preset)).unwrap();
        let manifest = store.cached();
        let list = store.presets(manifest.as_ref());
        list.iter().find(|p| p.name == preset).unwrap().needed
    }
    fn parts(&self) -> usize {
        self.count("part")
    }
    fn count(&self, extension: &str) -> usize {
        let files = fs::read_dir(self.at("hd-media")).unwrap().flatten();
        // macOS keeps attributes in "._" files on FAT and exFAT.
        files
            .filter(|e| !e.file_name().to_string_lossy().starts_with("._"))
            .filter(|e| e.path().extension().is_some_and(|x| x == extension))
            .count()
    }
    /// Every movie, note and partial file with its bytes. Not the log or
    /// the progress shown to the game.
    fn tree(&self) -> HashMap<PathBuf, Vec<u8>> {
        let mut folders = vec![self.at("hd-movies"), self.at("hd-media")];
        let mut files = HashMap::new();
        while let Some(folder) = folders.pop() {
            for entry in fs::read_dir(folder).unwrap().flatten() {
                let (path, name) = (entry.path(), entry.file_name());
                let name = name.to_string_lossy();
                if entry.file_type().unwrap().is_dir() {
                    folders.push(path);
                } else if !name.starts_with("._") && !["helper.log", "lock", "progress"].contains(&&*name) {
                    files.insert(path.clone(), fs::read(path).unwrap());
                }
            }
        }
        files
    }
    /// Leaves a partial file as an interrupted download of ours would.
    fn start(&self, movie: &[u8], received: &[u8]) -> PathBuf {
        fs::create_dir_all(self.at("hd-media")).unwrap();
        let list = self.at("hd-media/partials");
        let started = fs::read_to_string(&list).unwrap_or_default();
        fs::write(list, started + &sha(movie) + "\n").unwrap();
        let part = self.at(&format!("hd-media/{}.part", sha(movie)));
        fs::write(&part, received).unwrap();
        part
    }
    fn assert_installed(&self, preset: &str) {
        for (p, name, seed, size) in SIZES {
            if p == preset {
                let data = fs::read(self.at("hd-movies").join(p).join(name)).unwrap();
                assert!(data == movie(seed, size), "{p}/{name}");
            }
        }
    }
}

#[derive(Default)]
struct Behaviour {
    /// Close after this many body bytes, once per entry.
    cuts: Vec<usize>,
    ignore_range: bool,
    status: Option<u16>,
    requests: Vec<(String, Option<usize>)>,
}

fn serve(root: &Path, behaviour: Behaviour) -> (String, Arc<Mutex<Behaviour>>) {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let address = format!("http://{}", listener.local_addr().unwrap());
    let shared = Arc::new(Mutex::new(behaviour));
    let (root, state) = (root.to_owned(), shared.clone());
    thread::spawn(move || {
        for stream in listener.incoming() {
            let mut stream = stream.unwrap();
            let mut lines = BufReader::new(stream.try_clone().unwrap()).lines();
            let first = lines.next().unwrap().unwrap();
            let path = first.split(' ').nth(1).unwrap()[1..].to_owned();
            let headers: HashMap<_, _> = lines
                .map_while(|l| l.ok().filter(|l| !l.is_empty()))
                .filter_map(|l| {
                    l.split_once(": ")
                        .map(|(k, v)| (k.to_lowercase(), v.to_owned()))
                })
                .collect();
            let range = headers
                .get("range")
                .map(|r| r[6..].trim_end_matches('-').parse::<usize>().unwrap());
            let mut state = state.lock().unwrap();
            state.requests.push((path.clone(), range));
            let is_payload = path.ends_with(".bik") || path.ends_with(".png");
            if let Some(code) = state.status.filter(|_| is_payload) {
                write!(
                    stream,
                    "HTTP/1.1 {code} X\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
                )
                .unwrap();
                continue;
            }
            let data = fs::read(root.join(&path)).unwrap();
            let start = range.filter(|_| !state.ignore_range).unwrap_or(0);
            let body = &data[start..];
            let head = if start > 0 {
                format!(
                    "206 Partial Content\r\nContent-Range: bytes {start}-{}/{}",
                    data.len() - 1,
                    data.len()
                )
            } else {
                "200 OK".into()
            };
            write!(
                stream,
                "HTTP/1.1 {head}\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
                body.len()
            )
            .unwrap();
            let end = if is_payload && !state.cuts.is_empty() {
                state.cuts.remove(0).min(body.len())
            } else {
                body.len()
            };
            let _ = stream.write_all(&body[..end]);
        }
    });
    (address, shared)
}

#[test]
fn installs_changes_and_removes_presets_beside_the_players_files() {
    let f = Fixture::new();
    fs::write(f.at("hd-movies/50000.bik"), b"loose player file").unwrap();
    assert_eq!(f.run(&["install", "--preset", "800"]), 0);
    f.assert_installed("800");
    assert!(!f.at("hd-movies/1080").exists() && f.needed("800") == 0 && f.needed("1080") > 0);
    assert_eq!(f.run(&["install", "--preset", "1440"]), 0);
    f.assert_installed("800");
    f.assert_installed("1440");
    // A file the player adds or edits inside a preset survives its removal.
    fs::write(f.at("hd-movies/800/Mine.bik"), b"mine").unwrap();
    fs::write(f.at("hd-movies/800/Logo.bik"), b"edited").unwrap();
    assert_eq!(f.run(&["remove", "--preset", "800"]), 0);
    assert!(!f.at("hd-movies/800/50000.bik").exists());
    assert_eq!(fs::read(f.at("hd-movies/800/Mine.bik")).unwrap(), b"mine");
    assert_eq!(fs::read(f.at("hd-movies/800/Logo.bik")).unwrap(), b"edited");
    f.assert_installed("1440");
    assert_eq!(f.run(&["remove", "--preset", "1440"]), 0);
    assert!(!f.at("hd-movies/1440").exists());
    assert_eq!(
        fs::read(f.at("hd-movies/50000.bik")).unwrap(),
        b"loose player file"
    );
}

#[test]
fn a_players_file_in_a_preset_folder_is_never_replaced() {
    let f = Fixture::new();
    fs::create_dir(f.at("hd-movies/800")).unwrap();
    fs::write(f.at("hd-movies/800/Logo.bik"), b"mine").unwrap();
    assert_eq!(f.run(&["install", "--preset", "800"]), 0);
    assert_eq!(fs::read(f.at("hd-movies/800/Logo.bik")).unwrap(), b"mine");
    assert_eq!(f.needed("800"), 0);
}

#[test]
fn resumes_from_the_byte_where_the_connection_broke() {
    let f = Fixture::new();
    let (url, state) = serve(
        &f.source,
        Behaviour {
            cuts: vec![300_000],
            ..Default::default()
        },
    );
    assert_eq!(f.run_from(&url, &["install", "--preset", "1440"]), 0);
    f.assert_installed("1440");
    let requests = &state.lock().unwrap().requests;
    assert_eq!(requests[1], ("1440/50000.bik".into(), None));
    let resumed = requests[2].1.unwrap();
    assert!(resumed > 0 && resumed <= 300_000, "{resumed}");
    assert_eq!(f.parts(), 0);
}

#[test]
fn resumes_in_a_later_run_and_restarts_when_ranges_are_ignored() {
    for ignore_range in [false, true] {
        let f = Fixture::new();
        let data = movie(4, 1_200_000);
        f.start(&data, &data[..500_000]);
        fs::write(f.at("hd-media/wanted"), "1440\n").unwrap();
        let (url, state) = serve(
            &f.source,
            Behaviour {
                ignore_range,
                ..Default::default()
            },
        );
        // No preset on the command line: continue what was agreed to.
        assert_eq!(f.run_from(&url, &["install"]), 0);
        f.assert_installed("1440");
        assert_eq!(state.lock().unwrap().requests[1].1, Some(500_000));
        assert_eq!(
            fs::read_to_string(f.at("hd-media/wanted")).unwrap().trim(),
            ""
        );
    }
}

#[test]
fn a_bad_partial_is_downloaded_again_but_a_bad_source_is_refused() {
    let f = Fixture::new();
    f.start(&movie(4, 1_200_000), &[0; 1000]);
    assert_eq!(f.run(&["install", "--preset", "1440"]), 0);
    f.assert_installed("1440");

    let mut bad = movie(3, 900_000);
    bad[450_000] ^= 1;
    f.publish("1080", "50000.bik", &bad);
    assert_eq!(f.run(&["install", "--preset", "1080"]), CHECKSUM);
    assert!(!f.at("hd-movies/1080/50000.bik").exists());
    assert_eq!(f.parts(), 0);
    f.assert_installed("1440");
    // It is not downloaded again until asked for, and does not hold up others.
    let store = crate::store::Store::new(&f.game).unwrap();
    assert!(store.wanted().is_empty());
    store.want(&["1080", "800"]).unwrap();
    assert_eq!(f.run(&["install"]), CHECKSUM);
    f.assert_installed("800");
    f.publish("1080", "50000.bik", &movie(3, 900_000));
    assert_eq!(f.run(&["install", "--preset", "1080"]), 0);
    f.assert_installed("1080");
}

#[test]
fn a_full_disk_stops_before_downloading() {
    let f = Fixture::new();
    let args = ["install", "--preset", "800", "--assume-free", "1000000"];
    assert_eq!(f.run(&args), NO_SPACE);
    assert!(!f.at("hd-movies/800/50000.bik").exists() && f.parts() == 0);
    assert_eq!(f.run(&["install"]), 0);
    f.assert_installed("800");
    // A finished preset needs no space at all.
    assert_eq!(
        f.run(&["install", "--preset", "800", "--assume-free", "0"]),
        0
    );
}

#[test]
fn an_unreachable_source_changes_nothing() {
    let f = Fixture::new();
    let gone = f.source.join("gone");
    assert_eq!(
        f.run_from(gone.to_str().unwrap(), &["install", "--preset", "800"]),
        UNAVAILABLE
    );
    assert_eq!(f.run_from("", &["install", "--preset", "800"]), UNAVAILABLE);
    assert!(!f.at("hd-movies/800").exists());
}

#[test]
fn only_one_helper_works_at_a_time() {
    let f = Fixture::new();
    let store = crate::store::Store::new(&f.game).unwrap();
    let held = store.lock().unwrap().unwrap();
    assert_eq!(f.run(&["install", "--preset", "800"]), BUSY);
    assert_eq!(f.run(&["remove", "--preset", "800"]), BUSY);
    drop(held);
    assert_eq!(f.run(&["install", "--preset", "800"]), 0);
}

#[test]
fn a_new_version_replaces_our_file_and_removal_cancels_an_agreement() {
    let f = Fixture::new();
    assert_eq!(f.run(&["install", "--preset", "800"]), 0);
    let newer = movie(9, 650_000);
    f.publish("800", "50000.bik", &newer);
    f.manifest();
    assert_eq!(f.run(&["install", "--preset", "800"]), 0);
    assert!(fs::read(f.at("hd-movies/800/50000.bik")).unwrap() == newer);

    let store = crate::store::Store::new(&f.game).unwrap();
    store.want(&["1080"]).unwrap();
    f.start(&movie(3, 900_000), b"x");
    assert_eq!(f.run(&["remove", "--preset", "1080"]), 0);
    assert!(store.wanted().is_empty() && f.parts() == 0);
}

/// A link that leads to another folder, as a player might make one.
fn link(target: &Path, link: &Path) {
    #[cfg(unix)]
    std::os::unix::fs::symlink(target, link).unwrap();
    #[cfg(windows)]
    {
        // Junctions need no special rights, unlike symbolic links.
        let made = std::process::Command::new("cmd")
            .args(["/C", "mklink", "/J"])
            .args([link, target].map(|p| p.to_str().unwrap().replace('/', "\\")))
            .output();
        assert!(made.unwrap().status.success());
    }
}

#[test]
fn linked_folders_are_refused() {
    let f = Fixture::new();
    let outside = f.source.join("outside");
    fs::create_dir(&outside).unwrap();
    link(&outside, &f.at("hd-movies/800"));
    assert_ne!(f.run(&["install", "--preset", "800"]), 0);
    assert_eq!(fs::read_dir(outside).unwrap().count(), 0);
}

#[test]
fn removal_never_follows_a_folder_that_was_moved_and_linked() {
    for part in ["modern-ui/hd-movies/800", "modern-ui/hd-movies", "modern-ui"] {
        let f = Fixture::new();
        assert_eq!(f.run(&["install", "--preset", "800"]), 0);
        let (inside, outside) = (f.game.join(part), f.source.join("moved"));
        fs::rename(&inside, &outside).unwrap();
        link(&outside, &inside);
        let game = f.game.to_str().unwrap();
        for command in ["remove", "cancel"] {
            let store = crate::store::Store::new(&f.game).unwrap();
            if command == "cancel" {
                // Never complete, so giving it up would delete its files.
                fs::write(f.at("hd-media/complete"), "").unwrap();
            }
            let words = [command, "--preset", "800", "--game", game].map(String::from);
            let args = Args::parse(words.into_iter()).unwrap().unwrap();
            assert!(run(&args).is_err(), "{command} {part}");
            f.assert_installed("800");
            assert!(store.presets(None)[0].removable > 0);
        }
        // Back in its place, the same files can be deleted.
        #[cfg(unix)]
        fs::remove_file(&inside).unwrap();
        #[cfg(windows)]
        fs::remove_dir(&inside).unwrap();
        fs::rename(&outside, &inside).unwrap();
        assert_eq!(f.run(&["remove", "--preset", "800"]), 0);
        assert!(!f.at("hd-movies/800").exists());
    }
}

#[test]
fn an_update_never_reaches_a_folder_that_was_moved_and_linked() {
    let f = Fixture::new();
    assert_eq!(f.run(&["install", "--preset", "800"]), 0);
    f.publish("800", "50000.bik", &movie(9, 650_000));
    f.manifest();
    let (inside, outside) = (f.at("hd-movies/800"), f.source.join("moved"));
    let sources = [crate::source::Source::Folder(f.source.clone())];
    let store = crate::store::Store::new(&f.game).unwrap();
    let list = fs::read(f.source.join("manifest.json")).unwrap();
    let manifest = Manifest::parse(&list).unwrap();
    // The update has arrived when the folder is moved out and linked back.
    store.after_fetch.set(Some(Box::new(move || {
        fs::rename(&inside, &outside).unwrap();
        link(&outside, &inside);
    })));
    assert!(store.install(&sources, &manifest, "800").is_err());
    f.assert_installed("800");
}

#[test]
fn an_interrupted_deletion_can_be_finished() {
    let f = Fixture::new();
    assert_eq!(f.run(&["install", "--preset", "1440"]), 0);
    let aside = f.at("hd-media/1440-50000.bik.removing");
    fs::rename(f.at("hd-movies/1440/50000.bik"), &aside).unwrap();
    let store = crate::store::Store::new(&f.game).unwrap();
    assert_eq!(store.presets(None)[2].removable, 1_200_000);
    assert_eq!(f.run(&["remove", "--preset", "1440"]), 0);
    assert!(!aside.exists());
    // The same without the preset folder, which was empty by then.
    assert_eq!(f.run(&["install", "--preset", "1440"]), 0);
    fs::rename(f.at("hd-movies/1440/50000.bik"), &aside).unwrap();
    fs::remove_dir_all(f.at("hd-movies/1440")).unwrap();
    assert_eq!(f.run(&["remove", "--preset", "1440"]), 0);
    assert!(!aside.exists());
}

#[test]
fn notes_and_checks_overwrite_no_other_or_linked_file() {
    let f = Fixture::new();
    fs::create_dir_all(f.at("hd-media")).unwrap();
    let theirs = ["drive-check", "drive-check.moved"].map(|name| f.at("hd-media").join(name));
    for path in &theirs {
        fs::write(path, b"mine").unwrap();
    }
    let outside = f.source.join("outside");
    fs::write(&outside, b"mine").unwrap();
    #[cfg(unix)]
    for name in ["wanted", "partials", "installed.json", "complete", "manifest.json", "progress"] {
        let note = f.at(&format!("hd-media/{name}.new"));
        std::os::unix::fs::symlink(&outside, note).unwrap();
    }
    assert_eq!(f.run(&["install", "--preset", "800"]), 0);
    f.assert_installed("800");
    for path in theirs.iter().chain([&outside]) {
        assert_eq!(fs::read(path).unwrap(), b"mine");
    }
    let names = fs::read_dir(f.at("hd-media")).unwrap().flatten();
    let checks = names.filter(|e| e.file_name().to_string_lossy().starts_with("drive-check"));
    assert_eq!(checks.count(), 2);
}

#[test]
fn an_update_stopped_between_two_versions_loses_neither() {
    for next in ["cancel", "offline", "resume"] {
        let f = Fixture::new();
        assert_eq!(f.run(&["install", "--preset", "800"]), 0);
        let movie_file = f.at("hd-movies/800/50000.bik");
        let older = fs::read(&movie_file).unwrap();
        let newer = movie(9, 650_000);
        f.publish("800", "50000.bik", &newer);
        f.manifest();
        assert_eq!(f.run(&["status", "--refresh"]), 0);
        let store = crate::store::Store::new(&f.game).unwrap();
        store.want(&["800"]).unwrap();
        store.check_drive().unwrap();
        stop_between_moves();
        let sources = [crate::source::Source::Folder(f.source.clone())];
        let manifest = store.cached().unwrap();
        assert!(stopped(|| store.install(&sources, &manifest, "800")).is_none());
        assert!(!movie_file.exists());
        let expected = match next {
            "cancel" => {
                assert_eq!(f.run(&["cancel"]), 0);
                older
            }
            "offline" => {
                let gone = f.source.join("gone");
                assert_eq!(f.run_from(gone.to_str().unwrap(), &["install"]), UNAVAILABLE);
                older
            }
            _ => {
                assert_eq!(f.run(&["install"]), 0);
                newer
            }
        };
        assert!(fs::read(&movie_file).unwrap() == expected, "{next}");
        assert_eq!(f.parts(), usize::from(next == "offline"));
        assert_eq!(f.count("updating") + f.count("removing"), 0);
    }
}

/// The result, or None if the helper was stopped on the way.
fn stopped<T>(run: impl FnOnce() -> T) -> Option<T> {
    std::panic::catch_unwind(std::panic::AssertUnwindSafe(run)).ok()
}

/// Stops the next update while the older movie is aside.
fn stop_between_moves() {
    use crate::folder::BEFORE_MOVE;
    let second = || std::panic::resume_unwind(Box::new("stopped"));
    BEFORE_MOVE.set(Some(Box::new(move || BEFORE_MOVE.set(Some(Box::new(second))))));
}

#[test]
fn movies_with_the_same_content_are_recovered_separately() {
    let original = movie(1, 700_000);
    let newer = movie(9, 650_000);
    // The second movie is in the same preset or in another one.
    for (preset, name) in [("800", "Logo.bik"), ("1080", "50000.bik")] {
        for next in ["cancel", "offline"] {
            let f = Fixture::new();
            f.publish(preset, name, &original);
            f.manifest();
            for each in ["800", "1080"] {
                assert_eq!(f.run(&["install", "--preset", each]), 0);
            }
            let first = f.at("hd-movies/800/50000.bik");
            let second = f.at("hd-movies").join(preset).join(name);
            f.publish(preset, name, &newer);
            f.manifest();
            assert_eq!(f.run(&["status", "--refresh"]), 0);
            let store = crate::store::Store::new(&f.game).unwrap();
            store.want(&[preset]).unwrap();
            store.check_drive().unwrap();
            stop_between_moves();
            let sources = [crate::source::Source::Folder(f.source.clone())];
            let manifest = store.cached().unwrap();
            assert!(stopped(|| store.install(&sources, &manifest, preset)).is_none());
            assert!(first.exists() && !second.exists());
            // The other one was being deleted when that stopped, too.
            fs::rename(&first, f.at("hd-media/800-50000.bik.removing")).unwrap();
            if next == "cancel" {
                assert_eq!(f.run(&["cancel"]), 0);
            } else {
                let gone = f.source.join("gone");
                assert_eq!(f.run_from(gone.to_str().unwrap(), &["install"]), UNAVAILABLE);
            }
            assert!(fs::read(&first).unwrap() == original, "{preset} {next}");
            assert!(fs::read(&second).unwrap() == original, "{preset} {next}");
            assert_eq!(f.count("updating") + f.count("removing"), 0);
        }
    }
}

/// A player's file that appears before ours is published is never ours, even
/// with the same content, whether we lose the race or stop right there.
#[test]
fn a_copy_that_was_never_published_by_us_is_never_deleted() {
    let same = movie(3, 900_000);
    for crash in [false, true] {
        for command in ["remove", "cancel"] {
            let f = Fixture::new();
            assert_eq!(f.run(&["status", "--refresh"]), 0);
            let theirs = f.at("hd-movies/1080/50000.bik");
            let sources = [crate::source::Source::Folder(f.source.clone())];
            let store = crate::store::Store::new(&f.game).unwrap();
            store.want(&["1080"]).unwrap();
            let manifest = store.cached().unwrap();
            let (path, data) = (theirs.clone(), same.clone());
            crate::folder::BEFORE_MOVE.set(Some(Box::new(move || {
                fs::write(path, data).unwrap();
                if crash {
                    std::panic::resume_unwind(Box::new("stopped"));
                }
            })));
            match stopped(|| store.install(&sources, &manifest, "1080")) {
                Some(result) => assert!(!crash && result.is_err()),
                None => assert!(crash),
            }
            // A new process, perhaps after a restart that continues the download.
            for restart in [&["install"][..], &[command, "--preset", "1080"]] {
                assert_eq!(f.run(restart), 0);
                assert!(fs::read(&theirs).unwrap() == same, "{command} {crash}");
            }
            assert_eq!(f.parts(), 0);
        }
    }
}

/// Another preset's unfinished move ends before its note is written over.
#[test]
fn an_unfinished_move_survives_work_on_another_preset() {
    let f = Fixture::new();
    assert_eq!(f.run(&["install", "--preset", "1080"]), 0);
    let ours = f.at("hd-movies/800/50000.bik");
    let sources = [crate::source::Source::Folder(f.source.clone())];
    let store = crate::store::Store::new(&f.game).unwrap();
    let manifest = store.cached().unwrap();
    // Stopped after the movie arrived and before that was recorded.
    let note = f.at("hd-media/installed.json");
    for step in 0.. {
        crate::store::STOP_AFTER.set(Some(step));
        assert!(stopped(|| store.install(&sources, &manifest, "800")).is_none());
        if ours.exists() {
            break;
        }
    }
    assert!(!fs::read_to_string(&note).unwrap().contains("\"800\""));
    let theirs = f.at("hd-movies/1080/50000.bik");
    fs::rename(&theirs, f.at("hd-media/1080-50000.bik.removing")).unwrap();
    fs::write(&theirs, b"the player's").unwrap();
    assert_eq!(f.run(&["remove", "--preset", "1080"]), 0);
    assert_eq!(fs::read(&theirs).unwrap(), b"the player's");
    assert_eq!(f.run(&["remove", "--preset", "800"]), 0);
    assert!(!ours.exists());
}

/// What a drive can do is found out, not assumed: a move onto a taken name must
/// leave both files alone, or nothing is changed at all. CI runs this on real
/// FAT32 and exFAT volumes of macOS (HD_TEST_VOLUME).
#[test]
fn this_drive_moves_safely_or_is_refused() {
    let f = Fixture::new();
    let store = crate::store::Store::new(&f.game).unwrap();
    match store.check_drive() {
        Ok(()) => {
            println!("CAPABILITY: exclusive moves work");
            works_beside_the_players_files(&f);
        }
        Err(e) => {
            assert_eq!(e.downcast_ref(), Some(&crate::store::Stop::UnsafeDrive), "{e:#}");
            assert!(std::env::var_os("HD_TEST_VOLUME").is_some(), "an ordinary drive");
            println!("CAPABILITY: refused");
            refused_and_left_alone(&f);
        }
    }
}

fn works_beside_the_players_files(f: &Fixture) {
    use crate::folder::Folder;
    let state = Folder::open(&f.game, "modern-ui/hd-media").unwrap().unwrap();
    let movies = Folder::open(&f.game, "modern-ui/hd-movies").unwrap().unwrap();
    // A place taken by the player, also at the last moment before the move.
    let (new, theirs) = (f.at("hd-media/new"), f.at("hd-movies/taken"));
    for late in [false, true] {
        fs::write(&new, b"ours").unwrap();
        let put = {
            let theirs = theirs.clone();
            move || fs::write(theirs, b"the player's").unwrap()
        };
        if late {
            crate::folder::BEFORE_MOVE.set(Some(Box::new(put)));
        } else {
            put();
        }
        assert!(movies.receive(&state, "new", "taken").is_err());
        assert_eq!(fs::read(&new).unwrap(), b"ours");
        assert_eq!(fs::read(&theirs).unwrap(), b"the player's");
        fs::remove_file(&theirs).unwrap();
    }
    fs::remove_file(&new).unwrap();
    // Install, update and remove beside a movie of the player.
    let theirs = f.at("hd-movies/800/Logo.bik");
    fs::create_dir_all(f.at("hd-movies/800")).unwrap();
    fs::write(&theirs, b"mine").unwrap();
    let ours = f.at("hd-movies/800/50000.bik");
    for seed in [1, 9] {
        f.publish("800", "50000.bik", &movie(seed, 650_000));
        f.manifest();
        assert_eq!(f.run(&["install", "--preset", "800"]), 0);
        assert!(fs::read(&ours).unwrap() == movie(seed, 650_000));
    }
    assert_eq!(f.run(&["remove", "--preset", "800"]), 0);
    assert!(!ours.exists() && f.parts() == 0);
    assert_eq!(fs::read(&theirs).unwrap(), b"mine");
}

#[cfg(unix)]
#[test]
fn a_drive_without_safe_moves_is_refused_and_left_alone() {
    use crate::folder::{IGNORES_NAMES, ONLY_REPLACES};
    for drive in [&ONLY_REPLACES, &IGNORES_NAMES] {
        let f = Fixture::new();
        drive.set(true);
        refused_and_left_alone(&f);
        drive.set(false);
    }
}

fn refused_and_left_alone(f: &Fixture) {
    let store = || crate::store::Store::new(&f.game).unwrap();
    // A movie of ours, copied here with its record, and one of the player.
    let ours = f.at("hd-movies/800/50000.bik");
    let theirs = f.at("hd-movies/800/Logo.bik");
    fs::create_dir_all(f.at("hd-movies/800")).unwrap();
    fs::create_dir_all(f.at("hd-media")).unwrap();
    fs::write(&ours, movie(1, 700_000)).unwrap();
    fs::write(&theirs, b"mine").unwrap();
    let list = fs::read(f.source.join("manifest.json")).unwrap();
    let mut record = Manifest::parse(&list).unwrap();
    record.files.retain(|i| i.preset == "800" && i.name == "50000.bik");
    let record = serde_json::to_vec(&record).unwrap();
    fs::write(f.at("hd-media/installed.json"), &record).unwrap();
    f.publish("800", "50000.bik", &movie(9, 650_000));
    f.manifest();
    for args in [&["install", "--preset", "800"][..], &["install", "--preset", "1440"]] {
        assert_eq!(f.run(args), crate::UNSAFE_DRIVE);
        assert!(store().wanted().is_empty() && f.parts() == 0);
    }
    // Even past the first check, a finished download replaces nothing.
    let sources = [crate::source::Source::Folder(f.source.clone())];
    let list = fs::read(f.source.join("manifest.json")).unwrap();
    let manifest = Manifest::parse(&list).unwrap();
    let error = store().install(&sources, &manifest, "800").unwrap_err();
    assert_eq!(error.downcast_ref(), Some(&crate::store::Stop::UnsafeDrive));
    assert_eq!(f.parts(), 1);
    // "Nothing was changed" includes what the player agreed to.
    store().want(&["1440", "800"]).unwrap();
    let agreed = fs::read(f.at("hd-media/wanted")).unwrap();
    for command in ["remove", "cancel"] {
        let words = [command, "--preset", "800", "--game", f.game.to_str().unwrap()];
        let args = Args::parse(words.map(String::from).into_iter()).unwrap().unwrap();
        let error = run(&args).unwrap_err();
        assert_eq!(crate::exit_code(&error), crate::UNSAFE_DRIVE);
        assert!(error.to_string().contains("this drive cannot move a file"));
        assert_eq!(fs::read(f.at("hd-media/wanted")).unwrap(), agreed, "{command}");
        assert_eq!(f.parts(), 1);
    }
    assert!(fs::read(&ours).unwrap() == movie(1, 700_000));
    assert_eq!(fs::read(&theirs).unwrap(), b"mine");
    assert_eq!(fs::read(f.at("hd-media/installed.json")).unwrap(), record);
}

/// Without room for files of its own the helper cannot find out what the drive
/// does. Its notes must not stand in: a drive that replaces files would eat one.
#[test]
fn a_full_disk_never_risks_the_notes_to_test_the_drive() {
    #[cfg(unix)]
    let drives = [true, false];
    #[cfg(not(unix))]
    let drives = [false];
    for replaces in drives {
        for fits in 0..2 {
            #[cfg(unix)]
            crate::folder::IGNORES_NAMES.set(false);
            let f = Fixture::new();
            assert_eq!(f.run(&["install", "--preset", "800"]), 0);
            f.start(&movie(3, 900_000), b"received");
            let store = crate::store::Store::new(&f.game).unwrap();
            store.want(&["1080", "800"]).unwrap();
            let before = f.tree();
            for note in ["installed.json", "manifest.json", "partials", "wanted"] {
                assert!(before.keys().any(|path| path.ends_with(note)), "{note}");
            }
            #[cfg(unix)]
            crate::folder::IGNORES_NAMES.set(replaces);
            for words in [["remove", "--preset", "800"], ["install", "--preset", "1440"]] {
                crate::store::FAIL_CHECK_FILE.set(Some((fits, true)));
                let mut args = words.map(String::from).to_vec();
                args.extend(["--game", f.game.to_str().unwrap()].map(String::from));
                args.extend(["--source", f.source.to_str().unwrap()].map(String::from));
                let result = run(&Args::parse(args.into_iter()).unwrap().unwrap());
                crate::store::FAIL_CHECK_FILE.set(None);
                assert!(f.tree() == before, "{words:?} replaces {replaces} fits {fits}");
                assert_eq!(result.unwrap_or_else(|e| crate::exit_code(&e)), NO_SPACE);
            }
            #[cfg(unix)]
            crate::folder::IGNORES_NAMES.set(false);
            // With some room again, the same request works.
            assert_eq!(f.run(&["remove", "--preset", "800"]), 0);
            assert!(!f.at("hd-movies/800").exists());
            assert_eq!(store.wanted(), ["1080"]);
        }
    }
}

#[test]
fn partial_files_of_others_are_left_alone() {
    let f = Fixture::new();
    let ours = f.start(&movie(7, 10), b"x");
    let theirs = ["notes.part".into(), format!("{}.part", sha(b"other"))];
    let theirs = theirs.map(|name| f.at("hd-media").join(name));
    for path in &theirs {
        fs::write(path, b"mine").unwrap();
    }
    // It even has the name that a listed movie would use.
    let taken = f.at(&format!("hd-media/{}.part", sha(&movie(3, 900_000))));
    fs::write(&taken, b"mine").unwrap();
    assert_eq!(f.run(&["install", "--preset", "800"]), 0);
    assert!(!ours.exists(), "no listed movie needs it");
    assert_eq!(f.run(&["install", "--preset", "1080"]), FAILED);
    assert_eq!(f.needed("1080"), 900_000);
    for command in ["cancel", "remove"] {
        assert_eq!(f.run(&[command, "--preset", "1080"]), 0);
    }
    assert_eq!(f.run(&["remove", "--preset", "800"]), 0);
    // An empty or damaged record owns nothing, whatever it spells.
    let odd = [".part", ".removing", "x.part"].map(|name| f.at("hd-media").join(name));
    for path in &odd {
        fs::write(path, b"mine").unwrap();
    }
    let aside = f.at("hd-media/800-50000.bik.removing");
    fs::write(&aside, b"mine").unwrap();
    for record in ["\n", "\n\nx\n../hd-media/x\n"] {
        fs::write(f.at("hd-media/partials"), record).unwrap();
        assert_eq!(f.run(&["install", "--preset", "800"]), 0);
        assert_eq!(f.run(&["remove", "--preset", "800"]), 0);
        assert!(!f.at("hd-movies/800").exists());
    }
    for path in theirs.iter().chain([&taken, &aside]).chain(&odd) {
        assert_eq!(fs::read(path).unwrap(), b"mine");
    }
}

#[test]
fn manifests_with_unsafe_entries_are_rejected() {
    let good = r#"{"format":1,"files":[{"preset":"800","name":"A.bik","bytes":5,"sha256":"HASH"}]}"#
        .replace("HASH", &"a".repeat(64));
    assert!(Manifest::parse(good.as_bytes()).is_ok());
    for (from, to) in [
        ("A.bik", "../A.bik"),
        ("A.bik", "con.bik"),
        ("A.bik", "A.exe"),
        ("A.bik", "a/b.bik"),
        ("\"800\"", "\"..\""),
        (":5", ":0"),
        ("aaaa", "zzzz"),
        ("\"format\":1", "\"format\":2"),
    ] {
        let bad = good.replacen(from, to, 1);
        assert!(bad != good && Manifest::parse(bad.as_bytes()).is_err(), "{to}");
    }
}

#[test]
fn a_failing_server_is_retried_and_then_reported() {
    let f = Fixture::new();
    let behaviour = Behaviour {
        status: Some(503),
        ..Default::default()
    };
    let (url, state) = serve(&f.source, behaviour);
    let mut store = crate::store::Store::new(&f.game).unwrap();
    store.retry = std::time::Duration::from_millis(1);
    let sources = crate::source::configured(Some(&url), Component::Movies).unwrap();
    let manifest = Manifest::parse(&fs::read(f.source.join("manifest.json")).unwrap()).unwrap();
    let error = store.install(&sources, &manifest, "1440").unwrap_err();
    assert!(matches!(
        error.downcast_ref::<crate::store::Stop>(),
        Some(crate::store::Stop::Network(_))
    ));
    assert_eq!(state.lock().unwrap().requests.len(), 5);
    state.lock().unwrap().status = None;
    store.install(&sources, &manifest, "1440").unwrap();
    f.assert_installed("1440");
}

#[test]
fn a_preset_dropped_from_the_list_does_not_hold_up_the_others() {
    let f = Fixture::new();
    let path = f.source.join("manifest.json");
    let mut manifest = Manifest::parse(&fs::read(&path).unwrap()).unwrap();
    manifest.files.retain(|i| i.preset != "800");
    fs::write(&path, serde_json::to_vec(&manifest).unwrap()).unwrap();
    let store = crate::store::Store::new(&f.game).unwrap();
    // The order of the requests is kept as well.
    store.want(&["800", "1440", "1080"]).unwrap();
    assert_eq!(store.wanted(), ["800", "1440", "1080"]);
    assert_eq!(f.run(&["install"]), 0);
    f.assert_installed("1080");
    f.assert_installed("1440");
    assert!(store.wanted().is_empty());
    assert_eq!(f.run(&["install", "--preset", "800"]), FAILED);
    assert!(store.wanted().is_empty());
}

#[test]
fn an_edited_file_is_kept_without_downloading_it_again() {
    let f = Fixture::new();
    assert_eq!(f.run(&["install", "--preset", "1440"]), 0);
    fs::write(f.at("hd-movies/1440/50000.bik"), b"edited").unwrap();
    let (url, state) = serve(&f.source, Behaviour::default());
    assert_eq!(f.run_from(&url, &["install", "--preset", "1440"]), 0);
    assert_eq!(state.lock().unwrap().requests.len(), 1);
    assert_eq!(fs::read(f.at("hd-movies/1440/50000.bik")).unwrap(), b"edited");
    assert_eq!(f.needed("1440"), 0);
}

#[test]
fn removal_frees_space_before_it_needs_any() {
    let f = Fixture::new();
    assert_eq!(f.run(&["install", "--preset", "800"]), 0);
    // Folders in the way of the temporary files stand in for a full disk.
    let full = ["wanted.new", "installed.json.new", "pending-800.json.new"];
    for name in full {
        fs::create_dir(f.at("hd-media").join(name)).unwrap();
    }
    let store = crate::store::Store::new(&f.game).unwrap();
    assert!(store.remove("800").is_err());
    assert!(!f.at("hd-movies/800").exists());
    assert_eq!(f.count("removing"), 0);
    // What the player puts there now is not ours, even after a restart.
    let theirs = f.at("hd-movies/800/50000.bik");
    fs::create_dir_all(theirs.parent().unwrap()).unwrap();
    fs::write(&theirs, movie(1, 700_000)).unwrap();
    assert!(store.remove("800").is_err());
    for name in full {
        fs::remove_dir(f.at("hd-media").join(name)).unwrap();
    }
    for command in ["remove", "cancel"] {
        assert_eq!(f.run(&[command, "--preset", "800"]), 0);
        assert!(fs::read(&theirs).unwrap() == movie(1, 700_000));
    }
    assert_eq!(f.count("removed"), 0);
}

fn mark(movie: &[u8]) -> String {
    format!("hd-media/800-50000.bik.{}.removed", sha(movie))
}

/// The name that ends our ownership is trusted only with our content.
#[test]
fn a_foreign_file_under_the_name_for_removed_movies_stays() {
    for size in [700_000, 12] {
        for command in ["remove", "cancel", "install"] {
            let f = Fixture::new();
            assert_eq!(f.run(&["install", "--preset", "800"]), 0);
            let theirs = f.at(&mark(&movie(1, 700_000)));
            fs::write(&theirs, movie(9, size)).unwrap();
            assert_eq!(f.run(&[command, "--preset", "800"]), 0);
            assert!(fs::read(&theirs).unwrap() == movie(9, size), "{command}");
            let ours = f.at("hd-movies/800/50000.bik");
            // Giving up nothing keeps a complete preset.
            assert_eq!(ours.exists(), command != "remove");
        }
    }
}

/// Empty files that nothing of ours refers to belong to somebody else.
#[test]
fn empty_foreign_files_with_similar_names_stay() {
    let f = Fixture::new();
    for preset in ["800", "1080"] {
        assert_eq!(f.run(&["install", "--preset", preset]), 0);
    }
    let (ours, other) = (sha(&movie(1, 700_000)), sha(&movie(3, 900_000)));
    let names = [
        "800-.removed".into(),
        "800-notes.removed".into(),
        "800-50000.bik.removed".into(),
        "800-other.bik.removed".into(),
        // The content of another movie, and ours under another preset.
        format!("800-50000.bik.{other}.removed"),
        format!("1080-50000.bik.{ours}.removed"),
        format!("1440-50000.bik.{ours}.removed"),
    ];
    let paths = names.map(|name: String| f.at("hd-media").join(name));
    for path in &paths {
        fs::write(path, b"").unwrap();
    }
    for command in ["install", "cancel", "remove", "remove"] {
        for preset in ["800", "1080"] {
            assert_eq!(f.run(&[command, "--preset", preset]), 0);
            for path in &paths {
                assert!(path.exists(), "{command} {preset} {}", path.display());
            }
        }
    }
    // They do not cost us the movies either.
    assert!(!f.at("hd-movies/800").exists() && !f.at("hd-movies/1080").exists());
}

/// Links and folders are never marks of ours.
#[cfg(unix)]
#[test]
fn a_linked_or_folder_mark_changes_nothing() {
    for link in [true, false] {
        let f = Fixture::new();
        assert_eq!(f.run(&["install", "--preset", "800"]), 0);
        let mark = f.at(&mark(&movie(1, 700_000)));
        let theirs = f.at("theirs");
        fs::write(&theirs, b"").unwrap();
        if link {
            std::os::unix::fs::symlink(&theirs, &mark).unwrap();
        } else {
            fs::create_dir(&mark).unwrap();
        }
        assert_eq!(f.run(&["remove", "--preset", "800"]), 0);
        assert!(!f.at("hd-movies/800").exists());
        assert!(theirs.exists() && mark.symlink_metadata().is_ok());
    }
}

/// A removed movie that cannot be read may be ours, so its place is not.
#[test]
#[cfg(unix)]
fn an_unreadable_removed_movie_claims_nothing() {
    use std::os::unix::fs::PermissionsExt;
    let f = Fixture::new();
    assert_eq!(f.run(&["install", "--preset", "800"]), 0);
    let theirs = f.at("hd-movies/800/50000.bik");
    let mark = f.at(&mark(&movie(1, 700_000)));
    fs::rename(&theirs, &mark).unwrap();
    fs::write(&theirs, movie(1, 700_000)).unwrap();
    let store = crate::store::Store::new(&f.game).unwrap();
    for mode in [0o000, 0o600] {
        // FAT has no permissions, so there the file is already gone.
        let _ = fs::set_permissions(&mark, fs::Permissions::from_mode(mode));
        let _ = store.remove("800");
        assert!(fs::read(&theirs).unwrap() == movie(1, 700_000));
    }
    assert!(!mark.exists());
}

/// Stopped on a full disk before the movie was emptied. Work on another preset
/// must not forget it, or it would disown the movie when it is installed again.
#[test]
fn a_removed_movie_is_not_forgotten_by_another_preset() {
    for other in ["install", "remove"] {
        let f = Fixture::new();
        for preset in ["800", "1080"] {
            assert_eq!(f.run(&["install", "--preset", preset]), 0);
        }
        let ours = f.at("hd-movies/800/50000.bik");
        let mark = f.at(&mark(&movie(1, 700_000)));
        fs::rename(&ours, &mark).unwrap();
        let store = crate::store::Store::new(&f.game).unwrap();
        if other == "install" {
            let sources = [crate::source::Source::Folder(f.source.clone())];
            store.install(&sources, &store.cached().unwrap(), "1440").unwrap();
        } else {
            store.remove("1080").unwrap();
        }
        assert_eq!(f.run(&["install", "--preset", "800"]), 0);
        assert!(ours.exists() && !mark.exists());
        assert_eq!(f.run(&["remove", "--preset", "800"]), 0);
        assert!(!ours.exists(), "{other}");
    }
}

#[test]
fn an_unfinished_preset_can_be_replaced_or_dropped_with_its_files() {
    for replace in [true, false] {
        let f = Fixture::new();
        // One movie of 800 is installed and the other one has started.
        assert_eq!(f.run(&["install", "--preset", "800"]), 0);
        fs::remove_file(f.at("hd-movies/800/50000.bik")).unwrap();
        fs::remove_file(f.at("hd-media/complete")).unwrap();
        f.start(&movie(1, 700_000), &[0; 1000]);
        let store = crate::store::Store::new(&f.game).unwrap();
        store.want(&["800"]).unwrap();
        let list = store.presets(store.cached().as_ref());
        assert_eq!((list[0].needed, list[0].received), (699_000, 41_000));
        if replace {
            assert_eq!(f.run(&["install", "--preset", "1080", "--instead"]), 0);
            f.assert_installed("1080");
        } else {
            assert_eq!(f.run(&["cancel"]), 0);
        }
        assert!(!f.at("hd-movies/800").exists() && f.parts() == 0);
        assert!(store.wanted().is_empty());
    }
}

#[test]
fn giving_up_an_update_keeps_the_complete_older_preset() {
    let f = Fixture::new();
    for args in [&["cancel"][..], &["install", "--preset", "1080", "--instead"]] {
        f.publish("800", "50000.bik", &movie(1, 700_000));
        f.manifest();
        assert_eq!(f.run(&["install", "--preset", "800"]), 0);
        // A new list replaces one movie; its download has started.
        let newer = movie(9, 650_000);
        f.publish("800", "50000.bik", &newer);
        f.manifest();
        assert_eq!(f.run(&["status", "--refresh"]), 0);
        let store = crate::store::Store::new(&f.game).unwrap();
        store.want(&["800"]).unwrap();
        let part = f.start(&newer, &[0; 1000]);
        assert_eq!(store.presets(store.cached().as_ref())[0].received, 1000);
        assert_eq!(f.run(args), 0);
        f.assert_installed("800");
        assert!(!part.exists() && store.wanted().is_empty());
    }
}

#[test]
fn a_replacement_deletes_nothing_until_it_can_start() {
    let f = Fixture::new();
    assert_eq!(f.run(&["status", "--refresh"]), 0);
    let store = crate::store::Store::new(&f.game).unwrap();
    store.want(&["1440"]).unwrap();
    let part = f.start(&movie(4, 1_200_000), &vec![0; 500_000]);
    let args = ["install", "--preset", "800", "--instead"];
    let gone = f.source.join("gone");
    assert_eq!(f.run_from(gone.to_str().unwrap(), &args), UNAVAILABLE);
    assert!(part.exists());
    // A size the source no longer lists is no reason to give up the old one.
    let list = f.source.join("manifest.json");
    let full = fs::read(&list).unwrap();
    let mut manifest = Manifest::parse(&full).unwrap();
    manifest.files.retain(|i| i.preset != "800");
    fs::write(&list, serde_json::to_vec(&manifest).unwrap()).unwrap();
    let short_list = [&args[..], &["--assume-free", "0"]].concat();
    assert_ne!(f.run(&short_list), 0);
    assert!(part.exists() && store.wanted() == ["1440"]);
    fs::write(&list, full).unwrap();
    let words = ["install", "--instead", "--game", "x"].map(String::from);
    assert!(Args::parse(words.into_iter()).is_err());
    // 740 000 bytes are needed and 500 000 of them come from the old choice.
    let space = |free: u64| ((64 << 20) + free).to_string();
    let little = space(239_999);
    let short = [&args[..], &["--assume-free", &little]].concat();
    assert_eq!(f.run(&short), NO_SPACE);
    assert!(part.exists() && store.wanted() == ["800", "1440"]);
    assert_eq!(f.run(&args), 0);
    f.assert_installed("800");
    assert!(!part.exists() && store.wanted().is_empty());
}

const PICTURES: [(&str, [&str; 2]); 2] = [
    ("portraits", ["DWM1.png", "NPCVirg.png"]),
    ("slides", ["arcanum-one.png", "arcanum-two.png"]),
];

fn component_of(preset: &str) -> Component {
    if crate::manifest::movies(preset) {
        Component::Movies
    } else {
        Component::parse(preset).unwrap()
    }
}

/// Independent source bases with their own format-1 manifests.
fn with_pictures() -> Fixture {
    let fixture = Fixture::new();
    for (preset, names) in PICTURES {
        let mut manifest = Manifest {format: 1, files: Vec::new()};
        for name in names {
            let data = picture(name);
            fixture.publish(preset, name, &data);
            manifest.files.push(Item {
                preset: preset.into(),
                name: name.into(),
                bytes: data.len() as u64,
                sha256: sha(&data),
            });
        }
        let list = fixture.component_source(component_of(preset)).join("manifest.json");
        fs::write(list, serde_json::to_vec(&manifest).unwrap()).unwrap();
    }
    fixture
}

fn picture(name: &str) -> Vec<u8> {
    name.bytes().cycle().take(50_000).collect()
}

/// Every file under modern-ui that the game could show.
fn shown(fixture: &Fixture) -> std::collections::BTreeMap<PathBuf, Vec<u8>> {
    let mut files = std::collections::BTreeMap::new();
    let mut folders = vec![fixture.game.join("modern-ui")];
    while let Some(folder) = folders.pop() {
        for entry in fs::read_dir(folder).unwrap() {
            let path = entry.unwrap().path();
            if path.ends_with("hd-media") {
                continue;
            }
            if path.is_dir() {
                folders.push(path);
            } else {
                files.insert(path.clone(), fs::read(path).unwrap());
            }
        }
    }
    files
}

#[test]
fn each_kind_is_installed_and_removed_without_touching_the_others() {
    let fixture = with_pictures();
    let kinds = ["800", "portraits", "slides"];
    for preset in kinds {
        let before = shown(&fixture);
        assert_eq!(fixture.run(&["install", "--preset", preset]), 0, "{preset}");
        let after = shown(&fixture);
        assert!(after.len() > before.len());
        assert!(before.iter().all(|(path, data)| after.get(path) == Some(data)));
    }
    for (preset, names) in PICTURES {
        for name in names {
            let path = fixture.at(&format!("hd-{preset}/{name}"));
            assert_eq!(fs::read(path).unwrap(), picture(name));
        }
    }
    let full = shown(&fixture);
    for preset in kinds {
        assert_eq!(fixture.run(&["remove", "--preset", preset]), 0, "{preset}");
        let ours = fixture.game.join(crate::manifest::folder(preset));
        let left = shown(&fixture);
        for (path, data) in &full {
            assert_eq!(path.starts_with(&ours), left.get(path) != Some(data));
        }
        assert_eq!(fixture.run(&["install", "--preset", preset]), 0, "{preset}");
        assert_eq!(shown(&fixture), full);
    }
}

#[test]
fn the_players_own_pictures_stay() {
    let fixture = with_pictures();
    for (preset, names) in PICTURES {
        let folder = fixture.at(&format!("hd-{preset}"));
        fs::create_dir_all(&folder).unwrap();
        // One has a listed name, the other none of ours.
        for name in [names[0], "mine.png"] {
            fs::write(folder.join(name), b"mine").unwrap();
        }
        assert_eq!(fixture.run(&["install", "--preset", preset]), 0);
        assert_eq!(fixture.needed(preset), 0);
        assert!(folder.join(names[1]).exists());
        assert_eq!(fixture.run(&["remove", "--preset", preset]), 0);
        assert!(!folder.join(names[1]).exists());
        for name in [names[0], "mine.png"] {
            assert_eq!(fs::read(folder.join(name)).unwrap(), b"mine");
        }
    }
}

#[test]
fn a_damaged_picture_is_never_shown() {
    let fixture = with_pictures();
    for (preset, names) in PICTURES {
        let mut data = picture(names[0]);
        data[40_000] ^= 1;
        fixture.publish(preset, names[0], &data);
        assert_ne!(fixture.run(&["install", "--preset", preset]), 0);
        assert!(!fixture.at(&format!("hd-{preset}/{}", names[0])).exists());
        assert!(fixture.needed(preset) > 0);
    }
}

#[test]
fn another_movie_size_does_not_cancel_the_pictures() {
    let fixture = with_pictures();
    assert_eq!(fixture.component_run(Component::Slides, &["status", "--refresh"]), 0);
    let slide_state = fixture.at("hd-media/slides");
    fs::write(slide_state.join("wanted"), "slides\n").unwrap();
    let data = picture("arcanum-one.png");
    let digest = sha(&data);
    fs::write(slide_state.join("partials"), format!("{digest}\n")).unwrap();
    fs::write(slide_state.join(format!("{digest}.part")), &data[..8]).unwrap();
    let before = component_tree(&slide_state);
    fs::write(fixture.at("hd-media/wanted"), "800\n").unwrap();
    assert_eq!(fixture.run(&["install", "--preset", "1080", "--instead"]), 0);
    assert_eq!(fixture.needed("1080"), 0);
    assert!(fixture.needed("800") > 0);
    assert_eq!(component_tree(&slide_state), before);
}

#[test]
fn a_preset_takes_only_its_own_kind_of_file() {
    for (preset, name, valid) in [
        ("portraits", "DWM1.png", true),
        ("slides", "arcanum-one.png", true),
        ("portraits", "DWM1.PNG", false),
        ("slides", "50000.bik", false),
        ("slides", "../map.png", false),
        ("portraits", "con.png", false),
        ("800", "DWM1.png", false),
        ("pictures", "DWM1.png", false),
    ] {
        let item = Item {
            preset: preset.into(),
            name: name.into(),
            bytes: 1,
            sha256: "0".repeat(64),
        };
        let manifest = Manifest {
            format: 1,
            files: vec![item],
        };
        assert_eq!(manifest.check().is_ok(), valid, "{preset}/{name}");
    }
}

#[cfg(unix)]
#[test]
fn a_linked_picture_folder_is_left_alone() {
    let fixture = with_pictures();
    let outside = fixture.source.join("outside");
    fs::create_dir_all(&outside).unwrap();
    std::os::unix::fs::symlink(&outside, fixture.at("hd-slides")).unwrap();
    let game = fixture.game.to_str().unwrap();
    let source_path = fixture.component_source(Component::Slides);
    let source = source_path.to_str().unwrap();
    for command in ["install", "remove"] {
        let args = [command, "--component", "slides", "--preset", "slides", "--game", game, "--source", source];
        let args = Args::parse(args.map(String::from).into_iter()).unwrap().unwrap();
        assert!(!matches!(run(&args), Ok(0)), "{command}");
    }
    assert_eq!(fs::read_dir(outside).unwrap().count(), 0);
}

#[test]
fn a_full_disk_changes_no_picture_and_no_note() {
    let fixture = with_pictures();
    fs::create_dir_all(fixture.at("hd-movies")).unwrap();
    assert_eq!(fixture.run(&["install", "--preset", "slides"]), 0);
    let before = (shown(&fixture), fixture.tree());
    for words in [
        ["remove", "--preset", "slides"],
        ["install", "--preset", "portraits"],
    ] {
        crate::store::FAIL_CHECK_FILE.set(Some((0, true)));
        let mut args = words.map(String::from).to_vec();
        args.extend(["--game", fixture.game.to_str().unwrap()].map(String::from));
        let source = fixture.component_source(component_of(words[2]));
        args.extend(["--source", source.to_str().unwrap(), "--component", words[2]].map(String::from));
        let result = run(&Args::parse(args.into_iter()).unwrap().unwrap());
        crate::store::FAIL_CHECK_FILE.set(None);
        assert_eq!(result.unwrap_or_else(|e| crate::exit_code(&e)), NO_SPACE);
        let ours = (shown(&fixture), fixture.tree());
        let wanted = |path: &PathBuf| path.ends_with("wanted");
        assert_eq!(ours.0, before.0, "{words:?}");
        for (path, data) in before.1.iter().filter(|(path, _)| !wanted(path)) {
            assert_eq!(ours.1.get(path), Some(data), "{words:?}");
        }
    }
    assert_eq!(fixture.run(&["remove", "--preset", "slides"]), 0);
    assert_eq!(fs::read_dir(fixture.at("hd-slides")).unwrap().count(), 0);
}


fn component_tree(root: &Path) -> HashMap<PathBuf, Vec<u8>> {
    let mut files = HashMap::new();
    let mut dirs = vec![root.to_path_buf()];
    while let Some(dir) = dirs.pop() {
        for entry in fs::read_dir(dir).unwrap().flatten() {
            if entry.file_type().unwrap().is_dir() {
                dirs.push(entry.path());
            } else {
                files.insert(entry.path().strip_prefix(root).unwrap().to_path_buf(), fs::read(entry.path()).unwrap());
            }
        }
    }
    files
}

#[test]
fn separate_lists_and_operations_keep_other_state_byte_identical() {
    let fixture = with_pictures();
    for component in [Component::Portraits, Component::Slides] {
        assert_eq!(fixture.component_run(component, &["status", "--refresh"]), 0);
        let preset = component.presets()[0];
        let state = fixture.at(&format!("hd-media/{preset}"));
        let name = PICTURES.iter().find(|p| p.0 == preset).unwrap().1[0];
        let data = picture(name);
        let digest = sha(&data);
        fs::write(state.join("wanted"), format!("{preset}\n")).unwrap();
        fs::write(state.join("partials"), format!("{digest}\n")).unwrap();
        fs::write(state.join(format!("{digest}.part")), &data[..8]).unwrap();
    }
    let portraits = fixture.at("hd-media/portraits");
    let slides = fixture.at("hd-media/slides");
    let untouched = component_tree(&portraits);
    let slide_before = component_tree(&slides);
    let held = crate::store::Store::new(&fixture.game).unwrap().lock().unwrap().unwrap();
    assert_eq!(fixture.component_run(Component::Slides, &["install"]), BUSY);
    assert_eq!(fixture.component_run(Component::Slides, &["status", "--refresh"]), 0);
    assert_eq!(component_tree(&slides), slide_before);
    drop(held);

    for args in [
        &["status", "--refresh"][..],
        &["install"][..],
        &["cancel"][..],
        &["remove", "--preset", "slides"][..],
        &["install", "--preset", "slides"][..],
    ] {
        assert_eq!(fixture.component_run(Component::Slides, args), 0);
        assert_eq!(component_tree(&portraits), untouched);
    }
    let slide_after = component_tree(&slides);
    for args in [&["status", "--refresh"][..], &["install", "--preset", "800"][..], &["cancel"][..], &["remove", "--preset", "800"][..]] {
        assert_eq!(fixture.run(args), 0);
        assert_eq!(component_tree(&portraits), untouched);
        assert_eq!(component_tree(&slides), slide_after);
    }
    let top = fixture.at("hd-media");
    for name in ["manifest.json", "installed.json"] {
        let manifest: Manifest = serde_json::from_slice(&fs::read(top.join(name)).unwrap()).unwrap();
        assert!(Component::Movies.check(&manifest).is_ok());
    }
}

#[test]
fn wrong_component_and_unavailable_source_leave_consent_and_partial() {
    let fixture = with_pictures();
    let component = Component::Slides;
    assert_eq!(fixture.component_run(component, &["status", "--refresh"]), 0);
    let state = fixture.at("hd-media/slides");
    let data = picture("arcanum-one.png");
    let digest = sha(&data);
    fs::write(state.join("wanted"), "slides\n").unwrap();
    fs::write(state.join("partials"), format!("{digest}\n")).unwrap();
    fs::write(state.join(format!("{digest}.part")), &data[..8]).unwrap();
    let before = component_tree(&state);
    let wrong = fixture.component_source(Component::Portraits);
    let missing = fixture.source.join("missing");
    for source in [wrong, missing] {
        let source = source.to_str().unwrap();
        assert_eq!(fixture.run_from(source, &["status", "--component", "slides", "--refresh"]), 0);
        assert_eq!(fixture.run_from(source, &["install", "--component", "slides"]), UNAVAILABLE);
        assert_eq!(component_tree(&state), before);
    }
    assert_eq!(fixture.component_run(component, &["install"]), 0);
    assert_eq!(fixture.needed("slides"), 0);
}

#[test]
fn mixed_legacy_state_is_not_migrated() {
    let fixture = with_pictures();
    let root = fixture.at("hd-media");
    fs::create_dir_all(&root).unwrap();
    fs::write(root.join("wanted"), "slides 800\n").unwrap();
    let before = fs::read(root.join("wanted")).unwrap();
    let args = ["cancel", "--game", fixture.game.to_str().unwrap()].map(String::from);
    assert!(run(&Args::parse(args.into_iter()).unwrap().unwrap()).is_err());
    assert_eq!(fs::read(root.join("wanted")).unwrap(), before);
}


#[test]
fn picture_download_resumes_mid_file_on_another_mirror() {
    let fixture = with_pictures();
    let component = Component::Slides;
    let base = fixture.component_source(component);
    let (a, first) = serve(&base, Behaviour {cuts: vec![3000, 0, 0, 0, 0, 0], ..Behaviour::default()});
    let (b, second) = serve(&base, Behaviour::default());
    let sources = [crate::source::local(&a).unwrap(), crate::source::local(&b).unwrap()];
    let mut store = crate::store::Store::for_component(&fixture.game, component).unwrap();
    store.retry = std::time::Duration::ZERO;
    let _lock = store.lock().unwrap().unwrap();
    let args = ["install", "--component", "slides", "--preset", "slides", "--game", fixture.game.to_str().unwrap()];
    assert_eq!(crate::install(&store, &fixed(&sources), &Args::parse(args.map(String::from).into_iter()).unwrap().unwrap()).unwrap(), 0);
    assert!(first.lock().unwrap().requests.iter().any(|(path, offset)| path == "slides/arcanum-one.png" && *offset == Some(3000)));
    assert!(second.lock().unwrap().requests.iter().any(|(path, offset)| path == "slides/arcanum-one.png" && *offset == Some(3000)));
    assert_eq!(fs::read(fixture.at("hd-slides/arcanum-one.png")).unwrap(), picture("arcanum-one.png"));
}

#[test]
fn newer_component_list_keeps_unchanged_installed_and_partial_hashes() {
    let fixture = with_pictures();
    assert_eq!(fixture.run(&["install", "--preset", "slides"]), 0);
    let component = Component::Slides;
    let base = fixture.component_source(component);
    let state = fixture.at("hd-media/slides");
    let data = picture("arcanum-two.png");
    let digest = sha(&data);
    fs::remove_file(fixture.at("hd-slides/arcanum-two.png")).unwrap();
    fs::write(state.join("wanted"), "slides\n").unwrap();
    fs::write(state.join("partials"), format!("{digest}\n")).unwrap();
    fs::write(state.join(format!("{digest}.part")), &data[..8000]).unwrap();
    let list = base.join("manifest.json");
    let old = fs::read(&list).unwrap();
    let mut manifest = Manifest::parse(&old).unwrap();
    let name = "arcanum-third.png";
    let extra = picture(name);
    fixture.publish("slides", name, &extra);
    manifest.files.push(Item {preset: "slides".into(), name: name.into(), bytes: extra.len() as u64, sha256: sha(&extra)});
    let newer = serde_json::to_vec(&manifest).unwrap();
    assert_ne!(sha(&old), sha(&newer));
    fs::write(&list, newer).unwrap();
    let (url, requests) = serve(&base, Behaviour::default());
    assert_eq!(fixture.run_from(&url, &["install", "--component", "slides"]), 0);
    let requests = &requests.lock().unwrap().requests;
    assert!(!requests.iter().any(|(path, _)| path == "slides/arcanum-one.png"));
    assert!(requests.iter().any(|(path, offset)| path == "slides/arcanum-two.png" && *offset == Some(8000)));
    for name in ["arcanum-one.png", "arcanum-two.png", "arcanum-third.png"] {
        assert_eq!(fs::read(fixture.at(&format!("hd-slides/{name}"))).unwrap(), picture(name));
    }
}

#[test]
fn component_cli_rejects_foreign_or_mixed_presets() {
    for flags in [
        &["--preset", "slides"][..],
        &["--component", "slides", "--preset", "800"][..],
        &["--component", "slides", "--preset", "portraits"][..],
        &["--component", "slides", "--preset", "slides", "--instead"][..],
    ] {
        let args = ["install", "--game", "dummy"].into_iter().chain(flags.iter().copied()).map(String::from);
        assert!(Args::parse(args).is_err());
    }
}

#[cfg(unix)]
#[test]
fn linked_component_state_is_not_followed() {
    let fixture = with_pictures();
    let parent = fixture.at("hd-media");
    fs::create_dir_all(&parent).unwrap();
    let outside = fixture.source.join("outside-state");
    fs::create_dir_all(&outside).unwrap();
    std::os::unix::fs::symlink(&outside, parent.join("slides")).unwrap();
    let args = ["status", "--refresh", "--component", "slides", "--game", fixture.game.to_str().unwrap()];
    assert!(run(&Args::parse(args.map(String::from).into_iter()).unwrap().unwrap()).is_err());
    assert_eq!(fs::read_dir(outside).unwrap().count(), 0);
}

#[test]
fn status_shows_fresh_list_but_install_cannot_discard_partial_without_caching_it() {
    let fixture = with_pictures();
    let component = Component::Slides;
    assert_eq!(fixture.component_run(component, &["status", "--refresh"]), 0);
    let state = fixture.at("hd-media/slides");
    let original = picture("arcanum-one.png");
    let digest = sha(&original);
    fs::write(state.join("wanted"), "slides\n").unwrap();
    fs::write(state.join("partials"), format!("{digest}\n")).unwrap();
    fs::write(state.join(format!("{digest}.part")), &original[..8]).unwrap();
    let before = component_tree(&state);
    let source = fixture.component_source(component);
    let new_data = b"new slide version";
    fixture.publish("slides", "arcanum-one.png", new_data);
    let list = source.join("manifest.json");
    let mut manifest = Manifest::parse(&fs::read(&list).unwrap()).unwrap();
    manifest.files[0].sha256 = sha(new_data);
    manifest.files[0].bytes = new_data.len() as u64;
    fs::write(&list, serde_json::to_vec(&manifest).unwrap()).unwrap();
    let store = crate::store::Store::for_component(&fixture.game, component).unwrap();
    let sources = [crate::source::Source::Folder(source)];
    let status_args = Args::parse(["status", "--refresh", "--component", "slides", "--game", fixture.game.to_str().unwrap()].map(String::from).into_iter()).unwrap().unwrap();
    crate::store::FAIL_NOTE.set(Some((0, true)));
    let report = crate::status(&store, &fixed(&sources), &status_args).and_then(|s| s.text(status_args.json));
    crate::store::FAIL_NOTE.set(None);
    assert!(report.unwrap().starts_with("source ready"));
    assert_eq!(component_tree(&state), before);
    let install_args = Args::parse(["install", "--component", "slides", "--game", fixture.game.to_str().unwrap()].map(String::from).into_iter()).unwrap().unwrap();
    crate::store::FAIL_NOTE.set(Some((1, true))); // consent note succeeds, new list does not
    let result = crate::install(&store, &fixed(&sources), &install_args);
    crate::store::FAIL_NOTE.set(None);
    assert!(result.is_err());
    assert_eq!(component_tree(&state), before);
}

#[test]
fn different_state_or_target_volume_refuses_before_changing_consent_or_files() {
    for path in ["modern-ui/hd-media/slides", "modern-ui/hd-slides"] {
        let fixture = with_pictures();
        assert_eq!(fixture.run(&["install", "--preset", "slides"]), 0);
        let state = fixture.at("hd-media/slides");
        let target = fixture.at("hd-slides");
        let source = fixture.component_source(Component::Slides);
        fs::write(state.join("wanted"), "slides\n").unwrap();
        let data = picture("arcanum-one.png");
        let digest = sha(&data);
        fs::write(state.join("partials"), format!("{digest}\n")).unwrap();
        fs::write(state.join(format!("{digest}.part")), &data[..8]).unwrap();
        let before = (component_tree(&state), component_tree(&target));
        for command in ["status", "install", "cancel", "remove"] {
            let mut args = vec![command, "--component", "slides", "--game", fixture.game.to_str().unwrap(), "--source", source.to_str().unwrap()];
            if command == "status" {
                args.push("--refresh");
            } else if command == "remove" {
                args.extend(["--preset", "slides"]);
            }
            crate::folder::DIFFERENT_VOLUME.set(Some(path));
            let result = run(&Args::parse(args.into_iter().map(String::from)).unwrap().unwrap());
            crate::folder::DIFFERENT_VOLUME.set(None);
            assert_eq!(result.unwrap_or_else(|e| crate::exit_code(&e)), crate::UNSAFE_DRIVE, "{path}: {command}");
            assert_eq!((component_tree(&state), component_tree(&target)), before);
        }
        assert_eq!(fixture.run(&["remove", "--preset", "slides"]), 0);
    }
}

#[test]
fn changed_volume_after_download_cannot_inherit_earlier_drive_proof() {
    let fixture = with_pictures();
    let component = Component::Slides;
    let source = fixture.component_source(component);
    let store = crate::store::Store::for_component(&fixture.game, component).unwrap();
    let _lock = store.lock().unwrap().unwrap();
    let args = ["install", "--component", "slides", "--preset", "slides", "--game", fixture.game.to_str().unwrap()];
    store.after_fetch.set(Some(Box::new(|| crate::folder::DIFFERENT_VOLUME.set(Some("modern-ui/hd-slides")))));
    let result = crate::install(&store, &fixed(&[crate::source::Source::Folder(source)]), &Args::parse(args.map(String::from).into_iter()).unwrap().unwrap());
    crate::folder::DIFFERENT_VOLUME.set(None);
    assert_eq!(crate::exit_code(&result.unwrap_err()), crate::UNSAFE_DRIVE);
    assert!(!fixture.at("hd-slides/arcanum-one.png").exists());
    let bytes = picture("arcanum-one.png");
    assert_eq!(fs::read(fixture.at(&format!("hd-media/slides/{}.part", sha(&bytes)))).unwrap(), bytes);
}

#[test]
fn new_cache_uses_its_own_temp_and_detects_a_different_legacy_refresh() {
    let fixture = Fixture::new();
    let store = crate::store::Store::new(&fixture.game).unwrap();
    let _lock = store.lock().unwrap().unwrap();
    let data = fs::read(fixture.source.join("manifest.json")).unwrap();
    let legacy_temp = fixture.at("hd-media/manifest.json.new");
    fs::write(&legacy_temp, b"legacy refresh in progress").unwrap();
    store.cache(&data).unwrap();
    assert_eq!(fs::read(&legacy_temp).unwrap(), b"legacy refresh in progress");
    assert!(store.verify_cached_bytes(&data).is_ok());
    let mut other = Manifest::parse(&data).unwrap();
    other.files.retain(|i| i.preset != "1440");
    fs::write(fixture.at("hd-media/manifest.json"), serde_json::to_vec(&other).unwrap()).unwrap();
    assert_eq!(crate::exit_code(&store.verify_cached_bytes(&data).unwrap_err()), UNAVAILABLE);
}

/// Lists the same preset again with these movies.
fn relist(f: &Fixture, movies: &[(&str, &[u8])]) {
    let files = movies
        .iter()
        .map(|(name, data)| {
            f.publish("800", name, data);
            Item { preset: "800".into(), name: name.to_string(), bytes: data.len() as u64, sha256: sha(data) }
        })
        .collect();
    let list = serde_json::to_vec(&Manifest { format: 1, files }).unwrap();
    fs::write(f.source.join("manifest.json"), list).unwrap();
}

#[test]
fn the_service_may_not_list_the_same_movie_twice_in_a_preset() {
    for (second, code) in [(movie(9, 50_000), UNAVAILABLE), (movie(8, 50_000), 0)] {
        let f = Fixture::new();
        relist(&f, &[("a.bik", &movie(9, 50_000)), ("b.bik", &second)]);
        // The service's names for the same files.
        let parts = f.source.join("v1/packs/1/parts");
        fs::create_dir_all(&parts).unwrap();
        fs::copy(f.source.join("manifest.json"), parts.join("manifest.json")).unwrap();
        for name in ["a.bik", "b.bik"] {
            fs::copy(f.source.join("800").join(name), parts.join(format!("800-{name}"))).unwrap();
        }
        let session = r#"{"version":"1","expiresAt":4102444800,"token":"t"}"#;
        fs::write(f.source.join("v1/packs/1/session"), session).unwrap();
        let address = serve_with(&f.source, |_| ());
        // A list that came from elsewhere must suit the service as well.
        let plain = crate::source::local(&address).unwrap();
        let (_, list) = plain.manifest(std::time::Duration::from_secs(5), Component::Movies).unwrap();
        let address = format!("session+{address}/v1/packs/1/");
        let service = crate::source::local(&address).unwrap();
        assert_eq!((plain.suits(&list).is_ok(), service.suits(&list).is_ok()), (true, code == 0));
        assert_eq!(f.run_from(&address, &["install", "--preset", "800"]), code);
        assert_eq!(f.at("hd-movies/800/b.bik").exists(), code == 0);
    }
}

#[test]
fn nothing_is_put_in_place_before_the_whole_preset_is_good() {
    let f = Fixture::new();
    // The second movie of the list is damaged at its source.
    fs::write(f.source.join("800/Logo.bik"), movie(7, 40_000)).unwrap();
    assert_eq!(f.run(&["install", "--preset", "800"]), CHECKSUM);
    assert_eq!(fs::read_dir(f.at("hd-movies/800")).unwrap().count(), 0);
}

/// Serves the files and lets the test act when a movie is asked for.
fn serve_with(root: &Path, mut asked: impl FnMut(&str) + Send + 'static) -> String {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let address = format!("http://{}", listener.local_addr().unwrap());
    let root = root.to_path_buf();
    thread::spawn(move || {
        for stream in listener.incoming() {
            let mut stream = stream.unwrap();
            let mut lines = BufReader::new(stream.try_clone().unwrap()).lines();
            let first = lines.next().unwrap().unwrap();
            lines.map_while(|l| l.ok().filter(|l| !l.is_empty())).for_each(drop);
            let path = first.split(' ').nth(1).unwrap()[1..].to_owned();
            asked(path.rsplit('/').next().unwrap());
            let data = fs::read(root.join(path)).unwrap();
            write!(stream, "HTTP/1.1 200 OK\r\nContent-Length: {}\r\nConnection: close\r\n\r\n", data.len()).unwrap();
            let _ = stream.write_all(&data);
        }
    });
    address
}

#[test]
fn a_received_movie_is_checked_again_before_it_is_put_in_place() {
    // Another program changes the first movie while the second is received.
    let f = Fixture::new();
    let part = f.at(&format!("hd-media/{}.part", sha(&movie(1, 700_000))));
    let mut changed = false;
    let address = serve_with(&f.source, move |name| {
        if name == "Logo.bik" && !changed {
            changed = true;
            fs::write(&part, movie(66, 700_000)).unwrap();
        }
    });
    assert_eq!(f.run_from(&address, &["install", "--preset", "800"]), 0);
    f.assert_installed("800");
}

#[test]
fn a_changed_movie_that_cannot_be_received_again_puts_nothing_in_place() {
    // The second movie is changed while the third is received, and its source is bad by then.
    let f = Fixture::new();
    let (a, b, c) = (movie(5, 50_000), movie(6, 50_000), movie(7, 50_000));
    relist(&f, &[("a.bik", &a), ("b.bik", &b), ("c.bik", &c)]);
    let part = f.at(&format!("hd-media/{}.part", sha(&b)));
    let source = f.source.join("800/b.bik");
    let address = serve_with(&f.source, move |name| {
        if name == "c.bik" {
            fs::write(&part, movie(66, 50_000)).unwrap();
            fs::write(&source, movie(67, 50_000)).unwrap();
        }
    });
    assert_eq!(f.run_from(&address, &["install", "--preset", "800"]), CHECKSUM);
    assert_eq!(fs::read_dir(f.at("hd-movies/800")).unwrap().count(), 0);
}

#[test]
fn a_movie_the_player_removes_meanwhile_is_received_before_any_is_put_in_place() {
    for good in [false, true] {
        let f = Fixture::new();
        let (a, b, c) = (movie(5, 50_000), movie(6, 50_000), movie(7, 50_000));
        relist(&f, &[("a.bik", &a), ("b.bik", &b), ("c.bik", &c)]);
        if !good {
            fs::write(f.source.join("800/b.bik"), movie(67, 50_000)).unwrap();
        }
        let own = f.at("hd-movies/800/b.bik");
        fs::create_dir_all(own.parent().unwrap()).unwrap();
        fs::write(&own, b"the player's").unwrap();
        let address = serve_with(&f.source, move |name| {
            if name == "c.bik" {
                let _ = fs::remove_file(&own);
            }
        });
        let code = f.run_from(&address, &["install", "--preset", "800"]);
        assert_eq!(code, if good { 0 } else { CHECKSUM });
        let count = fs::read_dir(f.at("hd-movies/800")).unwrap().count();
        assert_eq!(count, if good { 3 } else { 0 });
    }
}

#[test]
fn a_movie_the_player_edits_during_an_update_keeps_the_others_complete() {
    let f = Fixture::new();
    assert_eq!(f.run(&["install", "--preset", "800"]), 0);
    let (new, logo) = (movie(11, 700_000), movie(12, 40_000));
    relist(&f, &[("50000.bik", &new), ("Logo.bik", &logo)]);
    let own = f.at("hd-movies/800/50000.bik");
    let address = serve_with(&f.source, move |name| {
        if name == "Logo.bik" {
            fs::write(&own, b"the player's").unwrap();
        }
    });
    assert_eq!(f.run_from(&address, &["install", "--preset", "800"]), 0);
    assert_eq!(fs::read(f.at("hd-movies/800/50000.bik")).unwrap(), b"the player's");
    assert!(fs::read(f.at("hd-movies/800/Logo.bik")).unwrap() == logo);
    assert_eq!(f.parts(), 0);
}

#[test]
fn a_shared_partial_file_is_counted_once_before_anything_is_given_up() {
    const MIB: usize = 1 << 20;
    let shared = movie(5, 4 * MIB);
    // Shared inside the preset that is given up, or with the new preset.
    for within in [true, false] {
        let f = Fixture::new();
        let item = |preset: &str, name: &str, data: &[u8]| {
            f.publish(preset, name, data);
            Item { preset: preset.into(), name: name.into(), bytes: data.len() as u64, sha256: sha(data) }
        };
        let mut files = vec![item("800", "a.bik", &shared), item("1080", "b.bik", &movie(6, 6 * MIB))];
        files.push(if within { item("800", "c.bik", &shared) } else { item("1080", "a.bik", &shared) });
        let list = serde_json::to_vec(&Manifest { format: 1, files }).unwrap();
        fs::write(f.source.join("manifest.json"), list).unwrap();
        assert_eq!(f.run(&["status", "--refresh"]), 0);
        let store = crate::store::Store::new(&f.game).unwrap();
        store.want(&["800"]).unwrap();
        let part = f.start(&shared, &shared);
        let list = store.presets(store.cached().as_ref());
        assert_eq!(list[0].received, if within { 4 << 20 } else { 0 });
        // The offer in the game allows exactly what the helper then accepts. A
        // complete partial file counts as one byte, since it has to be moved.
        assert_eq!(list[1].needed - list[0].received, if within { 2 << 20 } else { (6 << 20) + 1 });
        // The new preset needs 6 or 10 MiB and gets the 4 of the partial file.
        let needed = if within { 6 } else { 10 };
        let run = |free: usize| {
            let free = ((64 + free) * MIB).to_string();
            f.run(&["install", "--preset", "1080", "--instead", "--assume-free", &free])
        };
        assert_eq!(run(needed - 4 - 1), NO_SPACE);
        assert!(part.exists() && store.wanted() == ["1080", "800"], "{within}");
    }
}

#[test]
fn going_back_to_a_list_without_a_movie_takes_that_movie_away() {
    let (a, b, c) = (movie(5, 50_000), movie(6, 50_000), movie(7, 50_000));
    for edited in [false, true] {
        let f = Fixture::new();
        relist(&f, &[("a.bik", &a), ("b.bik", &b), ("c.bik", &c)]);
        assert_eq!(f.run(&["install", "--preset", "800"]), 0);
        fs::write(f.at("hd-movies/800/mine.bik"), b"mine").unwrap();
        if edited {
            fs::write(f.at("hd-movies/800/c.bik"), b"the player's").unwrap();
        }
        relist(&f, &[("a.bik", &a)]);
        // The window must not take the longer version for the finished one.
        assert_eq!(f.run(&["status", "--refresh"]), 0);
        assert_eq!(f.needed("800"), 1, "{edited}");
        assert_eq!(f.run(&["install", "--preset", "800"]), 0);
        assert_eq!(f.needed("800"), 0);
        assert!(fs::read(f.at("hd-movies/800/a.bik")).unwrap() == a);
        assert!(!f.at("hd-movies/800/b.bik").exists());
        assert_eq!(fs::read(f.at("hd-movies/800/c.bik")).ok(), edited.then(|| b"the player's".to_vec()));
        assert_eq!(fs::read(f.at("hd-movies/800/mine.bik")).unwrap(), b"mine");
        // Nothing of it is still claimed.
        assert_eq!(f.run(&["remove", "--preset", "800"]), 0);
        assert_eq!(fs::read_dir(f.at("hd-movies/800")).unwrap().count(), 1 + usize::from(edited));
    }
}

#[test]
fn a_failed_step_back_keeps_every_movie() {
    let (a, b, old) = (movie(5, 50_000), movie(6, 50_000), movie(8, 50_000));
    let f = Fixture::new();
    relist(&f, &[("a.bik", &a), ("b.bik", &b)]);
    assert_eq!(f.run(&["install", "--preset", "800"]), 0);
    relist(&f, &[("a.bik", &old)]);
    fs::write(f.source.join("800/a.bik"), movie(9, 50_000)).unwrap();
    assert_eq!(f.run(&["install", "--preset", "800"]), CHECKSUM);
    assert!(fs::read(f.at("hd-movies/800/a.bik")).unwrap() == a);
    assert!(fs::read(f.at("hd-movies/800/b.bik")).unwrap() == b);
}

/// Something changes the received movie at the last moment. Nothing but the
/// listed movie may be recorded, and an older one must be back in its place.
fn meddled(update: bool, replace: bool, late: bool) {
    let case = format!("update {update}, replace {replace}, late {late}");
    let f = Fixture::new();
    let (older, newer, wrong) = (movie(5, 50_000), movie(6, 50_000), movie(9, 50_000));
    if update {
        relist(&f, &[("a.bik", &older)]);
        assert_eq!(f.run(&["install", "--preset", "800"]), 0);
    }
    relist(&f, &[("a.bik", &newer)]);
    let (part, spare) = (f.at(&format!("hd-media/{}.part", sha(&newer))), f.at("spare"));
    let data = wrong.clone();
    let meddle = move || {
        // The same size and time, so that only the content tells.
        let time = fs::metadata(&part).unwrap().modified().unwrap();
        let path = if replace { &spare } else { &part };
        fs::write(path, &data).unwrap();
        fs::File::options().write(true).open(path).unwrap().set_modified(time).unwrap();
        if replace {
            fs::rename(&spare, &part).unwrap();
        }
    };
    let store = crate::store::Store::new(&f.game).unwrap();
    let sources = [crate::source::Source::Folder(f.source.clone())];
    let list = Manifest::parse(&fs::read(f.source.join("manifest.json")).unwrap()).unwrap();
    store.check_drive().unwrap();
    store.after_fetch.set(Some(if late {
        // Right before the move that brings the movie in: an older one steps aside first.
        Box::new(move || {
            let last: Box<dyn FnOnce()> = Box::new(meddle);
            crate::folder::BEFORE_MOVE.set(Some(match update {
                true => Box::new(move || crate::folder::BEFORE_MOVE.set(Some(last))),
                false => last,
            }));
        })
    } else {
        Box::new(move || {
            meddle();
            crate::folder::BEFORE_MOVE.set(Some(Box::new(|| ())));
        })
    }));
    let result = store.install(&sources, &list, "800");
    // Late: reached. Early: the wrong movie was noticed before any move.
    assert_eq!(crate::folder::BEFORE_MOVE.take().is_some(), !late, "{case}");
    assert!(result.is_err(), "{case}");
    let place = f.at("hd-movies/800/a.bik");
    assert!(fs::read(&place).ok() == update.then(|| older.clone()), "{case}");
    let record = fs::read_to_string(f.at("hd-media/installed.json")).unwrap_or_default();
    assert!(!record.contains(&sha(&newer)), "{case}");
    assert_eq!(record.contains(&sha(&older)), update, "{case}");
    // The next start receives it anew.
    assert_eq!(f.run(&["install", "--preset", "800"]), 0, "{case}");
    assert!(fs::read(&place).unwrap() == newer, "{case}");
}

#[test]
fn a_movie_changed_after_its_check_is_never_installed() {
    for update in [false, true] {
        for replace in [false, true] {
            meddled(update, replace, false);
        }
    }
}

#[cfg(unix)] // Windows moves the very file that it holds open and has checked.
#[test]
fn a_movie_changed_right_before_its_move_is_taken_out_again() {
    for update in [false, true] {
        for replace in [false, true] {
            meddled(update, replace, true);
        }
    }
}

/// Answers every request to the service with what `answer` says for its path.
fn service(answer: impl Fn(&str, usize) -> String + Send + 'static) -> (String, Arc<Mutex<Vec<String>>>) {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let address = format!("session+http://{}/v1/packs/1/", listener.local_addr().unwrap());
    let asked = Arc::new(Mutex::new(Vec::new()));
    let seen = asked.clone();
    thread::spawn(move || {
        for stream in listener.incoming() {
            let mut stream = stream.unwrap();
            let mut lines = BufReader::new(stream.try_clone().unwrap()).lines();
            let first = lines.next().unwrap().unwrap();
            lines.map_while(|l| l.ok().filter(|l| !l.is_empty())).for_each(drop);
            let path = first.split(' ').nth(1).unwrap().to_owned();
            let mut seen = seen.lock().unwrap();
            let earlier = seen.iter().filter(|p| **p == path).count();
            let _ = stream.write_all(answer(&path, earlier).as_bytes());
            seen.push(path);
        }
    });
    (address, asked)
}

fn reply(status: &str, more: &str, body: &str) -> String {
    format!("HTTP/1.1 {status}\r\n{more}Content-Length: {}\r\nConnection: close\r\n\r\n{body}", body.len())
}

const SESSION: &str = r#"{"version":"1","expiresAt":4102444800,"token":"t"}"#;

/// Whatever is not a session or a part ends the run: one request, no mirror.
#[test]
fn no_refusal_of_the_service_is_retried_or_taken_to_a_mirror() {
    let moved = "Location: http://127.0.0.1:9/elsewhere\r\n";
    let refusals = [
        reply("302 Found", moved, ""),
        reply("304 Not Modified", "", ""),
        reply("307 Temporary Redirect", moved, "<html>"),
        reply("403 Forbidden", "", "<html>not json"),
        reply("503 Service Unavailable", "", "{\"error\":"),
        reply("503 Service Unavailable", "", r#"{"error":"downloads_paused"}"#),
        reply("429 Too Many Requests", "", "<html>the day's requests are used up"),
        reply("204 No Content", "", ""),
    ];
    let of_session = [
        reply("200 OK", "", "<html>sign in"),
        reply("200 OK", "", r#"{"version":"2","token":"t"}"#),
        reply("200 OK", "", r#"{"version":"1","token":"a b"}"#),
    ];
    let of_part = [reply("416 Range Not Satisfiable", "", "")];
    let cases = refusals.iter().chain(&of_session).map(|r| ("session", r));
    let cases = cases.chain(refusals.iter().chain(&of_part).map(|r| ("a.bik", r)));
    for (at, refusal) in cases {
        let f = Fixture::new();
        relist(&f, &[("a.bik", &movie(5, 50_000))]);
        let answer = refusal.clone();
        let (address, asked) = service(move |path, _| match path.ends_with(at) {
            true => answer.clone(),
            false => reply("201 Created", "", SESSION),
        });
        let sources = [crate::source::local(&address).unwrap(), crate::source::Source::Folder(f.source.clone())];
        let list = Manifest::parse(&fs::read(f.source.join("manifest.json")).unwrap()).unwrap();
        let mut store = crate::store::Store::new(&f.game).unwrap();
        store.retry = std::time::Duration::ZERO;
        let error = store.install(&sources, &list, "800").expect_err(refusal);
        let later = ["HTTP/1.1 503", "HTTP/1.1 429"].iter().any(|s| refusal.starts_with(s));
        let code = if later { crate::OVERLOADED } else { UNAVAILABLE };
        assert_eq!(crate::exit_code(&error), code, "{at}: {refusal}");
        let asked = asked.lock().unwrap();
        assert_eq!(asked.iter().filter(|p| p.ends_with(at)).count(), 1, "{at}: {refusal}");
        assert!(!f.at("hd-movies/800/a.bik").exists(), "{at}: {refusal}");
    }
}

/// An overloaded service is named as such, not as a missing connection, and what
/// the player agreed to is kept.
#[test]
fn an_overloaded_service_is_told_apart_from_no_connection() {
    for refusal in [
        reply("429 Too Many Requests", "Retry-After: 3600\r\n", r#"{"error":"rate_limited"}"#),
        reply("503 Service Unavailable", "", r#"{"error":"new_sessions_paused"}"#),
    ] {
        let f = Fixture::new();
        let (address, asked) = service(move |_, _| refusal.clone());
        let status = |source: &str| {
            let args = ["status", "--component", "media", "--refresh", "--source", source, "--game", f.game.to_str().unwrap()];
            crate::media_status(&Args::parse(args.map(String::from).into_iter()).unwrap().unwrap()).unwrap()
        };
        let busy = status(&address);
        assert_eq!((busy.source, busy.components.iter().all(|c| c.1 == "busy")), ("busy", true));
        assert_eq!(asked.lock().unwrap().len(), 1, "the other components do not ask as well");
        assert_eq!(status(f.source.join("none").to_str().unwrap()).source, "offline");
        assert_eq!(f.run_from(&address, &["install", "--preset", "800"]), crate::OVERLOADED);
        assert_eq!(fs::read_to_string(f.at("hd-media/wanted")).unwrap().trim(), "800");
    }
    let of = |source| crate::Status {
        source, free: 0, maps: 0, wanted: vec![], presets: vec![], problems: vec![], stale: 0, components: vec![],
    };
    for (first, second, both) in [("none", "busy", "busy"), ("busy", "offline", "busy"), ("busy", "ready", "ready")] {
        let mut all = of(first);
        all.join(of(second));
        assert_eq!(all.source, both, "{first} and {second}");
    }
}

/// 416 answers a partial file that the service cannot continue: start it again.
#[test]
fn a_part_that_cannot_be_resumed_is_received_again() {
    let f = Fixture::new();
    let data = vec![b'x'; 50_000];
    relist(&f, &[("a.bik", &data)]);
    f.start(&data, &data[..1000]);
    let whole = String::from_utf8(data.clone()).unwrap();
    let (address, asked) = service(move |path, earlier| match (path.ends_with("session"), earlier) {
        (true, _) => reply("201 Created", "", SESSION),
        (_, 0) => reply("416 Range Not Satisfiable", "", ""),
        _ => reply("200 OK", "", &whole),
    });
    let list = Manifest::parse(&fs::read(f.source.join("manifest.json")).unwrap()).unwrap();
    let store = crate::store::Store::new(&f.game).unwrap();
    store.install(&[crate::source::local(&address).unwrap()], &list, "800").unwrap();
    assert!(fs::read(f.at("hd-movies/800/a.bik")).unwrap() == data);
    assert_eq!(asked.lock().unwrap().len(), 3);
}

/// What happens in the moment before the move that brings a movie in.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Moment {
    Nothing,
    /// Other bytes in the received file, of the same size and time.
    Changes,
    /// Another file under its name, also of the same size and time.
    Swaps,
    /// The player puts a file into the empty place.
    Fills,
}

/// Installs the listed movies of 800. `at` happens to the first one that is
/// missing, right before its move, which is the move with this number.
fn install_with(f: &Fixture, name: &str, number: usize, at: Moment, kill: bool) -> Option<anyhow::Result<()>> {
    let data = fs::read(f.source.join("manifest.json")).unwrap();
    let list = Manifest::parse(&data).unwrap();
    let item = list.of("800").find(|i| i.name == name).unwrap();
    let part = f.at(&format!("hd-media/{}.part", item.sha256));
    let (spare, place) = (f.at("spare"), f.at("hd-movies/800").join(name));
    let mut act: Box<dyn FnOnce()> = Box::new(move || {
        let time = || fs::metadata(&part).unwrap().modified().unwrap();
        let wrong = |path: &PathBuf| {
            let time = time();
            fs::write(path, movie(9, 50_000)).unwrap();
            fs::File::options().write(true).open(path).unwrap().set_modified(time).unwrap();
        };
        match at {
            Moment::Nothing => (),
            Moment::Changes => wrong(&part),
            Moment::Swaps => {
                wrong(&spare);
                fs::rename(&spare, &part).unwrap();
            }
            Moment::Fills => fs::write(&place, b"the player's own movie").unwrap(),
        }
        if kill {
            crate::store::STOP_AFTER.set(Some(0));
        }
    });
    for _ in 0..number {
        let next = act;
        act = Box::new(move || crate::folder::BEFORE_MOVE.set(Some(next)));
    }
    let store = crate::store::Store::new(&f.game).unwrap();
    let _lock = store.lock().unwrap().unwrap();
    store.check_drive().unwrap();
    store.cache(&data).unwrap();
    store.want(&["800"]).unwrap();
    store.after_fetch.set(Some(Box::new(move || crate::folder::BEFORE_MOVE.set(Some(act)))));
    let sources = [crate::source::Source::Folder(f.source.clone())];
    let run = std::panic::AssertUnwindSafe(|| store.install(&sources, &list, "800"));
    let result = std::panic::catch_unwind(run).ok();
    crate::store::STOP_AFTER.set(None);
    assert!(crate::folder::BEFORE_MOVE.take().is_none(), "never reached");
    assert_eq!(result.is_none(), kill, "killed");
    result
}

fn status_of(f: &Fixture) -> crate::store::Preset {
    let store = crate::store::Store::new(&f.game).unwrap();
    store.presets(store.cached().as_ref()).remove(0)
}

/// The exit code, also where the command itself fails.
fn code(f: &Fixture, words: &[&str], source: &str) -> u8 {
    let args = words.iter().copied().chain(["--game", f.game.to_str().unwrap(), "--source", source]);
    let args = Args::parse(args.map(String::from)).unwrap().unwrap();
    run(&args).unwrap_or_else(|e| crate::exit_code(&e))
}

fn left_behind(f: &Fixture) -> Vec<String> {
    let names = fs::read_dir(f.at("hd-media")).unwrap().flatten().map(|e| e.file_name().into_string().unwrap());
    let ours = [".part", ".updating", ".removing", ".removed", "pending", "unresolved"];
    names.filter(|name| ours.iter().any(|x| name.contains(x))).collect()
}

#[cfg(unix)] // Windows moves the very file that it holds open and has checked.
#[test]
fn a_wrong_movie_of_a_killed_helper_goes_and_the_older_one_returns() {
    let (older, newer) = (movie(5, 50_000), movie(6, 50_000));
    for update in [false, true] {
        let f = Fixture::new();
        if update {
            relist(&f, &[("a.bik", &older)]);
            assert_eq!(f.run(&["install", "--preset", "800"]), 0);
        }
        relist(&f, &[("a.bik", &newer)]);
        install_with(&f, "a.bik", usize::from(update), Moment::Changes, true);
        let place = f.at("hd-movies/800/a.bik");
        assert!(fs::read(&place).unwrap() == movie(9, 50_000), "killed too early");
        assert!(f.needed("800") > 0, "wrongly ready: {update}");
        // No source is needed to get the older movie back.
        let nowhere = f.source.join("none");
        assert_eq!(f.run_from(nowhere.to_str().unwrap(), &["install"]), UNAVAILABLE);
        assert!(fs::read(&place).ok() == update.then(|| older.clone()), "{update}");
        assert!(f.needed("800") > 0, "{update}");
        // The agreement is still there, so the next start receives it anew.
        assert_eq!(f.run(&["install"]), 0, "{update}");
        assert!(fs::read(&place).unwrap() == newer, "{update}");
        assert_eq!(f.needed("800"), 0);
        assert_eq!(f.run(&["remove", "--preset", "800"]), 0);
        assert!(!place.exists() && left_behind(&f).is_empty());
    }
}

/// Another file than the received one is in the place of one movie, and nobody
/// can tell whose it is. That costs neither that file nor the older movie, and
/// holds up nothing else.
#[test]
fn an_unknown_file_holds_up_one_movie_only() {
    let (older, newer, other) = (movie(5, 50_000), movie(6, 50_000), movie(7, 60_000));
    // After a kill, or in the empty place while the helper runs.
    let mut cases = vec![(true, Moment::Fills, false)];
    if cfg!(unix) {
        cases.extend([(false, Moment::Swaps, true), (true, Moment::Swaps, true)]);
    }
    for (update, moment, kill) in cases {
        for removes in [false, true] {
            let case = format!("update {update}, {moment:?}, killed {kill}, removes {removes}");
            let f = Fixture::new();
            let slide = picture("arcanum-one.png");
            f.publish("slides", "arcanum-one.png", &slide);
            component_manifest(&f, "slides", "arcanum-one.png", &slide);
            assert_eq!(f.run(&["install", "--preset", "slides"]), 0);
            if update {
                relist(&f, &[("a.bik", &older)]);
                assert_eq!(f.run(&["install", "--preset", "800"]), 0);
            }
            // Another preset waits behind this one.
            relist(&f, &[("a.bik", &newer), ("b.bik", &other)]);
            add(&f, "1080", "c.bik", &movie(3, 70_000));
            let slides = tree(&f.at("hd-media/slides"));
            let result = install_with(&f, "a.bik", usize::from(update), moment, kill);
            assert!(!matches!(result, Some(Ok(()))), "{case}");
            let place = f.at("hd-movies/800/a.bik");
            let there = fs::read(&place).unwrap();
            assert!(there != newer && there != older, "{case}");
            crate::store::Store::new(&f.game).unwrap().want(&["800", "1080"]).unwrap();
            let source = f.source.to_str().unwrap();
            for words in [&["install"][..], &["cancel", "--preset", "1440"], &["install"]] {
                let expected = if words[0] == "install" { crate::FAILED } else { 0 };
                assert_eq!(code(&f, words, source), expected, "{case} {words:?}");
                assert!(fs::read(&place).unwrap() == there, "{case} {words:?}");
                let aside = fs::read(f.at("hd-media/800-a.bik.updating")).ok();
                assert!(aside == update.then(|| older.clone()), "{case} {words:?}");
                assert!(!fs::read_to_string(f.at("hd-media/installed.json")).unwrap().contains(&sha(&newer)));
                // The others are there, but the preset is not ready.
                assert!(fs::read(f.at("hd-movies/800/b.bik")).unwrap() == other, "{case}");
                assert!(f.at("hd-movies/1080/c.bik").exists(), "{case}");
                let status = status_of(&f);
                assert!(status.needed > 0, "wrongly ready: {case} {words:?}");
                let ours = other.len() + if update { older.len() } else { 0 };
                assert!(status.removable >= ours as u64, "{case}: {}", status.removable);
                assert_eq!(crate::store::Store::new(&f.game).unwrap().wanted(), ["800"], "{case}");
            }
            let args = ["status", "--json", "--game", f.game.to_str().unwrap()].map(String::from);
            let args = Args::parse(args.into_iter()).unwrap().unwrap();
            let store = crate::store::Store::new(&f.game).unwrap();
            assert!(crate::status(&store, &fixed(&[]), &args).unwrap().text(args.json).unwrap().contains("800/a.bik"), "{case}");
            assert!(fs::read_to_string(f.at("hd-media/helper.log")).unwrap().contains("a.bik"), "{case}");
            if removes {
                let ours = other.len() + if update { older.len() } else { 0 };
                assert!(store.remove("800").unwrap() >= ours as u64, "{case}");
                assert!(fs::read(&place).unwrap() == there, "{case}");
                assert!(!f.at("hd-movies/800/b.bik").exists(), "{case}");
                assert!(left_behind(&f).is_empty(), "{case}: {:?}", left_behind(&f));
                assert!(!fs::read_to_string(f.at("hd-media/installed.json")).unwrap().contains("\"800\""));
            } else {
                fs::rename(&place, f.at("theirs")).unwrap();
                assert_eq!(f.run_from(f.source.join("none").to_str().unwrap(), &["install"]), UNAVAILABLE);
                assert!(fs::read(&place).ok() == update.then(|| older.clone()), "{case}");
                assert_eq!(f.run(&["install"]), 0, "{case}");
                assert!(fs::read(&place).unwrap() == newer && f.needed("800") == 0, "{case}");
                assert!(left_behind(&f).is_empty(), "{case}: {:?}", left_behind(&f));
            }
            assert!(tree(&f.at("hd-media/slides")) == slides, "another component changed: {case}");
            assert!(fs::read(f.at("hd-slides/arcanum-one.png")).unwrap() == slide, "{case}");
        }
    }
}

/// An update adds a movie and is killed before that is recorded. The list that
/// comes back does not have the movie, but the preset is not ready with it.
#[test]
fn a_note_counts_also_when_the_list_has_lost_its_movie() {
    let (a, logo) = (movie(5, 50_000), movie(6, 50_000));
    let mut moments = vec![Moment::Nothing];
    if cfg!(unix) {
        moments.extend([Moment::Changes, Moment::Swaps]);
    }
    for moment in moments {
        let f = Fixture::new();
        relist(&f, &[("a.bik", &a)]);
        assert_eq!(f.run(&["install", "--preset", "800"]), 0);
        relist(&f, &[("a.bik", &a), ("logo.bik", &logo)]);
        install_with(&f, "logo.bik", 0, moment, true);
        let place = f.at("hd-movies/800/logo.bik");
        assert!(place.exists());
        relist(&f, &[("a.bik", &a)]);
        let store = crate::store::Store::new(&f.game).unwrap();
        store.cache(&fs::read(f.source.join("manifest.json")).unwrap()).unwrap();
        assert!(f.needed("800") > 0, "wrongly ready: {moment:?}");
        assert_eq!(f.needed("1080"), 0, "{moment:?}");
        let unknown = moment == Moment::Swaps;
        let source = f.source.to_str().unwrap();
        assert_eq!(code(&f, &["install"], source), if unknown { crate::FAILED } else { 0 }, "{moment:?}");
        assert_eq!(place.exists(), unknown, "{moment:?}");
        assert_eq!(f.needed("800") > 0, unknown, "{moment:?}");
        if unknown {
            fs::remove_file(&place).unwrap();
            assert_eq!(code(&f, &["install"], source), 0);
            assert_eq!(f.needed("800"), 0);
        }
        assert!(fs::read(f.at("hd-movies/800/a.bik")).unwrap() == a, "{moment:?}");
        assert!(left_behind(&f).is_empty(), "{moment:?}: {:?}", left_behind(&f));
    }
}

/// The list has lost the whole preset while an unknown file holds up one of its
/// movies. The agreement and the note stay until the player has moved it away.
#[test]
fn a_note_counts_also_when_the_list_has_lost_its_preset() {
    let (older, newer) = (movie(5, 50_000), movie(6, 50_000));
    for agreed in [true, false] {
        let f = Fixture::new();
        relist(&f, &[("a.bik", &older)]);
        assert_eq!(f.run(&["install", "--preset", "800"]), 0);
        relist(&f, &[("a.bik", &newer)]);
        let _ = install_with(&f, "a.bik", 1, Moment::Fills, false);
        let place = f.at("hd-movies/800/a.bik");
        let source = f.source.to_str().unwrap();
        add(&f, "1080", "c.bik", &movie(3, 70_000));
        let path = f.source.join("manifest.json");
        let mut list = Manifest::parse(&fs::read(&path).unwrap()).unwrap();
        list.files.retain(|i| i.preset == "1080");
        fs::write(&path, serde_json::to_vec(&list).unwrap()).unwrap();
        crate::store::Store::new(&f.game).unwrap().cache(&fs::read(&path).unwrap()).unwrap();
        assert!(status_of(&f).needed > 0, "wrongly ready");
        let wanted = || crate::store::Store::new(&f.game).unwrap().wanted();
        if !agreed {
            assert_eq!(code(&f, &["cancel", "--preset", "800"], source), 0);
            assert!(wanted().is_empty());
        }
        let words = if agreed { &["install", "--preset", "1080"][..] } else { &["install"] };
        for _ in 0..2 {
            assert_eq!(code(&f, words, source), crate::FAILED, "{agreed}");
            assert_eq!(f.at("hd-movies/1080/c.bik").exists(), agreed);
            assert_eq!(fs::read(&place).unwrap(), b"the player's own movie");
            assert_eq!(wanted(), if agreed { &["800"][..] } else { &[] }, "agreement");
            let status = status_of(&f);
            assert!(status.needed > 0, "wrongly ready: {agreed}, {} files", status.files);
            assert!(status.removable >= older.len() as u64);
            let args = ["status", "--json", "--game", f.game.to_str().unwrap()].map(String::from);
            let args = Args::parse(args.into_iter()).unwrap().unwrap();
            let store = crate::store::Store::new(&f.game).unwrap();
            assert!(crate::status(&store, &fixed(&[]), &args).unwrap().text(args.json).unwrap().contains("800/a.bik"));
        }
        // Once it is away, the older movie returns, also without a source.
        fs::remove_file(&place).unwrap();
        code(&f, &["install"], f.source.join("none").to_str().unwrap());
        assert!(fs::read(&place).unwrap() == older, "{agreed}");
        assert!(left_behind(&f).iter().all(|name| name.ends_with(".part")), "{:?}", left_behind(&f));
        assert_eq!(status_of(&f).needed, 0);
        // The list has the preset again: an agreement that was kept goes on.
        relist(&f, &[("a.bik", &newer)]);
        assert_eq!(code(&f, &["install"], source), 0);
        assert!(fs::read(&place).unwrap() == *if agreed { &newer } else { &older }, "{agreed}");
    }
}

/// A build without any source still ends what was begun, but agrees to nothing.
#[test]
fn an_unfinished_move_ends_without_any_source() {
    let (older, newer) = (movie(5, 50_000), movie(6, 50_000));
    for queue in [&[][..], &["1440"]] {
        for words in [&["install"][..], &["install", "--preset", "800"]] {
            let case = format!("{queue:?} {words:?}");
            let f = Fixture::new();
            relist(&f, &[("a.bik", &older)]);
            assert_eq!(f.run(&["install", "--preset", "800"]), 0);
            relist(&f, &[("a.bik", &newer)]);
            let _ = install_with(&f, "a.bik", 1, Moment::Fills, false);
            assert_eq!(f.run(&["cancel", "--preset", "800"]), 0);
            let store = crate::store::Store::new(&f.game).unwrap();
            store.want(queue).unwrap();
            let args = words.iter().copied().chain(["--game", f.game.to_str().unwrap()]).map(String::from);
            let args = Args::parse(args).unwrap().unwrap();
            let place = f.at("hd-movies/800/a.bik");
            let aside = f.at("hd-media/800-a.bik.updating");
            // The unknown file is still there.
            assert_eq!(crate::install(&store, &fixed(&[]), &args).unwrap(), UNAVAILABLE, "{case}");
            assert_eq!(fs::read(&place).unwrap(), b"the player's own movie", "{case}");
            assert!(fs::read(&aside).unwrap() == older && store.unfinished("800"), "{case}");
            assert_eq!(store.wanted(), queue, "{case}");
            fs::remove_file(&place).unwrap();
            assert_eq!(crate::install(&store, &fixed(&[]), &args).unwrap(), UNAVAILABLE, "{case}");
            assert!(fs::read(&place).ok().as_ref() == Some(&older), "not restored: {case}");
            assert!(!aside.exists() && !store.unfinished("800"), "{case}");
            assert_eq!(store.wanted(), queue, "{case}");
            assert!(left_behind(&f).is_empty(), "{case}: {:?}", left_behind(&f));
        }
    }
}

/// Received in two parts, killed right after the move: it is recorded without
/// a source, and nothing is moved again.
#[test]
fn a_resumed_movie_is_put_in_place_once() {
    let f = Fixture::new();
    let data = movie(6, 50_000);
    relist(&f, &[("a.bik", &data)]);
    f.start(&data, &data[..20_000]);
    install_with(&f, "a.bik", 0, Moment::Nothing, true);
    let place = f.at("hd-movies/800/a.bik");
    let time = fs::metadata(&place).unwrap().modified().unwrap();
    assert!(f.needed("800") > 0);
    assert_eq!(f.run_from(f.source.join("none").to_str().unwrap(), &["install"]), UNAVAILABLE);
    assert_eq!(f.needed("800"), 0);
    assert_eq!(f.run(&["install"]), 0);
    assert!(fs::read(&place).unwrap() == data && fs::metadata(&place).unwrap().modified().unwrap() == time);
    assert!(left_behind(&f).is_empty());
}

fn component_manifest(f: &Fixture, preset: &str, name: &str, data: &[u8]) {
    let item = Item { preset: preset.into(), name: name.into(), bytes: data.len() as u64, sha256: sha(data) };
    let list = serde_json::to_vec(&Manifest { format: 1, files: vec![item] }).unwrap();
    fs::write(f.component_source(component_of(preset)).join("manifest.json"), list).unwrap();
}

/// Lists one more movie.
fn add(f: &Fixture, preset: &str, name: &str, data: &[u8]) {
    f.publish(preset, name, data);
    let path = f.source.join("manifest.json");
    let mut list = Manifest::parse(&fs::read(&path).unwrap()).unwrap();
    list.files.push(Item { preset: preset.into(), name: name.into(), bytes: data.len() as u64, sha256: sha(data) });
    fs::write(path, serde_json::to_vec(&list).unwrap()).unwrap();
}

fn tree(folder: &std::path::Path) -> Vec<(String, Vec<u8>)> {
    let mut files: Vec<_> = fs::read_dir(folder)
        .unwrap()
        .flatten()
        .map(|e| (e.file_name().into_string().unwrap(), fs::read(e.path()).unwrap()))
        .collect();
    files.sort();
    files
}

#[test]
fn a_removal_takes_the_partial_files_of_an_earlier_list_along() {
    let f = Fixture::new();
    assert_eq!(f.run(&["install", "--preset", "800"]), 0);
    // This list has no such movie.
    f.start(b"a movie of an earlier list", b"received");
    let store = crate::store::Store::new(&f.game).unwrap();
    assert_eq!((store.stale_partials(), f.parts()), (8, 1));
    // One that is listed for another size stays for that one.
    let list = store.cached().unwrap();
    let other = list.files.iter().find(|i| i.preset != "800").unwrap();
    let mut started = fs::read_to_string(f.at("hd-media/partials")).unwrap();
    started += &format!("{}\n", other.sha256);
    fs::write(f.at("hd-media/partials"), started).unwrap();
    let kept = f.at("hd-media").join(format!("{}.part", other.sha256));
    fs::write(&kept, b"half").unwrap();
    assert_eq!(store.stale_partials(), 8);
    assert_eq!(f.run(&["remove", "--preset", "800"]), 0);
    assert_eq!((store.stale_partials(), f.parts()), (0, 1));
    assert!(kept.exists());
}

/// The pictures of a trial source, beside its movies.
fn publish_pictures(f: &Fixture) {
    for (preset, seed) in [("portraits", 5), ("slides", 6)] {
        let base = f.source.join("pictures").join(preset);
        let name = if preset == "portraits" { "HUM_01.png" } else { "arcanum-a.png" };
        let data = movie(seed, 30_000);
        fs::create_dir_all(base.join(preset)).unwrap();
        fs::write(base.join(preset).join(name), &data).unwrap();
        let files = vec![Item { preset: preset.into(), name: name.into(), bytes: data.len() as u64, sha256: sha(&data) }];
        fs::write(base.join("manifest.json"), serde_json::to_vec(&Manifest { format: 1, files }).unwrap()).unwrap();
    }
}

fn media(f: &Fixture, args: &[&str]) -> u8 {
    f.run_from(f.source.to_str().unwrap(), &[args, &["--component", "media"]].concat())
}

const WITH_PICTURES: [&str; 4] = ["--preset", "portraits", "--preset", "slides"];

fn pictures(f: &Fixture) -> usize {
    ["hd-portraits", "hd-slides"].iter().filter(|d| f.at(d).read_dir().is_ok_and(|mut d| d.next().is_some())).count()
}

#[test]
fn media_installs_and_removes_pictures_and_movies_together() {
    let f = Fixture::new();
    publish_pictures(&f);
    assert_eq!(media(&f, &[&["install"], &WITH_PICTURES[..], &["--preset", "800", "--instead"]].concat()), 0);
    assert_eq!(pictures(&f), 2);
    for preset in ["portraits", "slides", "800"] {
        assert_eq!(f.needed(preset), 0, "{preset}");
    }
    assert_eq!(f.needed("1080"), 900_000);
    assert_eq!(media(&f, &[&["remove"], &WITH_PICTURES[..]].concat()), 0);
    assert_eq!((pictures(&f), f.needed("800")), (0, 0));
}

#[test]
fn media_keeps_the_pictures_when_the_movies_do_not_fit() {
    let f = Fixture::new();
    publish_pictures(&f);
    // Room for the pictures and the reserve, not for a movie.
    let free = ((64 << 20) + 200_000).to_string();
    let args = [&["install"], &WITH_PICTURES[..], &["--preset", "800", "--instead", "--assume-free", &free]].concat();
    assert_eq!(media(&f, &args), NO_SPACE);
    assert_eq!(pictures(&f), 2);
    // The movies stay agreed to and go on by themselves once there is room.
    assert_eq!(media(&f, &["install"]), 0);
    assert_eq!(f.needed("800"), 0);
}

#[test]
fn media_goes_on_with_everything_agreed_to() {
    let f = Fixture::new();
    publish_pictures(&f);
    // Damaged pictures of one kind stop neither the others nor the movies.
    let bad = f.source.join("pictures/portraits/portraits/HUM_01.png");
    let good = fs::read(&bad).unwrap();
    fs::write(&bad, movie(9, good.len())).unwrap();
    assert_eq!(media(&f, &[&["install"], &WITH_PICTURES[..], &["--preset", "800"]].concat()), CHECKSUM);
    assert_eq!((pictures(&f), f.needed("800")), (1, 0));
    // Agreed to and not begun, as after quitting during the first file.
    let store = crate::store::Store::for_component(&f.game, Component::Portraits).unwrap();
    store.want(&["portraits"]).unwrap();
    fs::write(&bad, good).unwrap();
    assert_eq!(media(&f, &["install"]), 0);
    assert_eq!(pictures(&f), 2);
}

#[test]
fn media_records_every_choice_before_the_first_download() {
    let f = Fixture::new();
    publish_pictures(&f);
    fs::remove_file(f.source.join("pictures/portraits/portraits/HUM_01.png")).unwrap();
    fs::remove_dir_all(f.source.join("pictures/slides/slides")).unwrap();
    fs::remove_dir_all(f.source.join("800")).unwrap();
    assert_eq!(media(&f, &[&["install"], &WITH_PICTURES[..], &["--preset", "800"]].concat()), UNAVAILABLE);
    for (component, wanted) in [(Component::Portraits, "portraits"), (Component::Slides, "slides"), (Component::Movies, "800")] {
        assert_eq!(crate::store::Store::for_component(&f.game, component).unwrap().wanted(), [wanted]);
    }
    assert_eq!(pictures(&f), 0);
    assert_eq!(media(&f, &["cancel"]), 0);
    assert!(crate::store::Store::for_component(&f.game, Component::Slides).unwrap().wanted().is_empty());
}

#[test]
fn media_without_a_size_can_give_up_unfinished_movies() {
    let f = Fixture::new();
    publish_pictures(&f);
    fs::remove_dir_all(f.source.join("800")).unwrap();
    assert_eq!(media(&f, &["install", "--preset", "800"]), UNAVAILABLE);
    let wanted = || crate::store::Store::for_component(&f.game, Component::Movies).unwrap().wanted();
    assert_eq!(wanted(), ["800"]);
    assert_eq!(media(&f, &[&["install"], &WITH_PICTURES[..], &["--instead"]].concat()), 0);
    assert_eq!((pictures(&f), wanted().len()), (2, 0));
}

#[test]
fn media_options_are_checked() {
    let parse = |line: &str| Args::parse(line.split(' ').map(String::from));
    assert!(parse("install --game g --component media --preset slides --preset 1080 --instead").is_ok());
    assert!(parse("install --game g --component media --preset textures").is_err());
    assert!(parse("install --game g --component media --movies-only").is_err());
    assert!(parse("install --game g --component media --preset slides --pictures-only").is_ok());
    for bad in ["install --game g --component media --preset 800 --pictures-only", "install --game g --component media --instead --pictures-only",
        "cancel --game g --component media --pictures-only", "install --game g --component movies --pictures-only"] {
        assert!(parse(bad).is_err(), "{bad}");
    }
}

fn queued(f: &Fixture, component: Component) -> Vec<&'static str> {
    crate::store::Store::for_component(&f.game, component).unwrap().wanted()
}

fn media_answer(f: &Fixture, refresh: bool) -> String {
    let mut words = vec!["status", "--component", "media", "--game", f.game.to_str().unwrap(), "--source", f.source.to_str().unwrap()];
    words.extend(refresh.then_some("--refresh"));
    crate::media_status(&Args::parse(words.into_iter().map(String::from)).unwrap().unwrap()).unwrap().text(false).unwrap()
}

#[test]
fn media_goes_on_past_an_unusable_component() {
    let f = Fixture::new();
    publish_pictures(&f);
    let state = f.at("hd-media/portraits");
    fs::create_dir_all(&state).unwrap();
    // Not a file, so neither the choice nor a refusal can be recorded.
    fs::create_dir(state.join("wanted")).unwrap();
    assert_eq!(media(&f, &[&["install"], &WITH_PICTURES[..], &["--preset", "800"]].concat()), crate::FAILED);
    assert_eq!((pictures(&f), f.needed("800")), (1, 0));
    let answer = media_answer(&f, true);
    assert!(answer.contains("component movies ready\n") && answer.contains("component slides ready\n"), "{answer}");
    let log = fs::read_to_string(f.at("hd-media/helper.log")).unwrap();
    assert!(log.contains("portraits: "), "{log}");
    crate::store::Store::new(&f.game).unwrap().want(&["1080"]).unwrap();
    media(&f, &["cancel"]);
    assert!(queued(&f, Component::Movies).is_empty());
}

#[test]
fn media_names_the_source_of_each_component() {
    let f = Fixture::new();
    publish_pictures(&f);
    fs::remove_dir_all(f.source.join("pictures/slides")).unwrap();
    let answer = media_answer(&f, true);
    for line in ["source ready", "component movies ready", "component portraits ready", "component slides offline"] {
        assert!(answer.lines().any(|l| l == line), "{line}: {answer}");
    }
    // Without the movies' list the others are not waited for.
    let f = Fixture::new();
    publish_pictures(&f);
    fs::remove_file(f.source.join("manifest.json")).unwrap();
    let answer = media_answer(&f, true);
    assert!(answer.contains("source offline\n") && answer.contains("component slides offline\n"), "{answer}");
}

#[test]
fn media_reports_a_size_that_is_not_listed() {
    let f = Fixture::new();
    publish_pictures(&f);
    let list = f.source.join("manifest.json");
    let mut manifest: Manifest = serde_json::from_slice(&fs::read(&list).unwrap()).unwrap();
    manifest.files.retain(|i| i.preset != "1440");
    fs::write(&list, serde_json::to_vec(&manifest).unwrap()).unwrap();
    assert_eq!(media(&f, &[&["install"], &WITH_PICTURES[..], &["--preset", "1440"]].concat()), crate::FAILED);
    assert_eq!((pictures(&f), queued(&f, Component::Movies).len()), (2, 0));
}

#[test]
fn media_can_leave_agreed_movies_alone() {
    let f = Fixture::new();
    publish_pictures(&f);
    crate::store::Store::new(&f.game).unwrap().want(&["800"]).unwrap();
    assert_eq!(media(&f, &[&["install"], &WITH_PICTURES[..], &["--pictures-only"]].concat()), 0);
    assert_eq!((pictures(&f), queued(&f, Component::Movies)), (2, vec!["800"]));
    assert!(!f.at("hd-movies/800").exists());
}

#[test]
fn media_keeps_an_unfinished_size_when_its_replacement_does_not_fit() {
    let f = Fixture::new();
    publish_pictures(&f);
    crate::store::Store::new(&f.game).unwrap().want(&["800"]).unwrap();
    let free = ((64 << 20) + 200_000).to_string();
    let args = [&["install"], &WITH_PICTURES[..], &["--preset", "1080", "--instead", "--assume-free", &free]].concat();
    assert_eq!(media(&f, &args), NO_SPACE);
    assert_eq!((pictures(&f), queued(&f, Component::Movies)), (2, vec!["1080", "800"]));
    // Refused once, and not tried again in the same run.
    let log = fs::read_to_string(f.at("hd-media/helper.log")).unwrap();
    assert_eq!(log.matches("movies: ").count(), 1, "{log}");
}

#[test]
fn media_reports_the_first_failure() {
    let f = Fixture::new();
    publish_pictures(&f);
    let bad = f.source.join("pictures/portraits/portraits/HUM_01.png");
    fs::write(&bad, movie(9, 30_000)).unwrap();
    fs::remove_dir_all(f.source.join("800")).unwrap();
    assert_eq!(media(&f, &[&["install"], &WITH_PICTURES[..], &["--preset", "800"]].concat()), CHECKSUM);
}

#[test]
fn media_records_every_choice_before_it_asks_a_source() {
    let f = Fixture::new();
    publish_pictures(&f);
    // Not a list, so each question fails and nothing is known about the files.
    for list in ["manifest.json", "pictures/portraits/manifest.json", "pictures/slides/manifest.json"] {
        fs::write(f.source.join(list), "broken").unwrap();
    }
    let words = [&["install"], &WITH_PICTURES[..], &["--preset", "800"]].concat();
    let words = words.into_iter().chain(["--component", "media", "--game", f.game.to_str().unwrap(), "--source", f.source.to_str().unwrap()]);
    let args = Args::parse(words.map(String::from)).unwrap().unwrap();
    let answers = std::rc::Rc::default();
    for component in crate::MEDIA {
        let share = crate::share(&args, component);
        let (store, origin) = crate::context(&share, &answers).unwrap();
        let choice = crate::choose(&store, &origin, &share).unwrap().unwrap();
        assert!(choice.known && choice.before.is_empty());
        assert_eq!(store.wanted(), choice.wanted);
    }
    assert_eq!(media(&f, &["install"]), UNAVAILABLE);
    assert_eq!((queued(&f, Component::Movies), queued(&f, Component::Portraits)), (vec!["800"], vec!["portraits"]));
    assert_eq!(pictures(&f), 0);
}
