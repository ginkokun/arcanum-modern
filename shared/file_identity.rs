//! Platform primitives for a staged file's identity and atomic no-replace
//! move. Shared by the HD helper and the first-install journal.
use anyhow::Result;
#[cfg(windows)]
use std::path::Path;
use std::{fs::File, io};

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

/// Creation time is zero where a drive does not report it. The device number is
/// left out, since it may change with a restart, just when this is needed.
#[cfg(unix)]
pub fn proof(file: &File) -> Result<String> {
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

/// Creation time is left out: Windows may copy it from a file that had the
/// same name shortly before.
#[cfg(windows)]
pub fn proof(file: &File) -> Result<String> {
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
pub fn information(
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

/// Move between already open folders, with no replacement.
#[cfg(unix)]
pub fn move_new(
    from_folder: &File,
    from_name: &std::ffi::CStr,
    to_folder: &File,
    to_name: &std::ffi::CStr,
) -> io::Result<()> {
    use std::os::fd::AsRawFd;
    let (from, to) = (from_folder.as_raw_fd(), to_folder.as_raw_fd());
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
    Err(io::Error::last_os_error())
}

#[cfg(windows)]
pub fn set_open(file: &File, class: i32, value: &[u64], bytes: usize) -> io::Result<()> {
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

/// Moves exactly the file that is open. It never replaces another one.
#[cfg(windows)]
pub fn move_open(file: &File, folder: &Path, name: &str) -> io::Result<()> {
    use std::mem::offset_of;
    use std::os::windows::ffi::OsStrExt;
    use windows_sys::Win32::Storage::FileSystem::{FileRenameInfo, FILE_RENAME_INFO};
    // The canonical form has no limit of 260 characters.
    let path = std::fs::canonicalize(folder)?.join(name);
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
    set_open(file, FileRenameInfo, &words, size)
}
