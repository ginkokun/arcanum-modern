//! Installed presets, resumable partial files and the record of what is ours.
use crate::folder::Folder;
use crate::manifest::{Item, Manifest, PRESETS};
use crate::platform;
use crate::source::Source;
use anyhow::{bail, ensure, Context, Result};
use renaissance_desktop::desktop_fs::{mkdir, private_file};
use sha2::{Digest, Sha256};
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Seek, Write};
use std::path::{Path, PathBuf};
use std::thread;
use std::time::{Duration, Instant};

const MOVIES: &str = "modern-ui/hd-movies";
const STATE: &str = "modern-ui/hd-media";
const MAPS: &str = "modern-ui/local-maps";
const MARGIN: u64 = 64 << 20;
const ATTEMPTS: u32 = 5;
const LOG_LIMIT: u64 = 64 << 10;

#[derive(Debug, PartialEq)]
pub enum Stop {
    NoSpace { missing: u64 },
    Checksum(String),
    Network(String),
    /// Files cannot be moved here without the risk of replacing another one.
    UnsafeDrive,
}

impl std::fmt::Display for Stop {
    fn fmt(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
        match self {
            Stop::NoSpace { missing } => write!(f, "not enough disk space: {missing} bytes short"),
            Stop::Checksum(name) => write!(f, "checksum mismatch: {name}"),
            Stop::Network(why) => write!(f, "download failed: {why}"),
            Stop::UnsafeDrive => write!(
                f,
                "this drive cannot move a file without the risk of replacing another one; nothing was changed"
            ),
        }
    }
}
impl std::error::Error for Stop {}

/// Starts one of our notes anew. A link under its name goes, not its target.
fn fresh(path: &Path) -> Result<File> {
    let _ = fs::remove_file(path);
    private_file(path, true)
}

/// Where a movie waits in the state folder while it is replaced or deleted.
/// Named after the movie, since two movies may have the same content.
fn slot(item: &Item, stage: &str) -> String {
    format!("{}-{}.{stage}", item.preset, item.name.to_ascii_lowercase())
}
const UPDATING: &str = "updating";
const REMOVING: &str = "removing";

pub struct Store {
    movies: PathBuf,
    state: PathBuf,
    maps: PathBuf,
    root: PathBuf,
    /// Replaces the disk's answer in tests and trials of a full disk.
    pub assume_free: Option<u64>,
    pub retry: Duration,
    /// Lets a test change the game folder between a download and its use.
    #[cfg(test)]
    pub after_fetch: std::cell::Cell<Option<Box<dyn FnOnce()>>>,
    /// Ends an update while the older movie is aside.
    #[cfg(test)]
    pub stop_update: std::cell::Cell<bool>,
}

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

fn fits(needed: u64, free: u64) -> Result<()> {
    if needed > 0 && needed + MARGIN > free {
        bail!(Stop::NoSpace {
            missing: needed + MARGIN - free
        });
    }
    Ok(())
}

fn disk_full(error: io::Error) -> anyhow::Error {
    if error.kind() == io::ErrorKind::StorageFull {
        Stop::NoSpace { missing: 0 }.into()
    } else {
        error.into()
    }
}

impl Store {
    pub fn new(game: &Path) -> Result<Self> {
        let root = std::path::absolute(game)?;
        ensure!(
            root.join("modern-ui").is_dir(),
            "not a game folder: {}",
            root.display()
        );
        Ok(Self {
            movies: root.join(MOVIES),
            state: root.join(STATE),
            maps: root.join(MAPS),
            root,
            assume_free: None,
            retry: Duration::from_secs(1),
            #[cfg(test)]
            after_fetch: Default::default(),
            #[cfg(test)]
            stop_update: Default::default(),
        })
    }

    /// Creates a folder we write into, refusing a link that leads elsewhere.
    fn folder(&self, path: &Path) -> Result<()> {
        mkdir(path)?;
        let mut at = self.root.clone();
        for part in path.strip_prefix(&self.root)? {
            at.push(part);
            ensure!(
                fs::symlink_metadata(&at)?.is_dir(),
                "linked folder: {}",
                at.display()
            );
        }
        Ok(())
    }

    pub fn lock(&self) -> Result<Option<File>> {
        self.folder(&self.state)?;
        platform::lock(&self.state.join("lock"))
    }

    fn write(&self, name: &str, data: impl AsRef<[u8]>) -> Result<()> {
        self.folder(&self.state)?;
        let temporary = self.state.join(format!("{name}.new"));
        fresh(&temporary)?.write_all(data.as_ref())?;
        fs::rename(temporary, self.state.join(name))?;
        Ok(())
    }

    pub fn progress(&self, stage: &str, preset: &str, done: u64, total: u64) {
        // The reader keeps its previous value if this one is missed.
        let _ = self.write("progress", format!("{stage} {preset} {done} {total}\n"));
    }

    /// Outcomes and failures for support, bounded to the last run or so.
    pub fn log(&self, message: impl std::fmt::Display) {
        eprintln!("{message}");
        let path = self.state.join("helper.log");
        if fs::metadata(&path).is_ok_and(|m| m.len() > LOG_LIMIT) {
            let _ = fs::rename(&path, self.state.join("helper.previous.log"));
        }
        let now = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map_or(0, |t| t.as_secs());
        if self.folder(&self.state).is_ok() {
            if let Ok(mut file) = OpenOptions::new().create(true).append(true).open(path) {
                let _ = writeln!(file, "{now} {message}");
            }
        }
    }

    pub fn free(&self) -> Result<u64> {
        self.assume_free
            .map_or_else(|| platform::free_space(&self.root), Ok)
    }

    pub fn map_bytes(&self) -> u64 {
        tree_bytes(&self.maps)
    }

    pub fn cached(&self) -> Option<Manifest> {
        Manifest::parse(&fs::read(self.state.join("manifest.json")).ok()?).ok()
    }

    pub fn cache(&self, data: &[u8]) -> Result<()> {
        self.write("manifest.json", data)
    }

    /// Files this helper installed. An unreadable record owns nothing.
    fn installed(&self) -> Manifest {
        let empty = Manifest {
            format: 1,
            files: Vec::new(),
        };
        fs::read(self.state.join("installed.json"))
            .ok()
            .and_then(|data| serde_json::from_slice::<Manifest>(&data).ok())
            .filter(|m| m.format == 1 && m.check().is_ok())
            .unwrap_or(empty)
    }

    fn record(&self, manifest: &Manifest) -> Result<()> {
        self.write("installed.json", serde_json::to_vec_pretty(manifest)?)
    }

    fn target(&self, item: &Item) -> PathBuf {
        self.movies.join(&item.preset).join(&item.name)
    }

    fn partial(&self, item: &Item) -> PathBuf {
        self.state.join(format!("{}.part", item.sha256))
    }

    /// SHA-256 names of the partial files this helper started. Any other file
    /// beside them belongs to somebody else.
    fn started(&self) -> Vec<String> {
        fs::read_to_string(self.state.join("partials"))
            .unwrap_or_default()
            .lines()
            .filter(|l| l.len() == 64 && l.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f')))
            .map(String::from)
            .collect()
    }

    /// Reaches the disk before any partial file does, so that a power cut
    /// cannot leave one of ours without its record.
    fn record_started(&self, started: &[String]) -> Result<()> {
        let text: String = started.iter().map(|s| format!("{s}\n")).collect();
        self.folder(&self.state)?;
        let temporary = self.state.join("partials.new");
        let mut file = fresh(&temporary)?;
        file.write_all(text.as_bytes())?;
        file.sync_all()?;
        drop(file);
        fs::rename(temporary, self.state.join("partials"))?;
        // Some network drives cannot do this for a folder.
        #[cfg(unix)]
        let _ = File::open(&self.state).and_then(|folder| folder.sync_all());
        Ok(())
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
        let state = Folder::open(&self.root, STATE)?.context("state folder")?;
        for sha in gone {
            state.forget(&format!("{sha}.part"))?;
        }
        self.record_started(&left)
    }

    /// Presets the player agreed to that are not complete yet, next one first.
    pub fn wanted(&self) -> Vec<&'static str> {
        let text = fs::read_to_string(self.state.join("wanted")).unwrap_or_default();
        let mut wanted = Vec::new();
        for word in text.split_whitespace() {
            if let Some(preset) = PRESETS.into_iter().find(|p| *p == word) {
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
        self.write("wanted", presets.join(" ") + "\n")
    }

    /// The file is in place, either ours at this version or the player's own.
    fn settled(&self, item: &Item, installed: &Manifest) -> bool {
        let Ok(meta) = fs::symlink_metadata(self.target(item)) else {
            return false;
        };
        match installed.index(item).map(|at| &installed.files[at]) {
            Some(old) => meta.len() == old.bytes && old.sha256 == item.sha256,
            None => true,
        }
    }

    fn needed(&self, item: &Item, installed: &Manifest) -> u64 {
        if self.settled(item, installed) {
            return 0;
        }
        // A complete partial still has to be checked and moved.
        item.bytes.saturating_sub(self.partial_bytes(item)).max(1)
    }

    fn partial_bytes(&self, item: &Item) -> u64 {
        if !self.started().contains(&item.sha256) {
            return 0;
        }
        fs::symlink_metadata(self.partial(item)).map_or(0, |m| if m.is_file() { m.len() } else { 0 })
    }

    pub fn presets(&self, manifest: Option<&Manifest>) -> Vec<Preset> {
        let installed = self.installed();
        let completed = self.completed();
        PRESETS
            .into_iter()
            .map(|name| {
                let list = manifest.unwrap_or(&installed);
                let partial: u64 = list.of(name).map(|i| self.partial_bytes(i)).sum();
                // An edited file is the player's; its size usually tells.
                let ours: u64 = installed
                    .of(name)
                    .filter(|i| {
                        // A deletion that was interrupted still has to finish.
                        let aside = |stage| self.state.join(slot(i, stage));
                        [self.target(i), aside(UPDATING), aside(REMOVING)]
                            .iter()
                            .any(|p| fs::metadata(p).is_ok_and(|m| m.len() == i.bytes))
                    })
                    .map(|i| i.bytes)
                    .sum();
                let kept = completed.iter().any(|p| p == name);
                Preset {
                    name,
                    files: list.of(name).count(),
                    bytes: list.of(name).map(|i| i.bytes).sum(),
                    needed: list.of(name).map(|i| self.needed(i, &installed)).sum(),
                    removable: ours + partial,
                    received: partial + if kept { 0 } else { ours },
                }
            })
            .collect()
    }

    pub fn install(&self, sources: &[Source], manifest: &Manifest, preset: &str) -> Result<()> {
        let items: Vec<_> = manifest.of(preset).collect();
        ensure!(!items.is_empty(), "preset {preset} is not available");
        self.folder(&self.state)?;
        self.folder(&self.movies)?;
        self.folder(&self.movies.join(preset))?;
        let mut installed = self.installed();
        // Settle whose files these are before asking for space or a download.
        for item in &items {
            if !self.settled(item, &installed) {
                self.replaceable(item, &mut installed)?;
            }
        }
        let total: u64 = items.iter().map(|i| i.bytes).sum();
        let needed: u64 = items.iter().map(|i| self.needed(i, &installed)).sum();
        let free = self.free()?;
        fits(needed, free)?;
        let mut before = 0;
        for item in items {
            if !self.settled(item, &installed) {
                self.fetch(sources, item, before, total)?;
                #[cfg(test)]
                if let Some(change) = self.after_fetch.take() {
                    change();
                }
                self.place(item, &mut installed)?;
            }
            before += item.bytes;
            self.progress("download", preset, before, total);
        }
        self.complete(preset, true)
    }

    fn fetch(&self, sources: &[Source], item: &Item, before: u64, total: u64) -> Result<()> {
        let mut last = Stop::Network("no source".into());
        for source in sources {
            let mut failures = 0;
            let mut clean = self.partial(item).symlink_metadata().is_err();
            loop {
                self.claim(item)?;
                let had = fs::metadata(self.partial(item)).map_or(0, |m| m.len());
                match self.attempt(source, item, before, total) {
                    Ok(true) => return Ok(()),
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
        let mut file = options.open(&path)?;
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
        file.sync_all().map_err(disk_full)?;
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
        let hash = if meta.is_file() {
            hash(&mut File::open(&target)?)?
        } else {
            String::new()
        };
        if hash == item.sha256 {
            // An update stopped between the rename and its record.
            installed.files[at] = item.clone();
        } else if hash == installed.files[at].sha256 {
            return Ok(true);
        } else {
            installed.files.remove(at);
        }
        self.record(installed)?;
        Ok(false)
    }

    /// Publishes a checked file. Only an unchanged file of ours is replaced.
    fn place(&self, item: &Item, installed: &mut Manifest) -> Result<()> {
        if !self.replaceable(item, installed)? {
            return self.drop_partials(|sha| sha == item.sha256);
        }
        // Held open from here on, so the file cannot land outside the game.
        let state = Folder::open(&self.root, STATE)?.context("state folder")?;
        let folder = Folder::open(&self.root, &format!("{MOVIES}/{}", item.preset))?
            .context("preset folder")?;
        // A new file is recorded first, so it never lacks an owner. An update
        // is recorded last; `replaceable` recognizes either version until then.
        let old = installed.index(item);
        if old.is_none() {
            installed.files.push(item.clone());
            self.record(installed)?;
        }
        // The older movie steps aside until the new one is in place. After an
        // interruption here, `restore` finds it.
        let sha = old.map(|at| installed.files[at].sha256.clone());
        let aside = slot(item, UPDATING);
        let older = |file: &mut File| Ok(Some(hash(file)?) == sha);
        if old.is_some() {
            folder.take(&item.name, &state, &aside, &older)?;
        }
        #[cfg(test)]
        if self.stop_update.get() {
            bail!("stopped");
        }
        if let Err(e) = folder.receive(&state, &format!("{}.part", item.sha256), &item.name) {
            if old.is_some() {
                folder.restore(&item.name, &state, &aside, &older)?;
            }
            return Err(e);
        }
        if let Some(at) = old {
            state.clear_aside(&aside, &older)?;
            installed.files[at] = item.clone();
            self.record(installed)?;
        }
        self.drop_partials(|sha| sha == item.sha256)
    }

    /// Stops before anything is given up if `preset` would still not fit.
    pub fn check_replacement(&self, manifest: &Manifest, preset: &str, old: &[&str]) -> Result<()> {
        let presets = self.presets(Some(manifest));
        let needed = presets.iter().filter(|p| p.name == preset);
        let freed = presets.iter().filter(|p| old.contains(&p.name));
        fits(
            needed.map(|p| p.needed).sum(),
            self.free()? + freed.map(|p| p.received).sum::<u64>(),
        )
    }

    /// Refuses a drive where installing could replace somebody's file.
    pub fn check_drive(&self) -> Result<()> {
        self.folder(&self.state)?;
        let state = Folder::open(&self.root, STATE)?.context("state folder")?;
        // A name of its own, so it neither meets another file nor a leftover.
        let time = std::time::UNIX_EPOCH.elapsed()?.as_nanos();
        let name = format!("drive-check-{}-{time}", std::process::id());
        private_file(&self.state.join(&name), true)?;
        state.check_moves(&name)
    }

    /// Puts back movies that an interrupted update or removal left aside.
    pub fn restore(&self) -> Result<()> {
        let Some(state) = Folder::open(&self.root, STATE)? else {
            return Ok(());
        };
        for item in self.installed().files {
            for aside in [UPDATING, REMOVING].map(|stage| slot(&item, stage)) {
                if self.state.join(&aside).symlink_metadata().is_err() {
                    continue;
                }
                let path = format!("{MOVIES}/{}", item.preset);
                if let Some(folder) = Folder::open(&self.root, &path)? {
                    let ours = |file: &mut File| Ok(hash(file)? == item.sha256);
                    folder.restore(&item.name, &state, &aside, &ours)?;
                }
            }
        }
        Ok(())
    }

    /// Ends an agreement and deletes what was received for it. A preset that
    /// was complete before only loses its unfinished update.
    pub fn cancel(&self, preset: &str) -> Result<u64> {
        if !self.completed().iter().any(|p| p == preset) {
            return self.remove(preset);
        }
        self.restore()?;
        let mut freed = 0;
        for item in self.cached().iter().flat_map(|m| m.of(preset)) {
            freed += self.partial_bytes(item);
            self.drop_partials(|sha| sha == item.sha256)?;
        }
        let mut wanted = self.wanted();
        wanted.retain(|p| *p != preset);
        self.want(&wanted)?;
        Ok(freed)
    }

    /// Deletes our unchanged files of a preset and returns the bytes freed.
    pub fn remove(&self, preset: &str) -> Result<u64> {
        let mut installed = self.installed();
        let mut freed = 0;
        let wanted: Vec<_> = self.wanted().into_iter().filter(|p| *p != preset).collect();
        // Deleting is what frees a full disk, so notes that do not fit wait for it.
        let unwanted = self.want(&wanted);
        let listed = self.cached();
        // A linked folder stops everything here, before the first deletion.
        let movies = Folder::open(&self.root, MOVIES)?;
        let folder = Folder::open(&self.root, &format!("{MOVIES}/{preset}"))?;
        let state = Folder::open(&self.root, STATE)?.context("state folder")?;
        let items: Vec<_> = installed.of(preset).cloned().collect();
        for item in items {
            // Either version is ours if an update stopped before its record.
            let newer = listed.as_ref().and_then(|m| Some(&m.files[m.index(&item)?]));
            let ours = |file: &mut File| {
                let hash = hash(file)?;
                Ok(hash == item.sha256 || newer.is_some_and(|i| i.sha256 == hash))
            };
            // Also when the preset folder itself is gone.
            let mut gone = state.clear_aside(&slot(&item, UPDATING), &ours)?;
            gone |= state.clear_aside(&slot(&item, REMOVING), &ours)?;
            if let Some(folder) = &folder {
                gone |= folder.remove_file(&item.name, &state, &slot(&item, REMOVING), &ours)?;
            }
            if gone {
                freed += item.bytes;
            }
            installed.files.retain(|i| *i != item);
            let _ = self.record(&installed);
        }
        if let Some(manifest) = listed {
            let of_preset = |sha: &str| manifest.of(preset).any(|i| i.sha256 == sha);
            self.drop_partials(of_preset)?;
        }
        drop(folder);
        // Succeeds only when nothing of the player's is left inside.
        if let Some(movies) = movies {
            let _ = movies.remove_empty(preset);
        }
        self.record(&installed)?;
        self.complete(preset, false)?;
        if unwanted.is_err() {
            self.want(&wanted)?;
        }
        Ok(freed)
    }

    /// Drops our partial files that no listed movie refers to any more.
    pub fn tidy(&self, manifest: &Manifest) {
        let unlisted = |sha: &str| !manifest.files.iter().any(|i| i.sha256 == sha);
        if let Err(e) = self.drop_partials(unlisted) {
            self.log(format!("tidy: {e:#}"));
        }
    }
}

pub fn context(game: &Path) -> Result<Store> {
    Store::new(game).context("game folder")
}
