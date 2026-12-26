//! Deleting inside the game folder without ever following a link out of it, or
//! deleting something other than what was checked.
use crate::store::Stop;
use anyhow::{bail, Context, Result};
use std::fs::File;
use std::io::{self, Seek};
use std::path::{Path, PathBuf};

/// An open folder inside the game. No part of the way from the game folder is
/// a link (or, on Windows, any reparse point).
#[cfg_attr(windows, allow(dead_code))] // Only Unix has to walk the way again.
pub struct Folder {
    root: PathBuf,
    parts: Vec<String>,
    open: Open,
}

/// A received file that stays open from its check until it is recorded, so
/// that the very file that was read is the one that is moved. On Windows nobody
/// can write, move or delete it in the meantime.
pub struct Incoming {
    open: File,
    pub proof: String,
    changed: Changed,
}

/// Decides by content whether an open file is ours.
pub type Ours<'a> = &'a dyn Fn(&mut File) -> Result<bool>;

impl Folder {
    /// None when the folder does not exist.
    pub fn open(root: &Path, inside: &str) -> Result<Option<Self>> {
        let parts: Vec<_> = inside.split('/').map(String::from).collect();
        let Some(open) = walk(root, &parts)? else {
            return Ok(None);
        };
        Ok(Some(Self {
            root: root.to_owned(),
            parts,
            open,
        }))
    }

    /// Identify the filesystem of the actual open directory, not of a path
    /// that might be a separate mount or have changed since it was checked.
    pub fn volume(&self) -> Result<u64> {
        #[cfg(unix)]
        let device = volume_of_file(&self.open)?;
        #[cfg(windows)]
        let device = volume_of_file(self.open.1.last().context("directory handle")?)?;
        #[cfg(test)]
        if DIFFERENT_VOLUME.get().is_some_and(|path| self.parts.join("/") == path) {
            return Ok(device.wrapping_add(1));
        }
        Ok(device)
    }

    /// Texture operations share no mutable files with media. Hold the private
    /// namespace lock without following a linked lock name.
    pub(crate) fn texture_lock(&self) -> Result<Option<File>> {
        #[cfg(unix)]
        {
            use std::os::fd::AsRawFd;
            let file = self.texture_partial("lock")?;
            // SAFETY: the open descriptor remains held for the lock lifetime.
            if unsafe { libc::flock(file.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) } == 0 {
                return Ok(Some(file));
            }
            let error = io::Error::last_os_error();
            if error.kind() == io::ErrorKind::WouldBlock { Ok(None) } else { Err(error.into()) }
        }
        #[cfg(windows)]
        {
            match self.texture_partial("lock") {
                Ok(file) => Ok(Some(file)),
                Err(e) if e.downcast_ref::<io::Error>().is_some_and(|e| e.raw_os_error() == Some(32)) => Ok(None),
                Err(e) => Err(e),
            }
        }
    }

    /// Where a file of ours lies aside under this name or a numbered one, and
    /// the first name that nobody uses. Files of others in between stay.
    fn aside(&self, aside: &str, ours: Ours) -> Result<(Option<String>, String)> {
        let mut found = None;
        for number in 0..100 {
            let name = match number {
                0 => aside.to_owned(),
                n => format!("{aside}.{n}"),
            };
            if !self.used(&name)? {
                return Ok((found, name));
            }
            if found.is_none() && self.read(&name)?.is_some_and(|mut f| ours(&mut f).unwrap_or(false)) {
                found = Some(name);
            }
        }
        anyhow::bail!("too many files beside {aside}")
    }

    /// Fails unless a move onto a taken name is seen to be refused. That a move
    /// onto a free name works proves nothing. One of the files may be lost, so
    /// both must be made for this and hold nothing else.
    pub fn check_refusal(&self, file: &str, taken: &str) -> Result<()> {
        let read = |name| -> Result<Vec<u8>> {
            let mut data = Vec::new();
            let mut file = self.read(name)?.with_context(|| format!("no file {name}"))?;
            io::Read::read_to_end(&mut file, &mut data)?;
            Ok(data)
        };
        let before = (read(file)?, read(taken)?);
        match self.receive(self, file, taken) {
            Ok(()) => return Err(Stop::UnsafeDrive.into()),
            Err(e) => {
                let taken = |e: &io::Error| e.kind() == io::ErrorKind::AlreadyExists;
                if !e.downcast_ref().is_some_and(taken) {
                    return Err(e);
                }
            }
        }
        anyhow::ensure!((read(file)?, read(taken)?) == before, Stop::UnsafeDrive);
        Ok(())
    }

    /// Deletes a file of ours that `take` left here.
    pub fn clear_aside(&self, aside: &str, ours: Ours) -> Result<bool> {
        match self.aside(aside, ours)?.0 {
            Some(name) => self.forget(&name).map(|_| true),
            None => Ok(false),
        }
    }

    /// True when a file of ours that `take` moved lies here.
    pub fn has_aside(&self, aside: &str, ours: Ours) -> Result<bool> {
        Ok(self.aside(aside, ours)?.0.is_some())
    }

    /// Puts a file that `take` left in `keep` back in its empty place.
    pub fn put_back(&self, file: &str, keep: &Folder, aside: &str, ours: Ours) -> Result<()> {
        match keep.aside(aside, ours)?.0 {
            Some(name) => self.receive(keep, &name, file),
            None => Ok(()),
        }
    }

    /// Renames a file of ours that `take` moved here. Needs no disk space.
    pub fn mark(&self, aside: &str, mark: &str, ours: Ours) -> Result<()> {
        let name = self.aside(aside, ours)?.0;
        let name = name.with_context(|| format!("no file {aside}"))?;
        let open = self.read(&name)?.context("moved away")?;
        // `empty` would reach the player's other name for it.
        anyhow::ensure!(links(&open)? == 1, "also linked elsewhere: {name}");
        drop(open);
        self.receive(self, &name, mark)
    }

    /// Gives back the space of a file of ours and leaves its name.
    pub fn empty(&self, file: &str) -> Result<()> {
        let open = self.open_to_write(file)?;
        anyhow::ensure!(links(&open)? == 1, "also linked elsewhere: {file}");
        anyhow::ensure!(volume_of_file(&open)? == self.volume()?, Stop::UnsafeDrive);
        open.set_len(0).with_context(|| file.to_owned())
    }

    /// Tells this very file from any other, also from a copy of it, and stays
    /// the same when the file is moved. Empty when there is no such file.
    pub fn proof(&self, file: &str) -> Result<String> {
        self.read(file)?.map_or(Ok(String::new()), |open| proof(&open))
    }

    /// Opens a file whose content is ours and stayed the same while it was read.
    /// None for any other file.
    pub fn incoming(&self, file: &str, ours: Ours) -> Result<Option<Incoming>> {
        let Some(mut open) = self.read(file)? else {
            return Ok(None);
        };
        let (proof, changed) = (proof(&open)?, changed(&open)?);
        let ours = ours(&mut open)?;
        let incoming = Incoming { open, proof, changed };
        Ok((ours && incoming.unchanged()?).then_some(incoming))
    }

    /// Takes the file that `described` proves out of here, back to its old name
    /// in `to` or a numbered one. Any other file stays or returns.
    pub fn send_back(&self, name: &str, described: &str, to: &Folder, file: &str) -> Result<()> {
        let (_, back) = to.aside(file, &|_| Ok(false))?;
        to.receive(self, name, &back).with_context(|| format!("not ours: {name}"))?;
        if lasting(&to.proof(&back)?) == lasting(described) {
            return Ok(());
        }
        self.receive(to, &back, name).with_context(|| format!("kept as {back}"))?;
        bail!("changed while it was being moved: {name}")
    }

    /// True when the file is the one that `proof` described and still ours.
    pub fn is(&self, file: &str, described: &str, ours: Ours) -> Result<bool> {
        let Some(mut open) = self.read(file)? else {
            return Ok(false);
        };
        Ok(!described.is_empty() && proof(&open)? == described && ours(&mut open)?)
    }
}

/// The part of a proof that no move changes: a drive may number a moved file
/// anew, but its size and times stay.
fn lasting(proof: &str) -> &str {
    proof.split_once(':').map_or(proof, |(_, lasting)| lasting)
}

impl Incoming {
    fn unchanged(&self) -> Result<bool> {
        Ok(proof(&self.open)? == self.proof && changed(&self.open)? == self.changed)
    }

    /// Reads the file once more where it is now. Its times may have changed
    /// with the move, but not while it is read.
    fn read_again(&mut self, ours: Ours) -> Result<bool> {
        (self.proof, self.changed) = (proof(&self.open)?, changed(&self.open)?);
        self.open.rewind()?;
        let ours = ours(&mut self.open);
        anyhow::ensure!(self.unchanged()?, "changed while it was checked");
        ours
    }
}

/// Filesystem identity from an open file/directory handle. A different
/// filesystem cannot inherit the no-clobber rename capability of the probe.
pub fn volume_of_file(file: &File) -> Result<u64> {
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        Ok(file.metadata()?.dev())
    }
    #[cfg(windows)]
    {
        // Folder::walk already rejects junctions and mounted-volume reparse
        // points; the volume serial is obtained from the held handle itself.
        Ok(information(file)?.dwVolumeSerialNumber.into())
    }
}

#[cfg(test)]
thread_local! {
    /// Simulate a distinct mounted volume at a real opened directory.
    pub static DIFFERENT_VOLUME: std::cell::Cell<Option<&'static str>> = const { std::cell::Cell::new(None) };
}

/// Creation time is zero where a drive does not report it. The device number is
/// left out, since it may change with a restart, just when this is needed.
#[cfg(unix)]
fn proof(file: &File) -> Result<String> {
    use std::os::unix::fs::MetadataExt;
    let meta = file.metadata()?;
    let created = meta.created().ok();
    let created = created.and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok());
    Ok(format!(
        "{}:{}:{}.{:09}:{}",
        meta.ino(),
        meta.size(),
        meta.mtime(),
        meta.mtime_nsec(),
        created.map_or(0, |t| t.as_nanos())
    ))
}

/// Moves with every change of the file and cannot be set back. It is no part of
/// the proof, since a move may change it as well.
#[cfg(unix)]
type Changed = (i64, i64);
#[cfg(windows)]
type Changed = ();

#[cfg(unix)]
fn changed(file: &File) -> Result<Changed> {
    use std::os::unix::fs::MetadataExt;
    let meta = file.metadata()?;
    Ok((meta.ctime(), meta.ctime_nsec()))
}

/// Nobody can write to a held file.
#[cfg(windows)]
fn changed(_: &File) -> Result<Changed> {
    Ok(())
}

#[cfg(unix)]
pub(crate) fn links(file: &File) -> Result<u64> {
    use std::os::unix::fs::MetadataExt;
    Ok(file.metadata()?.nlink())
}

#[cfg(windows)]
pub(crate) fn links(file: &File) -> Result<u64> {
    Ok(information(file)?.nNumberOfLinks.into())
}

/// Creation time is left out: Windows may copy it from a file that had the
/// same name shortly before.
#[cfg(windows)]
fn proof(file: &File) -> Result<String> {
    let info = information(file)?;
    Ok(format!(
        "{}:{}.{}:{}.{}:{}.{}",
        info.dwVolumeSerialNumber,
        info.nFileIndexHigh,
        info.nFileIndexLow,
        info.nFileSizeHigh,
        info.nFileSizeLow,
        info.ftLastWriteTime.dwHighDateTime,
        info.ftLastWriteTime.dwLowDateTime
    ))
}

#[cfg(windows)]
fn information(
    file: &File,
) -> Result<windows_sys::Win32::Storage::FileSystem::BY_HANDLE_FILE_INFORMATION> {
    use std::os::windows::io::AsRawHandle;
    use windows_sys::Win32::Storage::FileSystem::GetFileInformationByHandle;
    let mut info = std::mem::MaybeUninit::zeroed();
    // SAFETY: the handle is open, and `info` is plain data of the right size.
    unsafe {
        if GetFileInformationByHandle(file.as_raw_handle(), info.as_mut_ptr()) == 0 {
            return Err(io::Error::last_os_error().into());
        }
        Ok(info.assume_init())
    }
}

#[cfg(unix)]
type Open = File;

#[cfg(unix)]
fn name(text: &str) -> Result<std::ffi::CString> {
    anyhow::ensure!(
        !text.is_empty() && text != "." && text != ".." && !text.contains('/'),
        "not a plain name: {text:?}"
    );
    Ok(std::ffi::CString::new(text)?)
}

#[cfg(unix)]
fn open_at(folder: &File, text: &str, flags: i32) -> Result<io::Result<File>> {
    use std::os::fd::{AsRawFd, FromRawFd};
    let name = name(text)?;
    let flags = flags | libc::O_RDONLY | libc::O_NOFOLLOW | libc::O_NONBLOCK | libc::O_CLOEXEC;
    // SAFETY: `folder` is open, `name` is NUL-terminated, and a returned
    // descriptor is owned by nobody else.
    Ok(unsafe {
        match libc::openat(folder.as_raw_fd(), name.as_ptr(), flags) {
            -1 => Err(io::Error::last_os_error()),
            fd => Ok(File::from_raw_fd(fd)),
        }
    })
}

#[cfg(unix)]
fn walk(root: &Path, parts: &[String]) -> Result<Option<File>> {
    // The game folder itself may be a link; the player chose it.
    let mut at = File::open(root).with_context(|| root.display().to_string())?;
    for part in parts {
        at = match open_at(&at, part, libc::O_DIRECTORY)? {
            Ok(next) => next,
            Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(None),
            Err(e) => bail!("linked or unreadable folder: {part}: {e}"),
        };
    }
    Ok(Some(at))
}

/// Tells one version of a file from any other, also after a rename.
#[cfg(unix)]
fn identity(folder: &File, text: &str) -> Result<Option<[i64; 5]>> {
    use std::os::fd::AsRawFd;
    let name = name(text)?;
    let mut stat = std::mem::MaybeUninit::<libc::stat>::uninit();
    // SAFETY: `name` is NUL-terminated and `stat` is written before it is read.
    let stat = unsafe {
        let flags = libc::AT_SYMLINK_NOFOLLOW;
        if libc::fstatat(folder.as_raw_fd(), name.as_ptr(), stat.as_mut_ptr(), flags) != 0 {
            let error = io::Error::last_os_error();
            if error.kind() == io::ErrorKind::NotFound {
                return Ok(None);
            }
            return Err(error.into());
        }
        stat.assume_init()
    };
    #[allow(clippy::unnecessary_cast)] // Field widths differ between systems.
    Ok(Some([
        stat.st_dev as i64,
        stat.st_ino as i64,
        stat.st_size as i64,
        stat.st_mtime as i64,
        stat.st_mtime_nsec as i64,
    ]))
}

/// Moves a file in one step that fails if the new name is taken.
#[cfg(unix)]
fn move_new(from_folder: &File, old: &str, to_folder: &File, new: &str) -> Result<()> {
    use std::os::fd::AsRawFd;
    #[cfg(test)]
    if ONLY_REPLACES.get() {
        return Err(Stop::UnsafeDrive.into());
    }
    let (from_name, to_name) = (name(old)?, name(new)?);
    let (from, to) = (from_folder.as_raw_fd(), to_folder.as_raw_fd());
    #[cfg(test)]
    before_move()?;
    #[cfg(test)]
    if IGNORES_NAMES.get() {
        // SAFETY: as below.
        let done = unsafe { libc::renameat(from, from_name.as_ptr(), to, to_name.as_ptr()) };
        anyhow::ensure!(done == 0, io::Error::last_os_error());
        return Ok(());
    }
    // SAFETY: both folders are open and both names are NUL-terminated.
    let done = unsafe {
        #[cfg(target_os = "macos")]
        let result = libc::renameatx_np(
            from,
            from_name.as_ptr(),
            to,
            to_name.as_ptr(),
            libc::RENAME_EXCL,
        );
        #[cfg(target_os = "linux")]
        let result = libc::syscall(
            libc::SYS_renameat2,
            from,
            from_name.as_ptr(),
            to,
            to_name.as_ptr(),
            libc::RENAME_NOREPLACE,
        );
        result == 0
    };
    if done {
        return Ok(());
    }
    let error = io::Error::last_os_error();
    // Depends on the driver, for example for FAT on macOS or network drives.
    // A link and a deletion, or a check and a plain rename, could each destroy
    // a file that somebody puts there in between, so there is no other way.
    if [libc::EINVAL, libc::ENOTSUP, libc::ENOSYS]
        .iter()
        .any(|code| error.raw_os_error() == Some(*code))
    {
        return Err(Stop::UnsafeDrive.into());
    }
    Err(error).context(old.to_owned())
}

#[cfg(test)]
thread_local! {
    /// Runs once at the last moment before a file is moved.
    pub static BEFORE_MOVE: std::cell::Cell<Option<Box<dyn FnOnce()>>> = const { std::cell::Cell::new(None) };
}

#[cfg(test)]
thread_local! {
    /// Lets this many more moves succeed, then fails one or all of the rest.
    pub static FAIL_MOVE: std::cell::Cell<Option<(usize, bool)>> = const { std::cell::Cell::new(None) };
    /// The same for deletions.
    pub static FAIL_DELETE: std::cell::Cell<Option<(usize, bool)>> = const { std::cell::Cell::new(None) };
}

#[cfg(test)]
fn before_move() -> io::Result<()> {
    if let Some(run) = BEFORE_MOVE.take() {
        run();
    }
    countdown(&FAIL_MOVE)
}

/// Fails when the count has run out, once or from then on.
#[cfg(test)]
pub fn countdown(count: &'static std::thread::LocalKey<std::cell::Cell<Option<(usize, bool)>>>) -> io::Result<()> {
    if let Some((left, all)) = count.get() {
        count.set(match left {
            0 => all.then_some((0, all)),
            _ => Some((left - 1, all)),
        });
        if left == 0 {
            return Err(io::Error::from(io::ErrorKind::StorageFull));
        }
    }
    Ok(())
}

#[cfg(all(test, unix))]
thread_local! {
    /// Stands in for a drive that can only replace files.
    pub static ONLY_REPLACES: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
    /// Stands in for a drive that accepts the call and replaces files anyway.
    pub static IGNORES_NAMES: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
}

#[cfg(unix)]
fn unlink(folder: &File, text: &str, flags: i32) -> Result<()> {
    use std::os::fd::AsRawFd;
    let name = name(text)?;
    // SAFETY: `folder` is open and `name` is NUL-terminated.
    if unsafe { libc::unlinkat(folder.as_raw_fd(), name.as_ptr(), flags) } != 0 {
        return Err(io::Error::last_os_error()).context(text.to_owned());
    }
    Ok(())
}

#[cfg(unix)]
impl Folder {
    /// The game still leads to the folder that was opened.
    fn in_place(&self) -> bool {
        use std::os::unix::fs::MetadataExt;
        let id = |folder: &File| folder.metadata().ok().map(|m| (m.dev(), m.ino()));
        let now = walk(&self.root, &self.parts).ok().flatten();
        now.is_some_and(|now| id(&now).is_some() && id(&now) == id(&self.open))
    }

    pub fn used(&self, name: &str) -> Result<bool> {
        Ok(identity(&self.open, name)?.is_some())
    }

    /// An ordinary file, not a link.
    pub(crate) fn read(&self, name: &str) -> Result<Option<File>> {
        match open_at(&self.open, name, 0)? {
            Ok(file) if file.metadata()?.is_file() => Ok(Some(file)),
            _ => Ok(None),
        }
    }

    fn open_to_write(&self, name: &str) -> Result<File> {
        let file = open_at(&self.open, name, libc::O_WRONLY)?.with_context(|| name.to_owned())?;
        anyhow::ensure!(file.metadata()?.is_file(), "not a file: {name}");
        Ok(file)
    }

    pub(crate) fn texture_partial(&self, text: &str) -> Result<File> {
        use std::os::fd::{AsRawFd, FromRawFd};
        let name = name(text)?;
        let flags = libc::O_RDWR | libc::O_CREAT | libc::O_NOFOLLOW | libc::O_NONBLOCK | libc::O_CLOEXEC;
        // SAFETY: held directory, NUL-terminated name, exclusively owned returned fd.
        let fd = unsafe { libc::openat(self.open.as_raw_fd(), name.as_ptr(), flags, 0o600) };
        if fd < 0 { return Err(io::Error::last_os_error().into()); }
        let file = unsafe { File::from_raw_fd(fd) };
        anyhow::ensure!(file.metadata()?.is_file() && links(&file)? == 1, "not a private partial");
        Ok(file)
    }

    /// Deletes a file of ours that is known by its name alone.
    pub fn forget(&self, file: &str) -> Result<()> {
        #[cfg(test)]
        countdown(&FAIL_DELETE)?;
        match open_at(&self.open, file, 0)? {
            Ok(open) if open.metadata()?.is_file() => unlink(&self.open, file, 0),
            _ => Ok(()), // gone, or a link or folder that we never made
        }
    }

    /// Moves a finished file from `from` in here. It never replaces a file, and
    /// goes back if this folder has been moved out of the game meanwhile.
    pub fn receive(&self, from: &Folder, file: &str, name: &str) -> Result<()> {
        move_new(&from.open, file, &self.open, name)?;
        if self.in_place() {
            return Ok(());
        }
        move_new(&self.open, name, &from.open, file)?;
        bail!("the folder was moved: {name}")
    }

    #[cfg_attr(not(test), allow(dead_code))] // Until a command lays parts out.
    pub fn receive_folder(&self, from: &Folder, folder: &str, name: &str) -> Result<()> {
        self.receive(from, folder, name)
    }

    /// Moves a checked file in here and reads it once more in its new place.
    /// False when its content is wrong by then; it is back in `from` again.
    ///
    /// The move goes by name. If another file came along, nobody knows whose it
    /// is: it leaves this folder, too, but under a name that is never deleted.
    /// A file that is put or changed here after that stays.
    pub fn receive_ours(&self, from: &Folder, file: &str, name: &str, incoming: &mut Incoming, moved: &dyn Fn(), ours: Ours) -> Result<bool> {
        use std::os::unix::fs::MetadataExt;
        let same = |now: &File| -> Result<bool> {
            let (now, open) = (now.metadata()?, incoming.open.metadata()?);
            Ok((now.dev(), now.ino()) == (open.dev(), open.ino()))
        };
        let there = from.read(file)?.map_or(Ok(false), |now| same(&now))?;
        anyhow::ensure!(there && incoming.unchanged()?, "changed since its check: {name}");
        self.receive(from, file, name)?;
        moved();
        if !self.read(name)?.map_or(Ok(false), |now| same(&now))? {
            anyhow::ensure!(self.used(name)?, "taken away: {name}");
            let (_, kept) = from.aside(&format!("{file}.unknown"), &|_| Ok(false))?;
            from.receive(self, name, &kept)?;
            bail!("another file came in place of {name}; it is kept as {kept}");
        }
        // The move itself sets only the change time, and a drive may number the
        // file anew. Another size or time means other content, so there is no
        // need to read it. The change time starts over in `read_again`.
        let now = proof(&incoming.open)?;
        if lasting(&now) != lasting(&incoming.proof) {
            self.send_back(name, &now, from, file)?;
            return Ok(false);
        }
        let checked = incoming.read_again(ours)?;
        let there = self.read(name)?.is_some_and(|now| proof(&now).is_ok_and(|now| now == incoming.proof));
        anyhow::ensure!(there, "replaced while it was checked: {name}");
        if !checked {
            self.send_back(name, &incoming.proof, from, file)?;
        }
        Ok(checked)
    }

    /// Moves a file whose content is ours into `keep`, our own folder, and
    /// returns its name there. None when there is no such file.
    ///
    /// If what arrives there is not what was checked, or this folder has been
    /// moved out of the game meanwhile, it goes back.
    pub fn take(&self, file: &str, keep: &Folder, aside: &str, ours: Ours) -> Result<Option<String>> {
        let mut open = match open_at(&self.open, file, 0)? {
            Ok(open) => open,
            Err(e)
                if e.kind() == io::ErrorKind::NotFound || e.raw_os_error() == Some(libc::ELOOP) =>
            {
                return Ok(None)
            }
            Err(e) => return Err(e).context(file.to_owned()),
        };
        let checked = identity(&self.open, file)?;
        if !open.metadata()?.is_file() || !ours(&mut open)? {
            return Ok(None);
        }
        {
            use std::os::unix::fs::MetadataExt;
            let meta = open.metadata()?;
            let read = [
                meta.dev() as i64,
                meta.ino() as i64,
                meta.size() as i64,
                meta.mtime(),
                meta.mtime_nsec(),
            ];
            anyhow::ensure!(checked == Some(read), "changed while it was read: {file}");
        }
        let (_, aside) = keep.aside(aside, &|_| Ok(false))?;
        move_new(&self.open, file, &keep.open, &aside)?;
        // A drive may number a moved file anew; then its content decides.
        let same = identity(&keep.open, &aside)? == checked
            || match open_at(&keep.open, &aside, 0)? {
                Ok(mut moved) => moved.metadata()?.is_file() && ours(&mut moved)?,
                Err(_) => false,
            };
        if same && self.in_place() {
            return Ok(Some(aside));
        }
        move_new(&keep.open, &aside, &self.open, file)
            .with_context(|| format!("kept as {aside}"))?;
        bail!("changed while it was being moved: {file}")
    }

    /// Lets moves reach the disk. Some network drives cannot do this.
    pub fn sync(&self) {
        let _ = crate::store::flush(&self.open);
    }

    /// Deletes a folder inside this one if it is empty.
    pub fn remove_empty(&self, folder: &str) -> Result<()> {
        anyhow::ensure!(self.in_place(), "moved while it was in use");
        unlink(&self.open, folder, libc::AT_REMOVEDIR)
    }
}

/// Held handles do not share deletion, so Windows refuses to move or replace
/// any of these folders, or one above them, until they are closed.
#[cfg(windows)]
type Open = (PathBuf, Vec<File>);

#[cfg(windows)]
const DELETE: u32 = 0x0001_0000;

#[cfg(windows)]
fn open_plain(path: &Path, access: u32, share: u32) -> io::Result<Option<File>> {
    use std::os::windows::fs::{MetadataExt, OpenOptionsExt};
    use windows_sys::Win32::Storage::FileSystem::{
        FILE_ATTRIBUTE_REPARSE_POINT, FILE_FLAG_BACKUP_SEMANTICS, FILE_FLAG_OPEN_REPARSE_POINT,
    };
    let file = std::fs::OpenOptions::new()
        .access_mode(access)
        .share_mode(share)
        .custom_flags(FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT)
        .open(path)?;
    let linked = file.metadata()?.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT != 0;
    Ok((!linked).then_some(file))
}

#[cfg(windows)]
fn walk(root: &Path, parts: &[String]) -> Result<Option<Open>> {
    use windows_sys::Win32::Foundation::GENERIC_READ;
    use windows_sys::Win32::Storage::FileSystem::{FILE_SHARE_READ, FILE_SHARE_WRITE};
    let (mut path, mut held) = (root.to_owned(), Vec::new());
    for part in parts {
        path.push(part);
        match open_plain(&path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE) {
            Ok(Some(folder)) if folder.metadata()?.is_dir() => held.push(folder),
            Ok(_) => bail!("linked folder: {part}"),
            Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(None),
            Err(e) => bail!("unreadable folder: {part}: {e}"),
        }
    }
    Ok(Some((path, held)))
}

#[cfg(windows)]
fn set_open(file: &File, class: i32, value: &[u64], bytes: usize) -> io::Result<()> {
    use std::os::windows::io::AsRawHandle;
    use windows_sys::Win32::Storage::FileSystem::SetFileInformationByHandle;
    assert!(bytes <= std::mem::size_of_val(value));
    // SAFETY: the handle is open, and `value` is aligned and long enough.
    let ok = unsafe {
        SetFileInformationByHandle(
            file.as_raw_handle(),
            class,
            value.as_ptr().cast(),
            bytes as u32,
        )
    };
    if ok == 0 {
        return Err(io::Error::last_os_error());
    }
    Ok(())
}

/// Deletes exactly the file or empty folder that is open.
#[cfg(windows)]
fn delete_open(file: &File) -> io::Result<()> {
    use windows_sys::Win32::Storage::FileSystem::FileDispositionInfo;
    // FILE_DISPOSITION_INFO is a single BOOLEAN.
    set_open(file, FileDispositionInfo, &[u64::from_ne_bytes([1; 8])], 1)
}

/// Moves exactly the file that is open. It never replaces another one.
#[cfg(windows)]
fn move_open(file: &File, folder: &Folder, name: &str) -> io::Result<()> {
    use std::mem::offset_of;
    use std::os::windows::ffi::OsStrExt;
    use windows_sys::Win32::Storage::FileSystem::{FileRenameInfo, FILE_RENAME_INFO};
    // The canonical form has no limit of 260 characters.
    let path = std::fs::canonicalize(&folder.open.0)?.join(name);
    let path: Vec<u8> = path
        .as_os_str()
        .encode_wide()
        .flat_map(u16::to_ne_bytes)
        .collect();
    // Zero means: do not replace, and the name is a full path.
    let (length, start) = (
        offset_of!(FILE_RENAME_INFO, FileNameLength),
        offset_of!(FILE_RENAME_INFO, FileName),
    );
    let size = (start + path.len() + 2).max(std::mem::size_of::<FILE_RENAME_INFO>());
    let mut bytes = vec![0u8; size.next_multiple_of(8)];
    bytes[length..length + 4].copy_from_slice(&(path.len() as u32).to_ne_bytes());
    bytes[start..start + path.len()].copy_from_slice(&path);
    let words: Vec<u64> = bytes
        .chunks_exact(8)
        .map(|c| u64::from_ne_bytes(c.try_into().unwrap()))
        .collect();
    #[cfg(test)]
    before_move()?;
    set_open(file, FileRenameInfo, &words, size)
}

#[cfg(windows)]
impl Folder {
    /// An ordinary file, not a link, that nobody can write, move or replace
    /// until it is closed.
    fn held(&self, name: &str) -> Result<Option<File>> {
        use windows_sys::Win32::Foundation::GENERIC_READ;
        use windows_sys::Win32::Storage::FileSystem::FILE_SHARE_READ;
        match open_plain(&self.open.0.join(name), GENERIC_READ | DELETE, FILE_SHARE_READ) {
            Ok(Some(file)) if file.metadata()?.is_file() => Ok(Some(file)),
            Ok(_) => Ok(None),
            Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(None),
            Err(e) => Err(e).context(name.to_owned()),
        }
    }

    pub fn used(&self, name: &str) -> Result<bool> {
        match self.open.0.join(name).symlink_metadata() {
            Ok(_) => Ok(true),
            Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(false),
            Err(e) => Err(e).context(name.to_owned()),
        }
    }

    pub(crate) fn read(&self, name: &str) -> Result<Option<File>> {
        self.held(name)
    }

    fn open_to_write(&self, name: &str) -> Result<File> {
        use windows_sys::Win32::Foundation::{GENERIC_READ, GENERIC_WRITE};
        let file = open_plain(&self.open.0.join(name), GENERIC_READ | GENERIC_WRITE, 0)
            .with_context(|| name.to_owned())?
            .filter(|f| f.metadata().is_ok_and(|m| m.is_file()));
        file.with_context(|| format!("not a file: {name}"))
    }

    pub(crate) fn texture_partial(&self, name: &str) -> Result<File> {
        use std::os::windows::fs::{MetadataExt, OpenOptionsExt};
        use windows_sys::Win32::Storage::FileSystem::{FILE_ATTRIBUTE_REPARSE_POINT, FILE_FLAG_OPEN_REPARSE_POINT};
        let file = std::fs::OpenOptions::new().read(true).write(true).create(true).truncate(false)
            .share_mode(0).custom_flags(FILE_FLAG_OPEN_REPARSE_POINT).open(self.open.0.join(name))?;
        anyhow::ensure!(file.metadata()?.is_file() && file.metadata()?.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT == 0 && links(&file)? == 1, "not a private partial");
        Ok(file)
    }

    /// Deletes a file of ours that is known by its name alone.
    pub fn forget(&self, file: &str) -> Result<()> {
        #[cfg(test)]
        countdown(&FAIL_DELETE)?;
        match self.held(file)? {
            Some(open) => delete_open(&open).with_context(|| file.to_owned()),
            None => Ok(()),
        }
    }

    /// Moves a finished file from `from` in here. It never replaces a file, and
    /// the held handles keep both folders where they are.
    pub fn receive(&self, from: &Folder, file: &str, name: &str) -> Result<()> {
        let open = from.held(file)?.with_context(|| format!("no file {file}"))?;
        move_open(&open, self, name).with_context(|| name.to_owned())
    }

    #[cfg_attr(not(test), allow(dead_code))] // Until a command lays parts out.
    pub fn receive_folder(&self, from: &Folder, folder: &str, name: &str) -> Result<()> {
        use windows_sys::Win32::Foundation::GENERIC_READ;
        use windows_sys::Win32::Storage::FileSystem::{FILE_SHARE_READ, FILE_SHARE_WRITE};
        let open = open_plain(&from.open.0.join(folder), GENERIC_READ | DELETE, FILE_SHARE_READ | FILE_SHARE_WRITE)?
            .filter(|f| f.metadata().is_ok_and(|m| m.is_dir()));
        move_open(&open.with_context(|| format!("no folder {folder}"))?, self, name).with_context(|| name.to_owned())
    }

    /// Moves a checked file in here and reads it once more in its new place.
    /// The same open file is checked, moved and read again.
    pub fn receive_ours(&self, from: &Folder, file: &str, name: &str, incoming: &mut Incoming, moved: &dyn Fn(), ours: Ours) -> Result<bool> {
        move_open(&incoming.open, self, name).with_context(|| name.to_owned())?;
        moved();
        let checked = incoming.read_again(ours)?;
        if !checked {
            let (_, back) = from.aside(file, &|_| Ok(false))?;
            move_open(&incoming.open, from, &back).with_context(|| format!("not ours: {name}"))?;
        }
        Ok(checked)
    }

    /// Moves a file whose content is ours into `keep`, our own folder, and
    /// returns its name there. None when there is no such file.
    ///
    /// The same open file is checked and moved, so it cannot be another one.
    pub fn take(&self, file: &str, keep: &Folder, aside: &str, ours: Ours) -> Result<Option<String>> {
        let Some(mut open) = self.held(file)? else {
            return Ok(None);
        };
        if !ours(&mut open)? {
            return Ok(None);
        }
        let (_, aside) = keep.aside(aside, &|_| Ok(false))?;
        move_open(&open, keep, &aside).with_context(|| file.to_owned())?;
        Ok(Some(aside))
    }

    /// Windows records moves in order by itself.
    pub fn sync(&self) {}

    /// Deletes a folder inside this one if it is empty.
    pub fn remove_empty(&self, folder: &str) -> Result<()> {
        use windows_sys::Win32::Storage::FileSystem::{FILE_SHARE_READ, FILE_SHARE_WRITE};
        let path = self.open.0.join(folder);
        let open = open_plain(&path, DELETE, FILE_SHARE_READ | FILE_SHARE_WRITE)?;
        delete_open(&open.context("linked folder")?).with_context(|| folder.to_owned())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::io::Read;

    fn game() -> (tempfile::TempDir, PathBuf) {
        let dir = tempfile::tempdir().unwrap();
        let game = dir.path().join("game");
        fs::create_dir_all(game.join("a/b")).unwrap();
        fs::create_dir_all(game.join("keep")).unwrap();
        fs::write(game.join("a/b/movie"), b"ours").unwrap();
        (dir, game)
    }

    fn is_ours(file: &mut File) -> Result<bool> {
        let mut text = String::new();
        file.read_to_string(&mut text)?;
        Ok(text == "ours")
    }

    /// Runs `meddle` between the check and the deletion.
    fn remove(game: &Path, meddle: impl Fn()) -> Result<bool> {
        let folder = Folder::open(game, "a/b")?.unwrap();
        let keep = Folder::open(game, "keep")?.unwrap();
        let left = keep.clear_aside("aside", &is_ours)?;
        let taken = folder.take("movie", &keep, "aside", &|file| {
            let ours = is_ours(file)?;
            meddle();
            Ok(ours)
        })?;
        match taken {
            Some(name) => keep.forget(&name).map(|_| true),
            None => Ok(left),
        }
    }

    fn kept(game: &Path) -> usize {
        let names = fs::read_dir(game.join("keep")).unwrap().flatten();
        // macOS keeps attributes in "._" files on FAT and exFAT.
        let own = names.filter(|e| !e.file_name().to_string_lossy().starts_with("._"));
        own.count()
    }

    fn bring(folder: &Folder, keep: &Folder, moved: &dyn Fn(), ours: Ours) -> Result<bool> {
        let mut incoming = keep.incoming("part", &is_ours)?.context("wrong before the move")?;
        folder.receive_ours(keep, "part", "new", &mut incoming, moved, ours)
    }

    #[test]
    fn only_a_checked_file_of_ours_stays_where_it_arrives() {
        let (_dir, game) = game();
        let folder = Folder::open(&game, "a/b").unwrap().unwrap();
        let keep = Folder::open(&game, "keep").unwrap().unwrap();
        let (part, place) = (game.join("keep/part"), game.join("a/b/new"));
        fs::write(&part, b"else").unwrap();
        assert!(bring(&folder, &keep, &|| (), &is_ours).is_err());
        assert!(!place.exists() && fs::read(&part).unwrap() == b"else");
        fs::write(&part, b"ours").unwrap();
        assert!(bring(&folder, &keep, &|| (), &is_ours).unwrap());
        assert!(fs::read(&place).unwrap() == b"ours" && !part.exists());
    }

    #[cfg(unix)]
    #[test]
    fn a_file_changed_around_its_move_is_noticed() {
        let (_dir, game) = game();
        let folder = Folder::open(&game, "a/b").unwrap().unwrap();
        let keep = Folder::open(&game, "keep").unwrap().unwrap();
        let (part, place) = (game.join("keep/part"), game.join("a/b/new"));
        // Changed in place after the move: it goes back.
        fs::write(&part, b"ours").unwrap();
        assert!(!bring(&folder, &keep, &|| fs::write(&place, b"else").unwrap(), &is_ours).unwrap());
        assert!(!place.exists() && fs::read(&part).unwrap() == b"else");
        // Swapped by the time of the move: kept under a name of its own.
        for number in ["", ".1"] {
            fs::write(&part, b"ours").unwrap();
            let (from, to) = (game.join("mine"), part.clone());
            fs::write(&from, b"mine").unwrap();
            BEFORE_MOVE.set(Some(Box::new(move || fs::rename(from, to).unwrap())));
            assert!(bring(&folder, &keep, &|| (), &is_ours).is_err());
            assert!(!place.exists() && !part.exists());
            assert_eq!(fs::read(game.join(format!("keep/part.unknown{number}"))).unwrap(), b"mine");
        }
        // Changed or replaced while it is read there: that one stays.
        for replaced in [false, true] {
            fs::write(&part, b"ours").unwrap();
            let moved = bring(&folder, &keep, &|| (), &|file| {
                let ours = is_ours(file);
                // Of another size: FAT keeps the time of a change only to two seconds.
                if replaced {
                    fs::write(game.join("mine"), b"the player's").unwrap();
                    fs::rename(game.join("mine"), &place).unwrap();
                } else {
                    fs::write(&place, b"the player's").unwrap();
                }
                ours
            });
            assert!(moved.is_err() && !part.exists());
            assert_eq!(fs::read(&place).unwrap(), b"the player's");
            fs::remove_file(&place).unwrap();
        }
    }

    /// Reading a long movie again only to learn what its size tells is a waste.
    #[cfg(unix)]
    #[test]
    fn another_size_after_the_move_is_noticed_without_reading_again() {
        let (_dir, game) = game();
        let folder = Folder::open(&game, "a/b").unwrap().unwrap();
        let keep = Folder::open(&game, "keep").unwrap().unwrap();
        let (part, place) = (game.join("keep/part"), game.join("a/b/new"));
        for longer in [true, false] {
            fs::write(&part, b"ours").unwrap();
            let read = std::cell::Cell::new(0);
            let ours = |file: &mut File| {
                read.set(read.get() + 1);
                is_ours(file)
            };
            if longer {
                let part = part.clone();
                BEFORE_MOVE.set(Some(Box::new(move || fs::write(part, b"ours and more").unwrap())));
            }
            assert_eq!(bring(&folder, &keep, &|| (), &ours).unwrap(), !longer);
            assert_eq!(read.get(), usize::from(!longer));
            assert_eq!(place.exists(), !longer);
            assert_eq!(part.exists(), longer);
        }
    }

    #[cfg(windows)]
    #[test]
    fn nobody_can_touch_a_file_between_its_check_and_its_record() {
        let (_dir, game) = game();
        let folder = Folder::open(&game, "a/b").unwrap().unwrap();
        let keep = Folder::open(&game, "keep").unwrap().unwrap();
        let (part, place, mine) = (game.join("keep/part"), game.join("a/b/new"), game.join("mine"));
        let denied = |path: &Path| {
            fs::write(&mine, b"mine").unwrap();
            assert!(fs::OpenOptions::new().write(true).open(path).is_err());
            assert!(fs::rename(path, game.join("other")).is_err());
            assert!(fs::rename(&mine, path).is_err());
            assert!(fs::remove_file(path).is_err());
            assert_eq!(fs::read(path).unwrap(), b"ours");
        };
        fs::write(&part, b"ours").unwrap();
        let mut incoming = keep.incoming("part", &is_ours).unwrap().unwrap();
        denied(&part);
        let done = folder.receive_ours(&keep, "part", "new", &mut incoming, &|| denied(&place), &is_ours);
        assert!(done.unwrap() && !part.exists());
        denied(&place);
        drop(incoming);
        fs::remove_file(&place).unwrap();
    }

    #[test]
    fn deletes_only_a_file_that_is_ours() {
        let (_dir, game) = game();
        assert!(remove(&game, || ()).unwrap());
        assert!(!game.join("a/b/movie").exists() && kept(&game) == 0);
        assert!(!remove(&game, || ()).unwrap());
        fs::write(game.join("a/b/movie"), b"mine").unwrap();
        assert!(!remove(&game, || ()).unwrap());
        assert_eq!(fs::read(game.join("a/b/movie")).unwrap(), b"mine");
        assert!(Folder::open(&game, "a/none").unwrap().is_none());
        let folder = Folder::open(&game, "a").unwrap().unwrap();
        assert!(folder.remove_empty("b").is_err());
        fs::remove_file(game.join("a/b/movie")).unwrap();
        folder.remove_empty("b").unwrap();
        assert!(!game.join("a/b").exists());
    }

    #[test]
    fn a_file_exchanged_after_the_check_survives() {
        let (_dir, game) = game();
        let movie = game.join("a/b/movie");
        fs::write(game.join("other"), b"mine").unwrap();
        let exchanged = std::cell::Cell::new(false);
        let result = remove(&game, || {
            let now = fs::rename(game.join("other"), &movie).is_ok();
            exchanged.set(exchanged.get() || now);
        });
        // Windows refuses the exchange, so there the checked file is deleted.
        assert_eq!(exchanged.get(), cfg!(unix));
        if exchanged.get() {
            assert!(result.is_err());
            assert_eq!(fs::read(&movie).unwrap(), b"mine");
        } else {
            assert!(result.unwrap() && game.join("other").exists());
        }
        assert_eq!(kept(&game), 0);
    }

    #[test]
    fn a_folder_moved_out_after_the_check_keeps_its_files() {
        for part in ["a/b", "a"] {
            let (dir, game) = game();
            let outside = dir.path().join("outside");
            let moved = std::cell::Cell::new(false);
            let result = remove(&game, || {
                moved.set(fs::rename(game.join(part), &outside).is_ok());
            });
            assert_eq!(moved.get(), cfg!(unix), "{part}");
            if moved.get() {
                assert!(result.is_err());
                let movie = outside.join(if part == "a" { "b/movie" } else { "movie" });
                assert_eq!(fs::read(movie).unwrap(), b"ours");
            } else {
                assert!(result.unwrap());
            }
            assert_eq!(kept(&game), 0);
        }
    }

    #[test]
    fn a_received_file_replaces_nothing() {
        let (_dir, game) = game();
        fs::write(game.join("keep/new"), b"new").unwrap();
        let folder = Folder::open(&game, "a/b").unwrap().unwrap();
        let keep = Folder::open(&game, "keep").unwrap().unwrap();
        assert!(folder.receive(&keep, "new", "movie").is_err());
        assert_eq!(fs::read(game.join("a/b/movie")).unwrap(), b"ours");
        folder.receive(&keep, "new", "other").unwrap();
        assert_eq!(fs::read(game.join("a/b/other")).unwrap(), b"new");
        assert_eq!(kept(&game), 0);
    }

    #[cfg(unix)]
    #[test]
    fn a_file_is_not_received_into_a_folder_that_was_moved_out() {
        let (dir, game) = game();
        fs::write(game.join("keep/new"), b"new").unwrap();
        let folder = Folder::open(&game, "a/b").unwrap().unwrap();
        let keep = Folder::open(&game, "keep").unwrap().unwrap();
        fs::rename(game.join("a/b"), dir.path().join("outside")).unwrap();
        assert!(folder.receive(&keep, "new", "other").is_err());
        assert!(!dir.path().join("outside/other").exists());
        assert_eq!(fs::read(game.join("keep/new")).unwrap(), b"new");
    }

    #[test]
    fn a_file_that_appears_right_before_a_move_is_never_replaced() {
        let (_dir, game) = game();
        let folder = Folder::open(&game, "a/b").unwrap().unwrap();
        let keep = Folder::open(&game, "keep").unwrap().unwrap();
        fs::write(game.join("keep/new"), b"new").unwrap();
        // Any check for a free name has passed by then.
        let appear = |path: PathBuf| {
            BEFORE_MOVE.set(Some(Box::new(move || fs::write(path, b"mine").unwrap())));
        };
        appear(game.join("a/b/place"));
        assert!(folder.receive(&keep, "new", "place").is_err());
        assert_eq!(fs::read(game.join("a/b/place")).unwrap(), b"mine");
        assert_eq!(fs::read(game.join("keep/new")).unwrap(), b"new");
        appear(game.join("keep/aside"));
        assert!(folder.take("movie", &keep, "aside", &is_ours).is_err());
        assert_eq!(fs::read(game.join("keep/aside")).unwrap(), b"mine");
        assert_eq!(fs::read(game.join("a/b/movie")).unwrap(), b"ours");
    }

    #[test]
    fn only_one_of_two_competing_files_gets_a_name() {
        let (_dir, game) = game();
        let folder = Folder::open(&game, "a/b").unwrap().unwrap();
        let keep = Folder::open(&game, "keep").unwrap().unwrap();
        let (from, to) = (game.join("keep/new"), game.join("a/b/place"));
        for _ in 0..300 {
            fs::write(&from, b"new").unwrap();
            let start = std::sync::Barrier::new(2);
            let (moved, created) = std::thread::scope(|threads| {
                let other = threads.spawn(|| {
                    start.wait();
                    File::create_new(&to).is_ok()
                });
                start.wait();
                let moved = folder.receive(&keep, "new", "place").is_ok();
                (moved, other.join().unwrap())
            });
            assert!(moved != created);
            assert_eq!(fs::read(&to).unwrap().is_empty(), created);
            assert_eq!(from.exists(), created);
            fs::remove_file(&to).unwrap();
        }
    }

    #[test]
    fn a_stopped_deletion_is_finished_and_a_foreign_file_is_not_touched() {
        let (_dir, game) = game();
        fs::rename(game.join("a/b/movie"), game.join("keep/aside")).unwrap();
        assert!(remove(&game, || ()).unwrap());
        assert_eq!(kept(&game), 0);
        fs::write(game.join("a/b/movie"), b"ours").unwrap();
        fs::write(game.join("keep/aside"), b"mine").unwrap();
        assert!(remove(&game, || ()).unwrap());
        assert_eq!(fs::read(game.join("keep/aside")).unwrap(), b"mine");
        assert!(!game.join("a/b/movie").exists() && kept(&game) == 1);
    }

    #[test]
    fn a_file_put_aside_returns_and_replaces_nothing() {
        let (_dir, game) = game();
        let folder = Folder::open(&game, "a/b").unwrap().unwrap();
        let keep = Folder::open(&game, "keep").unwrap().unwrap();
        // A file of somebody else does not hide ours behind it.
        fs::write(game.join("keep/aside"), b"mine").unwrap();
        let take = || folder.take("movie", &keep, "aside", &is_ours).unwrap();
        assert_eq!(take().as_deref(), Some("aside.1"));
        assert!(!game.join("a/b/movie").exists() && keep.has_aside("aside", &is_ours).unwrap());
        folder.put_back("movie", &keep, "aside", &is_ours).unwrap();
        assert_eq!(fs::read(game.join("a/b/movie")).unwrap(), b"ours");
        take();
        fs::write(game.join("a/b/movie"), b"newer").unwrap();
        assert!(folder.put_back("movie", &keep, "aside", &is_ours).is_err());
        assert_eq!(fs::read(game.join("a/b/movie")).unwrap(), b"newer");
        assert_eq!(fs::read(game.join("keep/aside")).unwrap(), b"mine");
        assert_eq!(fs::read(game.join("keep/aside.1")).unwrap(), b"ours");
    }

    #[test]
    fn a_file_linked_under_another_name_is_not_emptied() {
        let (_dir, game) = game();
        let folder = Folder::open(&game, "a/b").unwrap().unwrap();
        fs::hard_link(game.join("a/b/movie"), game.join("keep/other")).unwrap();
        assert!(folder.mark("movie", "marked", &is_ours).is_err());
        assert!(folder.empty("movie").is_err());
        assert_eq!(fs::read(game.join("keep/other")).unwrap(), b"ours");
        fs::remove_file(game.join("keep/other")).unwrap();
        folder.mark("movie", "marked", &is_ours).unwrap();
        folder.empty("marked").unwrap();
        assert_eq!(fs::read(game.join("a/b/marked")).unwrap(), b"");
    }

    #[test]
    fn a_proof_follows_the_file_and_not_its_content() {
        let (_dir, game) = game();
        let folder = Folder::open(&game, "a/b").unwrap().unwrap();
        let keep = Folder::open(&game, "keep").unwrap().unwrap();
        let proof = folder.proof("movie").unwrap();
        keep.receive(&folder, "movie", "moved").unwrap();
        assert!(keep.is("moved", &proof, &is_ours).unwrap());
        // A copy, even one that keeps the times, is another file.
        fs::copy(game.join("keep/moved"), game.join("a/b/movie")).unwrap();
        let time = fs::metadata(game.join("keep/moved")).unwrap().modified().unwrap();
        let copy = File::options().write(true).open(game.join("a/b/movie")).unwrap();
        copy.set_modified(time).unwrap();
        drop(copy);
        assert!(!folder.is("movie", &proof, &is_ours).unwrap());
        assert_eq!(folder.proof("none").unwrap(), "");
        assert!(!folder.is("none", "", &is_ours).unwrap());
        fs::write(game.join("keep/moved"), b"mine").unwrap();
        assert!(!keep.is("moved", &proof, &is_ours).unwrap());
    }

    #[test]
    fn long_paths_can_be_moved() {
        let dir = tempfile::tempdir().unwrap();
        // The canonical form lets the test itself make such a path on Windows.
        let game = fs::canonicalize(dir.path()).unwrap().join("g".repeat(150));
        let game = game.join("h".repeat(150));
        fs::create_dir_all(game.join("a")).unwrap();
        fs::create_dir_all(game.join("keep")).unwrap();
        fs::write(game.join("a/movie"), b"ours").unwrap();
        let plain = game.to_str().unwrap().trim_start_matches(r"\\?\");
        let folder = Folder::open(Path::new(plain), "a").unwrap().unwrap();
        let keep = Folder::open(Path::new(plain), "keep").unwrap().unwrap();
        let name = folder.take("movie", &keep, "aside", &is_ours).unwrap();
        folder.receive(&keep, &name.unwrap(), "back").unwrap();
        assert_eq!(fs::read(game.join("a/back")).unwrap(), b"ours");
    }
}
