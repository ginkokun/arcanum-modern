//! Whether the Renaissance game of one folder is running, for the first
//! installation. The original game does not matter: none of its files change.
use crate::GAME;
use std::path::Path;

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum GameStatus {
    Running,
    NotRunning,
    CannotTell,
}
use GameStatus::*;

pub fn game_status(root: &Path) -> GameStatus {
    let Ok(root) = root.canonicalize() else {
        return CannotTell;
    };
    #[cfg(target_os = "linux")]
    return in_proc(Path::new("/proc"), &root.join(GAME));
    #[cfg(target_os = "macos")]
    return listed_by("/bin/ps", &root.join(GAME));
    #[cfg(windows)]
    return in_snapshot(&crate::platform::normal_path(&root).join(GAME));
}

/// A process that ended or that we may not read is passed over, but a list
/// without this very process is not the list of the running ones.
#[cfg(target_os = "linux")]
fn in_proc(proc: &Path, target: &Path) -> GameStatus {
    use std::os::unix::ffi::OsStrExt;
    let Ok(entries) = std::fs::read_dir(proc) else {
        return CannotTell;
    };
    let target = target.as_os_str().as_bytes();
    let own = std::process::id();
    let mut complete = false;
    for entry in entries.flatten() {
        let Ok(id) = entry.file_name().to_string_lossy().parse::<u32>() else {
            continue;
        };
        complete |= id == own;
        if let Ok(exe) = std::fs::read_link(entry.path().join("exe")) {
            let name = exe.as_os_str().as_bytes();
            if name == target || name.strip_suffix(b" (deleted)") == Some(target) {
                return Running;
            }
        }
    }
    if complete {
        NotRunning
    } else {
        CannotTell
    }
}

#[cfg(target_os = "macos")]
fn listed_by(ps: &str, target: &Path) -> GameStatus {
    use std::{ffi::OsStr, os::unix::ffi::OsStrExt};
    // In another locale ps writes other letters than ASCII as escapes.
    let output = std::process::Command::new(ps)
        .args(["-axo", "comm="])
        .env("LC_ALL", "en_US.UTF-8")
        .output();
    let list = match output {
        Ok(out) if out.status.success() && !out.stdout.is_empty() => out.stdout,
        _ => return CannotTell,
    };
    let running = list.split(|c| *c == b'\n').any(|line| {
        // The path as it was started, which may lead through a link.
        let path = Path::new(OsStr::from_bytes(line));
        path == target
            || (path.is_absolute()
                && path.file_name() == target.file_name()
                && path.canonicalize().is_ok_and(|path| path == target))
    });
    if running {
        Running
    } else {
        NotRunning
    }
}

#[cfg(windows)]
fn in_snapshot(target: &Path) -> GameStatus {
    use std::{ffi::OsString, os::windows::ffi::OsStringExt, path::PathBuf};
    use windows_sys::Win32::{
        Foundation::*,
        System::{Diagnostics::ToolHelp::*, Threading::*},
    };
    struct Handle(HANDLE);
    impl Drop for Handle {
        fn drop(&mut self) {
            unsafe {
                CloseHandle(self.0);
            }
        }
    }
    let lower = |path: &Path| path.to_string_lossy().to_lowercase();
    let target = lower(target);
    let mut result = NotRunning;
    let mut complete = false;
    unsafe {
        let handle = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
        if handle == INVALID_HANDLE_VALUE {
            return CannotTell;
        }
        let snapshot = Handle(handle);
        let mut entry: PROCESSENTRY32W = std::mem::zeroed();
        entry.dwSize = std::mem::size_of_val(&entry) as u32;
        let mut found = Process32FirstW(snapshot.0, &mut entry);
        while found != 0 {
            complete |= entry.th32ProcessID == std::process::id();
            let name = &entry.szExeFile;
            let end = name.iter().position(|c| *c == 0).unwrap_or(name.len());
            if String::from_utf16_lossy(&name[..end]).eq_ignore_ascii_case(GAME) {
                let process =
                    OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, entry.th32ProcessID);
                if process.is_null() {
                    // This error means that it has ended by now.
                    if GetLastError() != ERROR_INVALID_PARAMETER {
                        result = CannotTell;
                    }
                } else {
                    let process = Handle(process);
                    let mut buf = vec![0u16; 32768];
                    let mut size = buf.len() as u32;
                    let mut code = 0;
                    if QueryFullProcessImageNameW(process.0, 0, buf.as_mut_ptr(), &mut size) != 0 {
                        let path = PathBuf::from(OsString::from_wide(&buf[..size as usize]));
                        let real = path.canonicalize();
                        if lower(&path) == target
                            || real
                                .is_ok_and(|p| lower(&crate::platform::normal_path(&p)) == target)
                        {
                            return Running;
                        }
                    } else if GetExitCodeProcess(process.0, &mut code) == 0
                        || code == STILL_ACTIVE as u32
                    {
                        result = CannotTell;
                    }
                }
            }
            found = Process32NextW(snapshot.0, &mut entry);
        }
        if GetLastError() != ERROR_NO_MORE_FILES || !complete {
            result = CannotTell;
        }
    }
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn unknown_folder_cannot_be_checked() {
        let work = tempfile::tempdir().unwrap();
        assert_eq!(game_status(&work.path().join("missing")), CannotTell);
        assert_eq!(game_status(work.path()), NotRunning);
    }

    #[cfg(target_os = "linux")]
    #[test]
    fn process_list_must_hold_this_process() {
        use std::os::unix::fs::symlink;
        let work = tempfile::tempdir().unwrap();
        let (proc, target) = (work.path(), Path::new("/games/one/arcanum-modern"));
        assert_eq!(in_proc(&proc.join("missing"), target), CannotTell);
        assert_eq!(in_proc(proc, target), CannotTell);
        // Another process, whose program cannot be read.
        std::fs::create_dir(proc.join("1")).unwrap();
        assert_eq!(in_proc(proc, target), CannotTell);
        let own = proc.join(std::process::id().to_string());
        std::fs::create_dir(&own).unwrap();
        assert_eq!(in_proc(proc, target), NotRunning);
        for (exe, expected) in [
            ("/games/two/arcanum-modern", NotRunning),
            ("/games/one/arcanum-modern", Running),
            ("/games/one/arcanum-modern (deleted)", Running),
        ] {
            symlink(exe, proc.join("1/exe")).unwrap();
            assert_eq!(in_proc(proc, target), expected, "{exe}");
            std::fs::remove_file(proc.join("1/exe")).unwrap();
        }
    }

    /// Lists made up for this test, with the original game in the same folder:
    /// started by itself, and by a loader that is a program elsewhere.
    #[cfg(target_os = "linux")]
    #[test]
    fn original_game_in_the_list_is_not_the_subject() {
        use std::os::unix::fs::symlink;
        let work = tempfile::tempdir().unwrap();
        let proc = work.path();
        let target = Path::new("/games/one").join(GAME);
        let add = |id: u32, exe: &str, command: &str| {
            let dir = proc.join(id.to_string());
            std::fs::create_dir(&dir).unwrap();
            symlink(exe, dir.join("exe")).unwrap();
            std::fs::write(dir.join("cmdline"), command).unwrap();
        };
        let own = std::process::id();
        add(own, "/usr/bin/installer", "installer\0");
        let game = "/games/one/Arcanum.exe";
        add(own + 1, game, "Arcanum.exe\0");
        add(own + 2, "/opt/wine/bin/wine64-preloader", game);
        add(own + 3, "/opt/wine/bin/wineserver", "wineserver\0");
        assert_eq!(in_proc(proc, &target), NotRunning);
        // The same list with Renaissance in it.
        add(own + 4, target.to_str().unwrap(), "arcanum-modern\0");
        assert_eq!(in_proc(proc, &target), Running);
    }

    #[cfg(target_os = "macos")]
    #[test]
    fn original_game_in_the_list_is_not_the_subject() {
        use std::os::unix::fs::PermissionsExt;
        let work = tempfile::tempdir().unwrap();
        let target = Path::new("/games/one").join(GAME);
        // Stands for ps and prints a list made up for this test, with the
        // original game in the same folder and a loader that started it.
        let status = |name: &str, more: &str| {
            let ps = work.path().join(name);
            let list = format!(
                "/sbin/launchd\n/games/one/Arcanum.exe\n/opt/wine/bin/wine64-preloader\n\
                 C:\\games\\one\\Arcanum.exe\n{more}"
            );
            std::fs::write(&ps, format!("#!/bin/sh\n/bin/cat <<'END'\n{list}END\n")).unwrap();
            std::fs::set_permissions(&ps, PermissionsExt::from_mode(0o700)).unwrap();
            listed_by(ps.to_str().unwrap(), &target)
        };
        assert_eq!(status("without", ""), NotRunning);
        // The same list with Renaissance in it.
        let renaissance = format!("{}\n", target.display());
        assert_eq!(status("with", &renaissance), Running);
    }

    #[cfg(target_os = "macos")]
    #[test]
    fn failed_process_list_cannot_tell() {
        let target = Path::new("/games/one/game");
        // Missing, failing, and successful without any output.
        for ps in ["/missing/ps", "/usr/bin/false", "/usr/bin/true"] {
            assert_eq!(listed_by(ps, target), CannotTell, "{ps}");
        }
        assert_eq!(listed_by("/bin/ps", target), NotRunning);
    }
}
