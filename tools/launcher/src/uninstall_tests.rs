use super::super::tests::{age, cut, put, snapshot, Fixture, NESTED, PACKAGE, PLAYER};
use super::*;

const SETTINGS: &str = "modern-ui/settings.ini";

impl Fixture {
    fn installed() -> Fixture {
        let f = Fixture::new();
        f.install().unwrap();
        f
    }

    fn uninstall(&self, remove_hd: Option<bool>) -> Result<()> {
        uninstall(&self.root, &self.source, remove_hd, &|_| ())
    }

    /// Only the player's files are there, and these.
    fn removed_with(&self, more: &[(&str, &[u8])]) {
        let expected = tempfile::tempdir().unwrap();
        for (name, data) in PLAYER.iter().chain(more) {
            put(expected.path(), name, data);
        }
        assert_eq!(snapshot(&self.root), snapshot(expected.path()));
    }
}

#[test]
fn without_a_choice_nothing_changes() {
    let f = Fixture::installed();
    let times = age(&f.root);
    f.uninstall(None).unwrap();
    f.complete();
    assert_eq!(super::super::tests::times(&f.root), times);
}

#[test]
fn only_the_package_goes() {
    for choice in [true, false] {
        let f = Fixture::installed();
        f.uninstall(Some(choice)).unwrap();
        f.removed_with(&[]);
        let error = f.uninstall(Some(choice)).unwrap_err().to_string();
        assert!(error.contains("not installed"), "{error}");
        f.removed_with(&[]);
        // And the way back is open.
        f.install().unwrap();
        f.complete();
    }
}

#[test]
fn what_the_player_changed_or_added_stays() {
    let f = Fixture::installed();
    let mine: [(&str, &[u8]); 4] = [
        (NESTED, b"changed"),
        ("ArcanumModern/docs/mine.txt", b"mine"),
        ("ArcanumModern/launcher.log", b"log"),
        ("modern-ui/local-maps/a.png", b"map"),
    ];
    for (name, data) in mine {
        put(&f.root, name, data);
    }
    f.uninstall(Some(true)).unwrap();
    f.removed_with(&mine);
}

#[test]
fn every_cut_goes_on() {
    for label in ["removed", "before-manifest"] {
        let mut cuts = 0;
        loop {
            let f = Fixture::installed();
            if !cut(label, cuts, |step| {
                uninstall(&f.root, &f.source, Some(false), step)
            }) {
                break;
            }
            for (name, data) in PLAYER {
                assert_eq!(fs::read(f.at(name)).unwrap(), data);
            }
            if cuts + 1 < PACKAGE.len() {
                // Half a program is not taken for a whole one.
                assert!(!f.at(GAME).exists());
                let before = snapshot(&f.root);
                let error = f.install().unwrap_err().to_string();
                assert_eq!(error, HALF_REMOVED);
                assert_eq!(snapshot(&f.root), before);
                f.uninstall(Some(false)).unwrap();
            }
            for name in PACKAGE {
                assert!(!f.at(name).exists(), "{name}");
            }
            assert!(f.at(SETTINGS).exists());
            f.install().unwrap();
            f.complete();
            cuts += 1;
        }
        assert_eq!(cuts, if label == "removed" { PACKAGE.len() } else { 1 });
    }
}

#[test]
fn a_running_game_or_unfinished_work_stops_it() {
    let f = Fixture::installed();
    for (status, text) in [
        (GameStatus::Running, RUNNING),
        (GameStatus::CannotTell, CANNOT_TELL),
    ] {
        STATUS.set(match status {
            GameStatus::Running => |_| GameStatus::Running,
            _ => |_| GameStatus::CannotTell,
        });
        let result = f.uninstall(Some(true));
        STATUS.set(|_| GameStatus::NotRunning);
        assert_eq!(result.unwrap_err().to_string(), text);
        f.complete();
    }
    for name in [TRANSACTION_DIR, DIR] {
        fs::create_dir(f.at(name)).unwrap();
        let before = snapshot(&f.root);
        assert!(f.uninstall(Some(true)).is_err());
        assert_eq!(snapshot(&f.root), before);
        fs::remove_dir(f.at(name)).unwrap();
    }
}

#[test]
fn a_strange_list_removes_nothing() {
    let good = Fixture::installed();
    let text = fs::read_to_string(good.at(MANIFEST)).unwrap();
    for (from, to) in [
        ("{", ""),
        (NESTED, "../outside"),
        (NESTED, "arcanum1.dat"),
        (NESTED, "modern-ui/settings.ini"),
        (NESTED, "SAVE/player.gsi"),
        ("\"includes_game_data\":false", "\"includes_game_data\":true"),
    ] {
        let f = Fixture::installed();
        assert!(text.contains(from), "{from}");
        fs::write(f.at(MANIFEST), text.replacen(from, to, 1)).unwrap();
        let before = snapshot(&f.root);
        for choice in [None, Some(false), Some(true)] {
            assert!(f.uninstall(choice).is_err(), "{to}");
        }
        assert_eq!(snapshot(&f.root), before);
    }
}

#[test]
fn a_cut_download_goes_and_a_strange_folder_stays() {
    let f = Fixture::installed();
    put(&f.root, ".renaissance-download/owner", MARKER);
    put(&f.root, ".renaissance-download/update.zip", b"half");
    f.uninstall(Some(false)).unwrap();
    f.removed_with(&[]);
    let f = Fixture::installed();
    let mine: [(&str, &[u8]); 1] = [(".renaissance-download/mine", b"mine")];
    put(&f.root, mine[0].0, mine[0].1);
    f.uninstall(Some(false)).unwrap();
    f.removed_with(&mine);
}

#[cfg(unix)]
mod unix {
    use super::*;
    use std::os::unix::fs::{symlink, PermissionsExt};

    #[test]
    fn nothing_behind_a_link_is_touched() {
        let f = Fixture::installed();
        let away = f.source.parent().unwrap().join("away");
        fs::rename(f.at("ArcanumModern/docs"), &away).unwrap();
        symlink(&away, f.at("ArcanumModern/docs")).unwrap();
        let before = snapshot(&away);
        f.uninstall(Some(false)).unwrap();
        assert_eq!(snapshot(&away), before);
        assert!(f.at("ArcanumModern/docs").is_symlink());
        assert!(!f.at(MANIFEST).exists() && !f.at(GAME).exists());
    }

    #[test]
    fn an_error_keeps_the_list_and_the_next_try_ends_it() {
        // Root may write everywhere.
        if unsafe { libc::geteuid() } == 0 {
            return;
        }
        let f = Fixture::installed();
        let docs = f.at("ArcanumModern/docs");
        fs::set_permissions(&docs, fs::Permissions::from_mode(0o500)).unwrap();
        let error = f.uninstall(Some(false)).unwrap_err();
        fs::set_permissions(&docs, fs::Permissions::from_mode(0o700)).unwrap();
        assert!(format!("{error:#}").contains(NESTED), "{error:#}");
        assert!(f.at(MANIFEST).exists() && f.at(LAUNCHER).exists());
        f.uninstall(Some(false)).unwrap();
        f.removed_with(&[]);
    }

    /// A helper of this test in the package. It has one file per part and
    /// writes down each call.
    fn with_helper(failing: &str) -> Fixture {
        with_changed_helper(failing, |script| script)
    }

    fn with_changed_helper(failing: &str, change: impl Fn(String) -> String) -> Fixture {
        let f = Fixture::new();
        let script = format!(
            r#"#!/bin/sh
command=$1 game=$3 part=$5
file=$game/modern-ui/hd-$part.bin
echo "$command $part" >> "$game/../calls"
if [ "$command $part" = "{failing}" ]; then exit 1; fi
if [ "$command" = remove ]; then rm -f "$file"; exit 0; fi
bytes=0
if [ -f "$file" ]; then bytes=1000; fi
if [ $part = textures ]; then echo "{{\"removable\":$bytes}}"
else echo "{{\"presets\":[{{\"removable\":$bytes}},{{\"removable\":0}}]}}"; fi
"#
        );
        put(&f.source, HELPER, change(script).as_bytes());
        let helper = f.source.join(HELPER);
        fs::set_permissions(&helper, fs::Permissions::from_mode(0o755)).unwrap();
        let mut m = read_manifest(&f.source).unwrap();
        m.sha256.insert(HELPER.into(), file_hash(&helper).unwrap());
        put(&f.source, MANIFEST, &serde_json::to_vec(&m).unwrap());
        f.pin("v2.7.1");
        f.install().unwrap();
        for (part, notes, _) in HD.iter().filter(|part| part.0 != "slides") {
            fs::create_dir_all(f.at(notes)).unwrap();
            put(&f.root, &format!("modern-ui/hd-{part}.bin"), b"hd");
        }
        f
    }

    fn calls(f: &Fixture) -> String {
        let path = f.root.parent().unwrap().join("calls");
        let calls = fs::read_to_string(&path).unwrap_or_default();
        let _ = fs::remove_file(path);
        calls
    }

    fn hd(f: &Fixture) -> usize {
        HD.iter()
            .filter(|part| f.at(&format!("modern-ui/hd-{}.bin", part.0)).exists())
            .count()
    }

    #[test]
    fn hd_files_stay_or_go_as_chosen() {
        let f = with_helper("");
        let before = snapshot(&f.root);
        f.uninstall(None).unwrap();
        assert_eq!(snapshot(&f.root), before);
        assert!(!calls(&f).contains("remove"));
        f.uninstall(Some(false)).unwrap();
        // The helper is not even asked.
        assert_eq!((calls(&f).as_str(), hd(&f)), ("", 3));
        assert!(!f.at(MANIFEST).exists() && !f.at(HELPER).exists());
        // Later the player gives up the HD files, too.
        f.uninstall(None).unwrap();
        f.uninstall(Some(true)).unwrap();
        assert_eq!(hd(&f), 0);
        let removals: Vec<_> = calls(&f)
            .lines()
            .filter_map(|line| line.strip_prefix("remove ").map(str::to_owned))
            .collect();
        assert_eq!(removals, ["textures", "portraits", "movies"]);
        assert!(f.uninstall(Some(true)).is_err());
        assert!(f.at(SETTINGS).exists() && f.at("SAVE/player.gsi").exists());

        let f = with_helper("");
        // From the game folder itself, as the player does.
        uninstall(&f.root, &f.root, Some(true), &|_| ()).unwrap();
        assert_eq!(hd(&f), 0);
        assert!(!f.at(MANIFEST).exists() && !f.at(HELPER).exists());
    }

    #[test]
    fn obsolete_world_map_is_not_managed_by_the_new_helper() {
        let f = with_helper("");
        let path = "modern-ui/hd-worldmap/arcanum-chunks.png";
        let notes = "modern-ui/hd-media/worldmap/wanted";
        put(&f.root, path, b"old map");
        put(&f.root, notes, b"worldmap\n");
        f.uninstall(Some(true)).unwrap();
        assert_eq!(fs::read(f.at(path)).unwrap(), b"old map");
        assert_eq!(fs::read(f.at(notes)).unwrap(), b"worldmap\n");
        assert!(!calls(&f).contains("remove worldmap"));
    }

    #[test]
    fn every_cut_with_hd_files_goes_on_from_the_game_folder() {
        for i in 0.. {
            let f = with_helper("");
            if !cut("removed", i, |step| {
                uninstall(&f.root, &f.root, Some(true), step)
            }) {
                assert_eq!(i, PACKAGE.len() + 1);
                break;
            }
            // The player can ask again as long as the launcher is there.
            if f.at(LAUNCHER).exists() {
                uninstall(&f.root, &f.root, None, &|_| ()).unwrap();
                uninstall(&f.root, &f.root, Some(true), &|_| ()).unwrap();
            } else if f.at(MANIFEST).exists() {
                f.uninstall(Some(true)).unwrap();
            }
            assert_eq!(hd(&f), 0);
            for name in PACKAGE.iter().chain(&[HELPER]) {
                assert!(!f.at(name).exists(), "{i} {name}");
            }
        }
    }

    #[test]
    fn a_doubt_about_the_hd_files_keeps_the_program() {
        // It says that all is well, but the file is still there; it cannot say
        // what is ours; it is at work.
        for (failing, from, to, text) in [
            ("", "rm -f \"$file\"; exit 0", "exit 0", "could not be deleted"),
            ("", "bytes=1000", "bytes=null", "damaged"),
            ("remove movies", "then exit 1; fi", "then exit 3; fi", "being downloaded"),
        ] {
            let f = with_changed_helper(failing, |script| {
                assert!(script.contains(from), "{from} in {script}");
                script.replace(from, to)
            });
            let error = f.uninstall(Some(true)).unwrap_err();
            assert!(format!("{error:#}").contains(text), "{error:#}");
            for name in PACKAGE.iter().chain(&[HELPER]) {
                assert!(f.at(name).exists(), "{name}");
            }
        }
    }

    #[test]
    fn a_game_started_meanwhile_keeps_the_program() {
        let f = with_helper("");
        let result = uninstall(&f.root, &f.source, Some(true), &|at| {
            if at == "hd" {
                STATUS.set(|_| GameStatus::Running);
            }
        });
        STATUS.set(|_| GameStatus::NotRunning);
        assert_eq!(result.unwrap_err().to_string(), RUNNING);
        for name in PACKAGE {
            assert!(f.at(name).exists(), "{name}");
        }
    }

    #[test]
    fn a_linked_hd_folder_does_not_hold_up_the_program() {
        let f = Fixture::installed();
        let away = f.source.parent().unwrap().join("away");
        fs::rename(f.at("modern-ui"), &away).unwrap();
        symlink(&away, f.at("modern-ui")).unwrap();
        f.uninstall(None).unwrap();
        assert!(f.uninstall(Some(true)).is_err());
        assert!(f.at(MANIFEST).exists());
        f.uninstall(Some(false)).unwrap();
        assert!(!f.at(MANIFEST).exists() && away.join("settings.ini").exists());
    }

    #[test]
    fn hd_files_that_cannot_go_keep_the_program() {
        for failing in ["remove portraits", "status movies"] {
            let f = with_helper(failing);
            f.uninstall(None).unwrap();
            assert!(f.uninstall(Some(true)).is_err());
            for name in PACKAGE.iter().chain(&[HELPER]) {
                assert!(f.at(name).exists(), "{name}");
            }
            f.uninstall(Some(false)).unwrap();
            assert!(!f.at(MANIFEST).exists());
        }
        // A changed helper is not started.
        let f = with_helper("");
        put(&f.source, HELPER, b"#!/bin/sh\nrm -rf \"$3\"\n");
        assert!(f.uninstall(Some(true)).is_err());
        assert_eq!(hd(&f), 3);
        assert!(f.at(MANIFEST).exists());
    }

    #[test]
    fn a_cut_after_the_hd_files_goes_on() {
        let f = with_helper("");
        assert!(cut("hd", 0, |step| uninstall(&f.root, &f.root, Some(true), step)));
        assert_eq!(hd(&f), 0);
        uninstall(&f.root, &f.root, Some(true), &|_| ()).unwrap();
        assert!(!f.at(MANIFEST).exists());
    }
}
