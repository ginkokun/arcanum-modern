//! Numbers in brackets are the cases of the I1 recovery contract.
use super::*;
use std::cell::Cell;
use std::panic::{catch_unwind, AssertUnwindSafe};

const EXTRA: &str = "ArcanumModern/README.md";
pub(super) const NESTED: &str = "ArcanumModern/docs/manual.txt";
/// In the order of publication.
pub(super) const PACKAGE: [&str; 6] = [EXTRA, NESTED, GAME, PLAY, LAUNCHER, MANIFEST];
pub(super) const PLAYER: [(&str, &[u8]); 3] = [
    ("Arcanum1.dat", b"original"),
    ("SAVE/player.gsi", b"player"),
    ("modern-ui/settings.ini", b"settings"),
];
/// Every place where an installation is cut, up to its first move.
const CUTS: [&str; 11] = [
    "directory",
    "owner",
    "probe",
    "staged",
    "planned",
    "journal",
    "waited",
    "after-move",
    "before-commit",
    "committed",
    "clean",
];

pub(super) type Tree = BTreeMap<PathBuf, Vec<u8>>;

pub(super) fn put(root: &Path, name: &str, data: &[u8]) {
    let path = root.join(name);
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(path, data).unwrap();
}

pub(super) struct Fixture {
    _work: tempfile::TempDir,
    pub(super) root: PathBuf,
    pub(super) source: PathBuf,
}

impl Fixture {
    pub(super) fn new() -> Fixture {
        let work = tempfile::tempdir().unwrap();
        let base = work.path().canonicalize().unwrap();
        let (root, source) = (base.join("game"), base.join("source"));
        for (name, data) in PLAYER {
            put(&root, name, data);
        }
        let mut m = Manifest {
            version: "2.7.1".into(),
            target: TARGET.into(),
            launcher_format: 1,
            ..Default::default()
        };
        for name in &PACKAGE[..5] {
            put(&source, name, name.as_bytes());
            let digest = file_hash(&source.join(name)).unwrap();
            m.sha256.insert(name.to_string(), digest);
        }
        put(&source, MANIFEST, &serde_json::to_vec(&m).unwrap());
        let f = Fixture {
            _work: work,
            root,
            source,
        };
        f.pin("v2.7.1");
        f
    }

    /// The release index and checksums of the package.
    pub(super) fn pin(&self, tag: &str) {
        let index = serde_json::json!({"format": 1, "tag": tag, "packages": [{
            "target": TARGET, "archive": "package.zip", "size": 1, "sha256": "a".repeat(64),
            "manifest_sha256": file_hash(&self.source.join(MANIFEST)).unwrap(),
        }]})
        .to_string();
        let (name, digest) = (crate::source::INDEX, Sha256::digest(&index));
        let sums = format!(
            "{}  {name}\n{}  package.zip\n",
            hex::encode(digest),
            "a".repeat(64)
        );
        put(&self.source, name, index.as_bytes());
        put(&self.source, crate::source::SUMS, sums.as_bytes());
    }

    pub(super) fn at(&self, name: &str) -> PathBuf {
        self.root.join(name)
    }

    pub(super) fn install(&self) -> Result<()> {
        install(&self.root, &self.source, &|_| ())
    }

    fn cut(&self, label: &str, occurrence: usize) {
        assert!(
            cut(label, occurrence, |step| install(
                &self.root,
                &self.source,
                step
            )),
            "did not reach cut point {label} {occurrence}"
        );
    }

    /// Rolls back and returns the files that were reported as kept.
    fn roll_back(&self) -> Vec<String> {
        match recover(&self.root, false, &|_| ()).unwrap() {
            Recovery::RolledBack(kept) => kept,
            other => panic!("not rolled back: {other:?}"),
        }
    }

    fn journal(&self) -> FirstJournal {
        match staging(&self.at(DIR)).unwrap() {
            Staging::Open(j) => j,
            _ => panic!("no open journal"),
        }
    }

    /// The folder holds the package, the player's files and nothing else.
    pub(super) fn complete(&self) {
        self.complete_with(&[]);
    }

    fn complete_with(&self, more: &[(&str, &[u8])]) {
        let expected = tempfile::tempdir().unwrap();
        for name in PACKAGE {
            let data = fs::read(self.source.join(name)).unwrap();
            put(expected.path(), name, &data);
        }
        for (name, data) in PLAYER.iter().chain(more) {
            put(expected.path(), name, data);
        }
        assert_eq!(snapshot(&self.root), snapshot(expected.path()));
    }

    fn original(&self) {
        for (name, data) in PLAYER {
            assert_eq!(fs::read(self.at(name)).unwrap(), data, "{name}");
        }
    }
}

/// True if the run was stopped at that point.
pub(super) fn cut(label: &str, occurrence: usize, run: impl FnOnce(&dyn Fn(&str)) -> Result<()>) -> bool {
    let count = Cell::new(0);
    let reached = Cell::new(false);
    let result = catch_unwind(AssertUnwindSafe(|| {
        run(&|at| {
            if at == label {
                let i = count.replace(count.get() + 1);
                if i == occurrence {
                    reached.set(true);
                    // No panic message for a planned cut.
                    std::panic::resume_unwind(Box::new("cut"));
                }
            }
        })
    }));
    if !reached.get() {
        result
            .expect("unexpected panic")
            .expect("failed before the cut");
    }
    reached.get()
}

pub(super) fn snapshot(root: &Path) -> Tree {
    fn visit(root: &Path, path: &Path, out: &mut Tree) {
        for entry in fs::read_dir(path).unwrap() {
            let path = entry.unwrap().path();
            let kind = path.symlink_metadata().unwrap().file_type();
            let data = if kind.is_file() {
                fs::read(&path).unwrap()
            } else if kind.is_symlink() {
                fs::read_link(&path)
                    .unwrap()
                    .to_string_lossy()
                    .into_owned()
                    .into()
            } else {
                vec![]
            };
            out.insert(path.strip_prefix(root).unwrap().to_owned(), data);
            if kind.is_dir() {
                visit(root, &path, out)
            }
        }
    }
    let mut result = BTreeMap::new();
    visit(root, root, &mut result);
    result
}

fn modified(path: &Path) -> SystemTime {
    path.metadata().unwrap().modified().unwrap()
}

/// Gives every file an old time, so that a rewrite cannot fall into the same
/// time step. Returns what `times` has to give later.
pub(super) fn age(root: &Path) -> BTreeMap<PathBuf, SystemTime> {
    let mut time = SystemTime::UNIX_EPOCH + Duration::from_secs(1_000_000_000);
    for name in times(root).keys() {
        let file = fs::OpenOptions::new().write(true).open(root.join(name));
        file.unwrap().set_modified(time).unwrap();
        time += Duration::from_secs(60);
    }
    times(root)
}

pub(super) fn times(root: &Path) -> BTreeMap<PathBuf, SystemTime> {
    let mut names: Vec<_> = snapshot(root).into_keys().collect();
    names.retain(|name| root.join(name).is_file());
    let time = |name: PathBuf| (name.clone(), modified(&root.join(name)));
    names.into_iter().map(time).collect()
}

/// Writes in place, and puts the old time back as a drive does that has not
/// moved on to its next time step.
fn rewrite_in_same_tick(path: &Path, data: &[u8]) {
    let (time, before) = (modified(path), file_proof(path).unwrap());
    fs::write(path, data).unwrap();
    let file = fs::OpenOptions::new().write(true).open(path).unwrap();
    file.set_modified(time).unwrap();
    drop(file);
    assert_eq!(
        file_proof(path).unwrap(),
        before,
        "not the case to be tested"
    );
}

fn other_bytes(name: &str) -> Vec<u8> {
    name.bytes().map(|c| c ^ 1).collect()
}

#[test] // [1] [2]
fn every_cut_recovers_to_a_clean_install() {
    for label in CUTS {
        let f = Fixture::new();
        f.cut(label, 0);
        f.original();
        f.install().expect(label);
        f.complete();
    }
    for label in ["before-move", "after-move"] {
        for i in 0..PACKAGE.len() {
            let f = Fixture::new();
            f.cut(label, i);
            // The rows of the contract before the moves stay visible.
            for (at, name) in PACKAGE.iter().enumerate() {
                let published = at < i || (at == i && label == "after-move");
                assert_eq!(f.at(name).exists(), published, "{label} {i} {name}");
            }
            f.install().unwrap();
            f.complete();
        }
    }
    let mut i = 0;
    loop {
        let f = Fixture::new();
        if !cut("cleanup", i, |step| install(&f.root, &f.source, step)) {
            break;
        }
        // Whatever is left of our staging, the installation is complete.
        launcher_check(&f.root).unwrap();
        f.complete();
        f.install().unwrap();
        f.complete();
        i += 1;
    }
    assert!(i >= 4, "{i}");
}

#[test] // [1]
fn cut_while_the_owner_mark_is_written_recovers() {
    for written in [0, 1, OWNER.len() - 1] {
        let f = Fixture::new();
        f.cut("directory", 0);
        fs::write(f.at(DIR).join("owner"), &OWNER[..written]).unwrap();
        // The launcher still only reports it.
        assert!(launcher_check(&f.root).is_err());
        assert!(f.at(DIR).join("owner").exists());
        f.install().unwrap();
        f.complete();
    }
    // Something else is there as well, or the text is not ours.
    for (owner, more) in [
        (&OWNER[..5], true),
        (&b""[..], true),
        (&b"Arcanum?"[..], false),
        (&b"\n"[..], false),
    ] {
        let f = Fixture::new();
        f.cut("directory", 0);
        fs::write(f.at(DIR).join("owner"), owner).unwrap();
        if more {
            fs::write(f.at(DIR).join("x"), b"x").unwrap();
        }
        let before = snapshot(&f.root);
        for result in [f.install(), launcher_check(&f.root)] {
            let error = result.unwrap_err().to_string();
            assert!(error.contains("unrecognized"), "{error}");
        }
        assert_eq!(snapshot(&f.root), before);
    }
}

#[test] // [3]
fn every_cut_of_a_recovery_recovers() {
    for (label, moves) in [("after-move", 3), ("after-move", 5), ("before-commit", 0)] {
        for step in ["rollback", "cleanup", "completed"] {
            for i in 0.. {
                let f = Fixture::new();
                f.cut(label, moves);
                if label == "before-commit" && step == "rollback" {
                    // One changed file turns a completion into a rollback.
                    fs::write(f.at(NESTED), b"changed").unwrap();
                }
                let changed =
                    f.at(NESTED).exists() && fs::read(f.at(NESTED)).unwrap() == b"changed";
                if !cut(step, i, |s| recover(&f.root, false, s).map(|_| ())) {
                    break;
                }
                if changed {
                    f.roll_back();
                    assert_eq!(fs::read(f.at(NESTED)).unwrap(), b"changed");
                    fs::remove_file(f.at(NESTED)).unwrap();
                }
                f.install().unwrap();
                f.complete();
            }
        }
    }
}

#[test] // [4] [5]
fn file_added_before_its_move_is_kept() {
    for equal in [true, false] {
        for name in PACKAGE {
            let at = PACKAGE.iter().position(|n| *n == name).unwrap();
            let f = Fixture::new();
            f.cut("before-move", at);
            let package = fs::read(f.source.join(name)).unwrap();
            let bytes = if equal { package } else { b"foreign".into() };
            put(&f.root, name, &bytes);
            let before = file_proof(&f.at(name)).unwrap();
            let kept = f.roll_back();
            assert_eq!(kept.len(), 1, "{kept:?}");
            assert!(kept[0].starts_with(name));
            assert_eq!(file_proof(&f.at(name)).unwrap(), before);
            for other in PACKAGE.iter().filter(|n| **n != name) {
                assert!(!f.at(other).exists(), "{other}");
            }
            if name == MANIFEST {
                // R3: it says that Renaissance is installed. Here without the game.
                let text = if equal { HALF_REMOVED } else { PRESENT };
                assert_eq!(f.install().unwrap_err().to_string(), text);
            } else if equal {
                f.cut("journal", 0);
                let j = f.journal();
                let entry = j.files.iter().find(|f| f.name == name).unwrap();
                assert!(entry.proof.is_empty());
                assert_eq!(entry.sha256, file_hash(&f.at(name)).unwrap());
                f.install().unwrap();
                f.complete();
            } else {
                assert!(f.install().unwrap_err().to_string().contains(name));
            }
            assert_eq!(file_proof(&f.at(name)).unwrap(), before);
            assert_eq!(fs::read(f.at(name)).unwrap(), bytes);
            f.original();
        }
    }
}

#[test] // [6] [23]
fn equal_copy_in_place_of_a_published_file_is_kept() {
    for same_times in [false, true] {
        let f = Fixture::new();
        f.cut("after-move", 0);
        let target = f.at(EXTRA);
        let old = file_proof(&target).unwrap();
        let time = modified(&target);
        // Both exist for a moment, so the copy has a number of its own.
        fs::write(f.at("copy"), EXTRA).unwrap();
        fs::remove_file(&target).unwrap();
        fs::rename(f.at("copy"), &target).unwrap();
        if same_times {
            let file = fs::OpenOptions::new().write(true).open(&target).unwrap();
            file.set_modified(time).unwrap();
        }
        let before = file_proof(&target).unwrap();
        assert_ne!(before, old);
        assert_eq!(f.roll_back().len(), 1);
        assert_eq!(file_proof(&target).unwrap(), before);
        f.install().unwrap();
        f.complete();
        assert_eq!(file_proof(&target).unwrap(), before);
    }
}

#[test] // [7] [7b] [8]
fn published_file_goes_only_with_its_identity_and_its_bytes() {
    let at_once = |f: &Fixture, data: &[u8]| fs::write(f.at(EXTRA), data).unwrap();
    let same_tick = |f: &Fixture, data: &[u8]| rewrite_in_same_tick(&f.at(EXTRA), data);
    let other = other_bytes(EXTRA);
    type Edit<'a> = &'a dyn Fn(&Fixture);
    let cases: [(&str, Edit, bool); 6] = [
        ("untouched", &|_| (), false),
        (
            "same bytes, same identity",
            &|f| same_tick(f, EXTRA.as_bytes()),
            false,
        ),
        (
            "other bytes, same identity",
            &|f| same_tick(f, &other),
            true,
        ),
        ("other bytes, at once", &|f| at_once(f, &other), true),
        ("other size", &|f| at_once(f, b"edited"), true),
        // After the wait even a rewrite at once has a later time. That is
        // another identity, which stays by the same rule.
        (
            "same bytes, later time",
            &|f| at_once(f, EXTRA.as_bytes()),
            true,
        ),
    ];
    for (what, edit, stays) in cases {
        let f = Fixture::new();
        f.cut("after-move", 0);
        edit(&f);
        let before = file_proof(&f.at(EXTRA)).unwrap();
        let bytes = fs::read(f.at(EXTRA)).unwrap();
        let kept = f.roll_back();
        assert_eq!(kept.len(), usize::from(stays), "{what}: {kept:?}");
        assert_eq!(f.at(EXTRA).exists(), stays, "{what}");
        if stays {
            assert!(kept[0].starts_with(EXTRA));
            assert_eq!(file_proof(&f.at(EXTRA)).unwrap(), before, "{what}");
        }
        if bytes == EXTRA.as_bytes() {
            f.install().unwrap();
            f.complete();
        } else {
            assert!(
                f.install().unwrap_err().to_string().contains(EXTRA),
                "{what}"
            );
            assert_eq!(fs::read(f.at(EXTRA)).unwrap(), bytes, "{what}");
            f.original();
        }
    }
}

#[test] // [7]: what the drive itself does, with no wait and no time set back
fn rewrites_at_once_on_this_drive() {
    let f = Fixture::new();
    let payload = f.at(DIR).join("payload");
    fs::create_dir_all(&payload).unwrap();
    let expected = volume(&f.root).unwrap();
    let mut same = [0; 2];
    for i in 0..200 {
        let (name, new) = (GAME, if i % 2 == 0 { b"a" } else { b"b" });
        put(&payload, name, b"a");
        fs::create_dir_all(f.at(name).parent().unwrap()).unwrap();
        move_free(&payload.join(name), &f.at(name), expected).unwrap();
        let entry = FirstFile {
            name: name.into(),
            proof: file_proof(&f.at(name)).unwrap().unwrap(),
            sha256: hex::encode(Sha256::digest(b"a")),
        };
        let mut file = fs::File::create(f.at(name)).unwrap();
        file.write_all(new).unwrap();
        file.sync_all().unwrap();
        drop(file);
        let collided = file_proof(&f.at(name)).unwrap().as_ref() == Some(&entry.proof);
        same[i % 2] += usize::from(collided);
        let ours = matches!(examine(&f.root, &entry, expected, true), Target::Ours(_));
        assert_eq!(ours, collided && new == b"a", "{i}");
        fs::remove_file(f.at(name)).unwrap();
    }
    println!(
        "identity kept by a rewrite at once: {} of 100 with the same bytes, {} of 100 with others",
        same[0], same[1]
    );
}

#[test] // [9]
fn missing_staged_file_deletes_nothing() {
    let f = Fixture::new();
    f.cut("waited", 0);
    fs::remove_file(f.at(DIR).join("payload").join(EXTRA)).unwrap();
    assert!(f.roll_back().is_empty());
    f.install().unwrap();
    f.complete();
    // The player's file under the same name is not ours for want of a copy.
    let f = Fixture::new();
    f.cut("waited", 0);
    fs::remove_file(f.at(DIR).join("payload").join(EXTRA)).unwrap();
    put(&f.root, EXTRA, EXTRA.as_bytes());
    assert_eq!(f.roll_back().len(), 1);
    f.install().unwrap();
    f.complete();
}

#[test] // [10] R9
fn name_taken_at_the_last_moment() {
    for at in 0..PACKAGE.len() {
        let f = Fixture::new();
        let count = Cell::new(0);
        let result = install(&f.root, &f.source, &|label| {
            if label == "before-move" && count.replace(count.get() + 1) == at {
                let root = f.root.clone();
                BEFORE_MOVE.set(Some(Box::new(move || put(&root, PACKAGE[at], b"racer"))));
            }
        });
        let error = format!("{:#}", result.unwrap_err());
        assert!(error.contains("cannot publish"), "{error}");
        assert!(error.contains(
            Path::new(PACKAGE[at])
                .file_name()
                .unwrap()
                .to_str()
                .unwrap()
        ));
        for name in PACKAGE {
            assert_eq!(f.at(name).exists(), name == PACKAGE[at], "{name}");
        }
        assert_eq!(fs::read(f.at(PACKAGE[at])).unwrap(), b"racer");
        assert!(!f.at(DIR).exists());
        f.original();
    }
}

#[test] // [11] [12]
fn launcher_completes_but_never_rolls_back() {
    let unfinished = CUTS[..8].iter().map(|label| (*label, 0));
    for (label, i) in unfinished.chain((1..5).map(|i| ("after-move", i))) {
        let f = Fixture::new();
        f.cut(label, i);
        let before = snapshot(&f.root);
        let error = launcher_check(&f.root).unwrap_err().to_string();
        assert!(
            error.contains("Run the installer again"),
            "{label}: {error}"
        );
        assert_eq!(snapshot(&f.root), before, "{label}");
    }
    for label in ["after-move", "before-commit", "committed"] {
        for launcher in [true, false] {
            let f = Fixture::new();
            f.cut(label, if label == "after-move" { 5 } else { 0 });
            let before = PACKAGE.map(|name| file_proof(&f.at(name)).unwrap());
            assert_eq!(
                recover(&f.root, launcher, &|_| ()).unwrap(),
                Recovery::Completed
            );
            f.complete();
            assert_eq!(before, PACKAGE.map(|name| file_proof(&f.at(name)).unwrap()));
        }
    }
    // Cut while the mark was being written: every file was in place before.
    let f = Fixture::new();
    f.cut("before-commit", 0);
    fs::write(f.at(DIR).join("committed"), b"").unwrap();
    launcher_check(&f.root).unwrap();
    f.complete();
}

#[test]
fn sync_error_never_marks_an_installation_as_complete() {
    let folders = [
        Some("ArcanumModern"),
        Some("ArcanumModern/docs"),
        None,
        Some(DIR),
    ];
    for folder in folders {
        // The launcher and the installer after a cut, and a run without one.
        for run in ["launcher", "installer", "first run"] {
            let f = Fixture::new();
            let path = folder.map_or(f.root.clone(), |name| f.at(name));
            let fail = || SYNC_FAILS.set(Some(path.clone()));
            let error = if run == "first run" {
                install(&f.root, &f.source, &|label| {
                    if label == "before-commit" {
                        fail();
                    }
                })
                .unwrap_err()
            } else {
                f.cut("before-commit", 0);
                fail();
                recover(&f.root, run == "launcher", &|_| ()).unwrap_err()
            };
            SYNC_FAILS.set(None);
            let error = format!("{error:#}");
            assert!(error.contains("simulated sync error"), "{run}: {error}");
            assert!(!f.at(DIR).join("committed").exists(), "{run} {folder:?}");
            assert_eq!(f.journal().files.len(), PACKAGE.len());
            for name in PACKAGE {
                assert!(f.at(name).exists(), "{run} {name}");
            }
            assert_eq!(
                recover(&f.root, run == "launcher", &|_| ()).unwrap(),
                Recovery::Completed
            );
            f.complete();
        }
    }
}

#[test]
fn commit_needs_every_folder_of_ours_and_no_other() {
    let f = Fixture::new();
    f.cut("before-commit", 0);
    let away = f.root.parent().unwrap().join("away");
    fs::rename(f.at("ArcanumModern/docs"), &away).unwrap();
    let j = f.journal();
    let error = commit(&f.root, &j).unwrap_err().to_string();
    assert!(error.contains("missing directory"), "{error}");
    assert!(!f.at(DIR).join("committed").exists());
    fs::rename(away, f.at("ArcanumModern/docs")).unwrap();
    f.install().unwrap();
    f.complete();
    // A file from before, which the player takes away with its folder.
    let f = Fixture::new();
    put(&f.root, NESTED, NESTED.as_bytes());
    f.cut("before-commit", 0);
    fs::remove_dir_all(f.at("ArcanumModern/docs")).unwrap();
    launcher_check(&f.root).unwrap();
    assert!(!f.at(DIR).exists() && f.at(EXTRA).exists());
}

#[test]
fn rollback_accepts_a_missing_folder_but_no_sync_error() {
    // The folder of a published file is gone, or goes with the rollback.
    for gone in [true, false] {
        let f = Fixture::new();
        f.cut("after-move", 2);
        if gone {
            fs::remove_dir_all(f.at("ArcanumModern/docs")).unwrap();
        }
        assert!(f.roll_back().is_empty());
        assert!(!f.at("ArcanumModern").exists());
        f.install().unwrap();
        f.complete();
    }
    for folder in [Some("ArcanumModern"), None] {
        let f = Fixture::new();
        f.cut("after-move", 2);
        put(&f.root, "ArcanumModern/mine.txt", b"mine");
        SYNC_FAILS.set(Some(folder.map_or(f.root.clone(), |name| f.at(name))));
        let result = recover(&f.root, false, &|_| ());
        SYNC_FAILS.set(None);
        assert!(format!("{:#}", result.unwrap_err()).contains("simulated sync error"));
        assert_eq!(f.journal().files.len(), PACKAGE.len());
        assert!(f.roll_back().is_empty());
        f.install().unwrap();
        f.complete_with(&[("ArcanumModern/mine.txt", b"mine")]);
    }
}

#[test] // [21], and the same with a target that cannot be read
fn changed_or_unreadable_file_is_no_completion() {
    for name in PACKAGE {
        for part in ["changed", "identity", "bytes"] {
            let f = Fixture::new();
            f.cut("before-commit", 0);
            let mut bytes = fs::read(f.at(name)).unwrap();
            if part == "changed" {
                bytes[0] ^= 1;
                rewrite_in_same_tick(&f.at(name), &bytes);
            } else {
                UNREADABLE.set(Some((name, part)));
            }
            let before = snapshot(&f.root);
            assert!(launcher_check(&f.root).is_err());
            assert_eq!(snapshot(&f.root), before);
            let kept = f.roll_back();
            UNREADABLE.set(None);
            assert_eq!(kept.len(), 1, "{kept:?}");
            assert!(kept[0].starts_with(name));
            for other in PACKAGE {
                assert_eq!(f.at(other).exists(), other == name, "{other}");
            }
            assert_eq!(fs::read(f.at(name)).unwrap(), bytes);
            f.original();
        }
    }
}

#[test] // [24] [25]
fn unreadable_target_is_kept_and_the_rest_rolled_back() {
    for part in ["identity", "bytes", "permission"] {
        if part == "permission" && cfg!(windows) {
            continue;
        }
        let f = Fixture::new();
        f.cut("after-move", 3);
        #[cfg(unix)]
        let allow = |mode| {
            use std::os::unix::fs::PermissionsExt;
            fs::set_permissions(f.at(NESTED), fs::Permissions::from_mode(mode)).unwrap();
        };
        #[cfg(windows)]
        let allow = |_: u32| ();
        if part == "permission" {
            allow(0);
            if File::open(f.at(NESTED)).is_ok() {
                println!("skipped: this user or drive ignores permissions");
                continue;
            }
        } else {
            UNREADABLE.set(Some((NESTED, part)));
        }
        let kept = f.roll_back();
        UNREADABLE.set(None);
        assert_eq!(kept, [format!("{NESTED}: it cannot be read")]);
        for name in PACKAGE {
            assert_eq!(f.at(name).exists(), name == NESTED, "{part} {name}");
        }
        if part == "permission" {
            allow(0o644);
        }
        assert_eq!(fs::read(f.at(NESTED)).unwrap(), NESTED.as_bytes());
        f.install().unwrap();
        f.complete();
    }
}

#[cfg(unix)]
#[test] // [24] for a whole folder
fn unreadable_folder_does_not_block_a_rollback() {
    use std::os::unix::fs::PermissionsExt;
    let f = Fixture::new();
    f.cut("after-move", 3);
    let folder = f.at("ArcanumModern/docs");
    let allow = |mode| fs::set_permissions(&folder, fs::Permissions::from_mode(mode)).unwrap();
    allow(0);
    if fs::read_dir(&folder).is_ok() {
        println!("skipped: this user or drive ignores permissions");
        return;
    }
    let kept = f.roll_back();
    allow(0o755);
    assert_eq!(kept, [format!("{NESTED}: it cannot be read")]);
    assert_eq!(fs::read(f.at(NESTED)).unwrap(), NESTED.as_bytes());
    assert!(!f.at(DIR).exists() && !f.at(EXTRA).exists());
    f.install().unwrap();
    f.complete();
}

#[test] // [14] [15] [17]
fn refusals_leave_the_folder_alone() {
    type Prepare<'a> = &'a dyn Fn(&Fixture);
    let cases: [(&str, Prepare, &str); 17] = [
        ("R1 replaces", &|_| ONLY_REPLACES.set(true), UNSAFE_DRIVE),
        (
            "R1 ignores names",
            &|_| IGNORES_NAMES.set(true),
            UNSAFE_DRIVE,
        ),
        (
            "R1 volumes",
            &|f| {
                fs::create_dir(f.at("ArcanumModern")).unwrap();
                DIFFERENT_VOLUME.set(Some(f.at("ArcanumModern")));
            },
            UNSAFE_DRIVE,
        ),
        ("R2", &|f| put(&f.root, EXTRA, b"unowned"), EXTRA),
        ("R3 unknown", &|f| put(&f.root, MANIFEST, b"other"), PRESENT),
        (
            "R3 changed",
            &|f| {
                f.install().unwrap();
                fs::write(f.at(EXTRA), b"edited").unwrap();
            },
            PRESENT,
        ),
        (
            "R4 directory",
            &|f| fs::create_dir(f.at(TRANSACTION_DIR)).unwrap(),
            "An update did not finish",
        ),
        (
            "R4 journal",
            &|f| put(&f.root, PENDING, b"update"),
            "An update did not finish",
        ),
        (
            "R5 no owner",
            &|f| put(&f.root, &format!("{DIR}/x"), b"x"),
            "unrecognized",
        ),
        (
            "R5 other owner",
            &|f| {
                f.cut("after-move", 2);
                fs::write(f.at(DIR).join("owner"), b"somebody").unwrap();
            },
            "unrecognized",
        ),
        ("R5 file", &|f| put(&f.root, DIR, b"x"), "invalid directory"),
        (
            "R6",
            &|f| {
                f.cut("after-move", 2);
                fs::write(f.at(DIR).join("journal.json"), b"{").unwrap();
            },
            "cannot be continued automatically",
        ),
        (
            "R7",
            &|f| fs::remove_file(f.at("Arcanum1.dat")).unwrap(),
            "missing original",
        ),
        (
            "no index",
            &|f| fs::remove_file(f.source.join(crate::source::INDEX)).unwrap(),
            "incomplete installer",
        ),
        (
            "other index",
            &|f| f.pin("v2.7.2"),
            "incompatible update index",
        ),
        (
            "manifest",
            &|f| {
                let path = f.source.join(MANIFEST);
                let mut raw = fs::read(&path).unwrap();
                raw.push(b'\n');
                fs::write(path, raw).unwrap();
            },
            "manifest checksum mismatch",
        ),
        (
            "payload",
            &|f| fs::write(f.source.join(PLAY), b"damaged").unwrap(),
            "payload checksum mismatch",
        ),
    ];
    for (what, prepare, message) in cases {
        let f = Fixture::new();
        prepare(&f);
        let before = snapshot(&f.root);
        let result = f.install();
        ONLY_REPLACES.set(false);
        IGNORES_NAMES.set(false);
        DIFFERENT_VOLUME.set(None);
        let error = format!("{:#}", result.expect_err(what));
        assert!(error.contains(message), "{what}: {error}");
        assert_eq!(snapshot(&f.root), before, "{what}");
    }
    let f = Fixture::new();
    f.install().unwrap();
    let before = PACKAGE.map(|name| file_proof(&f.at(name)).unwrap());
    f.install().unwrap();
    assert_eq!(before, PACKAGE.map(|name| file_proof(&f.at(name)).unwrap()));
    f.complete();
}

#[cfg(unix)]
#[test] // [14] R8
fn links_and_special_files_are_refused() {
    use std::os::unix::{ffi::OsStrExt, fs::symlink};
    for mode in ["folder", "file", "dangling", "special", "staging"] {
        let f = Fixture::new();
        match mode {
            "folder" => symlink(&f.source, f.at("ArcanumModern")).unwrap(),
            "file" => symlink(f.source.join(PLAY), f.at(PLAY)).unwrap(),
            "dangling" => symlink("nowhere", f.at(PLAY)).unwrap(),
            "staging" => symlink(&f.source, f.at(DIR)).unwrap(),
            _ => {
                let path = std::ffi::CString::new(f.at(PLAY).as_os_str().as_bytes()).unwrap();
                // SAFETY: the path is NUL-terminated.
                assert_eq!(unsafe { libc::mkfifo(path.as_ptr(), 0o600) }, 0);
            }
        }
        let before = (snapshot(&f.root), snapshot(&f.source));
        assert!(f.install().is_err(), "{mode}");
        assert_eq!((snapshot(&f.root), snapshot(&f.source)), before, "{mode}");
    }
}

#[cfg(unix)]
#[test]
fn rollback_does_not_follow_a_link_to_our_own_files() {
    let f = Fixture::new();
    f.cut("after-move", 2);
    let elsewhere = f.root.parent().unwrap().join("elsewhere");
    fs::rename(f.at("ArcanumModern"), &elsewhere).unwrap();
    std::os::unix::fs::symlink(&elsewhere, f.at("ArcanumModern")).unwrap();
    fs::create_dir(elsewhere.join("empty")).unwrap();
    let before = snapshot(&elsewhere);
    let kept = f.roll_back();
    assert!(kept.iter().any(|k| k.starts_with(EXTRA)), "{kept:?}");
    assert_eq!(snapshot(&elsewhere), before);
    f.original();
    // One of our folders is empty behind the link, and stays all the same.
    let f = Fixture::new();
    f.cut("after-move", 2);
    let elsewhere = f.root.parent().unwrap().join("elsewhere");
    fs::remove_file(f.at(NESTED)).unwrap();
    fs::rename(f.at("ArcanumModern"), &elsewhere).unwrap();
    std::os::unix::fs::symlink(&elsewhere, f.at("ArcanumModern")).unwrap();
    f.roll_back();
    assert!(elsewhere.join("docs").is_dir());
}

/// A copy of this program that stands for a game until it is dropped. macOS
/// does not start a copy of a program of its own.
struct StandIn(std::process::Child);

impl StandIn {
    fn start(path: &Path, role: &str) -> StandIn {
        let mut command = std::process::Command::new(path);
        command
            .args([
                "--exact",
                "install::first_install::tests::stands_for_a_game",
            ])
            .env("FIRST_INSTALL_STANDS_FOR", role)
            .stdout(std::process::Stdio::null());
        // A child of another test may still hold the copy open for writing.
        for _ in 0..500 {
            match command.spawn() {
                Err(e) if e.kind() == io::ErrorKind::ExecutableFileBusy => pause(),
                child => return StandIn(child.unwrap()),
            }
        }
        panic!("cannot start {}", path.display());
    }

    fn alive(&mut self) -> bool {
        self.0.try_wait().unwrap().is_none()
    }
}

impl Drop for StandIn {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

fn pause() {
    std::thread::sleep(Duration::from_millis(10));
}

fn wait_until(what: &str, done: impl Fn() -> bool) {
    let started = Instant::now();
    while !done() {
        assert!(started.elapsed().as_secs() < 20, "{what}");
        pause();
    }
}

fn copy_program(to: &Path) {
    fs::create_dir_all(to.parent().unwrap()).unwrap();
    fs::copy(std::env::current_exe().unwrap(), to).unwrap();
}

#[test]
fn stands_for_a_game() {
    match std::env::var("FIRST_INSTALL_STANDS_FOR").as_deref() {
        Ok("renaissance") => std::thread::sleep(Duration::from_secs(60)),
        // Holds its files open and saves, as the original game does.
        Ok("original") => {
            let program = std::env::current_exe().unwrap();
            let root = program.parent().unwrap();
            let _open = (hold_open(&program), hold_open(&root.join("Arcanum1.dat")));
            for i in 0..6000 {
                fs::write(root.join(STAND_IN_SAVE), format!("save {i}")).unwrap();
                pause();
            }
        }
        _ => (),
    }
}

/// On Windows nobody else can open the file until it is closed. The other
/// systems have no such rule.
fn hold_open(path: &Path) -> File {
    let mut options = fs::OpenOptions::new();
    options.read(true);
    #[cfg(windows)]
    std::os::windows::fs::OpenOptionsExt::share_mode(&mut options, 0);
    // A virus scanner may still have the new copy open.
    for _ in 0..500 {
        if let Ok(file) = options.open(path) {
            return file;
        }
        pause();
    }
    options.open(path).unwrap()
}

/// The stand-in has its files open, and on Windows for itself alone.
fn assert_held(f: &Fixture) {
    for name in ["Arcanum.exe", "Arcanum1.dat"] {
        let result = File::open(f.at(name));
        if cfg!(windows) {
            const ERROR_SHARING_VIOLATION: i32 = 32;
            let code = result.expect_err(name).raw_os_error();
            assert_eq!(code, Some(ERROR_SHARING_VIOLATION), "{name}");
        } else {
            result.unwrap();
        }
    }
}

const STAND_IN_SAVE: &str = "SAVE/stand-in.gsi";

#[test]
fn only_the_game_of_this_folder_is_running() {
    // Other letters than ASCII, as in the name of a real folder.
    let f = Fixture::new();
    let base = f.root.parent().unwrap();
    let (one, two) = (base.join("Игра один"), base.join("two"));
    for root in [&one, &two] {
        copy_program(&root.join(GAME));
        assert_eq!(game_status(root), GameStatus::NotRunning);
    }
    let mut game = StandIn::start(&one.join(GAME), "renaissance");
    wait_until("running", || game_status(&one) == GameStatus::Running);
    assert_eq!(game_status(&two), GameStatus::NotRunning);
    #[cfg(unix)]
    {
        let link = base.join("link");
        std::os::unix::fs::symlink(&one, &link).unwrap();
        assert_eq!(game_status(&link), GameStatus::Running);
        assert!(game.alive());
        drop(game);
        wait_until("ended", || game_status(&one) == GameStatus::NotRunning);
        // Started through the link.
        game = StandIn::start(&link.join(GAME), "renaissance");
        wait_until("running", || game_status(&one) == GameStatus::Running);
        assert_eq!(game_status(&two), GameStatus::NotRunning);
    }
    assert!(game.alive());
    drop(game);
    wait_until("ended", || game_status(&one) == GameStatus::NotRunning);
}

#[test]
fn running_game_is_refused_before_staging() {
    let f = Fixture::new();
    copy_program(&f.at(GAME));
    let old = age(&f.root);
    let mut game = StandIn::start(&f.at(GAME), "renaissance");
    wait_until("running", || game_status(&f.root) == GameStatus::Running);
    let before = snapshot(&f.root);
    STATUS.set(game_status);
    let result = install(&f.root, &f.source, &|label| panic!("reached {label}"));
    STATUS.set(|_| GameStatus::NotRunning);
    assert!(game.alive());
    assert_eq!(result.unwrap_err().to_string(), RUNNING);
    assert_eq!(snapshot(&f.root), before);
    assert_eq!(times(&f.root), old);
}

#[test]
fn each_refusal_has_its_own_text() {
    let refused = |f: &Fixture| {
        let (before, old) = (snapshot(&f.root), age(&f.root));
        let result = install(&f.root, &f.source, &|label| panic!("reached {label}"));
        assert_eq!(snapshot(&f.root), before);
        assert_eq!(times(&f.root), old);
        result.unwrap_err().to_string()
    };
    let f = Fixture::new();
    STATUS.set(|_| GameStatus::Running);
    assert_eq!(refused(&f), "Close Arcanum Renaissance first.");
    STATUS.set(|_| GameStatus::CannotTell);
    assert_eq!(
        refused(&f),
        "Cannot check whether Arcanum Renaissance is running. Nothing was changed."
    );
    // The folder is wrong whatever runs.
    fs::remove_file(f.at("Arcanum1.dat")).unwrap();
    assert_eq!(refused(&f), "missing original arcanum1.dat");
    STATUS.set(|_| GameStatus::NotRunning);
}

#[test]
fn second_check_refuses_right_before_the_first_move() {
    for (status, text) in [
        (GameStatus::Running, RUNNING),
        (GameStatus::CannotTell, CANNOT_TELL),
    ] {
        let f = Fixture::new();
        // One file of the package is there already, and is not ours.
        put(&f.root, EXTRA, EXTRA.as_bytes());
        let (before, old) = (snapshot(&f.root), age(&f.root));
        let result = install(&f.root, &f.source, &|label| match label {
            "before-move" => STATUS.set(match status {
                GameStatus::Running => |_| GameStatus::Running,
                _ => |_| GameStatus::CannotTell,
            }),
            "after-move" => panic!("moved a file"),
            _ => (),
        });
        STATUS.set(|_| GameStatus::NotRunning);
        assert_eq!(result.unwrap_err().to_string(), text);
        assert_eq!(snapshot(&f.root), before);
        assert_eq!(times(&f.root), old);
        f.install().unwrap();
        f.complete();
    }
}

#[test]
fn original_game_may_run_and_keeps_its_files() {
    let f = Fixture::new();
    copy_program(&f.at("Arcanum.exe"));
    let mut before = snapshot(&f.root);
    let old = age(&f.root);
    let mut game = StandIn::start(&f.at("Arcanum.exe"), "original");
    let save = || fs::read(f.at(STAND_IN_SAVE)).unwrap_or_default();
    wait_until("first save", || !save().is_empty());
    assert_held(&f);
    STATUS.set(game_status);
    let result = install(&f.root, &f.source, &|label| {
        if label == "before-move" {
            // It goes on saving between the moves.
            let last = save();
            wait_until("next save", || !save().is_empty() && save() != last);
        }
    });
    STATUS.set(|_| GameStatus::NotRunning);
    result.unwrap();
    assert!(game.alive());
    assert_held(&f);
    drop(game);
    for (name, time) in old {
        assert_eq!(modified(&f.root.join(&name)), time, "{}", name.display());
    }
    // Only the package and the save of the game itself are new.
    let mut after = snapshot(&f.root);
    assert!(after.remove(Path::new(STAND_IN_SAVE)).is_some());
    for name in PACKAGE {
        let data = fs::read(f.source.join(name)).unwrap();
        assert_eq!(after.get(Path::new(name)), Some(&data), "{name}");
        for folder in parents(name) {
            before.entry(folder.into()).or_default();
        }
        before.insert(name.into(), data);
    }
    assert!(after == before);
}

#[test] // [13] for the updater of this version
fn update_recovery_ignores_first_install() {
    for label in CUTS {
        let f = Fixture::new();
        f.cut(label, 0);
        let before = snapshot(&f.root);
        recover_install(&f.root).unwrap();
        assert_eq!(snapshot(&f.root), before);
    }
}

#[test] // [18]
fn existing_empty_folder_stays() {
    let f = Fixture::new();
    fs::create_dir(f.at("ArcanumModern")).unwrap();
    f.cut("after-move", 1);
    let folders = f.journal().folders;
    assert!(folders.contains(&"ArcanumModern/docs".into()));
    assert!(!folders.contains(&"ArcanumModern".into()));
    assert!(f.roll_back().is_empty());
    assert!(f.at("ArcanumModern").is_dir());
    assert!(!f.at("ArcanumModern/docs").exists());
    f.install().unwrap();
    f.complete();
}

#[test]
fn folder_with_a_file_of_the_player_stays() {
    let f = Fixture::new();
    f.cut("after-move", 1);
    put(&f.root, "ArcanumModern/docs/mine.txt", b"mine");
    assert!(f.roll_back().is_empty());
    let mine: (&str, &[u8]) = ("ArcanumModern/docs/mine.txt", b"mine");
    assert_eq!(fs::read(f.at(mine.0)).unwrap(), mine.1);
    f.install().unwrap();
    f.complete_with(&[mine]);
}

#[test] // [19]
fn files_made_after_the_wait_differ_from_every_staged_one() {
    let f = Fixture::new();
    let checked = Cell::new(false);
    install(&f.root, &f.source, &|label| {
        if label != "waited" {
            return;
        }
        let j = f.journal();
        let staged = |name: &str| f.at(DIR).join("payload").join(name);
        let newest = PACKAGE.iter().map(|n| modified(&staged(n))).max().unwrap();
        for i in 0..50 {
            let path = f.at(&format!("new-{i}"));
            fs::write(&path, EXTRA).unwrap();
            assert!(modified(&path) > newest);
            let proof = file_proof(&path).unwrap().unwrap();
            assert!(j.files.iter().all(|file| file.proof != proof));
            fs::remove_file(path).unwrap();
        }
        checked.set(true);
    })
    .unwrap();
    assert!(checked.get());
    f.complete();
    // The number of a deleted file is often given to the next one.
    for _ in 0..20 {
        let f = Fixture::new();
        f.cut("after-move", 0);
        fs::remove_file(f.at(EXTRA)).unwrap();
        fs::write(f.at(EXTRA), EXTRA).unwrap();
        assert_eq!(f.roll_back().len(), 1);
        assert_eq!(fs::read(f.at(EXTRA)).unwrap(), EXTRA.as_bytes());
    }
}

#[test] // [19]: a staged file from the future stands for a clock that stops
fn wait_is_bounded() {
    let f = Fixture::new();
    let before = snapshot(&f.root);
    let started = Cell::new(None);
    let error = install(&f.root, &f.source, &|label| {
        assert_ne!(label, "before-move");
        if label == "journal" {
            let path = f.at(DIR).join("payload").join(EXTRA);
            let file = fs::OpenOptions::new().write(true).open(path).unwrap();
            let later = SystemTime::now() + Duration::from_secs(3600);
            file.set_modified(later).unwrap();
            started.set(Some(Instant::now()));
        }
    })
    .unwrap_err();
    let waited = started.get().unwrap().elapsed();
    assert!(error.to_string().contains(UNSAFE_DRIVE), "{error}");
    assert!(waited >= LONGEST_WAIT, "{waited:?}");
    assert!(waited < LONGEST_WAIT + Duration::from_secs(5), "{waited:?}");
    assert_eq!(snapshot(&f.root), before);
}

#[test] // [20], R6
fn malformed_journal_is_refused_without_a_change() {
    type Damage<'a> = &'a dyn Fn(&mut serde_json::Value);
    let json = |v: &str| serde_json::json!(v);
    let cases: [(&str, Damage); 17] = [
        ("format", &|j| j["Format"] = serde_json::json!(2)),
        ("kind", &|j| j["Kind"] = json("update")),
        ("unknown member", &|j| j["Unknown"] = json("")),
        ("no digest", &|j| {
            drop(j["Files"][0].as_object_mut().unwrap().remove("Sha256"))
        }),
        ("no digest, kept file", &|j| {
            drop(j["Files"][1].as_object_mut().unwrap().remove("Sha256"))
        }),
        ("no digest, manifest", &|j| {
            drop(j["Files"][5].as_object_mut().unwrap().remove("Sha256"))
        }),
        ("empty digest", &|j| j["Files"][0]["Sha256"] = json("")),
        ("short digest", &|j| j["Files"][0]["Sha256"] = json("ab")),
        ("capital digest", &|j| {
            j["Files"][0]["Sha256"] = json(&"A".repeat(64))
        }),
        ("no proof", &|j| {
            drop(j["Files"][0].as_object_mut().unwrap().remove("Proof"))
        }),
        ("invalid proof", &|j| j["Files"][0]["Proof"] = json(":")),
        ("duplicate proof", &|j| {
            j["Files"][2]["Proof"] = j["Files"][0]["Proof"].clone()
        }),
        ("duplicate name", &|j| {
            j["Files"][1]["Name"] = json(&EXTRA.to_uppercase())
        }),
        ("protected name", &|j| {
            j["Files"][0]["Name"] = json("modern-ui/settings.ini")
        }),
        ("outside name", &|j| {
            j["Files"][0]["Name"] = json("../Arcanum1.dat")
        }),
        ("foreign folder", &|j| {
            j["Folders"] = serde_json::json!(["SAVE"])
        }),
        ("order", &|j| j["Files"].as_array_mut().unwrap().swap(0, 5)),
    ];
    for (what, damage) in cases {
        let f = Fixture::new();
        put(&f.root, NESTED, NESTED.as_bytes());
        f.cut("after-move", 2);
        let path = f.at(DIR).join("journal.json");
        let mut j = serde_json::from_slice(&fs::read(&path).unwrap()).unwrap();
        damage(&mut j);
        fs::write(&path, serde_json::to_vec(&j).unwrap()).unwrap();
        let before = snapshot(&f.root);
        for result in [f.install(), launcher_check(&f.root)] {
            let error = result.expect_err(what).to_string();
            assert!(
                error.contains("cannot be continued automatically"),
                "{what}: {error}"
            );
            assert_eq!(snapshot(&f.root), before, "{what}");
        }
    }
}

#[test]
fn journal_has_the_agreed_form() {
    let f = Fixture::new();
    put(&f.root, NESTED, NESTED.as_bytes());
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        for name in [GAME, LAUNCHER] {
            let program = fs::Permissions::from_mode(0o700);
            fs::set_permissions(f.source.join(name), program).unwrap();
        }
    }
    f.cut("journal", 0);
    let raw = fs::read(f.at(DIR).join("journal.json")).unwrap();
    let j: serde_json::Value = serde_json::from_slice(&raw).unwrap();
    assert_eq!(j["Format"], 1);
    assert_eq!(j["Kind"], "first-install");
    assert_eq!(j["Version"], "2.7.1");
    for (file, name) in j["Files"].as_array().unwrap().iter().zip(PACKAGE) {
        assert_eq!(file["Name"], name);
        assert_eq!(file["Sha256"], file_hash(&f.source.join(name)).unwrap());
        assert_eq!(file["Proof"] == "", name == NESTED);
        assert_eq!(file.as_object().unwrap().len(), 3);
    }
    assert_eq!(j["Files"].as_array().unwrap().len(), PACKAGE.len());
    f.install().unwrap();
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let mode = |name| f.at(name).metadata().unwrap().permissions().mode() & 0o777;
        assert_eq!(mode(MANIFEST), 0o644);
        assert_eq!(mode(EXTRA), 0o644);
        assert_eq!((mode(GAME), mode(LAUNCHER)), (0o755, 0o755));
    }
}

#[test] // [16] [22]
fn first_install_volume_probe() {
    // CI mounts a new volume and leads the temporary files to it. That may
    // refuse; the drives of all other tests must not.
    let f = Fixture::new();
    let before = snapshot(&f.root);
    let drive = std::env::var_os("FIRST_INSTALL_TEST_VOLUME");
    match f.install() {
        Ok(()) => f.complete(),
        Err(e) if drive.is_some() => {
            println!("refused: {e:#}");
            assert!(format!("{e:#}").contains(UNSAFE_DRIVE), "{e:#}");
            assert_eq!(snapshot(&f.root), before);
            return;
        }
        Err(e) => panic!("{e:#}"),
    }
    let f = Fixture::new();
    f.cut("after-move", 2);
    fs::write(f.at(EXTRA), other_bytes(EXTRA)).unwrap();
    let kept = f.roll_back();
    println!("installed; kept after a cut: {kept:?}");
    assert_eq!(fs::read(f.at(EXTRA)).unwrap(), other_bytes(EXTRA));
    f.original();
}

#[test] // [13]: for tests/test_first_install_legacy.py
fn export_first_install_legacy_fixtures() -> Result<()> {
    let Some(output) = std::env::var_os("FIRST_INSTALL_LEGACY_FIXTURES") else {
        return Ok(());
    };
    fn copy_tree(from: &Path, to: &Path) -> Result<()> {
        fs::create_dir(to)?;
        for entry in fs::read_dir(from)? {
            let entry = entry?;
            let dest = to.join(entry.file_name());
            if entry.path().is_dir() {
                copy_tree(&entry.path(), &dest)?;
            } else {
                fs::copy(entry.path(), dest)?;
            }
        }
        Ok(())
    }
    for label in CUTS {
        let f = Fixture::new();
        f.cut(label, 0);
        copy_tree(&f.root, &Path::new(&output).join(label))?;
    }
    Ok(())
}
