use super::*;
use crate::folder::FAIL_MOVE;
use crate::manifest::Component;
use crate::store::{FLUSHED, STOP_AFTER};
use serde_json::{json, Value};
use std::fs;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::path::{Path, PathBuf};

const SET: &[u8] = include_bytes!("../testdata/builder-set/set.json");
const REAL: [&[u8]; 3] = [
    include_bytes!("../testdata/builder-set/47053f9db59312c51c0be9c6bcb781271937e691945b527aae8052abdbdab968"),
    include_bytes!("../testdata/builder-set/983d7e6d24ded5f3ac5bc81b68d77e664f4edb5914e801222195a43bed70dc53"),
    include_bytes!("../testdata/builder-set/f542b1467d2396e14c7f180a7a2ed0c22c70812ea5faf9dd2ba8ea3e5ded293b"),
];

fn sha(data: &[u8]) -> String {
    hex::encode(Sha256::digest(data))
}

type Tree = BTreeMap<String, Vec<u8>>;

/// The files below `root`; an empty folder has an entry of its own.
fn tree(root: &Path) -> Tree {
    fn walk(root: &Path, at: &Path, found: &mut Tree) {
        let entries: Vec<_> = fs::read_dir(at).unwrap().map(|e| e.unwrap().path()).collect();
        let name = |p: &Path| p.strip_prefix(root).unwrap().to_str().unwrap().replace('\\', "/");
        if entries.is_empty() && at != root {
            found.insert(name(at) + "/", Vec::new());
        }
        for path in entries {
            // macOS keeps attributes in "._" files on FAT and exFAT.
            if path.file_name().unwrap().to_string_lossy().starts_with("._") {
                continue;
            }
            match path.symlink_metadata().unwrap().is_dir() {
                true => walk(root, &path, found),
                false => drop(found.insert(name(&path), fs::read(&path).unwrap_or_default())),
            }
        }
    }
    let mut found = Tree::new();
    if root.exists() {
        walk(root, root, &mut found);
    }
    found
}

/// A part made by hand, to be made wrong in one place.
struct Sample {
    manifest: Vec<u8>,
    images: Vec<Vec<u8>>,
    /// What the table says.
    sizes: Vec<u32>,
}

impl Sample {
    fn new() -> Self {
        let images = vec![b"first".to_vec(), b"second image".to_vec(), b"3".to_vec()];
        let frames: Vec<_> = images.iter().enumerate().map(|(n, image)| json!({
            "rotation": 0, "frame": n, "palette": 0, "logical_size": [7, 9], "anchor": [-4, 2], "offset": [0, -2],
            "image": format!("images/u{}/{n}.png", n / 2), "image_sha256": sha(image)})).collect();
        let doc = json!({"schema_version": 1, "pack_id": "z", "pack_version": "0.0.1", "pixel_format": "rgba8-srgb-straight",
            "resources": [{"art_path": "art/unit.art", "source_sha256": "a".repeat(64), "scale": 2, "rotations": 1,
                "frames_per_rotation": 3, "fps": 12, "action_frame": -1, "frames": frames}]});
        let sizes = images.iter().map(|i| i.len() as u32).collect();
        Self { manifest: doc.to_string().into_bytes(), images, sizes }
    }

    fn file(&self) -> Vec<u8> {
        let table = self.sizes.iter().flat_map(|n| n.to_le_bytes()).collect();
        [MARK.to_vec(), self.manifest.clone(), table, self.images.concat()].concat()
    }

    fn part(&self) -> Described {
        let bytes = self.manifest.len() + self.images.iter().map(Vec::len).sum::<usize>();
        Described { id: sha(&self.manifest), manifest_bytes: self.manifest.len() as u64, files: 1 + self.images.len() as u64, bytes: bytes as u64 }
    }
}

struct Game {
    _dir: tempfile::TempDir,
    root: PathBuf,
}

impl Game {
    /// With this complete transfer file.
    fn with(data: &[u8]) -> Self {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().join("game");
        fs::create_dir_all(root.join("modern-ui/hd-media/textures")).unwrap();
        fs::write(root.join("modern-ui/hd-media/textures").join(sha(data)), data).unwrap();
        fs::write(root.join("Arcanum.exe"), b"the player's").unwrap();
        Self { _dir: dir, root }
    }

    fn store(&self) -> Store {
        Store::for_component(&self.root, Component::Textures).unwrap()
    }

    fn state(&self) -> PathBuf {
        self.root.join("modern-ui/hd-media/textures")
    }

    fn parts(&self) -> PathBuf {
        self.root.join("modern-ui/hd-store/parts")
    }

    fn lay_out(&self, data: &[u8], part: &Described) -> Result<Outcome> {
        lay_out(&self.store(), &item(data, part), part)
    }

    /// No part, no scratch folder, and the transfer file as it was.
    fn nothing_new(&self, data: &[u8], case: &str) {
        assert_eq!(tree(&self.parts()), Tree::new(), "{case}");
        assert_eq!(tree(&self.state()), Tree::from([(sha(data), data.to_vec())]), "{case}");
        assert_eq!(fs::read(self.root.join("Arcanum.exe")).unwrap(), b"the player's", "{case}");
    }
}

fn item(data: &[u8], part: &Described) -> Item {
    Item { preset: "textures".into(), name: part.id.clone(), bytes: data.len() as u64, sha256: sha(data) }
}

/// The part is complete: exactly the files that its manifest names, with their
/// hashes. With the hash of the manifest as its name it equals the builder's.
fn whole(game: &Game, part: &Described) {
    let mut files = tree(&game.parts().join(&part.id));
    assert_eq!(files.len() as u64, part.files);
    assert_eq!(files.values().map(|d| d.len() as u64).sum::<u64>(), part.bytes);
    let manifest = files.remove("manifest.json").unwrap();
    assert_eq!(sha(&manifest), part.id);
    let doc: Value = serde_json::from_slice(&manifest).unwrap();
    for frame in doc["resources"].as_array().unwrap().iter().flat_map(|r| r["frames"].as_array().unwrap()) {
        let image = files.remove(frame["image"].as_str().unwrap()).unwrap();
        assert_eq!(sha(&image), frame["image_sha256"]);
    }
    assert!(files.is_empty());
}

#[test]
fn parts_of_the_real_packer_come_out_complete() {
    let parts = Described::all(SET).unwrap();
    assert_eq!(parts.len(), REAL.len());
    let game = Game::with(REAL[0]);
    for data in &REAL[1..] {
        fs::write(game.state().join(sha(data)), data).unwrap();
    }
    let transfers = tree(&game.state());
    for (part, data) in parts.iter().zip(REAL) {
        assert_eq!(game.lay_out(data, part).unwrap(), Outcome::LaidOut);
        whole(&game, part);
    }
    // And an empty folder, where the game reports parts that it cannot read.
    assert_eq!(tree(&game.root.join("modern-ui/hd-store")).len() as u64, parts.iter().map(|p| p.files).sum::<u64>() + 1);
    assert!(parts.iter().all(|part| super::whole(&game.store(), &part.id)));
    assert_eq!(tree(&game.state()), transfers);
}

#[test]
fn a_part_that_is_there_is_left_alone() {
    let (sample, data) = (Sample::new(), Sample::new().file());
    let game = Game::with(&data);
    fs::create_dir_all(game.parts().join(sample.part().id)).unwrap();
    fs::write(game.parts().join(sample.part().id).join("kept"), b"kept").unwrap();
    let before = tree(&game.root);
    assert_eq!(game.lay_out(&data, &sample.part()).unwrap(), Outcome::Present);
    assert_eq!(tree(&game.root), before);
}

#[test]
fn the_same_manifests_as_in_the_game() {
    let shared: Value = serde_json::from_str(include_str!("../testdata/manifests.json")).unwrap();
    let base = shared["base"].as_str().unwrap();
    let cases = shared["cases"].as_array().unwrap();
    assert!(cases.len() > 90);
    for case in cases {
        let text = base.replacen(case["old"].as_str().unwrap(), case["new"].as_str().unwrap(), 1);
        assert_eq!(image_rows(text.as_bytes()).is_ok(), case["helper"].as_bool().unwrap(), "{}", case["name"]);
    }
    assert!(image_rows(&[base.as_bytes(), b"\0"].concat()).is_err());
    assert!(image_rows(&base.as_bytes().iter().map(|b| if *b == b'z' { 255 } else { *b }).collect::<Vec<_>>()).is_err());
}

/// The part is refused for this reason, which no second download would change.
fn refused(case: &str, reason: &str, data: &[u8], part: &Described) {
    let game = Game::with(data);
    let error = game.lay_out(data, part).unwrap_err();
    match error.downcast_ref::<Fault>() {
        Some(Fault::Release { part: id, why }) => assert!(*id == part.id && why.contains(reason), "{case}: {why}"),
        _ => panic!("{case}: {error:#}"),
    }
    game.nothing_new(data, case);
}

#[test]
fn a_part_published_with_an_error_is_refused_whole() {
    let good = Sample::new();
    let change = |change: &dyn Fn(&mut Sample)| {
        let mut sample = Sample::new();
        change(&mut sample);
        sample
    };
    let manifest = |old: &str, new: &str| change(&|s| {
        s.manifest = String::from_utf8(s.manifest.clone()).unwrap().replace(old, new).into_bytes();
    });

    let other = Described { id: "0".repeat(64), ..good.part() };
    refused("another part", "another manifest", &good.file(), &other);
    for (case, reason, sample) in [
        ("no manifest of the game", "invalid manifest", manifest("0.0.1", "0.1")),
        ("a way out", "invalid frame", manifest("images/u0/0.png", "images/../0.png")),
        ("an image twice", "named twice", manifest("images/u0/1.png", "images/u0/0.png")),
        ("a device", "device name", manifest("images/u0/1.png", "images/u0/aux.png")),
        ("an empty image", "size of an image", change(&|s| { s.images[1].clear(); s.sizes[1] = 0; })),
        ("a size too large", "size of an image", change(&|s| s.sizes[1] = IMAGE as u32 + 1)),
        ("a size of all bits", "size of an image", change(&|s| s.sizes[1] = u32::MAX)),
        ("a size too small", "do not add up", change(&|s| s.sizes[1] -= 1)),
        ("a size beyond the end", "do not add up", change(&|s| s.sizes[2] += 1)),
        ("other bytes", "another image: images/u1/2.png", change(&|s| s.images[2][0] ^= 1)),
        ("two sizes changed", "another image: images/u0/0.png", change(&|s| { s.sizes[0] += 1; s.sizes[1] -= 1; })),
    ] {
        refused(case, reason, &sample.file(), &sample.part());
    }
    refused("more after the end", "do not add up", &[good.file(), b"x".to_vec()].concat(), &good.part());
    for (length, case) in [(7, "within the mark"), (100, "within the manifest"), (8 + good.manifest.len() + 11, "within the table")] {
        refused(case, "too short", &good.file()[..length], &good.part());
    }
    // The set is wrong, not the file. Found before any image is written.
    let part = good.part();
    for (case, reason, part) in [
        ("a file more", "number of files", Described { files: part.files + 1, ..part.clone() }),
        ("a file less", "number of files", Described { files: part.files - 1, ..part.clone() }),
        ("a byte more", "another size", Described { bytes: part.bytes + 1, ..part.clone() }),
        ("a byte less", "another size", Described { bytes: part.bytes - 1, ..part.clone() }),
        ("a longer manifest", "another manifest", Described { manifest_bytes: part.manifest_bytes + 1, ..part.clone() }),
    ] {
        FAIL_FILE.set(Some((0, true)));
        refused(case, reason, &good.file(), &part);
        FAIL_FILE.set(None);
    }
}

#[test]
fn an_unknown_form_is_not_damage() {
    let sample = Sample::new();
    for mark in [b"ARCPART2", b"PK\x03\x04abcd"] {
        let data = [mark.as_slice(), &sample.file()[8..]].concat();
        let game = Game::with(&data);
        let error = game.lay_out(&data, &sample.part()).unwrap_err();
        assert_eq!(error.downcast_ref(), Some(&Fault::UnknownForm));
        assert_eq!(error.to_string(), "this build cannot unpack the set");
        game.nothing_new(&data, "unknown form");
    }
}

#[test]
fn only_the_listed_transfer_file_is_read() {
    let (sample, data) = (Sample::new(), Sample::new().file());
    let game = Game::with(&data);
    let mut other = item(&data, &sample.part());
    other.name = "set.json".into();
    assert!(lay_out(&game.store(), &other, &sample.part()).is_err());
    game.nothing_new(&data, "the file of something else");
    let path = game.state().join(sha(&data));
    let mut damaged = data.clone();
    *damaged.last_mut().unwrap() ^= 1;
    for wrong in [damaged, data[1..].to_vec()] {
        fs::write(&path, &wrong).unwrap();
        let error = game.lay_out(&data, &sample.part()).unwrap_err();
        assert_eq!(error.downcast_ref(), Some(&Stop::Checksum(sample.part().id)));
        assert_eq!(tree(&game.root).len(), 2);
    }
    fs::remove_file(&path).unwrap();
    assert!(game.lay_out(&data, &sample.part()).unwrap_err().to_string().contains("not received"));
}

#[test]
fn a_set_without_sound_numbers_cannot_be_read() {
    let good: Value = serde_json::from_slice(SET).unwrap();
    let read = |set: &Value| Described::all(set.to_string().as_bytes());
    let manifest = good["parts"][1]["manifest_bytes"].as_u64().unwrap();
    let files = good["parts"][1]["files"].as_u64().unwrap();
    let most = manifest + (files - 1) * IMAGE;
    let set = |key: &str, value: Value| {
        let mut doc = good.clone();
        doc["parts"][1][key] = value;
        read(&doc)
    };
    assert_eq!(set("bytes", json!(most)).unwrap()[1].bytes, most);
    for (manifest, readable) in [(MANIFEST, true), (MANIFEST + 1, false)] {
        let mut doc = good.clone();
        doc["parts"][1]["manifest_bytes"] = json!(manifest);
        doc["parts"][1]["bytes"] = json!(manifest + 1);
        assert_eq!(read(&doc).is_ok(), readable);
    }
    let bad = [
        ("files", json!(1)), ("files", json!(null)), ("files", json!("2")), ("files", json!(2.0)), ("files", json!(-2)),
        ("files", json!(1u64 << 32)), ("bytes", json!(manifest)), ("bytes", json!(most + 1)), ("bytes", json!(null)),
        ("manifest_bytes", json!(0)), ("id", json!("A".repeat(64))),
    ];
    for (key, value) in bad {
        let error = set(key, value.clone()).unwrap_err();
        assert_eq!(error.to_string(), "this build cannot read the set", "{key} {value}");
    }
    for (key, value) in [("schema", json!(2)), ("schema", json!(null)), ("parts", json!([])), ("parts", json!({}))] {
        let mut doc = good.clone();
        doc[key] = value;
        assert!(read(&doc).is_err(), "{key}");
    }
    assert!(Described::all(br#"{"schema":1,"schema":1,"parts":[]}"#).is_err());
}

#[test]
fn a_full_disk_keeps_the_transfer_and_is_no_damage() {
    let (sample, data) = (Sample::new(), Sample::new().file());
    let part = sample.part();
    let full = |game: &Game, missing| {
        let error = game.lay_out(&data, &part).unwrap_err();
        assert_eq!(error.downcast_ref(), Some(&Stop::NoSpace { missing }));
        game.nothing_new(&data, "full disk");
    };
    for written in 0..part.files as usize {
        let game = Game::with(&data);
        FAIL_FILE.set(Some((written, true)));
        full(&game, 0);
        FAIL_FILE.set(None);
        assert_eq!(game.lay_out(&data, &part).unwrap(), Outcome::LaidOut);
        whole(&game, &part);
    }
    // The last move is the third of a run: two belong to the test of the drive.
    let game = Game::with(&data);
    FAIL_MOVE.set(Some((2, true)));
    full(&game, 0);
    FAIL_MOVE.set(None);

    let mut store = game.store();
    let needed = part.bytes + part.files * BLOCK + (64 << 20);
    store.assume_free = Some(needed - 1);
    let error = lay_out(&store, &item(&data, &part), &part).unwrap_err();
    assert_eq!(error.downcast_ref(), Some(&Stop::NoSpace { missing: 1 }));
    game.nothing_new(&data, "too little space");
    store.assume_free = Some(needed);
    assert_eq!(lay_out(&store, &item(&data, &part), &part).unwrap(), Outcome::LaidOut);
}

#[test]
fn stopped_at_any_step_it_is_whole_or_absent_and_the_next_run_completes_it() {
    let (sample, data) = (Sample::new(), Sample::new().file());
    let part = sample.part();
    let mut published = 0;
    for step in 0.. {
        let game = Game::with(&data);
        STOP_AFTER.set(Some(step));
        let result = catch_unwind(AssertUnwindSafe(|| game.lay_out(&data, &part)));
        STOP_AFTER.set(None);
        let there = game.parts().join(&part.id).exists();
        if there {
            whole(&game, &part);
        }
        if let Ok(result) = result {
            assert_eq!(result.unwrap(), Outcome::LaidOut);
            // A folder, each file, and three around the final move.
            assert_eq!((step, published), (1 + part.files as usize + 3, 1));
            break;
        }
        published += usize::from(there);
        let expected = if there { Outcome::Present } else { Outcome::LaidOut };
        assert_eq!(game.lay_out(&data, &part).unwrap(), expected);
        whole(&game, &part);
        assert_eq!(tree(&game.state()).len(), 1, "stopped before {step}");
    }
}

#[test]
fn the_largest_image_is_accepted() {
    let mut sample = Sample::new();
    sample.images[1] = vec![7; IMAGE as usize];
    (sample.sizes[1], sample.manifest) = (IMAGE as u32, {
        let text = String::from_utf8(sample.manifest).unwrap();
        text.replace(&sha(b"second image"), &sha(&sample.images[1])).into_bytes()
    });
    // Only in memory: the disk of the tests may be small.
    let data = sample.file();
    assert!(Contents::read(&mut &data[..], data.len() as u64, &sample.part()).is_ok());
}

#[test]
fn the_disk_has_a_part_before_its_name() {
    let (data, part) = (Sample::new().file(), Sample::new().part());
    let game = Game::with(&data);
    // A folder and each file; the next step is the final move.
    STOP_AFTER.set(Some(1 + part.files as usize));
    let before = FLUSHED.get();
    assert!(catch_unwind(AssertUnwindSafe(|| game.lay_out(&data, &part))).is_err());
    STOP_AFTER.set(None);
    // Only Windows is asked for each file.
    assert_eq!(FLUSHED.get() - before, if cfg!(windows) { part.files } else { 1 });
    assert_eq!(tree(&game.state().join("unpacking")).len() as u64, part.files);
    assert!(tree(&game.parts()).is_empty());
    assert_eq!(game.lay_out(&data, &part).unwrap(), Outcome::LaidOut);
    whole(&game, &part);
}

#[test]
fn a_leftover_is_not_continued() {
    let (sample, data) = (Sample::new(), Sample::new().file());
    let game = Game::with(&data);
    let left = game.state().join("unpacking/images/u0");
    fs::create_dir_all(&left).unwrap();
    fs::write(left.join("0.png"), b"wrong").unwrap();
    fs::write(left.join("more.png"), b"more").unwrap();
    assert_eq!(game.lay_out(&data, &sample.part()).unwrap(), Outcome::LaidOut);
    whole(&game, &sample.part());
}

#[test]
fn what_is_not_ours_in_the_way_stays() {
    let (sample, data) = (Sample::new(), Sample::new().file());
    let part = sample.part();
    let refused = |game: &Game| {
        let before = tree(&game.root);
        assert!(game.lay_out(&data, &part).is_err());
        assert_eq!(tree(&game.root), before);
    };
    let game = Game::with(&data);
    fs::write(game.state().join("unpacking"), b"a file").unwrap();
    refused(&game);
    let game = Game::with(&data);
    fs::create_dir_all(game.parts()).unwrap();
    fs::write(game.parts().join(&part.id), b"a file").unwrap();
    refused(&game);
}

#[cfg(unix)]
#[test]
fn linked_folders_in_the_way_are_refused() {
    let (sample, data) = (Sample::new(), Sample::new().file());
    let part = sample.part();
    for place in ["modern-ui/hd-media/textures/unpacking", "modern-ui/hd-store", "modern-ui/hd-store/parts"] {
        let game = Game::with(&data);
        let elsewhere = game.root.with_file_name("elsewhere");
        fs::create_dir(&elsewhere).unwrap();
        fs::write(elsewhere.join("kept"), b"kept").unwrap();
        fs::create_dir_all(game.root.join(place).parent().unwrap()).unwrap();
        std::os::unix::fs::symlink(&elsewhere, game.root.join(place)).unwrap();
        assert!(game.lay_out(&data, &part).is_err(), "{place}");
        assert_eq!(tree(&elsewhere).into_keys().collect::<Vec<_>>(), ["kept"], "{place}");
        assert!(!game.state().join("unpacking/manifest.json").exists(), "{place}");
    }
}

#[test]
fn a_store_on_another_drive_is_refused() {
    use crate::folder::DIFFERENT_VOLUME;
    let (sample, data) = (Sample::new(), Sample::new().file());
    let game = Game::with(&data);
    DIFFERENT_VOLUME.set(Some("modern-ui/hd-store/parts"));
    let error = game.lay_out(&data, &sample.part()).unwrap_err();
    DIFFERENT_VOLUME.set(None);
    assert_eq!(error.downcast_ref(), Some(&Stop::UnsafeDrive));
    assert!(tree(&game.parts()).is_empty() && tree(&game.state()).len() == 1);
}
