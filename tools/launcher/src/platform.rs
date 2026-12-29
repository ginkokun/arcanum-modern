use crate::{
    has_game_archive, load_preferences, packs::pack_environment, App, GAME, LAUNCHER,
    TRANSACTION_DIR,
};
use anyhow::{ensure, Context, Result};
use sha2::{Digest, Sha256};
use std::{
    env, fs, io,
    path::{Path, PathBuf},
    process::Command,
    thread,
    time::Instant,
};

#[cfg_attr(windows, path = "platform_windows.rs")]
#[cfg_attr(unix, path = "platform_unix.rs")]
mod native;
pub use native::{game_running, instance, restart_launcher, system_language};

#[cfg(any(target_os = "linux", all(unix, test)))]
#[path = "hd_environment.rs"]
mod hd_environment;

#[cfg(any(target_os = "linux", all(unix, test)))]
#[path = "steam.rs"]
mod steam;

#[cfg(target_os = "linux")]
fn steam_search() -> Result<steam::Search> {
    let folder = |name| env::var_os(name).map(PathBuf::from).filter(|path| path.is_absolute());
    let home = folder("HOME")
        .context("HOME names no folder. Name the game folder: --install-to <game folder>")?;
    let found = steam::find(&home, folder("XDG_DATA_HOME").as_deref());
    for note in &found.notes {
        eprintln!("{note}");
    }
    Ok(found)
}

/// Installs into the only Arcanum that Steam has.
#[cfg(target_os = "linux")]
pub fn install_found() -> Result<()> {
    let found = steam_search()?;
    let game = found.only()?;
    println!("Arcanum in Steam: {}", game.display());
    install_to(game)
}

/// Prints each folder with the original game on a line of its own.
#[cfg(target_os = "linux")]
pub fn print_found() -> Result<()> {
    let found = steam_search()?;
    if found.games.is_empty() {
        found.only()?;
    }
    use std::{io::Write, os::unix::ffi::OsStrExt};
    for game in &found.games {
        // The exact name, also if it is not valid text.
        io::stdout().write_all(&[game.as_os_str().as_bytes(), b"\n"].concat())?;
    }
    Ok(())
}

#[cfg(not(target_os = "linux"))]
pub fn install_found() -> Result<()> {
    anyhow::bail!("Steam is searched on Linux only. Name the folder: --install-to <game folder>")
}

#[cfg(not(target_os = "linux"))]
pub fn print_found() -> Result<()> {
    install_found()
}

pub fn install_to(path: &Path) -> Result<()> {
    let (source, root) = package_and_game(path)?;
    crate::install::first_install::run(&root, &source)
}

/// Without a choice about the HD files this only shows what would go.
pub fn uninstall(path: &Path, remove_hd: Option<bool>) -> Result<()> {
    let (source, root) = package_and_game(path)?;
    crate::install::first_install::uninstall::run(&root, &source, remove_hd)
}

/// The package that this launcher belongs to, and the named folder.
fn package_and_game(path: &Path) -> Result<(PathBuf, PathBuf)> {
    let exe = env::current_exe()?.canonicalize()?;
    let source = exe.parent().context("missing launcher directory")?;
    let root = path.canonicalize().context("game folder does not exist")?;
    #[cfg(windows)]
    let (source, root) = (native::normal_path(source), native::normal_path(&root));
    #[cfg(unix)]
    let source = if cfg!(target_os = "macos") && source.ends_with("MacOS") {
        source.ancestors().nth(3).context("invalid app bundle")?
    } else {
        source
    };
    Ok((AsRef::<Path>::as_ref(&source).to_owned(), root))
}

#[cfg(windows)]
pub(crate) fn normal_path(path: &Path) -> PathBuf {
    native::normal_path(path)
}

pub fn run() -> Result<()> {
    let result = entry();
    #[cfg(windows)]
    if let Err(error) = &result {
        native::message(&format!("{error:#}"));
    }
    result
}

fn entry() -> Result<()> {
    let exe = env::current_exe()?.canonicalize()?;
    let root = exe.parent().context("missing launcher directory")?;
    let mut args: Vec<_> = env::args().skip(1).collect();
    if args.len() >= 3 && args[0] == "--launcher-redirect-parent" && args[2] == "--" {
        native::wait_for_parent(&args[1])?;
        args.drain(..3);
    }
    let preview = args.first().is_some_and(|s| s == "--launcher-preview");
    #[cfg(windows)]
    let root = if preview {
        native::normal_path(root)
    } else if args.len() >= 4 && args[0] == "--launcher-worker" && args[3] == "--" {
        native::wait_for_parent(&args[2])?;
        let root = PathBuf::from(&args[1]);
        args.drain(..4);
        root
    } else {
        return native::bootstrap(&exe, &native::normal_path(root), &args);
    };
    #[cfg(unix)]
    let root = if cfg!(target_os = "macos") && root.ends_with("MacOS") {
        root.ancestors()
            .nth(3)
            .context("invalid app bundle")?
            .to_owned()
    } else {
        root.to_owned()
    };
    let _guard = instance(&root)?;
    if !preview {
        crate::install::first_install::launcher_check(&root)?;
        let diagnostic = if cfg!(windows) {
            "Place the complete Renaissance package in your Arcanum game folder.\nPlacez Renaissance dans le dossier de votre jeu Arcanum."
        } else {
            "Extract the complete Renaissance package beside arcanum1.dat."
        };
        ensure!(
            has_game_archive(&root)
                && (root.join(GAME).exists() || root.join(TRANSACTION_DIR).exists()),
            "{diagnostic}"
        );
    }
    #[cfg(unix)]
    ensure!(!game_running(&root), "Close Arcanum Renaissance first.");
    let mut prefs = load_preferences(&root);
    if preview {
        #[cfg(windows)]
        if let Some(lang @ ("en" | "es" | "fr")) = args.get(1).map(String::as_str) {
            prefs.language = lang.to_owned();
        }
        args.clear();
        prefs.auto_play = false;
    }
    App::new(root, args, preview).run_launcher(prefs)
}

fn game_command(root: &Path, args: &[String]) -> Command {
    let mut command = Command::new(root.join(GAME));
    command.current_dir(root).args(args);
    pack_environment(root, &mut command);
    #[cfg(target_os = "linux")]
    hd_environment::configure_game(&mut command, root);
    if args.iter().any(|arg| arg == "-window") {
        command.env("ARCANUM_IGNORE_DISPLAY_SETTINGS", "1");
    }
    command
}

pub fn run_game(root: &Path, args: &[String]) -> Result<()> {
    native::execute(root, game_command(root, args))
}

// Linux uses this retry in production; the Unix-only HD environment unit
// tests also exercise the pure command mutation on macOS, without spawning it.
#[cfg(any(target_os = "linux", all(unix, test)))]
pub(crate) use native::software;
#[cfg(windows)]
pub(crate) use native::open_url;

#[cfg(test)]
mod tests {
    #[test]
    fn instance_lock_per_installation() -> anyhow::Result<()> {
        let first = tempfile::tempdir()?;
        let second = tempfile::tempdir()?;
        let guard = super::instance(first.path())?;
        assert!(super::instance(first.path()).is_err());
        assert!(super::instance(second.path()).is_ok());
        drop(guard);
        assert!(super::instance(first.path()).is_ok());
        Ok(())
    }
}
