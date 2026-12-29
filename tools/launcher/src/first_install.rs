//! First installation into a game folder. Its journal has a directory of its
//! own, which no released updater opens: they would roll it back by a rule that
//! deletes files without proof that the updater put them there.
//!
//! A published file is ours only if its staged copy is gone, it is the very file
//! that was staged, and it still has the bytes of the package. A drive may keep
//! the times of a file that is rewritten at once, and a copy has the same bytes,
//! so neither proof is enough alone. Whatever is not proved stays.
use super::*;
use anyhow::bail;
use renaissance_desktop::file_identity::{proof, volume_of_file};
use std::collections::BTreeSet;
use std::time::SystemTime;

#[path = "game_status.rs"]
mod game_status;
use game_status::{game_status, GameStatus};

#[path = "uninstall.rs"]
pub mod uninstall;

const DIR: &str = ".renaissance-install";
const OWNER: &[u8] = b"Arcanum Renaissance first install v1\n";
const UNSAFE_DRIVE: &str = "this drive cannot be installed to safely";
const UNFINISHED: &str = "Installation did not finish. Run the installer again.";
const RUNNING: &str = "Close Arcanum Renaissance first.";
const CANNOT_TELL: &str =
    "Cannot check whether Arcanum Renaissance is running. Nothing was changed.";
const PRESENT: &str = "Renaissance is already here; start it to update.";
const HALF_REMOVED: &str =
    "Renaissance is only partly here. Remove the rest first: --uninstall <game folder>";
/// FAT keeps the time of a change in steps of two seconds.
const LONGEST_WAIT: Duration = Duration::from_secs(5);

#[derive(Serialize, Deserialize)]
#[serde(rename_all = "PascalCase", deny_unknown_fields)]
struct FirstJournal {
    format: u32,
    kind: String,
    version: String,
    folders: Vec<String>,
    files: Vec<FirstFile>,
}

#[derive(Serialize, Deserialize)]
#[serde(rename_all = "PascalCase", deny_unknown_fields)]
struct FirstFile {
    name: String,
    /// Identity of the staged file. Empty: the target was there before us.
    proof: String,
    sha256: String,
}

/// What an earlier installation left, and what became of it.
#[derive(Debug, PartialEq)]
enum Recovery {
    Nothing,
    Completed,
    /// The published files that stay because they are not proved to be ours.
    RolledBack(Vec<String>),
}

enum Target {
    Absent,
    Ours(File),
    Kept(&'static str),
}

fn regular(path: &Path) -> Result<Option<File>> {
    let Some(meta) = metadata(path)? else {
        return Ok(None);
    };
    ensure!(meta.is_file(), "not a regular file: {}", path.display());
    #[cfg(unix)]
    let file = {
        use std::os::unix::fs::OpenOptionsExt;
        fs::OpenOptions::new()
            .read(true)
            .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
            .open(path)?
    };
    #[cfg(windows)]
    let file = open_windows(path, false, false)?;
    ensure!(
        file.metadata()?.is_file(),
        "not a regular file: {}",
        path.display()
    );
    Ok(Some(file))
}

#[cfg(windows)]
fn open_windows(path: &Path, dir: bool, delete: bool) -> Result<File> {
    use std::os::windows::fs::{MetadataExt, OpenOptionsExt};
    use windows_sys::Win32::Foundation::GENERIC_READ;
    use windows_sys::Win32::Storage::FileSystem::{
        FILE_ATTRIBUTE_REPARSE_POINT, FILE_FLAG_BACKUP_SEMANTICS, FILE_FLAG_OPEN_REPARSE_POINT,
        FILE_SHARE_READ, FILE_SHARE_WRITE,
    };
    const DELETE: u32 = 0x0001_0000;
    let file = fs::OpenOptions::new()
        .access_mode(GENERIC_READ | if delete { DELETE } else { 0 })
        .share_mode(FILE_SHARE_READ | if dir { FILE_SHARE_WRITE } else { 0 })
        .custom_flags(FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT)
        .open(path)?;
    let meta = file.metadata()?;
    ensure!(
        meta.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT == 0
            && if dir { meta.is_dir() } else { meta.is_file() },
        "linked or special path: {}",
        path.display()
    );
    Ok(file)
}

fn open_dir(path: &Path) -> Result<File> {
    ensure!(directory(path)?, "missing directory: {}", path.display());
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        Ok(fs::OpenOptions::new()
            .read(true)
            .custom_flags(libc::O_DIRECTORY | libc::O_NOFOLLOW)
            .open(path)?)
    }
    #[cfg(windows)]
    open_windows(path, true, false)
}

/// The tests cut the program and not the power, so they need no wait for the
/// drive itself, which takes long on macOS.
fn flush(file: &File) -> io::Result<()> {
    #[cfg(all(test, unix))]
    {
        use std::os::fd::AsRawFd;
        // SAFETY: the file is open.
        if unsafe { libc::fsync(file.as_raw_fd()) } != 0 {
            return Err(io::Error::last_os_error());
        }
        Ok(())
    }
    #[cfg(not(all(test, unix)))]
    file.sync_all()
}

/// Lets new names reach the disk.
fn sync_dir(path: &Path) -> Result<()> {
    #[cfg(test)]
    if SYNC_FAILS.with(|p| p.borrow().as_deref() == Some(path)) {
        return Err(io::Error::other("simulated sync error")).context("sync");
    }
    sync_folder(path)
}

/// Some drives have no such call for a folder. That is no error.
#[cfg(unix)]
fn sync_folder(path: &Path) -> Result<()> {
    match flush(&open_dir(path)?) {
        Err(e) if ![Some(libc::EINVAL), Some(libc::ENOTSUP)].contains(&e.raw_os_error()) => {
            Err(e).with_context(|| path.display().to_string())
        }
        _ => Ok(()),
    }
}

/// Windows records moves in order by itself, as in the HD helper. The folder
/// must be there all the same.
#[cfg(windows)]
fn sync_folder(path: &Path) -> Result<()> {
    ensure!(directory(path)?, "missing directory: {}", path.display());
    Ok(())
}

fn file_proof(path: &Path) -> Result<Option<String>> {
    regular(path)?.map(|file| proof(&file)).transpose()
}

fn volume(path: &Path) -> Result<u64> {
    let volume = volume_of_file(&open_dir(path)?)?;
    #[cfg(test)]
    if DIFFERENT_VOLUME.with(|p| p.borrow().as_deref() == Some(path)) {
        return Ok(volume.wrapping_add(1));
    }
    Ok(volume)
}

fn require_volume(path: &Path, expected: u64) -> Result<()> {
    ensure!(
        volume(path)? == expected,
        "{UNSAFE_DRIVE}: {}",
        path.display()
    );
    Ok(())
}

fn move_free(from: &Path, to: &Path, expected: u64) -> Result<()> {
    let from_dir = from.parent().context("missing source parent")?;
    let to_dir = to.parent().context("missing destination parent")?;
    let a = open_dir(from_dir)?;
    let b = open_dir(to_dir)?;
    ensure!(
        volume_of_file(&a)? == expected && volume_of_file(&b)? == expected,
        "{UNSAFE_DRIVE}: {}",
        to.display()
    );
    let old = from
        .file_name()
        .and_then(|s| s.to_str())
        .context("invalid source name")?;
    let new = to
        .file_name()
        .and_then(|s| s.to_str())
        .context("invalid target name")?;
    #[cfg(test)]
    if ONLY_REPLACES.get() {
        anyhow::bail!(UNSAFE_DRIVE);
    }
    #[cfg(test)]
    if let Some(hook) = BEFORE_MOVE.take() {
        hook();
    }
    #[cfg(test)]
    if IGNORES_NAMES.get() {
        return Ok(fs::rename(from, to)?);
    }
    #[cfg(unix)]
    {
        let old = std::ffi::CString::new(old)?;
        let new = std::ffi::CString::new(new)?;
        renaissance_desktop::file_identity::move_new(&a, &old, &b, &new)
            .with_context(|| format!("cannot publish {}", to.display()))?;
    }
    #[cfg(windows)]
    {
        let _ = old;
        let file = open_windows(from, false, true)?;
        renaissance_desktop::file_identity::move_open(&file, to_dir, new)
            .with_context(|| format!("cannot publish {}", to.display()))?;
    }
    Ok(())
}

#[cfg(test)]
thread_local! {
    /// A drive that takes the call and replaces the file anyway.
    static IGNORES_NAMES: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
    static ONLY_REPLACES: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
    static DIFFERENT_VOLUME: std::cell::RefCell<Option<PathBuf>> = const { std::cell::RefCell::new(None) };
    /// The folder whose sync reports an error.
    static SYNC_FAILS: std::cell::RefCell<Option<PathBuf>> = const { std::cell::RefCell::new(None) };
    static BEFORE_MOVE: std::cell::Cell<Option<Box<dyn FnOnce()>>> = const { std::cell::Cell::new(None) };
    /// Listing all processes takes most of the time of a test on macOS.
    static STATUS: std::cell::Cell<fn(&Path) -> GameStatus> = const { std::cell::Cell::new(|_| GameStatus::NotRunning) };
    /// The name of a target and the part of its proof that cannot be read.
    static UNREADABLE: std::cell::Cell<Option<(&'static str, &'static str)>> = const { std::cell::Cell::new(None) };
}

/// A move must fail on a taken name. Both files are ours, so a drive that
/// replaces one cannot touch a file of the player.
fn probe(dir: &Path, expected: u64) -> Result<()> {
    let (a, b) = (dir.join("probe-a"), dir.join("probe-b"));
    durable_file(&a, b"a")?;
    durable_file(&b, b"b")?;
    let refused = move_free(&a, &b, expected).is_err_and(|e| {
        e.downcast_ref::<io::Error>()
            .is_some_and(|e| e.kind() == io::ErrorKind::AlreadyExists)
    });
    ensure!(
        refused && fs::read(&a)? == b"a" && fs::read(&b)? == b"b",
        UNSAFE_DRIVE
    );
    fs::remove_file(&b)?;
    move_free(&a, &b, expected).context(UNSAFE_DRIVE)?;
    fs::remove_file(b)?;
    Ok(())
}

/// Waits until a new file gets later times than every staged one. Without this
/// a file made in the same tick could take over the number of a deleted one and
/// have the same identity.
fn wait_for_later_times(dir: &Path, j: &FirstJournal) -> Result<()> {
    let mut newest = SystemTime::UNIX_EPOCH;
    for file in j.files.iter().filter(|f| !f.proof.is_empty()) {
        let meta = fs::metadata(safe_path(&dir.join("payload"), &file.name)?)?;
        newest = newest.max(meta.modified()?);
        // Not every drive reports a creation time.
        newest = newest.max(meta.created().unwrap_or(newest));
    }
    let clock = dir.join("clock");
    let started = Instant::now();
    loop {
        write_private(&clock, b"clock")?;
        if fs::metadata(&clock)?.modified()? > newest {
            break;
        }
        ensure!(
            started.elapsed() < LONGEST_WAIT,
            "{UNSAFE_DRIVE}: its file times do not advance"
        );
        std::thread::sleep(Duration::from_millis(5));
    }
    Ok(fs::remove_file(clock)?)
}

fn read_limited(path: &Path, max: u64) -> Result<Vec<u8>> {
    let mut raw = Vec::new();
    regular(path)?
        .context("missing file")?
        .take(max + 1)
        .read_to_end(&mut raw)?;
    ensure!(
        raw.len() as u64 <= max,
        "file too large: {}",
        path.display()
    );
    Ok(raw)
}

fn durable_file(path: &Path, data: &[u8]) -> Result<()> {
    let mut file = private_file(path, true)?;
    file.write_all(data)?;
    flush(&file)?;
    Ok(())
}

fn names(m: &Manifest) -> Result<Vec<String>> {
    ensure!(
        m.launcher_format == 1
            && m.target == TARGET
            && !m.includes_game_data
            && version(&m.version).is_some()
            && m.sha256.len() < MAX_FILES,
        "incompatible manifest"
    );
    for name in [GAME, LAUNCHER, PLAY] {
        ensure!(m.sha256.contains_key(name), "missing {name}");
    }
    let mut seen = HashSet::new();
    for (name, digest) in &m.sha256 {
        ensure!(
            safe_install_path(name)
                && !name.eq_ignore_ascii_case(MANIFEST)
                && seen.insert(name.to_lowercase())
                && digest.len() == 64
                && hex::decode(digest).is_ok(),
            "invalid manifest entry: {name}"
        );
    }
    let mut result: Vec<_> = m
        .sha256
        .keys()
        .filter(|name| ![GAME, PLAY, LAUNCHER].contains(&name.as_str()))
        .cloned()
        .collect();
    result.extend([GAME, PLAY, LAUNCHER, MANIFEST].map(str::to_owned));
    Ok(result)
}

struct Package {
    manifest: Manifest,
    /// Every file with its digest, in the order of publication.
    files: Vec<(String, String)>,
}

/// The release index cannot be part of the package whose manifest it pins, so
/// it and its checksums are beside the launcher.
fn read_package(source: &Path) -> Result<Package> {
    let beside = |name: &str| {
        read_limited(&source.join(name), 64 << 10)
            .with_context(|| format!("incomplete installer: {name} must be beside the launcher"))
    };
    let raw = read_limited(&safe_path(source, MANIFEST)?, 4 << 20)?;
    let manifest: Manifest = serde_json::from_slice(&raw)?;
    let pinned = pinned_manifest(
        &beside(crate::source::INDEX)?,
        &beside(crate::source::SUMS)?,
        &manifest.version,
    )?;
    ensure!(
        hex::encode(Sha256::digest(&raw)) == pinned,
        "manifest checksum mismatch"
    );
    let files = names(&manifest)?
        .into_iter()
        .map(|name| {
            let digest = manifest.sha256.get(&name).unwrap_or(&pinned);
            let digest = digest.to_ascii_lowercase();
            (name, digest)
        })
        .collect();
    Ok(Package { manifest, files })
}

fn digest_matches(path: &Path, digest: &str) -> Result<bool> {
    let Some(mut file) = regular(path)? else {
        return Ok(false);
    };
    Ok(open_hash(&mut file)?.eq_ignore_ascii_case(digest))
}

fn open_hash(file: &mut File) -> Result<String> {
    let mut hash = Sha256::new();
    io::copy(file, &mut hash)?;
    Ok(hex::encode(hash.finalize()))
}

fn copy_checked(source: &Path, target: &Path, digest: &str, total: &mut u64) -> Result<()> {
    let mut input = regular(source)?.context("missing payload file")?;
    let meta = input.metadata()?;
    ensure!(meta.len() <= 2 << 30, "payload file too large");
    *total += meta.len();
    ensure!(*total <= 8 << 30, "payload size limit");
    fs::create_dir_all(target.parent().unwrap())?;
    let mut out = File::create_new(target)?;
    let mut hash = Sha256::new();
    let mut buf = [0; 65536];
    let mut written = 0u64;
    loop {
        let n = input.read(&mut buf)?;
        if n == 0 {
            break;
        }
        written += n as u64;
        ensure!(written <= meta.len(), "payload file grew");
        out.write_all(&buf[..n])?;
        hash.update(&buf[..n]);
    }
    ensure!(
        written == meta.len() && hex::encode(hash.finalize()).eq_ignore_ascii_case(digest),
        "payload checksum mismatch: {}",
        source.display()
    );
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let mode = if meta.permissions().mode() & 0o111 != 0 {
            0o755
        } else {
            0o644
        };
        out.set_permissions(fs::Permissions::from_mode(mode))?;
    }
    flush(&out)?;
    Ok(())
}

fn all_dirs(path: &Path, dirs: &mut Vec<PathBuf>) -> Result<bool> {
    let Some(meta) = metadata(path)? else {
        return Ok(false);
    };
    if meta.is_file() {
        return Ok(true);
    }
    let mut files = false;
    for entry in fs::read_dir(path)? {
        files |= all_dirs(&entry?.path(), dirs)?;
    }
    dirs.push(path.to_owned());
    Ok(files)
}

fn parents(name: &str) -> impl Iterator<Item = &str> {
    name.match_indices('/').map(move |(i, _)| &name[..i])
}

// Accept the actual helper's platform proof format, not a free-form
// string or a digest masquerading as an identity.
fn valid_proof(value: &str) -> bool {
    let parts: Vec<_> = value.split(':').collect();
    if parts.len() != 4 || value.len() > 180 {
        return false;
    }
    #[cfg(unix)]
    {
        parts[0].parse::<u64>().is_ok_and(|n| n != 0)
            && parts[1].parse::<u64>().is_ok()
            && parts[2].rsplit_once('.').is_some_and(|(secs, ns)| {
                secs.parse::<i64>().is_ok()
                    && ns.len() == 9
                    && ns.bytes().all(|c| c.is_ascii_digit())
            })
            && parts[3].parse::<u128>().is_ok()
    }
    #[cfg(windows)]
    {
        let pair = |s: &str| {
            s.split_once('.')
                .and_then(|(a, b)| Some((a.parse::<u32>().ok()?, b.parse::<u32>().ok()?)))
        };
        parts[0].parse::<u32>().is_ok()
            && pair(parts[1]).is_some_and(|p| p != (0, 0))
            && pair(parts[2]).is_some()
            && pair(parts[3]).is_some()
    }
}

fn validate(j: &FirstJournal) -> Result<()> {
    ensure!(
        j.format == 1
            && j.kind == "first-install"
            && version(&j.version).is_some()
            && j.files.len() >= 4
            && j.files.len() <= MAX_FILES,
        "invalid install journal"
    );
    let mut seen = HashSet::new();
    let mut all_parents = HashSet::new();
    let mut identities = HashSet::new();
    for file in &j.files {
        ensure!(
            safe_install_path(&file.name)
                && seen.insert(file.name.to_lowercase())
                && file.sha256.len() == 64
                && file
                    .sha256
                    .bytes()
                    .all(|c| matches!(c, b'0'..=b'9' | b'a'..=b'f'))
                && (file.proof.is_empty()
                    || (valid_proof(&file.proof) && identities.insert(&file.proof))),
            "invalid install journal entry"
        );
        all_parents.extend(parents(&file.name));
    }
    let last = &j.files[j.files.len() - 4..];
    ensure!(
        last.iter()
            .map(|f| f.name.as_str())
            .eq([GAME, PLAY, LAUNCHER, MANIFEST])
            && !last[3].proof.is_empty(),
        "invalid install journal order"
    );
    ensure!(
        j.files[..j.files.len() - 4]
            .windows(2)
            .all(|pair| pair[0].name < pair[1].name),
        "invalid install journal order"
    );
    let mut folders = HashSet::new();
    for folder in &j.folders {
        ensure!(
            all_parents.contains(folder.as_str()) && folders.insert(folder),
            "invalid install journal folder"
        );
    }
    Ok(())
}

/// What is in our staging directory. Nothing in an unknown one is touched.
enum Staging {
    /// Also an empty directory: cut before anything was published.
    NoJournal,
    Committed,
    Open(FirstJournal),
}

fn staging(dir: &Path) -> Result<Staging> {
    let names = fs::read_dir(dir)?.map(|entry| Ok(entry?.file_name()));
    let names = names.collect::<Result<Vec<_>>>()?;
    if names.is_empty() {
        return Ok(Staging::NoJournal);
    }
    let owner = read_limited(&dir.join("owner"), OWNER.len() as u64);
    // The first thing we write, so it is alone when a cut leaves a part of it.
    if names == ["owner"] && owner.as_ref().is_ok_and(|raw| OWNER.starts_with(raw)) {
        return Ok(Staging::NoJournal);
    }
    ensure!(
        owner.is_ok_and(|raw| raw == OWNER),
        "unrecognized install directory: {}",
        dir.display()
    );
    let path = dir.join("journal.json");
    let journal = if metadata(&path)?.is_some() {
        let read = || -> Result<FirstJournal> {
            let j = serde_json::from_slice(&read_limited(&path, 32 << 20)?)?;
            validate(&j)?;
            Ok(j)
        };
        Some(read().context("the installation cannot be continued automatically")?)
    } else {
        None
    };
    // Written only when every file was in place, so being there is enough.
    if metadata(&dir.join("committed"))?.is_some() {
        return Ok(Staging::Committed);
    }
    Ok(journal.map_or(Staging::NoJournal, Staging::Open))
}

/// Applies the whole proof to a target. Anything that cannot be read counts as
/// not proved. The digest is computed last, for few files.
fn examine(root: &Path, file: &FirstFile, expected: u64, delete: bool) -> Target {
    const UNREAD: Target = Target::Kept("it cannot be read");
    const OTHER: Target = Target::Kept("it is another file or was changed");
    #[cfg(test)]
    let unreadable = |part| UNREADABLE.get() == Some((file.name.as_str(), part));
    #[cfg(not(test))]
    let unreadable = |_| false;
    let staged = safe_path(&root.join(DIR).join("payload"), &file.name);
    if !staged.is_ok_and(|path| matches!(metadata(&path), Ok(None))) {
        return Target::Kept("it was not published by the installer");
    }
    let Ok(path) = safe_path(root, &file.name) else {
        return UNREAD;
    };
    let mut open = match metadata(&path) {
        Ok(None) => return Target::Absent,
        Ok(Some(meta)) if meta.is_file() => match open_target(&path, delete) {
            Ok(open) => open,
            Err(_) => return UNREAD,
        },
        Ok(Some(_)) => return OTHER,
        Err(_) => return UNREAD,
    };
    // File numbers mean nothing on another volume.
    match (volume_of_file(&open), proof(&open)) {
        (Ok(volume), Ok(found)) if !unreadable("identity") => {
            if file.proof.is_empty() || volume != expected || found != file.proof {
                return OTHER;
            }
        }
        _ => return UNREAD,
    }
    match open_hash(&mut open) {
        Ok(found) if !unreadable("bytes") => {
            if found != file.sha256 || !proof(&open).is_ok_and(|now| now == file.proof) {
                return Target::Kept("it was changed");
            }
        }
        _ => return UNREAD,
    }
    Target::Ours(open)
}

#[cfg(unix)]
fn open_target(path: &Path, _delete: bool) -> Result<File> {
    regular(path)?.context("missing file")
}

#[cfg(windows)]
fn open_target(path: &Path, delete: bool) -> Result<File> {
    open_windows(path, false, delete)
}

fn all_proved(root: &Path, j: &FirstJournal, expected: u64) -> Result<bool> {
    Ok(!all_dirs(&root.join(DIR).join("payload"), &mut Vec::new())?
        && j.files.iter().all(|file| {
            file.proof.is_empty() || matches!(examine(root, file, expected, false), Target::Ours(_))
        }))
}

/// Removes our staging in an order that a cut cannot turn into another state:
/// without the journal nothing is left to roll back, and the marks go last.
fn finish(root: &Path, step: &dyn Fn(&str)) -> Result<()> {
    let dir = root.join(DIR);
    let journal = dir.join("journal.json");
    if metadata(&journal)?.is_some() {
        fs::remove_file(journal)?;
        sync_dir(&dir)?;
        step("cleanup");
    }
    let marks = ["committed", "owner"];
    for entry in fs::read_dir(&dir)? {
        let entry = entry?;
        if marks.iter().any(|mark| entry.file_name() == *mark) {
            continue;
        }
        let removed = if entry
            .path()
            .symlink_metadata()
            .is_ok_and(|meta| meta.is_dir())
        {
            fs::remove_dir_all(entry.path())
        } else {
            fs::remove_file(entry.path())
        };
        match removed {
            // On FAT macOS deletes the "._" file of a file together with it.
            Err(e) if e.kind() == io::ErrorKind::NotFound => (),
            other => other?,
        }
        step("cleanup");
    }
    for mark in marks {
        let path = dir.join(mark);
        if metadata(&path)?.is_some() {
            sync_dir(&dir)?;
            fs::remove_file(path)?;
            step("cleanup");
        }
    }
    fs::remove_dir(&dir)?;
    sync_dir(root)
}

/// The folders of the files that are ours, outer ones first.
fn owned_folders(j: &FirstJournal) -> BTreeSet<&str> {
    let owned = j.files.iter().filter(|f| !f.proof.is_empty());
    owned.flat_map(|f| parents(&f.name)).collect()
}

/// Marks the installation as complete, but only once every folder with a file
/// of ours is on the disk. Each must be there, and any error leaves the journal
/// without the mark.
fn commit(root: &Path, j: &FirstJournal) -> Result<()> {
    for folder in owned_folders(j) {
        sync_dir(&root.join(folder))?;
    }
    sync_dir(root)?;
    let dir = root.join(DIR);
    let mark = dir.join("committed");
    let marked = durable_file(&mark, b"committed\n").and_then(|()| sync_dir(&dir));
    if marked.is_err() {
        let _ = fs::remove_file(mark);
    }
    marked
}

/// Lets the deletions of a rollback reach the disk before the journal goes. A
/// folder may be gone by now, or be one that the player closed or replaced and
/// where nothing was deleted. Any other error keeps the journal.
fn sync_rollback(root: &Path, j: &FirstJournal, changed: &HashSet<PathBuf>) -> Result<()> {
    let mut replaced: Vec<PathBuf> = Vec::new();
    for folder in owned_folders(j) {
        let path = root.join(folder);
        if replaced.iter().any(|link| path.starts_with(link)) {
            continue;
        }
        let synced = match path.symlink_metadata() {
            Err(e) if e.kind() == io::ErrorKind::NotFound => continue,
            Ok(meta) if !meta.is_dir() => {
                replaced.push(path);
                continue;
            }
            Err(e) => Err(e.into()),
            Ok(_) => sync_dir(&path),
        };
        if let Err(e) = synced {
            let closed = e
                .downcast_ref::<io::Error>()
                .is_some_and(|e| e.kind() == io::ErrorKind::PermissionDenied);
            if !closed || changed.contains(&path) {
                return Err(e);
            }
        }
    }
    sync_dir(root)
}

fn recover(root: &Path, launcher: bool, step: &dyn Fn(&str)) -> Result<Recovery> {
    let dir = root.join(DIR);
    if !directory(&dir)? {
        return Ok(Recovery::Nothing);
    }
    let j = match staging(&dir)? {
        Staging::NoJournal => {
            // The manifest comes last and we never begin beside one, so this is
            // the end of our own cleanup.
            let installed = metadata(&safe_path(root, MANIFEST)?)?.is_some();
            ensure!(!launcher || installed, UNFINISHED);
            finish(root, step)?;
            return Ok(Recovery::RolledBack(vec![]));
        }
        Staging::Committed => {
            finish(root, step)?;
            return Ok(Recovery::Completed);
        }
        Staging::Open(j) => j,
    };
    let expected = volume(&dir)?;
    if all_proved(root, &j, expected)? {
        commit(root, &j)?;
        step("completed");
        finish(root, step)?;
        return Ok(Recovery::Completed);
    }
    // The launcher would be removing itself.
    ensure!(!launcher, UNFINISHED);
    let mut kept = Vec::new();
    let mut changed = HashSet::new();
    for file in j.files.iter().rev().filter(|f| !f.proof.is_empty()) {
        match examine(root, file, expected, true) {
            Target::Absent => (),
            Target::Kept(why) => {
                // Most files of an early cut were never published at all.
                let path = root.join(&file.name);
                if !path
                    .symlink_metadata()
                    .is_err_and(|e| e.kind() == io::ErrorKind::NotFound)
                {
                    kept.push(format!("{}: {why}", file.name));
                }
            }
            Target::Ours(open) => {
                let path = root.join(&file.name);
                remove_open(open, &path).with_context(|| path.display().to_string())?;
                changed.insert(path.parent().unwrap().to_owned());
                step("rollback");
            }
        }
    }
    let mut folders = j.folders.clone();
    folders.sort_by_key(|name| std::cmp::Reverse(name.matches('/').count()));
    for folder in folders {
        if remove_empty(root, &folder)? {
            changed.insert(root.join(&folder).parent().unwrap().to_owned());
            step("rollback");
        }
    }
    sync_rollback(root, &j, &changed)?;
    finish(root, step)?;
    Ok(Recovery::RolledBack(kept))
}

/// Never through a link that took the place of a folder.
fn remove_empty(root: &Path, folder: &str) -> Result<bool> {
    let path = root.join(folder);
    let plain = parents(folder)
        .map(|name| root.join(name))
        .chain([path.clone()])
        .all(|path| matches!(directory(&path), Ok(true)));
    let empty = plain && fs::read_dir(&path).is_ok_and(|mut list| list.next().is_none());
    if empty {
        fs::remove_dir(&path)?;
    }
    Ok(empty)
}

/// Deletes the file that was examined. Unix deletes by name, so the name must
/// still lead to it; this is no protection against somebody who swaps files at
/// this very moment.
#[cfg(unix)]
fn remove_open(open: File, path: &Path) -> Result<()> {
    use std::os::unix::fs::MetadataExt;
    let (held, named) = (open.metadata()?, path.symlink_metadata()?);
    ensure!(
        (held.dev(), held.ino()) == (named.dev(), named.ino()),
        "file changed during recovery"
    );
    Ok(fs::remove_file(path)?)
}

#[cfg(windows)]
fn remove_open(open: File, _: &Path) -> Result<()> {
    use renaissance_desktop::file_identity::set_open;
    use windows_sys::Win32::Storage::FileSystem::FileDispositionInfo;
    Ok(set_open(
        &open,
        FileDispositionInfo,
        &[u64::from_ne_bytes([1; 8])],
        1,
    )?)
}

fn report(kept: &[String]) {
    for file in kept {
        eprintln!("kept {file}");
    }
}

fn validate_target(root: &Path, name: &str, expected: u64) -> Result<()> {
    let target = safe_path(root, name)?;
    for folder in parents(name) {
        let path = root.join(folder);
        if metadata(&path)?.is_some() {
            require_volume(&path, expected)?;
        }
    }
    if let Some(file) = regular(&target)? {
        ensure!(volume_of_file(&file)? == expected, "{UNSAFE_DRIVE}: {name}");
    }
    Ok(())
}

/// For the launcher inside the folder: completes an installation that lacks only
/// its end, and changes nothing in any other.
pub fn launcher_check(root: &Path) -> Result<()> {
    recover(root, true, &|_| ()).map(|_| ())
}

pub fn run(root: &Path, source: &Path) -> Result<()> {
    let _guard = platform::instance(root)?;
    install(root, source, &|_| ())
}

fn require_closed(root: &Path) -> Result<()> {
    #[cfg(test)]
    let game_status = STATUS.get();
    match game_status(root) {
        GameStatus::NotRunning => Ok(()),
        GameStatus::Running => bail!(RUNNING),
        GameStatus::CannotTell => bail!(CANNOT_TELL),
    }
}

fn no_open_update(root: &Path) -> Result<()> {
    ensure!(
        metadata(&root.join(TRANSACTION_DIR))?.is_none()
            && metadata(&root.join(PENDING))?.is_none(),
        "An update did not finish; start the installed launcher."
    );
    Ok(())
}

fn install(root: &Path, source: &Path, step: &dyn Fn(&str)) -> Result<()> {
    ensure!(
        directory(root)? && has_game_archive(root),
        "missing original arcanum1.dat"
    );
    require_closed(root)?;
    ensure!(
        !source.starts_with(root) && !root.starts_with(source),
        "payload and game folder must be separate"
    );
    no_open_update(root)?;
    if let Recovery::RolledBack(kept) = recover(root, false, step)? {
        report(&kept);
    }
    let package = read_package(source)?;
    if metadata(&safe_path(root, MANIFEST)?)?.is_some() {
        already_installed(root, &package.manifest)?;
        println!("already installed");
        return Ok(());
    }
    let expected = volume(root)?;
    for (name, _) in &package.files {
        validate_target(root, name, expected)?;
    }
    desktop_fs::private_dir_builder(false).create(root.join(DIR))?;
    step("directory");
    let applied = apply(root, source, &package, expected, step);
    if let Ok(j) = &applied {
        // After an error every file stays with the journal. Trying again at
        // once could succeed although the first attempt lost something.
        commit(root, j).context(UNFINISHED)?;
        step("committed");
        finish(root, step)?;
    }
    if let Err(e) = applied {
        // This run made the directory, so without a journal it only goes.
        let journal = root.join(DIR).join("journal.json");
        let recovered = if metadata(&journal)?.is_some() {
            recover(root, false, step)
        } else {
            finish(root, step).map(|()| Recovery::RolledBack(vec![]))
        };
        match recovered.with_context(|| format!("recovery after {e:#}"))? {
            Recovery::Completed => (),
            Recovery::RolledBack(kept) => {
                report(&kept);
                return Err(e);
            }
            Recovery::Nothing => return Err(e),
        }
    }
    step("clean");
    println!("installation verified");
    Ok(())
}

fn already_installed(root: &Path, m: &Manifest) -> Result<()> {
    let old = read_manifest(root).context(PRESENT)?;
    // A removal takes the game first and the manifest last.
    ensure!(
        names(&old).is_err() || metadata(&safe_path(root, GAME)?)?.is_some(),
        HALF_REMOVED
    );
    ensure!(
        old.version == m.version
            && old.target == m.target
            && old.launcher_format == m.launcher_format
            && !old.includes_game_data
            && old.sha256 == m.sha256,
        PRESENT
    );
    for (name, digest) in &m.sha256 {
        ensure!(digest_matches(&safe_path(root, name)?, digest)?, PRESENT);
    }
    Ok(())
}

/// Everything from the empty staging directory to the last move. No target is
/// touched before the journal is on the disk.
fn apply(
    root: &Path,
    source: &Path,
    package: &Package,
    expected: u64,
    step: &dyn Fn(&str),
) -> Result<FirstJournal> {
    let dir = root.join(DIR);
    durable_file(&dir.join("owner"), OWNER)?;
    sync_dir(&dir)?;
    sync_dir(root)?;
    step("owner");
    require_volume(&dir, expected)?;
    probe(&dir, expected)?;
    step("probe");
    let payload = dir.join("payload");
    desktop_fs::private_dir_builder(false).create(&payload)?;
    let mut total = 0;
    for (name, digest) in &package.files {
        copy_checked(
            &safe_path(source, name)?,
            &safe_path(&payload, name)?,
            digest,
            &mut total,
        )?;
    }
    step("staged");
    let j = plan(root, package, expected)?;
    step("planned");
    let mut dirs = Vec::new();
    all_dirs(&payload, &mut dirs)?;
    for path in dirs {
        sync_dir(&path)?;
    }
    validate(&j)?;
    let written = dir.join("journal.tmp");
    durable_file(&written, &serde_json::to_vec(&j)?)?;
    move_free(&written, &dir.join("journal.json"), expected)?;
    sync_dir(&dir)?;
    step("journal");
    wait_for_later_times(&dir, &j)?;
    step("waited");
    let mut moved = false;
    for f in j.files.iter().filter(|f| !f.proof.is_empty()) {
        let target = safe_path(root, &f.name)?;
        let staged = safe_path(&payload, &f.name)?;
        ensure!(
            file_proof(&staged)?.as_deref() == Some(&f.proof),
            "staged file changed: {}",
            f.name
        );
        for folder in parents(&f.name) {
            let folder = root.join(folder);
            if !directory(&folder)? {
                fs::create_dir(&folder)?;
            }
            require_volume(&folder, expected)?;
        }
        step("before-move");
        if !moved {
            // It may have been started since the first check.
            require_closed(root)?;
            moved = true;
        }
        move_free(&staged, &target, expected)?;
        step("after-move");
    }
    step("before-commit");
    Ok(j)
}

/// Takes the names that are free and keeps equal files, which are not ours.
fn plan(root: &Path, package: &Package, expected: u64) -> Result<FirstJournal> {
    let payload = root.join(DIR).join("payload");
    let mut files = Vec::new();
    let mut folders = BTreeSet::new();
    let mut conflicts = Vec::new();
    for (name, digest) in &package.files {
        validate_target(root, name, expected)?;
        let target = safe_path(root, name)?;
        let staged = safe_path(&payload, name)?;
        let proof = if metadata(&target)?.is_some() {
            if name == MANIFEST || !digest_matches(&target, digest)? {
                conflicts.push(name.as_str());
            }
            fs::remove_file(&staged)?;
            String::new()
        } else {
            for folder in parents(name) {
                if metadata(&root.join(folder))?.is_none() {
                    folders.insert(folder.to_owned());
                }
            }
            file_proof(&staged)?.context("missing staged file")?
        };
        files.push(FirstFile {
            name: name.clone(),
            proof,
            sha256: digest.clone(),
        });
    }
    ensure!(
        conflicts.is_empty(),
        "existing files differ: {}",
        conflicts.join(", ")
    );
    Ok(FirstJournal {
        format: 1,
        kind: "first-install".into(),
        version: package.manifest.version.clone(),
        folders: folders.into_iter().collect(),
        files,
    })
}

#[cfg(test)]
#[path = "first_install_tests.rs"]
mod tests;
