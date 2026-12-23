//! Every command is stopped before each change it makes, and each of its moves,
//! notes and deletions fails, while the player may do something to the movie before the
//! next start or right before a move.
//!
//! What must hold afterwards:
//! - a file the player put there stays, whatever it contains;
//! - where nobody can tell whether that file is the player's or arrived wrong,
//!   nothing is deleted, the preset is not ready, and only its removal by the
//!   player lets the helper go on;
//! - an update never leaves the player without the movie;
//! - a command that failed leaves the agreement as it was;
//! - deleting the preset in the end leaves nothing of ours behind.
use crate::folder::{BEFORE_MOVE, FAIL_DELETE, FAIL_MOVE};
use crate::manifest::{Item, Manifest};
use crate::store::{Store, FAIL_NOTE, STOP_AFTER};
use crate::{run, Args};
use sha2::{Digest, Sha256};
use std::fs;
use std::path::{Path, PathBuf};

const OLDER: &[u8] = b"the older movie";
const NEWER: &[u8] = b"the newer movie!";
const OTHER: &[u8] = b"another movie of this preset";
const PLAYERS: &[u8] = b"something else";

#[derive(Clone, Copy, Debug, PartialEq)]
enum Command {
    /// The first download of a movie.
    First,
    /// A newer version of a complete preset.
    Update,
    Remove,
    /// Gives up a preset that was never complete, with a movie in place.
    Cancel,
    /// Back to a list that does not have the movie.
    Back,
}

#[derive(Clone, Copy, Debug, PartialEq)]
enum Player {
    Nothing,
    Deletes,
    /// Puts a file of their own in the movie's place.
    Puts(&'static [u8]),
}

const PLAYER: [Player; 5] = [
    Player::Nothing,
    Player::Deletes,
    Player::Puts(NEWER),
    Player::Puts(OLDER),
    Player::Puts(PLAYERS),
];

struct Game {
    _dir: tempfile::TempDir,
    game: PathBuf,
    source: PathBuf,
}

fn sha(data: &[u8]) -> String {
    hex::encode(Sha256::digest(data))
}

impl Game {
    fn new(command: Command) -> Self {
        let dir = tempfile::tempdir().unwrap();
        let this = Self {
            game: dir.path().join("game"),
            source: dir.path().join("source"),
            _dir: dir,
        };
        // Written directly, since installing each time takes most of the test.
        fs::create_dir_all(this.movie().parent().unwrap()).unwrap();
        fs::create_dir_all(this.state("")).unwrap();
        fs::create_dir_all(this.source.join("800")).unwrap();
        if command != Command::First {
            let list = this.publish(OLDER);
            for name in ["A.bik", "B.bik"] {
                let from = this.source.join("800").join(name);
                fs::copy(from, this.movie().with_file_name(name)).unwrap();
            }
            fs::write(this.state("installed.json"), list).unwrap();
            if command != Command::Cancel {
                fs::write(this.state("complete"), "800\n").unwrap();
            }
        }
        if matches!(command, Command::First | Command::Update) {
            this.publish(NEWER);
        }
        if command == Command::Back {
            this.publish_without();
        }
        fs::copy(this.source.join("manifest.json"), this.state("manifest.json")).unwrap();
        fs::write(this.state("wanted"), "1440 800\n").unwrap();
        this
    }

    fn store(&self) -> Store {
        Store::new(&self.game).unwrap()
    }

    fn publish(&self, first: &[u8]) -> Vec<u8> {
        let files = [("A.bik", first), ("B.bik", OTHER)].map(|(name, data)| {
            fs::write(self.source.join("800").join(name), data).unwrap();
            Item {
                preset: "800".into(),
                name: name.into(),
                bytes: data.len() as u64,
                sha256: sha(data),
            }
        });
        let manifest = Manifest {
            format: 1,
            files: files.into(),
        };
        let list = serde_json::to_vec(&manifest).unwrap();
        fs::write(self.source.join("manifest.json"), &list).unwrap();
        list
    }

    fn publish_without(&self) {
        let path = self.source.join("manifest.json");
        let mut list: Manifest = serde_json::from_slice(&fs::read(&path).unwrap()).unwrap();
        list.files.retain(|i| i.name != "A.bik");
        fs::write(path, serde_json::to_vec(&list).unwrap()).unwrap();
    }

    fn state(&self, name: &str) -> PathBuf {
        self.game.join("modern-ui/hd-media").join(name)
    }

    fn movie(&self) -> PathBuf {
        self.game.join("modern-ui/hd-movies/800/A.bik")
    }

    /// The exit code of a new process, or None if it was stopped.
    fn run_from(&self, command: &str, source: &str) -> Option<u8> {
        let mut words = vec![command, "--game", self.game.to_str().unwrap()];
        words.extend(["--source", source]);
        match command {
            "status" => words.push("--refresh"),
            _ => words.extend(["--preset", "800"]),
        }
        let args = Args::parse(words.into_iter().map(String::from));
        let args = args.unwrap().unwrap();
        let code = || run(&args).unwrap_or_else(|e| crate::exit_code(&e));
        std::panic::catch_unwind(std::panic::AssertUnwindSafe(code)).ok()
    }

    fn run(&self, command: &str) -> Option<u8> {
        match command {
            "offline" => self.run_from("install", self.source.join("none").to_str().unwrap()),
            _ => self.run_from(command, self.source.to_str().unwrap()),
        }
    }

    fn start(&self, command: Command) -> Option<u8> {
        self.run(match command {
            Command::First | Command::Update | Command::Back => "install",
            Command::Remove => "remove",
            Command::Cancel => "cancel",
        })
    }

    /// Returns the file that must survive from now on.
    fn act(&self, player: Player) -> Option<&'static [u8]> {
        let ours = matches!(player, Player::Puts(data) if ours_by_content(&self.game, data, self.movie().exists()));
        if let Player::Puts(data) = player {
            put(&self.movie(), data);
            return (!ours).then_some(data);
        }
        if player == Player::Deletes {
            let _ = fs::remove_file(self.movie());
        }
        None
    }

    fn check_kept(&self, theirs: Option<&[u8]>, case: &str) {
        if let Some(theirs) = theirs {
            let now = fs::read(self.movie()).ok();
            assert_eq!(now.as_deref(), Some(theirs), "player's file: {case}");
        }
    }

    /// The newer movie has left the state folder, was never recorded, and an
    /// unknown file is in its place.
    fn undecided(&self) -> bool {
        let text = |name| fs::read_to_string(self.state(name)).unwrap_or_default();
        let note = text("pending-800.json");
        let Some((newer, older)) = note.split_once("\"older\"") else {
            return false;
        };
        let (name, now) = (sha(NEWER), fs::read(self.movie()).map(|data| sha(&data)));
        newer.contains(&name)
            && !text("installed.json").contains(&name)
            && !self.state(&format!("{name}.part")).exists()
            && now.is_ok_and(|now| now != name && !older.contains(&now))
    }

    /// Deletes the preset and finds nothing of ours afterwards.
    fn check_end(&self, mut theirs: Option<&[u8]>, case: &str) {
        self.check_kept(theirs, case);
        if self.undecided() {
            let updates = fs::read_to_string(self.state("pending-800.json")).unwrap().contains(&sha(OLDER));
            for command in ["remove", "cancel", "install"] {
                assert_eq!(self.run(command), Some(crate::FAILED), "{command}: {case}");
                self.check_kept(Some(theirs.expect(case)), case);
                let aside = fs::read(self.state("800-a.bik.updating")).ok();
                assert_eq!(aside.as_deref(), updates.then_some(OLDER), "{command}: {case}");
                let store = self.store();
                assert!(store.presets(store.cached().as_ref())[0].needed > 0, "ready: {case}");
            }
            fs::remove_file(self.movie()).unwrap();
            theirs = None;
        }
        assert_eq!(self.run("remove"), Some(0), "{case}");
        self.check_kept(theirs, case);
        assert_eq!(self.movie().exists(), theirs.is_some(), "left: {case}");
        // Installing drops the other preset, which this source does not list.
        let wanted = self.store().wanted();
        let installed = ["install", "First", "Update", "Back"].iter().any(|x| case.contains(x));
        assert!(wanted == ["1440"] || (installed && wanted.is_empty()), "{case}: {wanted:?}");
        let installed = fs::read_to_string(self.state("installed.json")).unwrap();
        assert!(!installed.contains("800"), "{case}: {installed}");
        for entry in fs::read_dir(self.state("")).unwrap().flatten() {
            let name = entry.file_name().into_string().unwrap();
            let left = [".part", ".updating", ".removing", ".removed", "pending"];
            assert!(!left.iter().any(|x| name.contains(x)), "{case}: {name}");
        }
    }

    fn check_next(&self, command: Command, player: Player, next: &str, case: &str) {
        if player == Player::Nothing && command == Command::Update && next != "remove" {
            let now = fs::read(self.movie()).ok();
            let now = now.as_deref();
            assert!(now == Some(NEWER) || (now == Some(OLDER) && next != "install"), "{case}");
        }
        if player == Player::Nothing && command == Command::Back && next == "install" {
            assert!(!self.movie().exists(), "{case}");
        }
    }
}

/// If the player deletes a movie of the helper and copies it back unchanged, it
/// still counts as the helper's. Not so after the helper itself deleted it.
fn ours_by_content(game: &Path, data: &[u8], player_deleted: bool) -> bool {
    let state = game.join("modern-ui/hd-media");
    let text = |name| fs::read_to_string(state.join(name)).unwrap_or_default();
    let aside = ["800-a.bik.updating", "800-a.bik.removing"];
    let newer = text("pending-800.json").split("older").next().unwrap().contains(&sha(data));
    player_deleted
        && text("installed.json").contains(&sha(data))
        && !newer
        && !aside.iter().any(|name| state.join(name).exists())
}

/// Runs the cases beside each other, also where tests run one at a time.
fn each<T: Copy + Send + 'static>(cases: &[T], test: fn(Command, T), command: Command) {
    std::thread::scope(|threads| {
        for case in cases.iter().copied() {
            threads.spawn(move || test(command, case));
        }
    });
}

/// Written beside the old file first, so that it cannot get its number.
fn put(movie: &Path, data: &[u8]) {
    let folder = movie.parent().unwrap();
    fs::create_dir_all(folder).unwrap();
    let new = folder.with_file_name("new");
    fs::write(&new, data).unwrap();
    let _ = fs::remove_file(movie);
    fs::rename(new, movie).unwrap();
}

const NEXT: [&str; 4] = ["remove", "cancel", "offline", "install"];

/// Calls `test` with 0, 1, 2 … until it reports that nothing was left to stop.
fn count(mut test: impl FnMut(usize) -> bool) -> usize {
    (0..200).find(|n| !test(*n)).expect("too many steps")
}

/// The state that the cases start from is the one that an installation leaves.
#[test]
fn cases_start_from_a_real_installation() {
    let game = Game::new(Command::First);
    game.publish(OLDER);
    assert_eq!(game.run("install"), Some(0));
    let start = Game::new(Command::Remove);
    let read = |game: &Game| {
        let list = fs::read(game.state("installed.json")).unwrap();
        let list: Manifest = serde_json::from_slice(&list).unwrap();
        let complete = fs::read(game.state("complete")).unwrap();
        (list.files, complete, fs::read(game.movie()).unwrap())
    };
    assert!(read(&game) == read(&start));
}

fn stop_everywhere(command: Command, player: Player) {
    for next in NEXT {
        let steps = count(|step| {
            let case = format!("{command:?} stopped before {step}, {player:?}, {next}");
            let game = Game::new(command);
            STOP_AFTER.set(Some(step));
            let result = game.start(command);
            STOP_AFTER.set(None);
            let theirs = game.act(player);
            assert!(game.run(next).is_some());
            game.check_next(command, player, next, &case);
            game.check_end(theirs, &case);
            result.is_none()
        });
        assert!(steps > 5, "{command:?} has only {steps} steps");
    }
}

/// The next command is stopped as well, before each of its changes.
fn stop_twice(command: Command, player: Player) {
    for next in ["remove", "cancel", "install"] {
        count(|step| {
            let mut result = None;
            count(|again| {
                let case = format!("{command:?} {step}, {player:?}, {next} {again}");
                let game = Game::new(command);
                STOP_AFTER.set(Some(step));
                result = Some(game.start(command));
                STOP_AFTER.set(None);
                let theirs = game.act(player);
                STOP_AFTER.set(Some(again));
                let second = game.run(next);
                STOP_AFTER.set(None);
                game.check_end(theirs, &case);
                second.is_none()
            });
            result == Some(None)
        });
    }
}

/// No note fits, as on a full disk, so that a `.removed` file has to serve. The
/// next command then has room and is stopped before each of its changes.
fn stop_after_full_disk(command: Command, player: Player) {
    for next in ["remove", "cancel", "install"] {
        count(|step| {
            let case = format!("{command:?} on a full disk, {player:?}, {next} {step}");
            let game = Game::new(command);
            FAIL_NOTE.set(Some((0, true)));
            assert_ne!(game.start(command), Some(0));
            FAIL_NOTE.set(None);
            let marks = fs::read_dir(game.state("")).unwrap().flatten();
            assert!(marks.into_iter().any(|e| e.file_name().to_string_lossy().ends_with(".removed")));
            let theirs = game.act(player);
            STOP_AFTER.set(Some(step));
            let second = game.run(next);
            STOP_AFTER.set(None);
            game.check_end(theirs, &case);
            second.is_none()
        });
    }
}

/// One note does not fit, and the command is stopped later on, when there is
/// room again: a movie that is marked and one that is noted wait together.
fn stop_after_one_failed_note(command: Command, player: Player) {
    for next in ["remove", "cancel", "install"] {
        count(|note| {
            let mut reached = false;
            count(|step| {
                let case = format!("{command:?} without note {note}, stop {step}, {player:?}, {next}");
                let game = Game::new(command);
                FAIL_NOTE.set(Some((note, false)));
                STOP_AFTER.set(Some(step));
                let first = game.start(command);
                STOP_AFTER.set(None);
                reached |= FAIL_NOTE.take().is_none();
                let theirs = game.act(player);
                assert!(game.run(next).is_some());
                game.check_end(theirs, &case);
                first.is_none()
            });
            reached
        });
    }
}

type Failure = &'static std::thread::LocalKey<std::cell::Cell<Option<(usize, bool)>>>;

fn fail_everywhere(command: Command, (failure, player): (Failure, Player)) {
    for all in [false, true] {
        for next in NEXT {
            let failures = count(|number| {
                let case = format!("{command:?} failed at {number} {all} {player:?} {next}");
                let game = Game::new(command);
                let agreed = fs::read(game.state("wanted")).unwrap();
                failure.set(Some((number, all)));
                let code = game.start(command);
                let reached = failure.get().is_none_or(|(left, _)| left == 0);
                failure.set(None);
                if code != Some(0) {
                    let now = fs::read(game.state("wanted")).unwrap();
                    let installs = matches!(command, Command::First | Command::Update | Command::Back);
                    let still = installs && game.store().wanted().contains(&"800");
                    assert!(now == agreed || still, "agreement: {case}");
                }
                let theirs = game.act(player);
                assert!(game.run(next).is_some());
                game.check_next(command, player, next, &case);
                game.check_end(theirs, &case);
                reached
            });
            assert!(failures > 1, "{command:?} has only {failures}");
        }
    }
}

/// Runs `act` right before the move with this number.
fn before_move(number: usize, act: Box<dyn FnOnce()>) {
    BEFORE_MOVE.set(Some(match number {
        0 => act,
        _ => Box::new(move || before_move(number - 1, act)),
    }));
}

/// The player fills the empty place right before a move of ours.
fn race_everywhere(command: Command, (data, deleted): (&'static [u8], bool)) {
    for next in NEXT {
        for crash in [false, true] {
            let mut raced = false;
            count(|number| {
                let case = format!("{command:?} raced at {number} {crash} {deleted} {next}");
                let game = Game::new(command);
                let (movie, folder) = (game.movie(), game.game.clone());
                if deleted {
                    let _ = fs::remove_file(&movie);
                }
                before_move(
                    number,
                    Box::new(move || {
                        if !movie.exists() && !ours_by_content(&folder, data, deleted) {
                            put(&movie, data);
                            fs::write(movie.with_file_name("raced"), "").unwrap();
                        }
                        if crash {
                            std::panic::resume_unwind(Box::new("stopped"));
                        }
                    }),
                );
                game.start(command);
                let reached = BEFORE_MOVE.take().is_none();
                let theirs = fs::remove_file(game.movie().with_file_name("raced")).is_ok();
                raced |= theirs;
                let theirs = theirs.then_some(data);
                game.check_kept(theirs, &case);
                assert!(game.run(next).is_some());
                game.check_end(theirs, &case);
                reached
            });
            // Going back takes one movie away and moves nothing after that.
            assert!(raced || deleted || command == Command::Back, "{command:?} left no empty place");
        }
    }
}

#[test]
fn stopped_after_one_failed_note() {
    let player = [Player::Nothing, Player::Puts(NEWER), Player::Puts(OLDER)];
    for command in [Command::First, Command::Update, Command::Remove, Command::Cancel, Command::Back] {
        each(&player, stop_after_one_failed_note, command);
    }
}

#[test]
fn stopped_after_a_full_disk() {
    let player = [Player::Nothing, Player::Puts(NEWER), Player::Puts(OLDER)];
    for command in [Command::Remove, Command::Cancel] {
        each(&player, stop_after_full_disk, command);
    }
}

macro_rules! interruptions {
    ($($name:ident: $command:ident;)*) => {$(
        mod $name {
            use super::{Command::$command, *};
            #[test]
            fn stopped_before_every_change() {
                each(&PLAYER, stop_everywhere, $command);
            }
            #[test]
            fn stopped_twice() {
                let player = [Player::Nothing, Player::Puts(NEWER), Player::Puts(OLDER)];
                each(&player, stop_twice, $command);
            }
            #[test]
            fn with_every_move_failing() {
                each(&PLAYER.map(|p| (&FAIL_MOVE as Failure, p)), fail_everywhere, $command);
            }
            #[test]
            fn with_every_note_failing() {
                each(&PLAYER.map(|p| (&FAIL_NOTE as Failure, p)), fail_everywhere, $command);
            }
            #[test]
            fn with_every_deletion_failing() {
                each(&PLAYER.map(|p| (&FAIL_DELETE as Failure, p)), fail_everywhere, $command);
            }
            #[test]
            fn raced_before_every_move() {
                let data = [NEWER, OLDER, PLAYERS];
                each(&data.map(|d| (d, false)), race_everywhere, $command);
                each(&data.map(|d| (d, true)), race_everywhere, $command);
            }
        }
    )*};
}
interruptions! {
    first: First;
    update: Update;
    remove: Remove;
    cancel: Cancel;
    back: Back;
}
