//! Installed presets, resumable partial files and the record of what is ours.
use crate::folder::{volume_of_file, Folder, Incoming};
use crate::manifest::{self, Component, Item, Manifest};
use crate::platform;
use crate::source::Source;
use anyhow::{bail, ensure, Context, Result};
use renaissance_desktop::desktop_fs::{private_dir_builder, private_file};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::BTreeSet;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Seek, Write};
use std::path::{Path, PathBuf};
use std::thread;
use std::time::{Duration, Instant};

const MOVIES: &str = "modern-ui/hd-movies";
const STATE: &str = "modern-ui/hd-media";
const MAPS: &str = "modern-ui/local-maps";
const CATALOGUE: &str = "catalogue";
/// What the game reads: the pointer, a folder for each set and the parts.
const HD_STORE: &str = "modern-ui/hd-store";
const POINTER: &str = "active";
const PARTS: &str = "modern-ui/hd-store/parts";
/// The game leaves an empty file here for each part that it could not read. It
/// does not create the folder.
const REPORTS: &str = "modern-ui/hd-store/reports";
const MARKER: &str = ".quarantine";
/// In the private state: a part or a set on its way into the store, or out of it.
const UNPACKING: &str = "unpacking";
const MARGIN: u64 = 64 << 20;
const ATTEMPTS: u32 = 5;
/// Both as in the game.
pub const SET_LIMIT: u64 = 16 << 20;
const POINTER_LIMIT: u64 = 256;
/// A list of names for hundreds of sets of today's size.
const OWNED_LIMIT: u64 = 64 << 20;
const LOG_LIMIT: u64 = 64 << 10;

#[derive(Debug, PartialEq)]
pub enum Stop {
    NoSpace { missing: u64 },
    Checksum(String),
    Network(String),
    /// The service has too much to do, or takes a break. Later it may answer.
    Overloaded(String),
    /// Files cannot be moved here without the risk of replacing another one.
    UnsafeDrive,
    /// These movies wait until the player has moved another file away.
    Unresolved(String),
}

impl std::fmt::Display for Stop {
    fn fmt(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
        match self {
            Stop::NoSpace { missing: 0 } => write!(f, "the disk is full; free some space and try again"),
            Stop::NoSpace { missing } => write!(f, "not enough disk space: {missing} bytes short"),
            Stop::Checksum(name) => write!(f, "checksum mismatch: {name}"),
            Stop::Network(why) => write!(f, "download failed: {why}"),
            Stop::Overloaded(why) => write!(f, "the service is overloaded: {why}"),
            Stop::Unresolved(what) => write!(f, "{what}"),
            Stop::UnsafeDrive => write!(
                f,
                "this drive cannot move a file without the risk of replacing another one; nothing was changed"
            ),
        }
    }
}
impl std::error::Error for Stop {}

/// Nothing can be written before this many files have been deleted.
#[cfg(test)]
pub fn room_after_a_deletion() {
    FULL.set(FULL.get().and_then(|left| left.checked_sub(1)).filter(|left| *left > 0));
}

#[cfg(test)]
fn disk_is_full() -> io::Result<()> {
    if FULL.get().is_some() { Err(io::ErrorKind::StorageFull.into()) } else { Ok(()) }
}

#[cfg(test)]
thread_local! {
    pub static FULL: std::cell::Cell<Option<usize>> = const { std::cell::Cell::new(None) };
    pub static FLUSHED: std::cell::Cell<u64> = const { std::cell::Cell::new(0) };
}

/// Waits until the disk has it. Tests stop the helper thousands of times, but
/// never the computer, so they do not wait.
pub fn flush(file: &File) -> io::Result<()> {
    #[cfg(test)]
    {
        FLUSHED.set(FLUSHED.get() + 1);
        // Once in a while the tests should do what the helper does.
        static REAL: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
        if !REAL.get_or_init(|| std::env::var_os("HD_MEDIA_TEST_FLUSH").is_some()) {
            return Ok(());
        }
    }
    file.sync_all()
}

/// Of the files, without following a link.
fn size_below(folder: &Path) -> Result<u64> {
    let mut size = 0;
    for entry in fs::read_dir(folder)? {
        let entry = entry?;
        let found = entry.metadata()?;
        size += if found.is_dir() { size_below(&entry.path())? } else { found.len() };
    }
    Ok(size)
}

/// Starts one of our notes anew. A link under its name goes, not its target.
fn fresh(path: &Path) -> Result<File> {
    let _ = fs::remove_file(path);
    private_file(path, true)
}

/// Decides whether an open file has this content.
fn has(sha: &str) -> impl Fn(&mut File) -> Result<bool> + '_ {
    move |file| Ok(hash(file)? == sha)
}

/// Where a movie waits in the state folder while it is replaced or deleted.
/// Named after the movie, since two movies may have the same content.
fn slot(item: &Item, stage: &str) -> String {
    format!("{}-{}.{stage}", item.preset, item.name.to_ascii_lowercase())
}
/// The note of a move that only the player can end, one per movie.
fn unresolved(item: &Item) -> String {
    format!("unresolved-{}.json", slot(item, "").trim_end_matches('.'))
}
const UPDATING: &str = "updating";
const REMOVING: &str = "removing";
/// Our movie under this name, later emptied, says that its place is no longer
/// ours. This works on a full disk, where `installed.json` may not fit. The
/// name has the movie's SHA-256, so that no other file is taken for it.
fn mark(item: &Item) -> String {
    slot(item, &format!("{}.removed", item.sha256))
}

/// A move that has begun, one per preset. It is on the disk before the change
/// it describes and goes when `installed.json` tells the truth again. While it exists, nothing in the
/// movie's place is ours unless it is proven here or in `installed.json`.
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Pending {
    /// The movie on its way in, and the proof of that very file.
    newer: Option<(Item, String)>,
    /// Our movie that had this place before.
    older: Option<Item>,
}

impl Pending {
    /// The movie's place. None in a damaged note, which then decides nothing.
    fn place(&self) -> Option<&Item> {
        let newer = self.newer.as_ref().map(|(item, _)| item);
        let all: Vec<_> = newer.into_iter().chain(&self.older).collect();
        let first = *all.first()?;
        let sound = |item: &&Item| {
            let files = vec![(*item).clone()];
            item.same_place(first) && Manifest { format: 1, files }.check().is_ok()
        };
        all.iter().all(sound).then_some(first)
    }

}

#[cfg(test)]
thread_local! {
    /// Ends the process, as far as a test can, before this many more changes.
    pub static STOP_AFTER: std::cell::Cell<Option<usize>> = const { std::cell::Cell::new(None) };
    /// Lets this many more notes be written, then fails one or all of the rest.
    pub static FAIL_NOTE: std::cell::Cell<Option<(usize, bool)>> = const { std::cell::Cell::new(None) };
    /// The same for the files that test the drive.
    pub static FAIL_CHECK_FILE: std::cell::Cell<Option<(usize, bool)>> = const { std::cell::Cell::new(None) };
}

pub struct Store {
    state: PathBuf,
    state_rel: &'static str,
    shared: PathBuf,
    component: Component,
    maps: PathBuf,
    root: PathBuf,
    /// Replaces the disk's answer in tests and trials of a full disk.
    pub assume_free: Option<u64>,
    pub retry: Duration,
    /// Seen by this process; a game folder may be on another drive next time.
    moves_are_safe: std::cell::Cell<Option<u64>>,
    /// Lets a test change the game folder between a download and its use.
    #[cfg(test)]
    pub after_fetch: std::cell::Cell<Option<Box<dyn FnOnce()>>>,
}

#[derive(Debug, PartialEq)]
pub struct Preset {
    pub name: &'static str,
    pub files: usize,
    pub bytes: u64,
    /// Still to download, after installed files and partial ones.
    pub needed: u64,
    /// Bytes this helper installed or started, and may delete.
    pub removable: u64,
    /// The part of it that cancelling an unfinished download gives back.
    pub received: u64,
    /// The part of `received` that is in place as movies.
    movies: u64,
}

fn hash(file: &mut File) -> Result<String> {
    let mut hash = Sha256::new();
    io::copy(file, &mut hash)?;
    Ok(hex::encode(hash.finalize()))
}

fn tree_bytes(path: &Path) -> u64 {
    let Ok(entries) = fs::read_dir(path) else {
        return 0;
    };
    entries
        .flatten()
        .map(|entry| match entry.file_type() {
            Ok(kind) if kind.is_dir() => tree_bytes(&entry.path()),
            Ok(kind) if kind.is_file() => entry.metadata().map_or(0, |m| m.len()),
            _ => 0,
        })
        .sum()
}

pub(crate) fn fits(needed: u64, free: u64) -> Result<()> {
    if needed > 0 && needed + MARGIN > free {
        bail!(Stop::NoSpace {
            missing: needed + MARGIN - free
        });
    }
    Ok(())
}

pub fn is_full(error: &io::Error) -> bool {
    matches!(error.kind(), io::ErrorKind::StorageFull | io::ErrorKind::QuotaExceeded)
}

fn disk_full(error: io::Error) -> anyhow::Error {
    if is_full(&error) {
        Stop::NoSpace { missing: 0 }.into()
    } else {
        error.into()
    }
}

impl Store {
    #[cfg(test)]
    pub fn new(game: &Path) -> Result<Self> {
        Self::for_component(game, Component::Movies)
    }

    pub fn for_component(game: &Path, component: Component) -> Result<Self> {
        let root = std::path::absolute(game)?;
        ensure!(
            root.join("modern-ui").is_dir(),
            "not a game folder: {}",
            root.display()
        );
        let state_rel = match component {
            Component::Movies => STATE,
            Component::Portraits => "modern-ui/hd-media/portraits",
            Component::Slides => "modern-ui/hd-media/slides",
            Component::Textures => "modern-ui/hd-media/textures",
        };
        let store = Self {
            state: root.join(state_rel),
            state_rel,
            shared: root.join(STATE),
            component,
            maps: root.join(MAPS),
            root,
            assume_free: None,
            retry: Duration::from_secs(1),
            moves_are_safe: Default::default(),
            #[cfg(test)]
            after_fetch: Default::default(),
        };
        Ok(store)
    }

    /// Precedes every change on the disk that a crash could separate from the
    /// next one.
    pub(crate) fn step(&self) {
        #[cfg(test)]
        if let Some(left) = STOP_AFTER.get() {
            STOP_AFTER.set(left.checked_sub(1));
            if left == 0 {
                std::panic::resume_unwind(Box::new("stopped"));
            }
        }
    }

    /// Even a read must not follow a linked component state directory.
    fn check_path(&self, path: &Path) -> Result<()> {
        let mut at = self.root.clone();
        for part in path.strip_prefix(&self.root)? {
            at.push(part);
            match fs::symlink_metadata(&at) {
                Ok(metadata) => ensure!(metadata.is_dir(), "linked or non-directory folder: {}", at.display()),
                Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(()),
                Err(e) => return Err(e.into()),
            }
        }
        Ok(())
    }

    /// Check parents before creating any nested namespace.
    fn folder(&self, path: &Path) -> Result<()> {
        let mut at = self.root.clone();
        for part in path.strip_prefix(&self.root)? {
            at.push(part);
            match fs::symlink_metadata(&at) {
                Ok(metadata) => ensure!(metadata.is_dir(), "linked or non-directory folder: {}", at.display()),
                Err(e) if e.kind() == io::ErrorKind::NotFound => {
                    match private_dir_builder(false).create(&at) {
                        Ok(()) => (),
                        Err(e) if e.kind() == io::ErrorKind::AlreadyExists => (),
                        Err(e) => return Err(e.into()),
                    }
                    ensure!(fs::symlink_metadata(&at)?.is_dir(), "linked folder: {}", at.display());
                }
                Err(e) => return Err(e.into()),
            }
        }
        Ok(())
    }

    pub fn lock(&self) -> Result<Option<File>> {
        if self.component == Component::Textures {
            self.folder(&self.state)?;
            self.validate_layout(self.shared_volume()?)?;
            return self.open_checked(self.state_rel)?.context("texture state")?.texture_lock();
        }
        self.folder(&self.shared)?;
        platform::lock(&self.shared.join("lock"))
    }

    pub fn prepare(&self) -> Result<()> {
        self.folder(&self.state)
    }

    /// Compare actual held handles to the shared filesystem, not just paths
    /// with a common parent. A nested mount is not covered by its drive test.
    fn require_volume(folder: &Folder, expected: u64) -> Result<()> {
        ensure!(folder.volume().context(Stop::UnsafeDrive)? == expected, Stop::UnsafeDrive);
        Ok(())
    }

    fn shared_volume(&self) -> Result<u64> {
        let shared = Folder::open(&self.root, STATE)?.context("shared state folder")?;
        let volume = shared.volume().context(Stop::UnsafeDrive)?;
        if let Some(probed) = self.moves_are_safe.get() {
            ensure!(volume == probed, Stop::UnsafeDrive);
        }
        Ok(volume)
    }

    fn validate_layout(&self, volume: u64) -> Result<()> {
        // modern-ui is the parent for a not-yet-created target directory.
        let ui = Folder::open(&self.root, "modern-ui")?.context("modern-ui folder")?;
        Self::require_volume(&ui, volume)?;
        if let Some(state) = Folder::open(&self.root, self.state_rel)? {
            Self::require_volume(&state, volume)?;
        }
        if self.component == Component::Movies {
            if let Some(movies) = Folder::open(&self.root, MOVIES)? {
                Self::require_volume(&movies, volume)?;
            }
        }
        for preset in self.component.presets().iter().filter(|_| self.component != Component::Textures) {
            if let Some(target) = Folder::open(&self.root, &manifest::folder(preset))? {
                Self::require_volume(&target, volume)?;
            }
        }
        Ok(())
    }

    pub fn validate_volumes(&self) -> Result<()> {
        self.validate_layout(self.shared_volume()?)
    }

    fn open_checked(&self, relative: &str) -> Result<Option<Folder>> {
        let folder = Folder::open(&self.root, relative)?;
        if let Some(folder) = &folder {
            Self::require_volume(folder, self.shared_volume()?)?;
        }
        Ok(folder)
    }

    fn require_probed(&self, folder: &Folder) -> Result<()> {
        Self::require_volume(folder, self.moves_are_safe.get().context(Stop::UnsafeDrive)?)
    }

    /// A trial that used the earlier mixed state format is not a migration
    /// source. Refuse an identifiable foreign record, without rewriting it.
    pub fn validate_namespace(&self) -> Result<()> {
        self.check_path(&self.state)?;
        if self.component == Component::Textures { return Ok(()); }
        for name in ["manifest.json", "installed.json"] {
            if let Ok(data) = fs::read(self.state.join(name)) {
                if let Ok(manifest) = serde_json::from_slice::<Manifest>(&data) {
                    self.component.check(&manifest).context("mixed state is not supported; no migration is performed")?;
                }
            }
        }
        for name in ["wanted", "complete"] {
            if let Ok(data) = fs::read_to_string(self.state.join(name)) {
                ensure!(!data.split_whitespace().any(|p| manifest::preset(p).is_ok() && !self.component.includes(p)),
                    "foreign preset in {name}; no migration is performed");
            }
        }
        for p in manifest::PRESETS.into_iter().filter(|p| !self.component.includes(p)) {
            match self.state.join(format!("pending-{p}.json")).symlink_metadata() {
                Ok(_) => bail!("foreign pending note; no migration is performed"),
                Err(e) if e.kind() == io::ErrorKind::NotFound => (),
                Err(e) => return Err(e.into()),
            }
        }
        Ok(())
    }

    /// Replaces a note in one step that has reached the disk.
    fn write(&self, name: &str, data: impl AsRef<[u8]>) -> Result<()> {
        self.step();
        #[cfg(test)]
        crate::folder::countdown(&FAIL_NOTE)?;
        #[cfg(test)]
        disk_is_full()?;
        self.replace(&self.state, name, data.as_ref(), true)?;
        // Some network drives cannot do this for a folder.
        #[cfg(unix)]
        let _ = File::open(&self.state).and_then(|folder| flush(&folder));
        Ok(())
    }

    fn replace(&self, folder: &Path, name: &str, data: &[u8], sync: bool) -> Result<()> {
        self.folder(folder)?;
        if folder == self.state {
            self.open_checked(self.state_rel)?.context("state folder")?;
        }
        let temporary = folder.join(format!("{name}.new"));
        let mut file = fresh(&temporary)?;
        file.write_all(data)?;
        if sync {
            flush(&file)?;
        }
        drop(file);
        fs::rename(temporary, folder.join(name))?;
        Ok(())
    }

    pub fn progress(&self, stage: &str, preset: &str, done: u64, total: u64) {
        // The reader keeps its previous value if this one is missed.
        let text = format!("{stage} {preset} {done} {total}\n");
        if self.component != Component::Textures {
            let _ = self.replace(&self.shared, "progress", text.as_bytes(), false);
        }
    }

    /// Outcomes and failures for support, bounded to the last run or so.
    pub fn log(&self, message: impl std::fmt::Display) {
        eprintln!("{message}");
        if self.component == Component::Textures { return; }
        let path = self.shared.join("helper.log");
        if fs::metadata(&path).is_ok_and(|m| m.len() > LOG_LIMIT) {
            let _ = fs::rename(&path, self.shared.join("helper.previous.log"));
        }
        let now = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map_or(0, |t| t.as_secs());
        if self.folder(&self.shared).is_ok() {
            if let Ok(mut file) = OpenOptions::new().create(true).append(true).open(path) {
                let _ = writeln!(file, "{now} {message}");
            }
        }
    }

    pub fn free(&self) -> Result<u64> {
        self.assume_free
            .map_or_else(|| platform::free_space(&self.root.join("modern-ui")), Ok)
    }

    pub fn map_bytes(&self) -> u64 {
        tree_bytes(&self.maps)
    }

    pub fn cached(&self) -> Option<Manifest> {
        Manifest::parse(&fs::read(self.state.join("manifest.json")).ok()?).ok().filter(|m| self.component.check(m).is_ok())
    }

    /// The signed source list that was accepted last. All components share it.
    pub fn catalogue(&self) -> Result<Option<Vec<u8>>> {
        let file = match File::open(self.shared.join(CATALOGUE)) {
            Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(None),
            file => file?,
        };
        let mut data = Vec::new();
        file.take(crate::catalogue::LIMIT + 1).read_to_end(&mut data)?;
        Ok(Some(data))
    }

    /// Under the lock. The earlier one stays until the new one is complete.
    pub fn keep_catalogue(&self, data: &[u8]) -> Result<()> {
        self.step();
        #[cfg(test)]
        crate::folder::countdown(&FAIL_NOTE)?;
        #[cfg(test)]
        disk_is_full()?;
        self.replace(&self.shared, CATALOGUE, data, true)?;
        // Some network drives cannot do this for a folder.
        #[cfg(unix)]
        let _ = File::open(&self.shared).and_then(|folder| flush(&folder));
        Ok(())
    }

    pub fn cache(&self, data: &[u8]) -> Result<()> {
        self.component.check(&Manifest::parse(data)?)?;
        self.step();
        #[cfg(test)]
        crate::folder::countdown(&FAIL_NOTE)?;
        #[cfg(test)]
        disk_is_full()?;
        self.folder(&self.state)?;
        self.open_checked(self.state_rel)?.context("state folder")?;
        // A legacy movie-only refresh does not take the lock and still writes
        // manifest.json.new. Never use or unlink its temporary file.
        let time = std::time::UNIX_EPOCH.elapsed()?.as_nanos();
        let temporary = self.state.join(format!("manifest.json.{}-{time}.new", std::process::id()));
        let mut file = private_file(&temporary, true)?;
        let result = (|| -> Result<()> {
            file.write_all(data)?;
            flush(&file)?;
            drop(file);
            fs::rename(&temporary, self.state.join("manifest.json"))?;
            Ok(())
        })();
        if result.is_err() {
            let _ = fs::remove_file(&temporary);
        }
        result?;
        #[cfg(unix)]
        let _ = File::open(&self.state).and_then(|folder| flush(&folder));
        self.verify_cached_bytes(data)
    }

    /// Detect a competing refresh of a different list before applying it.
    /// A legacy different-list refresh can still happen afterwards; running
    /// that build concurrently is unsupported. Same-pin refreshes are identical.
    pub fn verify_cached_bytes(&self, data: &[u8]) -> Result<()> {
        ensure!(fs::read(self.state.join("manifest.json"))? == data,
            Stop::Network("manifest cache changed; stop the old helper and retry".into()));
        Ok(())
    }

    /// Files this helper has put in their place. An unreadable record owns
    /// nothing.
    fn installed(&self) -> Manifest {
        let mut installed = self.recorded();
        installed.files.retain(|i| !self.disowned(i));
        installed
    }

    fn disowned(&self, item: &Item) -> bool {
        let path = self.state.join(mark(item));
        path.symlink_metadata().is_ok_and(|m| {
            // Not emptied yet, or somebody else's file. If it cannot be read,
            // the place is not claimed either.
            let ours = || File::open(&path).map_or(true, |mut f| has(&item.sha256)(&mut f).unwrap_or(true));
            m.is_file() && (m.len() == 0 || (m.len() == item.bytes && ours()))
        })
    }

    fn recorded(&self) -> Manifest {
        let empty = Manifest {
            format: 1,
            files: Vec::new(),
        };
        fs::read(self.state.join("installed.json"))
            .ok()
            .and_then(|data| serde_json::from_slice::<Manifest>(&data).ok())
            .filter(|m| m.format == 1 && m.check().is_ok() && self.component.check(m).is_ok())
            .unwrap_or(empty)
    }

    /// Keeps the movies that only a `.removed` file disowns, so that this file
    /// is not forgotten. `settle_removed` drops both.
    fn record(&self, manifest: &Manifest) -> Result<()> {
        let mut all = manifest.clone();
        let removed = self.recorded().files.into_iter().filter(|i| self.disowned(i));
        all.files.extend(removed.filter(|i| manifest.index(i).is_none()));
        self.write_record(&all)
    }

    fn write_record(&self, manifest: &Manifest) -> Result<()> {
        self.component.check(manifest)?;
        self.write("installed.json", serde_json::to_vec_pretty(manifest)?)
    }

    fn target(&self, item: &Item) -> PathBuf {
        self.root.join(manifest::folder(&item.preset)).join(&item.name)
    }

    fn partial(&self, item: &Item) -> PathBuf {
        self.state.join(format!("{}.part", item.sha256))
    }

    /// SHA-256 names of the partial files this helper started. Any other file
    /// beside them belongs to somebody else.
    fn started(&self) -> Vec<String> {
        let text = if self.component == Component::Textures {
            self.texture_read("partials", manifest::MANIFEST_LIMIT).ok().flatten()
                .and_then(|bytes| String::from_utf8(bytes).ok()).unwrap_or_default()
        } else { fs::read_to_string(self.state.join("partials")).unwrap_or_default() };
        text.lines()
            .filter(|l| l.len() == 64 && l.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f')))
            .map(String::from)
            .collect()
    }

    fn record_started(&self, started: &[String]) -> Result<()> {
        let text: String = started.iter().map(|s| format!("{s}\n")).collect();
        self.write("partials", text)
    }

    fn pending(&self, preset: &str) -> Option<Pending> {
        self.note(&format!("pending-{preset}.json")).filter(|p| p.place().is_some_and(|item| item.preset == preset))
    }

    fn note(&self, name: &str) -> Option<Pending> {
        let pending: Pending = serde_json::from_slice(&fs::read(self.state.join(name)).ok()?).ok()?;
        pending.place().is_some().then_some(pending)
    }

    /// The movies of this preset whose place holds an unknown file.
    fn parked(&self, preset: &str) -> Vec<Pending> {
        let names = fs::read_dir(&self.state).into_iter().flatten().flatten();
        let mut names: Vec<_> = names
            .filter_map(|e| e.file_name().into_string().ok())
            .filter(|name| name.starts_with(&format!("unresolved-{preset}-")) && name.ends_with(".json"))
            .collect();
        names.sort();
        let notes = names.iter().filter_map(|name| {
            self.note(name).filter(|p| p.place().is_some_and(|i| i.preset == preset && unresolved(i) == **name))
        });
        notes.collect()
    }

    /// The helper leaves this movie's place alone until the player has.
    fn blocked(&self, item: &Item) -> bool {
        self.note(&unresolved(item)).is_some_and(|p| p.place().is_some_and(|i| i.same_place(item)))
    }

    fn unpark(&self, item: &Item) -> Result<()> {
        self.step();
        fs::remove_file(self.state.join(unresolved(item))).context("unresolved note")
    }

    /// What holds this preset up, for the log and the status.
    pub fn problems(&self, preset: &str) -> Vec<String> {
        let parked = self.parked(preset);
        let places = parked.iter().filter_map(Pending::place);
        places
            .map(|i| format!("{}/{}: another file is in its place; move it away to go on: {}", i.preset, i.name, self.target(i).display()))
            .collect()
    }

    /// Every note of a move that has not ended.
    fn notes(&self, preset: &str) -> Vec<Pending> {
        self.pending(preset).into_iter().chain(self.parked(preset)).collect()
    }

    pub fn unfinished(&self, preset: &str) -> bool {
        !self.notes(preset).is_empty()
    }

    /// Older movies that wait for their deletion after an update is recorded.
    fn leftover(&self, preset: &str, installed: &Manifest) -> u64 {
        let older = self.notes(preset).into_iter().filter_map(|p| p.older);
        let older = older.filter(|i| !installed.files.contains(i));
        older.map(|i| if self.lies_aside(&i) { i.bytes } else { 0 }).sum()
    }

    fn lies_aside(&self, item: &Item) -> bool {
        [UPDATING, REMOVING].iter().any(|stage| {
            fs::metadata(self.state.join(slot(item, stage))).is_ok_and(|m| m.len() == item.bytes)
        })
    }

    fn begin(&self, preset: &str, pending: &Pending) -> Result<()> {
        let name = format!("pending-{preset}.json");
        self.write(&name, serde_json::to_vec_pretty(pending)?)
    }

    fn finish(&self, preset: &str) -> Result<()> {
        self.step();
        match fs::remove_file(self.state.join(format!("pending-{preset}.json"))) {
            Err(e) if e.kind() != io::ErrorKind::NotFound => Err(e.into()),
            _ => Ok(()),
        }
    }

    /// Gives up a movie of ours that lies aside: its place is no longer ours
    /// before the movie is deleted. Without room for the record, the movie is
    /// emptied first and its new name says so until the record fits.
    fn disown(&self, state: &Folder, item: &Item, installed: &mut Manifest) -> Result<bool> {
        let older = Some(item.clone());
        installed.files.retain(|i| i != item);
        let known = self.pending(&item.preset);
        let known = known.is_some_and(|p| p.older.as_ref() == Some(item));
        let noted = known || self.begin(&item.preset, &Pending { newer: None, older }).is_ok();
        if noted && self.record(installed).is_ok() {
            let gone = self.clear_slots(state, item)?;
            self.finish(&item.preset)?;
            return Ok(gone);
        }
        let name = mark(item);
        for stage in [UPDATING, REMOVING] {
            let aside = slot(item, stage);
            if state.has_aside(&aside, &has(&item.sha256))? {
                self.step();
                state.mark(&aside, &name, &has(&item.sha256))?;
                state.sync();
                self.step();
                state.empty(&name)?;
                return Ok(true);
            }
        }
        Ok(false)
    }

    /// Records what the files left by `disown` say, and deletes them. Only the
    /// record or the pending note leads to such a file.
    fn settle_removed(&self, state: &Folder, preset: &str) -> Result<()> {
        let recorded = self.recorded();
        for item in recorded.of(preset).filter(|i| self.disowned(i)) {
            self.step();
            let name = mark(item);
            let mut file = File::open(self.state.join(&name))?;
            if file.metadata()?.len() > 0 {
                ensure!(has(&item.sha256)(&mut file)?, "not ours: {name}");
                drop(file); // Windows empties only a file that nobody has open.
                state.empty(&name)?;
            }
            // Leads to the file once the record no longer does.
            let older = Some(item.clone());
            self.begin(preset, &Pending { newer: None, older })?;
            let mut left = self.recorded();
            left.files.retain(|i| i != item);
            self.write_record(&left)?;
            self.step();
            state.forget(&name)?;
            self.finish(preset)?;
        }
        Ok(())
    }

    /// Deletes our file that waits aside for this movie.
    fn clear_slots(&self, state: &Folder, item: &Item) -> Result<bool> {
        let mut gone = false;
        for stage in [UPDATING, REMOVING] {
            self.step();
            gone |= state.clear_aside(&slot(item, stage), &has(&item.sha256))?;
        }
        Ok(gone)
    }

    /// Records a partial file as ours before it exists.
    fn claim(&self, item: &Item) -> Result<()> {
        let mut started = self.started();
        if started.contains(&item.sha256) {
            return Ok(());
        }
        ensure!(
            self.partial(item).symlink_metadata().is_err(),
            "not started by this helper: {}.part",
            item.sha256
        );
        started.push(item.sha256.clone());
        self.record_started(&started)
    }

    /// Deletes partial files we started and forgets them.
    fn drop_partials(&self, unwanted: impl Fn(&str) -> bool) -> Result<()> {
        let (gone, left): (Vec<_>, Vec<_>) = self.started().into_iter().partition(|s| unwanted(s));
        if gone.is_empty() {
            return Ok(());
        }
        self.validate_volumes()?;
        let state = self.open_checked(self.state_rel)?.context("state folder")?;
        for sha in gone {
            self.step();
            state.forget(&format!("{sha}.part"))?;
        }
        self.record_started(&left)
    }

    /// Presets the player agreed to that are not complete yet, next one first.
    pub fn wanted(&self) -> Vec<&'static str> {
        let text = if self.component == Component::Textures {
            self.texture_read("wanted", 64).ok().flatten()
                .and_then(|bytes| String::from_utf8(bytes).ok()).unwrap_or_default()
        } else { fs::read_to_string(self.state.join("wanted")).unwrap_or_default() };
        let mut wanted = Vec::new();
        for word in text.split_whitespace() {
            if let Some(preset) = self.component.presets().iter().copied().find(|p| *p == word) {
                if !wanted.contains(&preset) {
                    wanted.push(preset);
                }
            }
        }
        wanted
    }

    /// Presets that were complete once. Giving up an update must not cost them.
    fn completed(&self) -> Vec<String> {
        fs::read_to_string(self.state.join("complete"))
            .unwrap_or_default()
            .split_whitespace()
            .map(String::from)
            .collect()
    }

    fn complete(&self, preset: &str, yes: bool) -> Result<()> {
        let mut list = self.completed();
        if list.iter().any(|p| p == preset) == yes {
            return Ok(());
        }
        list.retain(|p| p != preset);
        if yes {
            list.push(preset.into());
        }
        self.write("complete", list.join(" ") + "\n")
    }

    pub fn want(&self, presets: &[&str]) -> Result<()> {
        ensure!(presets.iter().all(|p| self.component.includes(p)), "foreign wanted preset");
        self.write("wanted", presets.join(" ") + "\n")
    }

    /// A move of ours into this place has not ended. Whatever is there now has
    /// not been checked, or is not known.
    fn unsettled(&self, item: &Item, installed: &Manifest) -> bool {
        let newer = self.pending(&item.preset).and_then(|p| p.newer);
        self.blocked(item)
            || newer.is_some_and(|(newer, _)| newer.same_place(item) && !installed.files.contains(&newer))
    }

    /// The file is in place, either ours at this version or the player's own.
    fn settled(&self, item: &Item, installed: &Manifest) -> bool {
        if self.unsettled(item, installed) {
            return false;
        }
        let Ok(meta) = fs::symlink_metadata(self.target(item)) else {
            return false;
        };
        match installed.index(item).map(|at| &installed.files[at]) {
            Some(old) => meta.len() == old.bytes && old.sha256 == item.sha256,
            None => true,
        }
    }

    /// Bytes still to receive. A partial file serves one movie only, and none
    /// if it is in `gone`.
    fn needed<'a>(
        &self,
        items: impl Iterator<Item = &'a Item>,
        installed: &Manifest,
        gone: &BTreeSet<&str>,
    ) -> u64 {
        let mut used = gone.clone();
        let open = items.filter(|i| !self.settled(i, installed));
        open.map(|item| {
            if self.unsettled(item, installed) && fs::symlink_metadata(self.target(item)).is_ok() {
                return 1; // Probably here already; the next start decides.
            }
            let had = if used.insert(&item.sha256) { self.partial_bytes(item) } else { 0 };
            // A complete partial still has to be checked and moved.
            item.bytes.saturating_sub(had).max(1)
        })
        .sum()
    }

    /// Size of the partial files of these movies, each file once.
    fn partials<'a>(&self, items: impl Iterator<Item = &'a Item>) -> u64 {
        let mut seen = BTreeSet::new();
        items.filter(|i| seen.insert(&i.sha256)).map(|i| self.partial_bytes(i)).sum()
    }

    fn partial_bytes(&self, item: &Item) -> u64 {
        if !self.started().contains(&item.sha256) {
            return 0;
        }
        fs::symlink_metadata(self.partial(item)).map_or(0, |m| if m.is_file() { m.len() } else { 0 })
    }

    /// Partial files of ours that the current list does not have. The next
    /// removal deletes them, whatever its preset.
    pub fn stale_partials(&self) -> u64 {
        let list = self.cached();
        let listed = |sha: &str| list.iter().flat_map(|m| &m.files).any(|i| i.sha256 == sha);
        let sizes = self.started().into_iter().filter(|sha| !listed(sha)).map(|sha| {
            let file = self.state.join(format!("{sha}.part")).symlink_metadata();
            file.map_or(0, |m| if m.is_file() { m.len() } else { 0 })
        });
        sizes.sum()
    }

    pub fn presets(&self, manifest: Option<&Manifest>) -> Vec<Preset> {
        let installed = self.installed();
        let completed = self.completed();
        self.component.presets()
            .iter().copied()
            .map(|name| {
                let list = manifest.unwrap_or(&installed);
                let partial = self.partials(list.of(name));
                // An edited file is the player's; its size usually tells.
                let ours: u64 = installed
                    .of(name)
                    // A deletion that was interrupted still has to finish.
                    .filter(|i| self.lies_aside(i) || fs::metadata(self.target(i)).is_ok_and(|m| m.len() == i.bytes))
                    .map(|i| i.bytes)
                    .sum();
                let ours = ours + self.leftover(name, &installed);
                let kept = completed.iter().any(|p| p == name);
                let movies = if kept { 0 } else { ours };
                // Already taken off what another preset needs, so giving this
                // one up for that one gains nothing.
                let elsewhere = |i: &&Item| list.files.iter().any(|o| o.preset != name && o.sha256 == i.sha256);
                let shared = self.partials(list.of(name).filter(elsewhere));
                // Nothing to receive, but not finished either.
                let extra = manifest::movies(name) && !self.unlisted(list, name, &installed).is_empty();
                // A move that has not ended may be of a movie the list has lost.
                let extra = (extra && list.of(name).next().is_some()) || self.unfinished(name);
                Preset {
                    name,
                    files: list.of(name).count(),
                    bytes: list.of(name).map(|i| i.bytes).sum(),
                    needed: self.needed(list.of(name), &installed, &BTreeSet::new()).max(u64::from(extra)),
                    removable: ours + partial,
                    received: partial - shared + movies,
                    movies,
                }
            })
            .collect()
    }

    pub fn install(&self, sources: &[Source], manifest: &Manifest, preset: &str) -> Result<()> {
        ensure!(self.component.includes(preset), "foreign install preset");
        self.component.check(manifest)?;
        let mut items: Vec<_> = manifest.of(preset).collect();
        ensure!(!items.is_empty(), "preset {preset} is not available");
        self.folder(&self.shared)?;
        self.validate_volumes()?;
        self.folder(&self.state)?;
        self.folder(&self.root.join(manifest::folder(preset)))?;
        self.validate_volumes()?;
        // The caller goes on after a failure, so that other presets are served.
        if self.unfinished(preset) {
            self.settle(preset)?;
        }
        items.retain(|i| !self.blocked(i));
        let mut installed = self.installed();
        // Settle whose files these are before asking for space or a download.
        for item in &items {
            if !self.settled(item, &installed) {
                self.replaceable(item, &mut installed)?;
            }
        }
        let total: u64 = items.iter().map(|i| i.bytes).sum();
        let needed = self.needed(items.iter().copied(), &installed, &BTreeSet::new());
        let free = self.free()?;
        fits(needed, free)?;
        // Pictures are put in place one by one, each as soon as it is good.
        let whole = manifest::movies(preset);
        // Receive the whole preset before any of it replaces a movie. Each round
        // checks every file again, as it or the player's movies may have changed
        // during the downloads, until one round has nothing left to receive.
        let mut ready = items.clone();
        for round in 0.. {
            if !whole {
                break;
            }
            let (mut before, mut received) = (0, false);
            ready.clear();
            for item in &items {
                if !self.settled(item, &installed) {
                    received |= self.fetch(sources, item, before, total)?;
                    ready.push(item);
                }
                before += item.bytes;
                if round == 0 {
                    self.progress("download", preset, before, total);
                }
            }
            if !received {
                break;
            }
        }
        let mut before = 0;
        for item in ready {
            if !self.settled(item, &installed) {
                self.fetch(sources, item, if whole { total - item.bytes } else { before }, total)?;
                #[cfg(test)]
                if let Some(change) = self.after_fetch.take() {
                    change();
                }
                self.place(item, &mut installed)?;
            }
            before += item.bytes;
            if !whole {
                self.progress("download", preset, before, total);
            }
        }
        // Also of a movie whose place the player has filled meanwhile.
        items.retain(|i| !self.blocked(i));
        self.drop_partials(|sha| items.iter().any(|i| i.sha256 == sha))?;
        if whole {
            // Removed while the others were put in place: the next run gets it.
            let gone = items.iter().find(|i| !self.settled(i, &installed));
            ensure!(gone.is_none(), "removed during the installation: {gone:?}");
            self.drop_unlisted(manifest, preset, &mut installed)?;
        }
        let problems = self.problems(preset);
        ensure!(problems.is_empty(), Stop::Unresolved(problems.join("; ")));
        self.complete(preset, true)
    }

    /// True when something had to be received, false when the partial file was
    /// already complete and good.
    pub(crate) fn fetch(&self, sources: &[Source], item: &Item, before: u64, total: u64) -> Result<bool> {
        let mut last = Stop::Network("no source".into());
        for source in sources {
            let mut failures = 0;
            let mut clean = self.partial(item).symlink_metadata().is_err();
            loop {
                self.claim(item)?;
                let had = fs::metadata(self.partial(item)).map_or(0, |m| m.len());
                match self.attempt(source, item, before, total) {
                    Ok(true) => return Ok(had < item.bytes),
                    Ok(false) => {
                        // Bytes kept from an earlier run may be the bad ones.
                        self.drop_partials(|sha| sha == item.sha256)?;
                        last = Stop::Checksum(item.name.clone());
                        if clean {
                            break;
                        }
                        clean = true;
                    }
                    Err(e) => {
                        if e.downcast_ref::<Stop>().is_some() {
                            return Err(e);
                        }
                        self.log(format!("{}: {e:#}", item.name));
                        last = Stop::Network(format!("{e:#}"));
                        let now = fs::metadata(self.partial(item)).map_or(0, |m| m.len());
                        failures = if now > had { 1 } else { failures + 1 };
                        if failures >= ATTEMPTS {
                            break;
                        }
                        thread::sleep(self.retry * (1 << (failures - 1)));
                    }
                }
            }
        }
        bail!(last)
    }

    /// One request. True means the partial file is complete and matches.
    fn attempt(&self, source: &Source, item: &Item, before: u64, total: u64) -> Result<bool> {
        let path = self.partial(item);
        let mut options = OpenOptions::new();
        options.read(true).write(true).create(true).truncate(false);
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            options.mode(0o600).custom_flags(libc::O_NOFOLLOW);
        }
        let mut file = if self.component == Component::Textures {
            self.open_checked(self.state_rel)?.context("texture state")?.texture_partial(&format!("{}.part", item.sha256))?
        } else { options.open(&path)? };
        ensure!(volume_of_file(&file).context(Stop::UnsafeDrive)? == self.shared_volume()?, Stop::UnsafeDrive);
        if self.component == Component::Textures {
            ensure!(crate::folder::links(&file)? == 1 && file.metadata()?.is_file(), "not a private texture partial");
        }
        let mut hash = Sha256::new();
        // Reading everything also leaves the position where writing continues.
        let mut done = io::copy(&mut file, &mut hash)?;
        if done > item.bytes {
            return Ok(false);
        }
        if done < item.bytes {
            let mut body = match source.open(item, done) {
                Ok(body) => body,
                Err(e)
                    if matches!(
                        e.downcast_ref::<ureq::Error>(),
                        Some(ureq::Error::Status(416, _))
                    ) =>
                {
                    return Ok(false)
                }
                Err(e) => return Err(e),
            };
            if body.start != done {
                file.set_len(0)?;
                file.rewind()?;
                hash = Sha256::new();
                done = 0;
            }
            let mut buffer = vec![0; 256 << 10];
            let mut shown: Option<Instant> = None;
            loop {
                let n = body.reader.read(&mut buffer)?;
                if n == 0 {
                    break;
                }
                done += n as u64;
                if done > item.bytes {
                    file.set_len(0)?;
                    return Ok(false);
                }
                file.write_all(&buffer[..n]).map_err(disk_full)?;
                hash.update(&buffer[..n]);
                if shown.is_none_or(|t| t.elapsed() > Duration::from_millis(250)) {
                    self.progress("download", &item.preset, before + done, total);
                    shown = Some(Instant::now());
                }
            }
            ensure!(done == item.bytes, "connection closed early");
        }
        flush(&file).map_err(disk_full)?;
        Ok(hex::encode(hash.finalize()) == item.sha256)
    }

    /// True when the target is free or holds our own unchanged older file. A
    /// file the player changed is theirs from here on.
    fn replaceable(&self, item: &Item, installed: &mut Manifest) -> Result<bool> {
        let target = self.target(item);
        let Ok(meta) = target.symlink_metadata() else {
            return Ok(true);
        };
        let Some(at) = installed.index(item) else {
            return Ok(false);
        };
        if meta.is_file() && hash(&mut File::open(&target)?)? == installed.files[at].sha256 {
            return Ok(installed.files[at].sha256 != item.sha256);
        }
        installed.files.remove(at);
        self.record(installed)?;
        Ok(false)
    }

    /// Publishes a checked file. Only an unchanged file of ours is replaced.
    ///
    /// The movie counts as ours only once it is in place. If this stops before
    /// that is recorded, `settle` decides by the proof in its pending note.
    fn place(&self, item: &Item, installed: &mut Manifest) -> Result<()> {
        self.settle(&item.preset)?;
        *installed = self.installed();
        if self.blocked(item) {
            return Ok(());
        }
        if !self.replaceable(item, installed)? {
            return self.drop_partials(|sha| sha == item.sha256);
        }
        // Held open from here on, so the file cannot land outside the game.
        let state = self.open_checked(self.state_rel)?.context("state folder")?;
        let folder = self.open_checked(&manifest::folder(&item.preset))?
            .context("preset folder")?;
        self.check_drive()?;
        self.require_probed(&state)?;
        self.require_probed(&folder)?;
        let mut older = installed.index(item).map(|at| installed.files[at].clone());
        if older.is_some() && !folder.used(&item.name)? {
            // Somebody deleted ours, so whatever comes here next is not ours.
            older = None;
            installed.files.retain(|i| !i.same_place(item));
            self.record(installed)?;
        }
        // The download was closed since its check. Under this name the game
        // does not see it, so nothing has moved yet if it is wrong now. That is
        // no fault of the source, so the agreement stays. It is held open from
        // here on until it is recorded.
        let part = format!("{}.part", item.sha256);
        let incoming = state.incoming(&part, &has(&item.sha256))?;
        let mut incoming = incoming.with_context(|| format!("changed since its download: {}", item.name))?;
        let pending = Pending {
            newer: Some((item.clone(), incoming.proof.clone())),
            older: older.clone(),
        };
        self.begin(&item.preset, &pending)?;
        let moved = self.exchange(item, older.as_ref(), &state, &folder, &mut incoming);
        if let Err(e) = moved {
            drop(incoming); // Windows moves it back only when nobody has it open.
            // Puts the older movie back, or leaves the place to who took it.
            if let Err(e) = self.settle(&item.preset) {
                self.log(format!("settle {}: {e:#}", item.name));
            }
            *installed = self.installed();
            if self.blocked(item) {
                // The other movies do not have to wait for this one.
                self.log(format!("{}: {e:#}", item.name));
                return Ok(());
            }
            return Err(e);
        }
        // Checked in its place by this very move, so no proof is needed: some
        // drives number a moved file anew.
        installed.files.retain(|i| !i.same_place(item));
        installed.files.push(item.clone());
        self.record(installed)?;
        drop(incoming);
        if let Some(older) = &older {
            self.clear_slots(&state, older)?;
        }
        self.finish(&item.preset)?;
        self.drop_partials(|sha| sha == item.sha256)
    }

    /// The older movie steps aside until the new one is in place.
    fn exchange(
        &self,
        item: &Item,
        older: Option<&Item>,
        state: &Folder,
        folder: &Folder,
        incoming: &mut Incoming,
    ) -> Result<()> {
        if let Some(older) = older {
            self.step();
            folder.take(&item.name, state, &slot(item, UPDATING), &has(&older.sha256))?;
        }
        self.step();
        let part = format!("{}.part", item.sha256);
        let ours = folder.receive_ours(state, &part, &item.name, incoming, &|| self.step(), &has(&item.sha256))?;
        ensure!(ours, "changed while it was being moved: {}", item.name);
        folder.sync();
        state.sync();
        Ok(())
    }

    /// Ends a move of this preset that was interrupted, in either direction,
    /// and makes `installed.json` tell the truth. Only a proven file becomes
    /// ours; whatever else is in the place of a movie belongs to the player.
    pub fn settle(&self, preset: &str) -> Result<()> {
        let Some(state) = self.open_checked(self.state_rel)? else {
            return Ok(());
        };
        let waits = |item: &Item| {
            let paths = [UPDATING, REMOVING].map(|stage| self.state.join(slot(item, stage)));
            paths.iter().any(|p| p.symlink_metadata().is_ok())
        };
        ensure!(self.component.includes(preset), "foreign pending preset");
        let pending = self.pending(preset);
        let parked = self.parked(preset);
        let needs_moves = pending.is_some() || !parked.is_empty() || self.installed().of(preset).any(waits);
        if needs_moves {
            self.check_drive()?;
            self.require_probed(&state)?;
        }
        let folder = self.open_checked(&manifest::folder(preset))?;
        if needs_moves {
            if let Some(folder) = &folder {
                self.require_probed(folder)?;
            }
        }
        // First what the note describes, since the steps below write new ones
        // and it can be all that leads to a file of ours.
        if let Some(pending) = pending {
            if !self.settle_pending(&state, folder.as_ref(), &pending)? {
                // Makes room for the notes of the other movies.
                let item = pending.place().context("note")?;
                self.write(&unresolved(item), serde_json::to_vec_pretty(&pending)?)?;
            }
            self.finish(preset)?;
        }
        for note in parked {
            if self.settle_pending(&state, folder.as_ref(), &note)? {
                self.unpark(note.place().context("note")?)?;
            }
        }
        self.settle_removed(&state, preset)?;
        // Without its folder, a movie that lies aside has to wait.
        let Some(folder) = folder else {
            return Ok(());
        };
        let mut installed = self.installed();
        let items: Vec<_> = installed.of(preset).filter(|i| waits(i) && !self.blocked(i)).cloned().collect();
        for item in items {
            for aside in [UPDATING, REMOVING].map(|stage| slot(&item, stage)) {
                if !state.has_aside(&aside, &has(&item.sha256))? {
                    continue;
                }
                if !folder.used(&item.name)? {
                    self.step();
                    folder.put_back(&item.name, &state, &aside, &has(&item.sha256))?;
                    folder.sync();
                    continue;
                }
                // Ours lies aside, so the file in its place is not ours.
                self.disown(&state, &item, &mut installed)?;
                break;
            }
        }
        state.sync();
        Ok(())
    }

    /// Ends the move that this note describes. False when only the player can.
    fn settle_pending(&self, state: &Folder, folder: Option<&Folder>, pending: &Pending) -> Result<bool> {
        let mut installed = self.installed();
        if let Some((item, proof)) = &pending.newer {
            let older = pending.older.as_ref().filter(|older| installed.files.contains(older));
            let waiting = match older {
                Some(older) => state.has_aside(&slot(older, UPDATING), &has(&older.sha256))?,
                None => false,
            };
            let Some(folder) = folder else {
                // The older movie has no place to return to yet.
                return Ok(!waiting);
            };
            let ours = folder.is(&item.name, proof, &has(&item.sha256))?;
            let recorded = installed.files.contains(item);
            if ours && !recorded {
                installed.files.retain(|i| !i.same_place(item));
                installed.files.push(item.clone());
                self.record(&installed)?;
            } else if !ours && recorded && folder.used(&item.name)? {
                installed.files.retain(|i| i != item);
                self.record(&installed)?;
            } else if !ours && !recorded {
                if folder.used(&item.name)? && !self.settle_arrival(state, folder, pending, waiting)? {
                    return Ok(false);
                }
                if let Some(older) = older.filter(|_| waiting) {
                    if folder.used(&item.name)? {
                        // The player's own copy of the new movie.
                        self.disown(state, older, &mut installed)?;
                    } else {
                        self.step();
                        folder.put_back(&older.name, state, &slot(older, UPDATING), &has(&older.sha256))?;
                        folder.sync();
                        state.sync();
                    }
                }
            }
        }
        let Some(older) = &pending.older else {
            return Ok(true);
        };
        if !installed.files.contains(older) {
            // Replaced, deleted, or its place was taken: it is not needed.
            self.clear_slots(state, older)?;
        }
        if !self.recorded().files.contains(older) && self.disowned(older) {
            self.step();
            state.forget(&mark(older))?;
        }
        Ok(true)
    }

    /// Something is in the place that a movie was moving to, and it is not that
    /// movie. If it is the very file we moved, it was changed on the way and
    /// goes, so that the older movie can return. A good copy is the player's,
    /// and so is any file if none of ours has left its place for it. Otherwise
    /// nobody can tell: everything stays as it is.
    fn settle_arrival(&self, state: &Folder, folder: &Folder, pending: &Pending, waiting: bool) -> Result<bool> {
        let (item, proof) = pending.newer.as_ref().context("note")?;
        let part = format!("{}.part", item.sha256);
        let any = |_: &mut File| Ok(true);
        if folder.is(&item.name, proof, &any)? {
            self.step();
            folder.send_back(&item.name, proof, state, &part)?;
            folder.sync();
            state.sync();
            return Ok(true);
        }
        if folder.incoming(&item.name, &has(&item.sha256))?.is_some() {
            return Ok(true);
        }
        if waiting {
            return Ok(false);
        }
        let older = |file: &mut File| Ok(pending.older.is_some() && Some(hash(file)?) == pending.older.as_ref().map(|i| i.sha256.clone()));
        Ok(state.is(&part, proof, &any)? || folder.incoming(&item.name, &older)?.is_some())
    }

    /// Stops before anything is given up if `preset` would still not fit.
    pub fn check_replacement(&self, manifest: &Manifest, preset: &str, old: &[&str]) -> Result<()> {
        let presets = self.presets(Some(manifest));
        // Giving up the old presets deletes their partial files, also one that
        // the new preset could have used.
        let given_up = || manifest.files.iter().filter(|i| old.contains(&i.preset.as_str()));
        let gone = given_up().map(|i| i.sha256.as_str()).collect();
        let needed = self.needed(manifest.of(preset), &self.installed(), &gone);
        let movies: u64 = presets.iter().filter(|p| old.contains(&p.name)).map(|p| p.movies).sum();
        fits(needed, self.free()? + movies + self.partials(given_up()))
    }

    /// Refuses a drive where installing could replace somebody's file.
    pub fn check_drive(&self) -> Result<()> {
        let (probe, relative) = if self.component == Component::Textures {
            (&self.state, self.state_rel)
        } else { (&self.shared, STATE) };
        self.folder(probe)?;
        let state = Folder::open(&self.root, relative)?.context("state folder")?;
        let volume = state.volume().context(Stop::UnsafeDrive)?;
        self.validate_layout(volume)?;
        // A private probe is not permission to move files across volumes.
        if self.component == Component::Textures {
            ensure!(volume == self.shared_volume()?, Stop::UnsafeDrive);
        }
        if let Some(probed) = self.moves_are_safe.get() {
            ensure!(volume == probed, Stop::UnsafeDrive);
            return Ok(());
        }
        // Names of their own, so they meet neither another file nor a leftover.
        let time = std::time::UNIX_EPOCH.elapsed()?.as_nanos();
        let name = format!("drive-check-{}-{time}", std::process::id());
        let (taken, moved) = (format!("{name}.taken"), format!("{name}.moved"));
        let create = |name: &str| -> Result<()> {
            #[cfg(test)]
            crate::folder::countdown(&FAIL_CHECK_FILE)?;
            #[cfg(test)]
            disk_is_full()?;
            Ok(private_file(&probe.join(name), true)?.write_all(name.as_bytes())?)
        };
        // Without room for them nothing is moved: a note in their place could be
        // the one that the drive replaces.
        let full = |e: anyhow::Error| match e.downcast_ref().is_some_and(is_full) {
            true => Stop::NoSpace { missing: 0 }.into(),
            false => e,
        };
        let result = create(&name)
            .and_then(|_| create(&taken))
            .map_err(full)
            .and_then(|_| state.check_refusal(&name, &taken))
            // Some drives refuse a taken name, but cannot move to a free one.
            .and_then(|_| state.receive(&state, &name, &moved));
        let clean = [&name, &taken, &moved].map(|name| state.forget(name));
        result?;
        clean.into_iter().collect::<Result<()>>()?;
        self.moves_are_safe.set(Some(volume));
        Ok(())
    }

    /// Ends an agreement and deletes what was received for it. A preset that
    /// was complete before only loses its unfinished update.
    ///
    /// The agreement goes last: if this fails, it is still in force.
    pub fn cancel(&self, preset: &str) -> Result<u64> {
        ensure!(self.component.includes(preset), "foreign cancel preset");
        self.validate_volumes()?;
        if !self.completed().iter().any(|p| p == preset) {
            return self.remove(preset);
        }
        self.settle(preset)?;
        for other in self.component.presets().iter().copied().filter(|p| *p != preset) {
            if let Err(e) = self.settle(other) {
                if matches!(e.downcast_ref::<Stop>(), Some(Stop::UnsafeDrive)) {
                    return Err(e);
                }
                self.log(format!("settle {other}: {e:#}"));
            }
        }
        let mut freed = 0;
        for item in self.cached().iter().flat_map(|m| m.of(preset)) {
            freed += self.partial_bytes(item);
            self.drop_partials(|sha| sha == item.sha256)?;
        }
        self.unwant(preset)?;
        Ok(freed)
    }

    fn unwant(&self, preset: &str) -> Result<()> {
        let mut wanted = self.wanted();
        wanted.retain(|p| *p != preset);
        self.want(&wanted)
    }

    /// Deletes these movies of ours where they are unchanged and gives them up.
    fn take_out(&self, items: Vec<Item>, installed: &mut Manifest, folder: Option<&Folder>, state: &Folder) -> Result<u64> {
        let mut freed = 0;
        for item in items {
            let taken = if let Some(folder) = folder.filter(|_| !self.blocked(&item)) {
                self.step();
                let aside = slot(&item, REMOVING);
                let taken = folder.take(&item.name, state, &aside, &has(&item.sha256))?;
                folder.sync();
                taken.is_some()
            } else {
                // Left aside when the preset folder itself is gone, or when an
                // unknown file has the place, which stays.
                true
            };
            if !taken {
                installed.files.retain(|i| *i != item);
            } else if self.disown(state, &item, installed)? {
                freed += item.bytes;
            }
        }
        Ok(freed)
    }

    /// Our movies of this preset that the list does not have.
    fn unlisted(&self, manifest: &Manifest, preset: &str, installed: &Manifest) -> Vec<Item> {
        installed.of(preset).filter(|i| manifest.index(i).is_none() && !self.blocked(i)).cloned().collect()
    }

    /// Going back to an earlier list must also undo what the later one added.
    fn drop_unlisted(&self, manifest: &Manifest, preset: &str, installed: &mut Manifest) -> Result<()> {
        if self.unlisted(manifest, preset, installed).is_empty() {
            return Ok(());
        }
        self.settle(preset)?;
        *installed = self.installed();
        let folder = self.open_checked(&manifest::folder(preset))?.context("preset folder")?;
        let state = self.open_checked(self.state_rel)?.context("state folder")?;
        self.check_drive()?;
        self.require_probed(&state)?;
        self.require_probed(&folder)?;
        let items = self.unlisted(manifest, preset, installed);
        self.take_out(items, installed, Some(&folder), &state)?;
        self.record(installed)?;
        self.settle(preset)
    }

    /// Deletes our unchanged files of a preset and returns the bytes freed.
    ///
    /// The agreement goes last: if this fails, it is still in force. No note has
    /// to fit on a full disk before the deletion has freed it.
    pub fn remove(&self, preset: &str) -> Result<u64> {
        ensure!(self.component.includes(preset), "foreign remove preset");
        self.validate_volumes()?;
        // A linked folder stops everything here, before the first deletion.
        // The player's own pictures share a folder with ours, so that one stays.
        let movies = if manifest::movies(preset) {
            self.open_checked(MOVIES)?
        } else {
            None
        };
        let folder = self.open_checked(&manifest::folder(preset))?;
        let state = self.open_checked(self.state_rel)?.context("state folder")?;
        let leftover = self.leftover(preset, &self.installed());
        self.settle(preset)?;
        let mut installed = self.installed();
        let items: Vec<_> = installed.of(preset).cloned().collect();
        if !items.is_empty() {
            self.check_drive()?;
            self.require_probed(&state)?;
            if let Some(folder) = &folder {
                self.require_probed(folder)?;
            }
            if let Some(movies) = &movies {
                self.require_probed(movies)?;
            }
        }
        let freed = self.take_out(items, &mut installed, folder.as_ref(), &state)?;
        // Also those of an earlier list, which nothing can complete any more.
        let list = self.cached();
        let other = |sha: &str| list.iter().flat_map(|m| &m.files).any(|i| i.preset != preset && i.sha256 == sha);
        let listed = |sha: &str| list.iter().any(|m| m.of(preset).any(|i| i.sha256 == sha));
        self.drop_partials(|sha| listed(sha) || !other(sha))?;
        drop(folder);
        // Succeeds only when nothing of the player's is left inside.
        if let Some(movies) = movies {
            let _ = movies.remove_empty(preset);
        }
        self.record(&installed)?;
        // Nothing of ours waits for these places any more.
        for note in self.parked(preset) {
            if let Some(older) = note.older.as_ref().filter(|i| !self.disowned(i)) {
                self.clear_slots(&state, older)?;
            }
            self.unpark(note.place().context("note")?)?;
        }
        self.settle(preset)?;
        self.complete(preset, false)?;
        self.unwant(preset)?;
        Ok(freed + leftover)
    }

    /// Drops our partial files that no listed movie refers to any more.
    pub fn tidy(&self, manifest: &Manifest) -> Result<()> {
        let unlisted = |sha: &str| !manifest.files.iter().any(|i| i.sha256 == sha);
        if let Err(e) = self.drop_partials(unlisted) {
            if matches!(e.downcast_ref::<Stop>(), Some(Stop::UnsafeDrive)) {
                return Err(e);
            }
            self.log(format!("tidy: {e:#}"));
        }
        Ok(())
    }

    // Textures have their own private cache and content-addressed transfers.
    pub(crate) fn texture_read(&self, name: &str, limit: u64) -> Result<Option<Vec<u8>>> {
        let Some(folder) = self.open_checked(self.state_rel)? else { return Ok(None); };
        let Some(file) = folder.read(name)? else { return Ok(None); };
        let mut data = Vec::new();
        file.take(limit + 1).read_to_end(&mut data)?;
        ensure!(data.len() as u64 <= limit, "texture cache exceeds its bound");
        Ok(Some(data))
    }

    pub(crate) fn texture_write(&self, name: &str, data: &[u8]) -> Result<()> {
        ensure!(self.component == Component::Textures, "not texture state");
        self.write(name, data)
    }

    pub(crate) fn texture_complete(&self, item: &Item) -> Result<bool> {
        let Some(folder) = self.open_checked(self.state_rel)? else { return Ok(false); };
        let Some(mut file) = folder.read(&item.sha256)? else { return Ok(false); };
        Ok(file.metadata()?.len() == item.bytes && has(&item.sha256)(&mut file)?)
    }

    pub(crate) fn texture_open(&self, item: &Item) -> Result<File> {
        let state = self.open_checked(self.state_rel)?.context("texture state")?;
        let mut file = state.read(&item.sha256)?.with_context(|| format!("not received: {}", item.name))?;
        let whole = file.metadata()?.len() == item.bytes && has(&item.sha256)(&mut file)?;
        ensure!(whole, Stop::Checksum(item.name.clone()));
        file.rewind()?;
        Ok(file)
    }

    pub(crate) fn part_present(&self, id: &str) -> Result<bool> {
        let Some(parts) = self.open_checked(PARTS)? else { return Ok(false) };
        if !parts.used(id)? {
            return Ok(false);
        }
        ensure!(self.root.join(PARTS).join(id).symlink_metadata()?.is_dir(), "something else is in the place of part {id}");
        Ok(true)
    }

    /// Deletes what an interrupted run left. It is never continued.
    pub(crate) fn part_clear(&self) -> Result<()> {
        self.check_path(&self.state)?;
        let path = self.state.join(UNPACKING);
        match path.symlink_metadata() {
            Ok(found) => {
                ensure!(found.is_dir(), "not our folder: {}", path.display());
                Ok(fs::remove_dir_all(&path)?)
            }
            Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(()),
            Err(e) => Err(e.into()),
        }
    }

    /// A new folder. Anything in its place is an error.
    pub(crate) fn part_scratch(&self) -> Result<PathBuf> {
        self.prepare()?;
        self.step();
        let path = self.state.join(UNPACKING);
        private_dir_builder(false).create(&path)?;
        Ok(path)
    }

    /// Gives the complete folder its final name in one step.
    pub(crate) fn part_publish(&self, id: &str) -> Result<()> {
        self.publish(PARTS, id)
    }

    fn publish(&self, place: &str, name: &str) -> Result<()> {
        self.step();
        // The game lists the parts also when there are none yet.
        self.folder(&self.root.join(PARTS))?;
        self.folder(&self.root.join(REPORTS))?;
        let state = self.open_checked(self.state_rel)?.context("texture state")?;
        let store = self.open_checked(place)?.context("HD store")?;
        self.require_probed(&state)?;
        self.require_probed(&store)?;
        self.step();
        store.receive_folder(&state, UNPACKING, name)?;
        self.step();
        store.sync();
        state.sync();
        Ok(())
    }

    /// The set in the store under this name. None when there is none; an error
    /// when the game would refuse the folder.
    pub(crate) fn set_read(&self, sha: &str) -> Result<Option<Vec<u8>>> {
        let Some(folder) = self.open_checked(&format!("{HD_STORE}/{sha}"))? else { return Ok(None) };
        let mut data = Vec::new();
        let file = folder.read("set.json")?.with_context(|| format!("no set in {sha}"))?;
        file.take(SET_LIMIT + 1).read_to_end(&mut data)?;
        ensure!(hex::encode(Sha256::digest(&data)) == sha, "damaged set {sha}");
        ensure!(!folder.used("manifest.json")?, "two kinds of pack in {sha}");
        Ok(Some(data))
    }

    /// The manifest of a pack in the form before the sets.
    pub(crate) fn older_pack(&self, name: &str) -> Result<Option<Vec<u8>>> {
        let Some(folder) = self.open_checked(&format!("{HD_STORE}/{name}"))? else { return Ok(None) };
        if folder.used("set.json")? {
            return Ok(None);
        }
        let Some(file) = folder.read("manifest.json")? else { return Ok(None) };
        let mut data = Vec::new();
        file.take(SET_LIMIT + 1).read_to_end(&mut data)?;
        Ok(Some(data))
    }

    /// Puts the index of a set beside the parts. The game does not see it before
    /// the pointer names it.
    pub(crate) fn set_publish(&self, sha: &str, set: &[u8]) -> Result<()> {
        ensure!(hex::encode(Sha256::digest(set)) == sha, "not the bytes of set {sha}");
        if self.set_read(sha)?.is_some() {
            return Ok(());
        }
        self.check_drive()?;
        self.part_clear()?;
        let file = self.part_scratch()?.join("set.json");
        self.step();
        let mut file = private_file(&file, true)?;
        file.write_all(set).map_err(disk_full)?;
        flush(&file).map_err(disk_full)?;
        drop(file);
        self.publish(HD_STORE, sha)
    }

    /// The set or older pack that the game opens at its next start, and the one
    /// before it. Empty when the game would find nothing, too.
    pub(crate) fn pointer(&self) -> Result<Vec<String>> {
        let Some(store) = self.open_checked(HD_STORE)? else { return Ok(Vec::new()) };
        let Some(file) = store.read(POINTER)? else {
            ensure!(!store.used(POINTER)?, "something else is in the place of the HD pointer");
            return Ok(Vec::new());
        };
        let mut data = Vec::new();
        file.take(POINTER_LIMIT + 1).read_to_end(&mut data)?;
        let names: Vec<String> = serde_json::from_slice(&data).unwrap_or_default();
        let sound = data.len() as u64 <= POINTER_LIMIT && names.len() <= 2 && names.iter().all(|n| manifest::digest(n));
        Ok(if sound { names } else { Vec::new() })
    }

    /// One step for the game: it finds the old names or the new ones.
    pub(crate) fn pointer_write(&self, names: &[String]) -> Result<()> {
        self.check_drive()?;
        let state = self.open_checked(self.state_rel)?.context("texture state")?;
        let store = self.open_checked(HD_STORE)?.context("HD store")?;
        self.require_probed(&state)?;
        self.require_probed(&store)?;
        ensure!(store.read(POINTER)?.is_some() || !store.used(POINTER)?, "something else is in the place of the HD pointer");
        let new = self.state.join("active.new");
        let mut file = fresh(&new)?;
        file.write_all(&[&serde_json::to_vec(names)?[..], b"\n"].concat()).map_err(disk_full)?;
        flush(&file).map_err(disk_full)?;
        drop(file);
        self.step();
        fs::rename(new, self.root.join(HD_STORE).join(POINTER))?;
        self.step();
        store.sync();
        Ok(())
    }

    /// The next start of the game shows the original graphics.
    pub(crate) fn pointer_clear(&self) -> Result<()> {
        let Some(store) = self.open_checked(HD_STORE)? else { return Ok(()) };
        self.step();
        store.forget(POINTER)?;
        store.sync();
        Ok(())
    }

    /// Takes a part or a set of ours out of the store in one step, then deletes
    /// it. Returns the size of its files.
    fn take_away(&self, place: &str, name: &str) -> Result<u64> {
        self.part_clear()?;
        let Some(store) = self.open_checked(place)? else { return Ok(0) };
        if !store.used(name)? {
            return Ok(0);
        }
        ensure!(self.root.join(place).join(name).symlink_metadata()?.is_dir(), "something else is in the place of {name}");
        self.prepare()?;
        self.check_drive()?;
        let state = self.open_checked(self.state_rel)?.context("texture state")?;
        self.require_probed(&state)?;
        self.require_probed(&store)?;
        self.step();
        state.receive_folder(&store, name, UNPACKING)?;
        self.step();
        state.sync();
        store.sync();
        let size = size_below(&self.state.join(UNPACKING))?;
        self.part_clear()?;
        Ok(size)
    }

    /// A set, a part, or both of this name.
    pub(crate) fn bytes_in_store(&self, name: &str) -> u64 {
        [HD_STORE, PARTS].iter().map(|place| tree_bytes(&self.root.join(place).join(name))).sum()
    }

    /// Transfer files of ours, and what an interrupted step has set aside.
    pub(crate) fn received_bytes(&self) -> u64 {
        let size = |name: String| self.state.join(name).symlink_metadata().map_or(0, |m| if m.is_file() { m.len() } else { 0 });
        let files: u64 = self.started().into_iter().map(|sha| size(format!("{sha}.part")) + size(sha)).sum();
        files + tree_bytes(&self.state.join(UNPACKING))
    }

    pub(crate) fn part_take_away(&self, id: &str) -> Result<u64> {
        self.take_away(PARTS, id)
    }

    /// Deletes a part of ours where it is, without writing anything. If this
    /// stops half-way, the manifest is gone and `part_cut` tells.
    pub(crate) fn part_delete_in_place(&self, id: &str) -> Result<u64> {
        let place = format!("{PARTS}/{id}");
        let Some(folder) = self.open_checked(&place)? else { return Ok(0) };
        let size = size_below(&self.root.join(&place))?;
        self.step();
        folder.forget("manifest.json")?;
        folder.sync();
        self.step();
        // Windows does not delete a folder that is held open.
        drop(folder);
        fs::remove_dir_all(self.root.join(place))?;
        Ok(size)
    }

    /// The folder of a part is there, but its manifest is not.
    pub(crate) fn part_cut(&self, id: &str) -> Result<bool> {
        let folder = self.open_checked(&format!("{PARTS}/{id}"))?;
        folder.map_or(Ok(false), |folder| Ok(!folder.used("manifest.json")?))
    }

    pub(crate) fn set_take_away(&self, sha: &str) -> Result<u64> {
        self.take_away(HD_STORE, sha)
    }

    /// One file of a part, if it is an ordinary file of at most this size.
    pub(crate) fn part_file(&self, id: &str, name: &str, limit: u64) -> Result<Option<Vec<u8>>> {
        let (folder, file) = name.rsplit_once('/').map_or((String::new(), name), |(f, n)| (format!("/{f}"), n));
        let Some(folder) = self.open_checked(&format!("{PARTS}/{id}{folder}"))? else { return Ok(None) };
        let Some(file) = folder.read(file)? else { return Ok(None) };
        let mut data = Vec::new();
        file.take(limit + 1).read_to_end(&mut data)?;
        Ok((data.len() as u64 <= limit).then_some(data))
    }

    /// Parts that the game could not read since the last repair.
    pub(crate) fn marked(&self) -> Result<BTreeSet<String>> {
        if self.open_checked(REPORTS)?.is_none() {
            return Ok(BTreeSet::new());
        }
        let mut ids = BTreeSet::new();
        for entry in fs::read_dir(self.root.join(REPORTS))? {
            let name = entry?.file_name();
            ids.extend(name.to_str().and_then(|n| n.strip_suffix(MARKER)).filter(|id| manifest::digest(id)).map(String::from));
        }
        Ok(ids)
    }

    /// The names of all files of a part, in the form of its manifest.
    pub(crate) fn part_names(&self, id: &str) -> Result<BTreeSet<String>> {
        fn walk(at: &Path, prefix: &str, names: &mut BTreeSet<String>) -> Result<()> {
            for entry in fs::read_dir(at)? {
                let entry = entry?;
                let name = entry.file_name().into_string().map_err(|n| anyhow::anyhow!("a foreign name: {n:?}"))?;
                let full = format!("{prefix}{name}");
                if entry.file_type()?.is_dir() {
                    walk(&entry.path(), &format!("{full}/"), names)?;
                // macOS keeps attributes in "._" files on FAT and exFAT.
                } else if !name.starts_with("._") {
                    names.insert(full);
                }
            }
            Ok(())
        }
        let place = format!("{PARTS}/{id}");
        self.open_checked(&place)?.context("no part")?;
        let mut names = BTreeSet::new();
        walk(&self.root.join(place), "", &mut names)?;
        Ok(names)
    }

    pub(crate) fn unmark(&self, id: &str) -> Result<()> {
        let Some(reports) = self.open_checked(REPORTS)? else { return Ok(()) };
        self.step();
        reports.forget(&format!("{id}{MARKER}"))
    }

    pub(crate) fn removing(&self) -> Result<bool> {
        Ok(self.texture_read(REMOVING, 16)?.is_some())
    }

    pub(crate) fn set_removing(&self, on: bool) -> Result<()> {
        if on {
            return self.texture_write(REMOVING, b"1\n");
        }
        self.step();
        match self.open_checked(self.state_rel)? {
            Some(state) => state.forget(REMOVING),
            None => Ok(()),
        }
    }

    /// What nobody uses any more: reports on parts that are gone, also of a game
    /// that was running, and empty folders.
    pub(crate) fn store_tidy(&self) -> Result<()> {
        for id in self.marked()? {
            if !self.part_present(&id)? {
                self.unmark(&id)?;
            }
        }
        for (folder, name) in [(HD_STORE, "reports"), (HD_STORE, "parts"), ("modern-ui", "hd-store")] {
            if let Some(folder) = self.open_checked(folder)? {
                let _ = folder.remove_empty(name);
            }
        }
        Ok(())
    }

    /// Records parts and sets as ours before they get their names, so that a
    /// removal can tell them from others.
    pub(crate) fn claim_in_store<'a>(&self, names: impl Iterator<Item = &'a str>) -> Result<()> {
        let mut owned = self.owned()?;
        let before = owned.len();
        owned.extend(names.map(String::from));
        if owned.len() == before {
            return Ok(());
        }
        self.record_owned(&owned)
    }

    pub(crate) fn record_owned(&self, owned: &BTreeSet<String>) -> Result<()> {
        let text: String = owned.iter().map(|n| format!("{n}\n")).collect();
        self.texture_write("owned", text.as_bytes())
    }

    pub(crate) fn owned(&self) -> Result<BTreeSet<String>> {
        let data = self.texture_read("owned", OWNED_LIMIT)?.unwrap_or_default();
        let text = String::from_utf8(data)?;
        ensure!(text.lines().all(manifest::digest), "damaged record of the HD store");
        Ok(text.lines().map(String::from).collect())
    }

    /// Deletes received files of ours, complete or not. The record goes last.
    pub(crate) fn texture_drop(&self, unwanted: impl Fn(&str) -> bool) -> Result<()> {
        let (gone, left): (Vec<_>, Vec<_>) = self.started().into_iter().partition(|sha| unwanted(sha));
        if gone.is_empty() {
            return Ok(());
        }
        let state = self.open_checked(self.state_rel)?.context("texture state")?;
        for sha in gone {
            self.step();
            state.forget(&format!("{sha}.part"))?;
            state.forget(&sha)?;
        }
        self.record_started(&left)
    }

    pub(crate) fn texture_received(&self, item: &Item) -> Result<u64> {
        if self.texture_complete(item)? { return Ok(item.bytes); }
        if !self.started().contains(&item.sha256) { return Ok(0); }
        let Some(folder) = self.open_checked(self.state_rel)? else { return Ok(0); };
        let Some(mut file) = folder.read(&format!("{}.part", item.sha256))? else { return Ok(0); };
        let size = file.metadata()?.len();
        if size == item.bytes && !has(&item.sha256)(&mut file)? { return Ok(0); }
        Ok(if size <= item.bytes { size } else { 0 })
    }

    pub(crate) fn texture_fetch_set(&self, source: &Source, item: &Item) -> Result<Vec<u8>> {
        self.prepare()?;
        self.fetch(std::slice::from_ref(source), item, 0, item.bytes)?;
        let data = self.texture_read(&format!("{}.part", item.sha256), item.bytes)?.context("missing checked set")?;
        ensure!(data.len() as u64 == item.bytes && hex::encode(Sha256::digest(&data)) == item.sha256, Stop::Checksum(item.name.clone()));
        self.texture_write("set.json", &data)?;
        self.drop_partials(|sha| sha == item.sha256)?;
        Ok(data)
    }

    pub(crate) fn texture_finish(&self, item: &Item) -> Result<()> {
        let state = self.open_checked(self.state_rel)?.context("texture state")?;
        self.check_drive()?;
        self.require_probed(&state)?;
        let part = format!("{}.part", item.sha256);
        if self.texture_complete(item)? {
            // A crash after a successful move can leave a claim, not a second file.
            return Ok(());
        }
        ensure!(!state.used(&item.sha256)?, "unverified existing texture transfer");
        let ours = |f: &mut File| Ok(f.metadata()?.len() == item.bytes && has(&item.sha256)(f)?);
        let mut incoming = state.incoming(&part, &ours)?.context("unverified texture transfer")?;
        ensure!(state.receive_ours(&state, &part, &item.sha256, &mut incoming, &|| self.step(), &ours)?, "texture transfer changed while moved");
        state.sync();
        Ok(())
    }

    /// Ends the agreement. Needs no space.
    pub(crate) fn end_agreement(&self) -> Result<()> {
        self.step();
        match self.open_checked(self.state_rel)? {
            Some(state) => state.forget("wanted"),
            None => Ok(()),
        }
    }

    /// Deletes notes that can be had again, where not even a small one fits.
    pub(crate) fn make_room(&self) -> Result<()> {
        if let Some(state) = self.open_checked(self.state_rel)? {
            for name in ["set.json", "manifest.json", "active.new", "removing.new"] {
                state.forget(name)?;
            }
        }
        Ok(())
    }

    /// Returns the bytes freed.
    pub(crate) fn texture_cancel(&self, remove: bool) -> Result<u64> {
        ensure!(self.component == Component::Textures, "not texture state");
        if let Err(e) = self.part_clear() {
            // Not a reason to keep the agreement.
            self.log(format!("{e:#}"));
        }
        let Some(state) = self.open_checked(self.state_rel)? else { return Ok(0); };
        let (mut keep, mut freed) = (Vec::new(), 0);
        for sha in self.started() {
            let partial = format!("{sha}.part");
            freed += match state.read(&partial)? { Some(f) => f.metadata()?.len(), None => 0 };
            state.forget(&partial)?;
            if let Some(mut f) = state.read(&sha)? {
                let size = f.metadata()?.len();
                let valid = has(&sha)(&mut f)?;
                drop(f);
                if valid && remove { state.forget(&sha)?; freed += size; }
                else if valid { keep.push(sha); }
            }
        }
        if keep.len() != self.started().len() {
            self.record_started(&keep)?;
        }
        self.end_agreement()?;
        Ok(freed)
    }

}

pub fn context(game: &Path, component: Component) -> Result<Store> {
    Store::for_component(game, component).context("game folder")
}
