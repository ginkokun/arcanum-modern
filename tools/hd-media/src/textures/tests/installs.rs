//! The way of a set into the store and the switch of the game to it.
use super::*;
use crate::store::STOP_AFTER;
use std::panic::{catch_unwind, AssertUnwindSafe};

const INSTALL: &[&str] = &["--preset", "textures"];
type Tree = BTreeMap<String, Vec<u8>>;

fn tree(root: &Path) -> Tree {
    fn walk(root: &Path, at: &Path, found: &mut Tree) {
        for path in fs::read_dir(at).unwrap().map(|e| e.unwrap().path()) {
            // macOS keeps attributes in "._" files on FAT and exFAT.
            if path.file_name().unwrap().to_string_lossy().starts_with("._") {
                continue;
            }
            if path.is_dir() {
                walk(root, &path, found);
            } else {
                let name = path.strip_prefix(root).unwrap().to_str().unwrap().replace('\\', "/");
                found.insert(name, fs::read(&path).unwrap());
            }
        }
    }
    let mut found = Tree::new();
    if root.exists() {
        walk(root, root, &mut found);
    }
    found
}

fn world() -> (Fixture, World, Trust) {
    let f = builder_fixture();
    let w = fixture_world(&f);
    let trust = w.trust(&["/texture"], false);
    (f, w, trust)
}

impl World {
    fn hd(&self) -> PathBuf {
        self.game.join("modern-ui/hd-store")
    }
    fn active(&self) -> Vec<String> {
        fs::read(self.hd().join("active")).map_or(vec![], |data| serde_json::from_slice(&data).unwrap())
    }
    fn there(&self, id: &str) -> bool {
        self.hd().join("parts").join(id).exists()
    }
    /// The parts asked for since the last call, in order.
    fn asked(&self) -> Vec<String> {
        let lines = std::mem::take(&mut *self.requests.lock().unwrap());
        lines.iter().filter_map(|l| l[0].split(' ').nth(1)?.split("/parts/").nth(1))
            .filter(|name| !name.ends_with(".json")).map(String::from).collect()
    }
    /// A newer offer with these parts of the fixture, by position.
    fn offer(&self, f: &Fixture, revision: u64, parts: &[(usize, bool)], note: &str) -> String {
        let old: Value = serde_json::from_slice(&f.set).unwrap();
        let mut set = old.clone();
        set["note"] = json!(note);
        let ids: Vec<_> = parts.iter().map(|(n, _)| old["parts"][*n]["id"].clone()).collect();
        set["parts"] = parts.iter().map(|(n, starter)| {
            let mut part = old["parts"][*n].clone();
            part["starter"] = json!(starter);
            part
        }).collect();
        set["arts"] = old["arts"].as_array().unwrap().iter().filter(|a| ids.contains(&a["part"])).cloned().collect();
        let set = serde_json::to_vec(&set).unwrap();
        let mut list = f.list.clone();
        list.files.retain(|i| i.name == "set.json" || ids.contains(&json!(i.name)));
        serve_set(self, &set, list);
        let mut doc = self.doc();
        doc["revision"] = json!(revision);
        self.put("/texture", &sign(&doc, TEXTURE_PURPOSE));
        hash(&set)
    }
}

/// What the pointer names can be opened: the set by its hash, and its starters.
fn sound(w: &World) {
    if let Some(sha) = w.active().first() {
        let set = fs::read(w.hd().join(sha).join("set.json")).unwrap();
        assert_eq!(hash(&set), *sha);
        let set: Value = serde_json::from_slice(&set).unwrap();
        for part in set["parts"].as_array().unwrap().iter().filter(|p| p["starter"] == true) {
            assert!(w.there(part["id"].as_str().unwrap()));
        }
    }
}

#[test]
fn an_install_ends_with_the_whole_active_set() {
    let (f, w, trust) = world();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let sha = hash(&f.set);
    assert_eq!(fs::read_to_string(w.hd().join("active")).unwrap(), format!("[\"{sha}\"]\n"));
    let files = tree(&w.hd());
    assert_eq!(files[&format!("{sha}/set.json")], f.set);
    // The pointer, the set, and the files of the three parts.
    assert_eq!(files.len(), 2 + 2 + 33 + 2);
    let left: Vec<_> = tree(&w.state()).into_keys().collect();
    assert_eq!(left, ["catalogue", "lock", "manifest.json", "owned", "partials", "set.json", "wanted"]);
    let report = status_json(&w, &trust, false, 0);
    assert_eq!((&report["active"], &report["installed"], &report["usable"]), (&json!(sha), &json!(3), &json!(true)));
    assert_eq!((&report["received"], &report["missing"]), (&json!(f.starter + f.rest), &json!(0)));

    // Again: nothing is asked for and nothing in the store changes.
    w.asked();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    assert_eq!((w.asked(), tree(&w.hd())), (vec![], files));
}

#[test]
fn the_game_switches_when_the_beginning_is_there() {
    let (f, w, trust) = world();
    // The rest cannot be had.
    w.replies.lock().unwrap().remove(&format!("/v1/packs/{RELEASE}/parts/{}", f.list.files[1].name));
    assert_eq!(w.exec("install", INSTALL, &trust), UNAVAILABLE);
    assert_eq!(w.active(), [hash(&f.set)]);
    assert!(w.there(&f.list.files[0].name) && w.there(&f.list.files[2].name) && !w.there(&f.list.files[1].name));
    assert_eq!(w.store().wanted(), ["textures"]);
    assert_eq!(status_json(&w, &trust, false, 0)["wanted"], true);
    // The next start goes on without being told what.
    w.put(&format!("/v1/packs/{RELEASE}/parts/{}", f.list.files[1].name), &f.transfers[1]);
    w.asked();
    assert_eq!(w.exec("install", &[], &trust), 0);
    assert_eq!(w.asked(), [f.list.files[1].name.clone()]);
    assert!(w.there(&f.list.files[1].name) && w.store().wanted().is_empty());

    // Without all of the beginning there is no switch.
    let (f, w, trust) = world();
    w.replies.lock().unwrap().remove(&format!("/v1/packs/{RELEASE}/parts/{}", f.list.files[2].name));
    assert_eq!(w.exec("install", INSTALL, &trust), UNAVAILABLE);
    assert!(w.active().is_empty() && w.there(&f.list.files[0].name) && !w.asked().contains(&f.list.files[1].name));
}

#[test]
fn an_update_asks_only_for_new_parts_and_a_rollback_for_nothing() {
    let (f, w, trust) = world();
    let first = w.offer(&f, 1, &[(0, true), (2, false)], "one");
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    assert_eq!(w.active(), [first.clone()]);
    w.asked();
    let second = w.offer(&f, 2, &[(0, true), (1, false)], "two");
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    assert_eq!(w.asked(), [f.list.files[1].name.clone()]);
    assert_eq!(w.active(), [second.clone(), first.clone()]);

    let requests = w.paths().len();
    *w.offline.lock().unwrap() = true;
    assert_eq!(w.exec("rollback", &[], &trust), 0);
    assert_eq!(w.active(), [first.clone(), second.clone()]);
    sound(&w);
    // A start does not go forward by itself.
    assert_eq!(w.exec("install", &[], &trust), 0);
    assert_eq!(w.active(), [first.clone(), second.clone()]);
    assert_eq!(w.exec("rollback", &[], &trust), 0);
    assert_eq!(w.active(), [second.clone(), first.clone()]);
    assert_eq!(w.paths().len(), requests);
    *w.offline.lock().unwrap() = false;

    // The project itself goes back with a newer catalogue.
    assert_eq!(w.offer(&f, 3, &[(0, true), (2, false)], "one"), first);
    w.asked();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    assert_eq!((w.active(), w.asked()), (vec![first, second], vec![]));
}

#[test]
fn a_rollback_that_cannot_work_changes_nothing() {
    let (f, w, trust) = world();
    assert_eq!(w.exec("rollback", &[], &trust), crate::FAILED);
    let first = w.offer(&f, 1, &[(0, true)], "one");
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    assert_eq!(w.exec("rollback", &[], &trust), crate::FAILED);
    w.offer(&f, 2, &[(1, true)], "two");
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let refused = |case: &str| {
        let before = tree(&w.hd());
        assert_eq!(w.exec("rollback", &[], &trust), crate::FAILED, "{case}");
        assert_eq!(tree(&w.hd()), before, "{case}");
    };
    let (part, aside) = (w.hd().join("parts").join(&f.list.files[0].name), w.game.join("aside"));
    fs::rename(&part, &aside).unwrap();
    refused("a starter is gone");
    fs::rename(&aside, &part).unwrap();
    let index = w.hd().join(&first).join("set.json");
    let good = fs::read(&index).unwrap();
    fs::write(&index, [&good[..], b" "].concat()).unwrap();
    refused("another index");
    fs::write(&index, &good).unwrap();
    fs::write(w.hd().join(&first).join("manifest.json"), b"{}").unwrap();
    refused("the game refuses two kinds");
    fs::remove_file(w.hd().join(&first).join("manifest.json")).unwrap();
    assert_eq!(w.exec("rollback", &[], &trust), 0);
}

#[test]
fn a_complete_set_stays_until_all_of_the_new_one_is_there() {
    let (f, w, trust) = world();
    let first = w.offer(&f, 1, &[(0, true), (1, false)], "one");
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let second = w.offer(&f, 2, &[(0, true), (2, false)], "two");
    let missing = format!("/v1/packs/{RELEASE}/parts/{}", f.list.files[2].name);
    w.replies.lock().unwrap().remove(&missing);
    assert_eq!(w.exec("install", INSTALL, &trust), UNAVAILABLE);
    assert_eq!(w.active(), [first.clone()]);
    // One that has holes itself is left as soon as the new beginning is there.
    fs::remove_dir_all(w.hd().join("parts").join(&f.list.files[1].name)).unwrap();
    assert_eq!(w.exec("install", &[], &trust), UNAVAILABLE);
    assert_eq!(w.active(), [second.clone(), first.clone()]);
    w.put(&missing, &f.transfers[2]);
    assert_eq!(w.exec("install", &[], &trust), 0);
    assert_eq!(w.active(), [second, first]);
}

#[test]
fn a_part_of_the_beginning_that_vanished_comes_back() {
    let (f, w, trust) = world();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let before = tree(&w.hd());
    fs::remove_dir_all(w.hd().join("parts").join(&f.list.files[2].name)).unwrap();
    w.asked();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    assert_eq!((w.asked(), tree(&w.hd())), (vec![f.list.files[2].name.clone()], before));
}

/// Serves other bytes for a part, correctly listed and signed.
fn publish_wrong(w: &World, f: &Fixture, n: usize, data: &[u8]) {
    let mut list = f.list.clone();
    (list.files[n].bytes, list.files[n].sha256) = (data.len() as u64, hash(data));
    w.put(&format!("/v1/packs/{RELEASE}/parts/{}", list.files[n].name), data);
    serve_set(w, &f.set, list);
}

#[test]
fn a_part_published_with_an_error_is_downloaded_once() {
    let mut wrong = builder_fixture().transfers;
    wrong.iter_mut().for_each(|data| *data.last_mut().unwrap() ^= 1);
    // In the beginning it prevents the switch.
    let (f, w, trust) = world();
    publish_wrong(&w, &f, 0, &wrong[0]);
    assert_eq!(w.exec("install", INSTALL, &trust), crate::FAILED);
    assert!(w.active().is_empty() && !w.there(&f.list.files[0].name) && !w.there(&f.list.files[1].name));
    w.asked();
    assert_eq!(w.exec("install", &[], &trust), crate::FAILED);
    assert_eq!(w.asked(), Vec::<String>::new());
    // Later it is one place without HD.
    let (f, w, trust) = world();
    publish_wrong(&w, &f, 1, &wrong[1]);
    assert_eq!(w.exec("install", INSTALL, &trust), crate::FAILED);
    assert_eq!(w.active(), [hash(&f.set)]);
    sound(&w);
    assert!(!w.there(&f.list.files[1].name));
    // The corrected release needs that part only, and the wrong file goes.
    serve_set(&w, &f.set, f.list.clone());
    let mut doc = w.doc();
    doc["revision"] = json!(2);
    w.put("/texture", &sign(&doc, TEXTURE_PURPOSE));
    w.put(&format!("/v1/packs/{RELEASE}/parts/{}", f.list.files[1].name), &f.transfers[1]);
    w.asked();
    assert_eq!(w.exec("install", &[], &trust), 0);
    assert_eq!(w.asked(), [f.list.files[1].name.clone()]);
    assert!(!w.state().join(hash(&wrong[1])).exists());
}

#[test]
fn a_newer_form_of_parts_is_not_damage() {
    let (f, w, trust) = world();
    publish_wrong(&w, &f, 0, &[b"ARCPART2", &f.transfers[0][8..]].concat());
    assert_eq!(w.exec("install", INSTALL, &trust), crate::FAILED);
    assert!(w.active().is_empty() && tree(&w.hd()).is_empty());
    // Of another size it is not even downloaded.
    let (f, w, trust) = world();
    publish_wrong(&w, &f, 0, &[b"ARCPART2more", &f.transfers[0][8..]].concat());
    assert_eq!(w.exec("install", INSTALL, &trust), UNAVAILABLE);
    assert!(w.asked().is_empty() && w.store().wanted().is_empty());
}

#[test]
fn little_space_first_refuses_and_later_pauses() {
    let (f, w, trust) = world();
    let args = Args::parse(["install", "--game", w.game.to_str().unwrap(), "--component", "textures", "--preset", "textures"]
        .into_iter().map(String::from)).unwrap().unwrap();
    let with = |free: u64| {
        let mut store = w.store();
        store.assume_free = Some(free);
        run(&args, &store, &trust).map_err(|e| match e.downcast_ref() {
            Some(Stop::NoSpace { missing }) => *missing,
            _ => panic!("{e:#}"),
        })
    };
    // Two parts of 610 bytes in 2 files, the larger transfer, and the margin.
    let transfer = f.transfers[0].len().max(f.transfers[2].len()) as u64;
    let first = 2 * (610 + 2 * 4096) + transfer + (64 << 20);
    assert_eq!(with(first - 1), Err(1));
    assert!(w.asked().is_empty() && !w.hd().exists());
    // The beginning fits; the rest would take what the game needs to save.
    let rest = 11305 + 33 * 4096 + f.transfers[1].len() as u64 + (2 << 30);
    assert_eq!(with(first), Err(rest - first));
    assert_eq!(w.active(), [hash(&f.set)]);
    assert_eq!(w.asked(), [f.list.files[0].name.clone(), f.list.files[2].name.clone()]);
    assert_eq!(w.store().wanted(), ["textures"]);
    assert_eq!(with(rest - 1), Err(1));
    assert!(w.asked().is_empty());
    assert_eq!(with(rest), Ok(0));
    assert!(w.there(&f.list.files[1].name));
}

#[test]
fn a_set_for_another_game_is_not_downloaded() {
    let (f, w, trust) = world();
    let mut set: Value = serde_json::from_slice(&f.set).unwrap();
    set["engine"] = json!({"min": 2, "below": 3});
    serve_set(&w, &serde_json::to_vec(&set).unwrap(), f.list.clone());
    assert_eq!(status_json(&w, &trust, true, 1000)["usable"], false);
    assert_eq!(w.exec("install", INSTALL, &trust), UNAVAILABLE);
    assert!(w.asked().is_empty() && !w.hd().exists() && w.store().wanted().is_empty());
}

#[test]
fn what_others_put_in_the_store_stays() {
    // An older pack, as the pointer of a developer names it.
    let (f, w, trust) = world();
    let older = "e".repeat(64);
    fs::create_dir_all(w.hd().join(&older)).unwrap();
    fs::write(w.hd().join(&older).join("manifest.json"), b"{}").unwrap();
    fs::write(w.hd().join("active"), format!("[\"{older}\"]")).unwrap();
    fs::write(w.hd().join("mine"), b"mine").unwrap();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    assert_eq!(w.active(), [hash(&f.set), older.clone()]);
    let files = tree(&w.hd());
    assert_eq!((&files["mine"][..], &files[&format!("{older}/manifest.json")][..]), (&b"mine"[..], &b"{}"[..]));
    assert!(!w.store().owned().unwrap().contains(&older));
    // A folder in the place of the pointer, or of the set, is not ours to move.
    for place in ["active".to_owned(), hash(&f.set)] {
        let (_, w, trust) = world();
        fs::create_dir_all(w.hd().join(&place).join("kept")).unwrap();
        assert_ne!(w.exec("install", INSTALL, &trust), 0, "{place}");
        assert!(w.hd().join(&place).join("kept").exists() && (place == "active" || w.active().is_empty()), "{place}");
    }
}

#[cfg(unix)]
#[test]
fn linked_places_in_the_store_are_not_followed() {
    let sha = hash(&builder_fixture().set);
    for place in [String::new(), "active".into(), sha] {
        let (_, w, trust) = world();
        let elsewhere = w.game.with_file_name("elsewhere");
        fs::create_dir(&elsewhere).unwrap();
        fs::write(elsewhere.join("kept"), b"kept").unwrap();
        let link = w.hd().join(&place);
        fs::create_dir_all(link.parent().unwrap()).unwrap();
        let target = if place == "active" { elsewhere.join("kept") } else { elsewhere.clone() };
        std::os::unix::fs::symlink(target, w.game.join("modern-ui/hd-store").join(&place).components().collect::<PathBuf>()).unwrap();
        assert_ne!(w.exec("install", INSTALL, &trust), 0, "{place}");
        assert_eq!(tree(&elsewhere), Tree::from([("kept".into(), b"kept".to_vec())]), "{place}");
    }
}

#[test]
fn a_damaged_pointer_is_replaced() {
    for text in ["", "{}", "[]", "[1]", "[\"x\"]", "null"] {
        let (f, w, trust) = world();
        fs::create_dir_all(w.hd()).unwrap();
        fs::write(w.hd().join("active"), text).unwrap();
        assert_eq!(w.exec("install", INSTALL, &trust), 0, "{text}");
        assert_eq!(w.active(), [hash(&f.set)], "{text}");
    }
}

fn with_free(w: &World, trust: &Trust, free: u64) -> std::result::Result<u8, u64> {
    let args = Args::parse(["install", "--game", w.game.to_str().unwrap(), "--component", "textures", "--preset", "textures"]
        .into_iter().map(String::from)).unwrap().unwrap();
    let mut store = w.store();
    store.assume_free = Some(free);
    run(&args, &store, trust).map_err(|e| match e.downcast_ref() {
        Some(Stop::NoSpace { missing }) => *missing,
        _ => panic!("{e:#}"),
    })
}

#[test]
fn what_a_stop_left_does_not_use_up_the_space() {
    for step in 0..40 {
        let (_, w, trust) = world();
        STOP_AFTER.set(Some(step));
        let result = catch_unwind(AssertUnwindSafe(|| w.exec("install", INSTALL, &trust)));
        STOP_AFTER.set(None);
        assert!(result.is_err());
        // Too little for anything, so only the cleaning happens.
        let ready: Vec<_> = tree(&w.hd().join("parts")).into_keys().filter_map(|n| n.split('/').next().map(String::from)).collect();
        assert!(with_free(&w, &trust, 0).is_err(), "{step}");
        assert!(!w.state().join("unpacking").exists(), "{step}");
        for item in builder_fixture().list.files.iter().filter(|i| ready.contains(&i.name)) {
            assert!(!w.state().join(&item.sha256).exists(), "{step}");
        }
    }
    for command in ["cancel", "remove"] {
        let (_, w, trust) = world();
        fs::create_dir_all(w.state().join("unpacking/images")).unwrap();
        assert_eq!(w.exec(command, INSTALL, &trust), 0);
        assert!(!w.state().join("unpacking").exists(), "{command}");
        // Somebody's file there does not hold the agreement.
        fs::write(w.state().join("unpacking"), b"mine").unwrap();
        w.store().want(&["textures"]).unwrap();
        assert_eq!(w.exec(command, INSTALL, &trust), 0);
        assert!(w.store().wanted().is_empty() && w.state().join("unpacking").is_file());
    }
    // An ordinary start cleans, too, without asking for anything.
    let (_, w, trust) = world();
    fs::create_dir_all(w.state().join("unpacking/images")).unwrap();
    assert_eq!(w.exec("install", &[], &trust), 0);
    assert!(!w.state().join("unpacking").exists() && w.paths().is_empty());
}

#[test]
fn an_update_leaves_the_reserve_and_names_all_that_is_missing() {
    let (f, w, trust) = world();
    w.offer(&f, 1, &[(0, true)], "one");
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    w.offer(&f, 2, &[(1, false), (2, true)], "two");
    let all = 610 + 11305 + (2 + 33) * 4096 + f.transfers[1].len() as u64 + (2 << 30);
    let free = (2 << 30) - 1;
    w.asked();
    assert_eq!(with_free(&w, &trust, free), Err(all - free));
    assert!(w.asked().is_empty());
    assert_eq!(with_free(&w, &trust, all), Ok(0));
}

#[test]
fn sizes_that_do_not_agree_are_refused_before_a_download() {
    let (f, w, trust) = world();
    let mut set: Value = serde_json::from_slice(&f.set).unwrap();
    for part in set["parts"].as_array_mut().unwrap() {
        part["files"] = json!(u32::MAX);
        part["bytes"] = json!(u64::from(u32::MAX - 1) * (17 << 20));
    }
    serve_set(&w, &serde_json::to_vec(&set).unwrap(), f.list.clone());
    assert_eq!(status_json(&w, &trust, true, 1000)["usable"], false);
    assert_eq!(w.exec("install", INSTALL, &trust), UNAVAILABLE);
    assert!(w.asked().is_empty() && !w.hd().exists() && w.store().wanted().is_empty());
}

#[test]
fn a_part_published_with_an_error_does_not_hold_up_the_others() {
    let (f, w, trust) = world();
    let mut wrong = f.transfers[0].clone();
    *wrong.last_mut().unwrap() ^= 1;
    publish_wrong(&w, &f, 0, &wrong);
    assert_eq!(w.exec("install", INSTALL, &trust), crate::FAILED);
    assert!(w.active().is_empty() && w.there(&f.list.files[2].name) && !w.there(&f.list.files[1].name));
}

#[test]
fn a_rollback_gives_up_the_agreement_first_but_only_if_it_can_work() {
    let prepared = || {
        let (f, w, trust) = world();
        for (revision, part) in [(1, 0), (2, 2)] {
            w.offer(&f, revision, &[(part, true)], "");
            assert_eq!(w.exec("install", INSTALL, &trust), 0);
        }
        w.store().want(&["textures"]).unwrap();
        (w, trust)
    };
    let (w, trust) = prepared();
    let before = w.active();
    crate::store::FAIL_CHECK_FILE.set(Some((0, false)));
    assert_ne!(w.exec("rollback", &[], &trust), 0);
    crate::store::FAIL_CHECK_FILE.set(None);
    assert_eq!((w.active(), w.store().wanted()), (before.clone(), vec!["textures"]));
    // Never an agreement that would go forward again.
    for step in 0.. {
        let (w, trust) = prepared();
        STOP_AFTER.set(Some(step));
        let result = catch_unwind(AssertUnwindSafe(|| w.exec("rollback", &[], &trust)));
        STOP_AFTER.set(None);
        assert!(w.active() == before || w.store().wanted().is_empty(), "{step}");
        if result.is_ok() { break; }
    }
}

#[test]
fn a_rollback_to_a_set_for_another_game_is_refused() {
    let (f, w, trust) = world();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let mut set: Value = serde_json::from_slice(&f.set).unwrap();
    set["engine"] = json!({"min": 2, "below": 3});
    let set = serde_json::to_vec(&set).unwrap();
    fs::create_dir(w.hd().join(hash(&set))).unwrap();
    fs::write(w.hd().join(hash(&set)).join("set.json"), &set).unwrap();
    let pointer = format!("[\"{}\",\"{}\"]", hash(&f.set), hash(&set));
    fs::write(w.hd().join("active"), &pointer).unwrap();
    assert_eq!(w.exec("rollback", &[], &trust), crate::FAILED);
    assert_eq!(fs::read_to_string(w.hd().join("active")).unwrap(), pointer);
}

#[test]
fn a_rollback_to_an_older_pack_works() {
    let (f, w, trust) = world();
    let older = "e".repeat(64);
    fs::create_dir_all(w.hd().join(&older)).unwrap();
    let manifest = w.hd().join(&older).join("manifest.json");
    fs::write(&manifest, &f.transfers[0][8..8 + 522]).unwrap();
    fs::write(w.hd().join("active"), format!("[\"{older}\"]")).unwrap();
    // A complete one stays until all of the set is there.
    let rest = format!("/v1/packs/{RELEASE}/parts/{}", f.list.files[1].name);
    w.replies.lock().unwrap().remove(&rest);
    assert_eq!(w.exec("install", INSTALL, &trust), UNAVAILABLE);
    assert_eq!(w.active(), [older.clone()]);
    w.put(&rest, &f.transfers[1]);
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    assert!(status_json(&w, &trust, false, 0).get("wanted").is_none());
    assert_eq!(w.exec("rollback", &[], &trust), 0);
    assert_eq!(w.active(), [older.clone(), hash(&f.set)]);
    assert_eq!(w.exec("rollback", &[], &trust), 0);
    fs::write(&manifest, b"{}").unwrap();
    assert_eq!(w.exec("rollback", &[], &trust), crate::FAILED);
    assert_eq!(w.active(), [hash(&f.set), older]);
}

#[test]
fn a_set_with_holes_does_not_push_out_a_complete_one() {
    let (f, w, trust) = world();
    let first = w.offer(&f, 1, &[(0, true)], "one");
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let second = w.offer(&f, 2, &[(0, true), (1, false)], "two");
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    assert_eq!(w.active(), [second, first.clone()]);
    fs::remove_dir_all(w.hd().join("parts").join(&f.list.files[1].name)).unwrap();
    let third = w.offer(&f, 3, &[(2, true)], "three");
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    assert_eq!(w.active(), [third.clone(), first.clone()]);
    // Back to that one: a set is never named twice.
    fs::remove_dir_all(w.hd().join("parts").join(&f.list.files[2].name)).unwrap();
    assert_eq!(w.offer(&f, 4, &[(0, true)], "one"), first);
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    assert_eq!(w.active(), [first, third]);
}

#[test]
fn the_disk_has_the_index_and_the_pointer_before_they_get_their_names() {
    let (f, w, trust) = world();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let _ = fs::remove_file(w.hd().join("active"));
    fs::remove_dir_all(w.hd().join(hash(&f.set))).unwrap();
    // A step before the final move, and what has been flushed by then.
    let store = w.store();
    store.prepare().unwrap();
    store.check_drive().unwrap();
    let flushed_at = |step: usize, act: &dyn Fn()| {
        let before = crate::store::FLUSHED.get();
        STOP_AFTER.set(Some(step));
        assert!(catch_unwind(AssertUnwindSafe(act)).is_err());
        STOP_AFTER.set(None);
        crate::store::FLUSHED.get() - before
    };
    // The folder, the file, then the publication.
    assert_eq!(flushed_at(2, &|| store.set_publish(&hash(&f.set), &f.set).unwrap()), 1);
    assert_eq!(flushed_at(0, &|| store.pointer_write(&[hash(&f.set)]).unwrap()), 1);
}

fn mark(w: &World, id: &str) {
    fs::write(w.hd().join("reports").join(format!("{id}.quarantine")), b"").unwrap();
}

fn image(w: &World, id: &str) -> PathBuf {
    let name = tree(&w.hd().join("parts").join(id)).into_keys().find(|n| n.ends_with(".png")).unwrap();
    w.hd().join("parts").join(id).join(name)
}

#[test]
fn a_part_that_the_game_could_not_read_is_repaired_at_the_next_start() {
    let (f, w, trust) = world();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let good = tree(&w.hd());
    let ids: Vec<_> = f.list.files[..3].iter().map(|i| i.name.clone()).collect();
    let damages: [(&str, &dyn Fn(&str)); 5] = [
        ("changed", &|id| fs::write(image(&w, id), b"x").unwrap()),
        ("lost", &|id| fs::remove_file(image(&w, id)).unwrap()),
        ("no manifest", &|id| fs::remove_file(w.hd().join("parts").join(id).join("manifest.json")).unwrap()),
        ("gone", &|id| fs::remove_dir_all(w.hd().join("parts").join(id)).unwrap()),
        ("other manifest", &|id| fs::write(w.hd().join("parts").join(id).join("manifest.json"), b"{}").unwrap()),
    ];
    for (n, (name, damage)) in damages.into_iter().enumerate() {
        let id = &ids[n % 3];
        damage(id);
        mark(&w, id);
        w.asked();
        assert_eq!(status_json(&w, &trust, false, 0)["damaged"], 1, "{name}");
        assert_eq!(w.exec("install", &[], &trust), 0, "{name}");
        assert_eq!((w.asked(), tree(&w.hd())), (vec![id.clone()], good.clone()), "{name}");
        assert!(status_json(&w, &trust, false, 0).get("damaged").is_none());
    }
    // A false alarm costs no request.
    mark(&w, &ids[0]);
    let requests = w.paths().len();
    assert_eq!(w.exec("install", &[], &trust), 0);
    assert_eq!((w.paths().len(), tree(&w.hd())), (requests, good.clone()));

    // Offline the damaged part and its marker stay for the next start.
    fs::write(image(&w, &ids[1]), b"x").unwrap();
    mark(&w, &ids[1]);
    let before = tree(&w.hd());
    *w.offline.lock().unwrap() = true;
    assert_ne!(w.exec("install", &[], &trust), 0);
    assert_eq!(tree(&w.hd()), before);
    *w.offline.lock().unwrap() = false;
    // An install that is asked for repairs, too.
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    assert_eq!(tree(&w.hd()), good);
}

#[test]
fn only_marked_parts_of_ours_are_repaired() {
    let (f, w, trust) = world();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    // Not marked: nothing looks for it. Marked, but unknown: it stays.
    fs::write(image(&w, &f.list.files[0].name), b"x").unwrap();
    let other = "e".repeat(64);
    fs::create_dir(w.hd().join("parts").join(&other)).unwrap();
    fs::write(w.hd().join("parts").join(&other).join("manifest.json"), b"x").unwrap();
    mark(&w, &other);
    fs::write(w.hd().join("reports/notes.txt"), b"mine").unwrap();
    let before = tree(&w.hd());
    let requests = w.paths().len();
    assert_eq!(w.exec("install", &[], &trust), 0);
    assert_eq!((tree(&w.hd()), w.paths().len()), (before, requests));
}

#[test]
fn a_part_that_the_release_no_longer_has_cannot_be_repaired() {
    let (f, w, trust) = world();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    w.offer(&f, 2, &[(0, true)], "less");
    fs::write(image(&w, &f.list.files[1].name), b"x").unwrap();
    mark(&w, &f.list.files[1].name);
    let before = tree(&w.hd());
    w.asked();
    assert_eq!(w.exec("install", &[], &trust), UNAVAILABLE);
    assert_eq!((w.asked(), tree(&w.hd())), (vec![], before));
    assert_eq!(w.active(), [hash(&f.set)]);
}

#[test]
fn a_damaged_index_of_ours_is_replaced() {
    let (f, w, trust) = world();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let good = tree(&w.hd());
    for flags in [INSTALL, &[]] {
        for damage in [Some(&b"x"[..]), Some(b""), None] {
            let index = w.hd().join(hash(&f.set)).join("set.json");
            match damage {
                Some(data) => fs::write(index, data).unwrap(),
                None => fs::remove_dir_all(index.parent().unwrap()).unwrap(),
            }
            w.asked();
            assert_eq!(w.exec("install", flags, &trust), 0);
            assert_eq!((w.asked(), tree(&w.hd())), (vec![], good.clone()));
        }
    }
}

#[test]
fn a_start_notices_that_the_beginning_is_gone_but_not_that_the_rest_is() {
    let (f, w, trust) = world();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let good = tree(&w.hd());
    // The player may have ended the download of the rest.
    let rest = w.hd().join("parts").join(&f.list.files[1].name);
    fs::remove_dir_all(&rest).unwrap();
    let requests = w.paths().len();
    assert_eq!(w.exec("install", &[], &trust), 0);
    assert!(!rest.exists() && w.paths().len() == requests);
    fs::remove_dir_all(w.hd().join("parts").join(&f.list.files[0].name)).unwrap();
    w.asked();
    assert_eq!(w.exec("install", &[], &trust), 0);
    assert_eq!(w.asked(), [f.list.files[0].name.clone()]);
    assert!(!rest.exists());
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    assert_eq!(tree(&w.hd()), good);
}

#[test]
fn an_update_deletes_what_neither_of_the_two_sets_needs() {
    let (f, w, trust) = world();
    let id = |n: usize| f.list.files[n].name.clone();
    let sets = [
        w.offer(&f, 1, &[(0, true)], "one"),
        w.offer(&f, 2, &[(1, true)], "two"),
        w.offer(&f, 3, &[(2, true)], "three"),
    ];
    for (n, note) in ["one", "two", "three"].into_iter().enumerate() {
        w.offer(&f, 4 + n as u64, &[(n, true)], note);
        assert_eq!(w.exec("install", INSTALL, &trust), 0);
    }
    assert_eq!(w.active(), [sets[2].clone(), sets[1].clone()]);
    assert!(!w.there(&id(0)) && w.there(&id(1)) && w.there(&id(2)));
    assert!(!w.hd().join(&sets[0]).exists());
    assert_eq!(w.store().owned().unwrap(), BTreeSet::from([id(1), id(2), sets[1].clone(), sets[2].clone()]));
    assert_eq!(w.exec("rollback", &[], &trust), 0);
    sound(&w);
}

#[test]
fn a_removal_leaves_nothing_of_ours_and_all_of_the_rest() {
    let (f, w, trust) = world();
    let outside = w.outside();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let size: usize = tree(&w.hd()).values().map(Vec::len).sum::<usize>() - fs::read(w.hd().join("active")).unwrap().len();
    mark(&w, &f.list.files[0].name);
    *w.offline.lock().unwrap() = true;
    let requests = w.paths().len();
    assert_eq!(set::removable(&w.store()).unwrap(), size as u64);
    assert_eq!(set::remove(&w.store()).unwrap(), size as u64);
    assert_eq!(set::removable(&w.store()).unwrap(), 0);
    assert!(!w.hd().exists() && w.paths().len() == requests);
    assert_eq!(w.outside(), outside);
    let left: Vec<_> = tree(&w.state()).into_keys().collect();
    assert_eq!(left, ["catalogue", "lock", "manifest.json", "owned", "partials", "set.json"]);
    // Neither the next start nor a second removal does anything.
    assert_eq!(w.exec("install", &[], &trust), 0);
    assert_eq!(w.exec("remove", INSTALL, &trust), 0);
    assert!(!w.hd().exists());
    *w.offline.lock().unwrap() = false;
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    assert_eq!(w.active(), [hash(&f.set)]);
}

#[test]
fn a_removal_keeps_what_others_put_in_the_store() {
    let (f, w, trust) = world();
    // The first part was there, and so were a pack and a file.
    let (part, older) = (f.list.files[0].name.clone(), "e".repeat(64));
    {
        let (_, other, trust) = world();
        assert_eq!(other.exec("install", INSTALL, &trust), 0);
        for (name, data) in tree(&other.hd().join("parts").join(&part)) {
            let to = w.hd().join("parts").join(&part).join(name);
            fs::create_dir_all(to.parent().unwrap()).unwrap();
            fs::write(to, data).unwrap();
        }
    }
    fs::create_dir_all(w.hd().join(&older)).unwrap();
    fs::write(w.hd().join(&older).join("manifest.json"), b"{}").unwrap();
    fs::write(w.hd().join("mine"), b"mine").unwrap();
    let before = tree(&w.hd());
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    assert_eq!(w.exec("remove", INSTALL, &trust), 0);
    assert_eq!(tree(&w.hd()), before);

    // Somebody else's set is the active one: it stays, and so do its parts.
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let mut own: Value = serde_json::from_slice(&f.set).unwrap();
    own["note"] = json!("made by hand");
    let own = serde_json::to_vec(&own).unwrap();
    fs::create_dir(w.hd().join(hash(&own))).unwrap();
    fs::write(w.hd().join(hash(&own)).join("set.json"), &own).unwrap();
    fs::write(w.hd().join("active"), format!("[\"{}\",\"{}\"]", hash(&own), hash(&f.set))).unwrap();
    // Only our set itself would go.
    assert_eq!(set::removable(&w.store()).unwrap(), f.set.len() as u64);
    assert_eq!(w.exec("remove", INSTALL, &trust), 0);
    assert_eq!(set::removable(&w.store()).unwrap(), 0);
    assert_eq!(w.active(), [hash(&own)]);
    assert!(f.list.files[..3].iter().all(|i| w.there(&i.name)) && !w.hd().join(hash(&f.set)).exists());
    sound(&w);
}

#[cfg(unix)]
#[test]
fn a_removal_does_not_follow_linked_folders() {
    let (f, w, trust) = world();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let elsewhere = w.game.with_file_name("elsewhere");
    fs::create_dir(&elsewhere).unwrap();
    fs::write(elsewhere.join("kept"), b"kept").unwrap();
    // Inside a part of ours the link goes, not its target.
    std::os::unix::fs::symlink(&elsewhere, w.hd().join("parts").join(&f.list.files[1].name).join("more")).unwrap();
    // In the place of a part it stays.
    let part = w.hd().join("parts").join(&f.list.files[0].name);
    fs::remove_dir_all(&part).unwrap();
    std::os::unix::fs::symlink(&elsewhere, &part).unwrap();
    assert_ne!(w.exec("remove", INSTALL, &trust), 0);
    assert_eq!(tree(&elsewhere), Tree::from([("kept".into(), b"kept".to_vec())]));
    assert!(w.active().is_empty() && !w.there(&f.list.files[1].name) && !w.there(&f.list.files[2].name));
    // The rest of the removal waits for that.
    assert!(w.store().removing().unwrap());
    fs::remove_file(&part).unwrap();
    assert_eq!(w.exec("install", &[], &trust), 0);
    assert!(!w.hd().exists() && !w.store().removing().unwrap());
}

#[test]
fn a_removal_works_on_a_full_disk() {
    let (_, w, trust) = world();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    w.store().want(&["textures"]).unwrap();
    // Nothing can be written, not even a file to test the drive.
    crate::store::FULL.set(Some(4));
    assert_eq!(w.exec("remove", INSTALL, &trust), 0);
    assert!(crate::store::FULL.get().is_none());
    assert!(!w.hd().exists() && w.store().wanted().is_empty() && !w.store().removing().unwrap());

    // Stopped at any step: a part that was cut is not taken for a whole one.
    for step in 0.. {
        let (_, w, trust) = world();
        assert_eq!(w.exec("install", INSTALL, &trust), 0);
        let good = tree(&w.hd());
        crate::store::FULL.set(Some(7));
        STOP_AFTER.set(Some(step));
        let result = catch_unwind(AssertUnwindSafe(|| w.exec("remove", INSTALL, &trust)));
        STOP_AFTER.set(None);
        crate::store::FULL.set(None);
        if let Ok(code) = result {
            assert!(code == 0 && step > 10 && !w.hd().exists());
            break;
        }
        assert_eq!(w.exec("install", INSTALL, &trust), 0, "{step}");
        assert_eq!(tree(&w.hd()), good, "{step}");
    }

    // Not even that helps: HD is off all the same, and does not come back.
    let (_, w, trust) = world();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    w.store().want(&["textures"]).unwrap();
    crate::store::FULL.set(Some(1000));
    assert_ne!(w.exec("remove", INSTALL, &trust), 0);
    crate::store::FULL.set(None);
    assert!(w.active().is_empty() && w.store().wanted().is_empty());
    assert_eq!(w.exec("install", &[], &trust), 0);
    assert!(w.active().is_empty());
    assert_eq!(w.exec("remove", INSTALL, &trust), 0);
    assert!(!w.hd().exists());
}

#[test]
fn a_part_that_is_deleted_in_place_loses_its_manifest_first() {
    let (f, w, trust) = world();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let (store, id) = (w.store(), &f.list.files[1].name);
    STOP_AFTER.set(Some(1));
    assert!(catch_unwind(AssertUnwindSafe(|| store.part_delete_in_place(id))).is_err());
    STOP_AFTER.set(None);
    assert!(store.part_cut(id).unwrap() && w.there(id));
    assert!(set::damaged(&store, false).unwrap().contains(id));
}

#[test]
fn a_full_disk_takes_received_files_before_parts() {
    let (f, w, trust) = world();
    w.replies.lock().unwrap().remove(&format!("/v1/packs/{RELEASE}/parts/{}", f.list.files[1].name));
    assert_eq!(w.exec("install", INSTALL, &trust), UNAVAILABLE);
    let received = w.state().join(hash(&f.transfers[1]));
    fs::write(&received, &f.transfers[1]).unwrap();
    fs::write(w.state().join("partials"), format!("{}\n", hash(&f.transfers[1]))).unwrap();
    // No room at all: everything that can go without a note is gone.
    crate::store::FULL.set(Some(1000));
    assert_eq!(w.exec("remove", INSTALL, &trust), 4);
    crate::store::FULL.set(None);
    assert!(!received.exists() && f.list.files[..3].iter().all(|i| !w.there(&i.name)));
}

#[test]
fn a_removal_counts_received_files_and_cleans_reports_of_a_running_game() {
    let (f, w, trust) = world();
    w.replies.lock().unwrap().remove(&format!("/v1/packs/{RELEASE}/parts/{}", f.list.files[1].name));
    assert_eq!(w.exec("install", INSTALL, &trust), UNAVAILABLE);
    let size: usize = tree(&w.hd()).values().map(Vec::len).sum::<usize>() - fs::read(w.hd().join("active")).unwrap().len();
    // Received, but not laid out yet.
    fs::write(w.state().join(hash(&f.transfers[1])), &f.transfers[1]).unwrap();
    fs::write(w.state().join("partials"), format!("{}\n", hash(&f.transfers[1]))).unwrap();
    // The helper never had this one in the store.
    mark(&w, &"d".repeat(64));
    let size = (size + f.transfers[1].len()) as u64;
    assert_eq!(set::removable(&w.store()).unwrap(), size);
    assert_eq!(set::remove(&w.store()).unwrap(), size);
    assert!(!w.hd().exists());
}

#[test]
fn a_damaged_record_still_lets_the_player_switch_hd_off() {
    let (_, w, trust) = world();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    fs::write(w.state().join("owned"), b"x\n").unwrap();
    assert!(set::removable(&w.store()).is_err());
    assert_eq!(w.exec("remove", INSTALL, &trust), crate::FAILED);
    assert!(w.active().is_empty() && w.hd().join("parts").exists());
    assert_eq!(w.exec("install", &[], &trust), 0);
}

#[test]
fn parts_of_a_set_that_cannot_be_read_now_stay() {
    let (f, w, trust) = world();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let other = "e".repeat(64);
    fs::create_dir(w.hd().join(&other)).unwrap();
    fs::write(w.hd().join(&other).join("set.json"), &f.set).unwrap();
    fs::write(w.hd().join("active"), format!("[\"{other}\"]")).unwrap();
    assert_eq!(w.exec("remove", INSTALL, &trust), crate::FAILED);
    assert!(f.list.files[..3].iter().all(|i| w.there(&i.name)) && w.active() == [other]);
    // The same after an update, whose success this does not change.
    let (f, w, trust) = world();
    let first = w.offer(&f, 1, &[(0, true)], "one");
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    fs::write(w.hd().join(&first).join("set.json"), b"x").unwrap();
    let second = w.offer(&f, 2, &[(2, true)], "two");
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    assert!(w.there(&f.list.files[0].name) && w.active() == [second, first]);
}

#[test]
fn a_start_without_an_agreement_is_quiet() {
    // Never asked for textures: a strange store is no concern.
    let (_, w, trust) = world();
    fs::create_dir_all(w.hd()).unwrap();
    fs::write(w.hd().join("reports"), b"a file").unwrap();
    assert_eq!(w.exec("install", &[], &trust), 0);
    assert!(w.paths().is_empty());
    // A damaged part that only the set before needs is not asked for at each start.
    let (f, w, trust) = world();
    w.offer(&f, 1, &[(0, true)], "one");
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    fs::write(image(&w, &f.list.files[0].name), b"x").unwrap();
    mark(&w, &f.list.files[0].name);
    w.offer(&f, 2, &[(2, true)], "two");
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let requests = w.paths().len();
    assert_eq!(w.exec("install", &[], &trust), 0);
    assert_eq!(w.paths().len(), requests);
}

#[test]
fn a_lost_index_and_a_lost_beginning_come_back_together() {
    let (f, w, trust) = world();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let good = tree(&w.hd());
    fs::remove_dir_all(w.hd().join(hash(&f.set))).unwrap();
    fs::remove_dir_all(w.hd().join("parts").join(&f.list.files[2].name)).unwrap();
    // It was somebody else's before; the new one is ours.
    let mut owned = w.store().owned().unwrap();
    owned.remove(&f.list.files[2].name);
    w.store().record_owned(&owned).unwrap();
    assert_eq!(w.exec("install", &[], &trust), 0);
    assert_eq!(tree(&w.hd()), good);
    assert!(w.store().owned().unwrap().contains(&f.list.files[2].name));
}

#[test]
fn a_repair_leaves_the_reserve_and_keeps_what_it_has_received() {
    let (f, w, trust) = world();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let id = &f.list.files[1].name;
    // Another file beside the right ones is damage as well.
    fs::write(w.hd().join("parts").join(id).join("images/Extra.png"), b"x").unwrap();
    mark(&w, id);
    let args = Args::parse(["install", "--game", w.game.to_str().unwrap(), "--component", "textures"].into_iter().map(String::from)).unwrap().unwrap();
    let mut store = w.store();
    store.assume_free = Some(2 << 30);
    w.asked();
    assert_eq!(crate::exit_code(&run(&args, &store, &trust).unwrap_err()), 4);
    assert!(w.asked().is_empty());
    fs::write(w.state().join(hash(&f.transfers[1])), &f.transfers[1]).unwrap();
    fs::write(w.state().join("partials"), format!("{}\n", hash(&f.transfers[1]))).unwrap();
    assert_eq!(w.exec("install", &[], &trust), 0);
    assert!(w.asked().is_empty() && !w.hd().join("parts").join(id).join("images/Extra.png").exists());
}

#[test]
fn a_new_agreement_ends_an_interrupted_removal() {
    let (f, w, trust) = world();
    assert_eq!(w.exec("install", INSTALL, &trust), 0);
    let good = tree(&w.hd());
    for step in 3..12 {
        STOP_AFTER.set(Some(step));
        let result = catch_unwind(AssertUnwindSafe(|| w.exec("remove", INSTALL, &trust)));
        STOP_AFTER.set(None);
        assert!(result.is_err() && w.active().is_empty(), "{step}");
        assert_eq!(w.exec("install", INSTALL, &trust), 0, "{step}");
        assert_eq!((tree(&w.hd()), w.active()), (good.clone(), vec![hash(&f.set)]), "{step}");
        assert_eq!(w.exec("install", &[], &trust), 0);
        assert_eq!(tree(&w.hd()), good, "{step}");
    }
}

/// Stops at every step of `command`, checks what the game would find, and
/// lets the next run finish. The store then equals the undisturbed one.
fn stopped_anywhere(prepare: impl Fn(&World, &Fixture), command: &str, flags: &[&str], next: (&str, &[&str])) {
    let whole = {
        let (f, w, trust) = world();
        prepare(&w, &f);
        assert_eq!(w.exec(command, flags, &trust), 0);
        tree(&w.hd())
    };
    for step in 0.. {
        let (f, w, trust) = world();
        prepare(&w, &f);
        let before = w.active();
        STOP_AFTER.set(Some(step));
        let result = catch_unwind(AssertUnwindSafe(|| w.exec(command, flags, &trust)));
        STOP_AFTER.set(None);
        // A part under repair is as good as absent, and its marker says so.
        if w.store().marked().unwrap().is_empty() {
            sound(&w);
        }
        if !before.is_empty() {
            assert!(!w.active().is_empty(), "{step}");
        }
        if let Ok(code) = result {
            assert!(code == 0 && step > 2, "{step}");
            break;
        }
        if tree(&w.hd()) != whole {
            // Before the agreement is written down there is nothing to go on with.
            let flags = if w.store().wanted().is_empty() { flags } else { next.1 };
            assert_eq!(w.exec(next.0, flags, &trust), 0, "{step}");
        }
        assert_eq!(tree(&w.hd()), whole, "{step}");
        // Nothing is left in the private state after the last word.
        assert_eq!(w.exec("install", &[], &trust), 0);
        assert!(!w.state().join("unpacking").exists() && w.store().wanted().is_empty(), "{step}");
    }
}

#[test]
fn an_install_stopped_at_any_step_is_completed_by_the_next() {
    stopped_anywhere(|_, _| (), "install", INSTALL, ("install", &[]));
}

#[test]
fn an_update_stopped_at_any_step_is_completed_by_the_next() {
    stopped_anywhere(|w, f| {
        w.offer(f, 1, &[(0, true), (2, false)], "one");
        assert_eq!(w.exec("install", INSTALL, &w.trust(&["/texture"], false)), 0);
        w.offer(f, 2, &[(0, true), (1, false)], "two");
    }, "install", INSTALL, ("install", &[]));
}

#[test]
fn a_rollback_stopped_at_any_step_leaves_one_of_the_two() {
    stopped_anywhere(|w, f| {
        for (revision, part) in [(1, 0), (2, 2)] {
            w.offer(f, revision, &[(part, true)], "");
            assert_eq!(w.exec("install", INSTALL, &w.trust(&["/texture"], false)), 0);
        }
    }, "rollback", &[], ("rollback", &[]));
}

#[test]
fn a_removal_stopped_at_any_step_ends_at_the_next_start() {
    for step in 0.. {
        let (_, w, trust) = world();
        assert_eq!(w.exec("install", INSTALL, &trust), 0);
        let good = tree(&w.hd());
        STOP_AFTER.set(Some(step));
        let result = catch_unwind(AssertUnwindSafe(|| w.exec("remove", INSTALL, &trust)));
        STOP_AFTER.set(None);
        if result.is_ok() {
            assert!(step > 10 && !w.hd().exists());
            break;
        }
        // The pointer is the first to go.
        assert!(!w.active().is_empty() || tree(&w.hd()).len() < good.len());
        assert!(w.active().is_empty() || tree(&w.hd()) == good, "{step}");
        *w.offline.lock().unwrap() = true;
        let begun = w.store().removing().unwrap();
        assert_eq!(w.exec("install", &[], &trust), 0, "{step}");
        assert_eq!(w.hd().exists(), !begun && !w.active().is_empty(), "{step}");
        assert!(!w.state().join("unpacking").exists() && !w.store().removing().unwrap());
        assert!(w.hd().exists() || set::removable(&w.store()).unwrap() == 0);
    }
}

#[test]
fn a_repair_stopped_at_any_step_is_completed_by_the_next() {
    stopped_anywhere(|w, f| {
        assert_eq!(w.exec("install", INSTALL, &w.trust(&["/texture"], false)), 0);
        for item in &f.list.files[..2] {
            fs::write(image(w, &item.name), b"x").unwrap();
            mark(w, &item.name);
        }
    }, "install", &[], ("install", &[]));
}

#[test]
fn an_update_that_deletes_stopped_at_any_step_is_completed_by_the_next() {
    stopped_anywhere(|w, f| {
        for (revision, part) in [(1, 0), (2, 1)] {
            w.offer(f, revision, &[(part, true)], "");
            assert_eq!(w.exec("install", INSTALL, &w.trust(&["/texture"], false)), 0);
        }
        w.offer(f, 3, &[(2, true)], "");
    }, "install", INSTALL, ("install", &[]));
}
