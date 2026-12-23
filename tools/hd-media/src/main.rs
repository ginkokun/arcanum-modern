//! Downloads, checks, installs and removes HD movies and pictures. The game starts it
//! and reads its output; docs/hd-media.md describes the same commands for people.
// The game has no console on Windows; without this each start would flash one.
// Redirected output still works.
#![cfg_attr(all(windows, not(test)), windows_subsystem = "windows")]
mod folder;
mod manifest;
mod platform;
mod source;
mod store;
#[cfg(test)]
mod tests;
#[cfg(test)]
mod interruptions;

use anyhow::{bail, ensure, Context, Result};
use manifest::Manifest;
use source::Source;
use std::io::Read;
use std::path::PathBuf;
use std::process::ExitCode;
use std::time::Duration;
use store::{Stop, Store};

pub const FAILED: u8 = 1;
const USAGE: u8 = 2;
pub const BUSY: u8 = 3;
pub const NO_SPACE: u8 = 4;
pub const UNAVAILABLE: u8 = 5;
pub const CHECKSUM: u8 = 6;
pub const UNSAFE_DRIVE: u8 = 8;
const STOPPED: i32 = 7;

const HELP: &str = "Usage: hd-media-helper COMMAND --game DIR [options]

Commands:
  status             report the source, free space and each preset
  install            download, verify and enable presets; without --preset,
                     continue the ones already agreed to
  cancel             give up unfinished presets and delete what was received;
                     a preset that was complete before the update stays
  remove             delete the files this helper installed for a preset

Options:
  --preset NAME      movies: 800, 1080 or 1440; pictures: portraits, slides
                     or worldmap; repeat for several
  --movies-only      install/cancel: act only on movie sizes already requested
  --instead          install: then cancel the other unfinished movie sizes
  --source PLACE     absolute folder or localhost address
                     (default: ARCANUM_HD_MEDIA_SOURCE, then the project list)
  --refresh          status: read the file list from the source again
  --json             status: print JSON
  --watch-stdin      stop when standard input closes; progress is kept
  --assume-free N    treat the disk as having N free bytes (for trials)

Exit codes: 0 done, 1 failed, 2 usage, 3 already running, 4 disk full,
5 source unavailable, 6 checksum mismatch, 7 stopped,
8 the drive cannot move files safely
";

#[derive(Default)]
pub struct Args {
    command: String,
    game: Option<PathBuf>,
    presets: Vec<&'static str>,
    source: Option<String>,
    instead: bool,
    movies_only: bool,
    refresh: bool,
    json: bool,
    watch: bool,
    assume_free: Option<u64>,
}

impl Args {
    pub fn parse(mut args: impl Iterator<Item = String>) -> Result<Option<Self>> {
        let mut result = Self {
            command: args.next().unwrap_or_default(),
            ..Self::default()
        };
        if matches!(result.command.as_str(), "-h" | "--help" | "help") {
            return Ok(None);
        }
        ensure!(
            matches!(result.command.as_str(), "status" | "install" | "cancel" | "remove"),
            "unknown command: {:?}",
            result.command
        );
        while let Some(flag) = args.next() {
            let mut value = || args.next().with_context(|| format!("{flag} needs a value"));
            match flag.as_str() {
                "--game" => result.game = Some(value()?.into()),
                "--preset" => {
                    let preset = manifest::preset(&value()?)?;
                    if !result.presets.contains(&preset) {
                        result.presets.push(preset);
                    }
                }
                "--source" => result.source = Some(value()?),
                "--assume-free" => result.assume_free = Some(value()?.parse()?),
                "--instead" => result.instead = true,
                "--movies-only" => result.movies_only = true,
                "--refresh" => result.refresh = true,
                "--json" => result.json = true,
                "--watch-stdin" => result.watch = true,
                "-h" | "--help" => return Ok(None),
                _ => bail!("unknown option: {flag}"),
            }
        }
        ensure!(result.game.is_some(), "--game is required");
        ensure!(
            result.command != "remove" || !result.presets.is_empty(),
            "remove needs --preset"
        );
        ensure!(
            !result.instead || !result.presets.is_empty(),
            "--instead needs --preset"
        );
        ensure!(
            !result.movies_only || (matches!(result.command.as_str(), "install" | "cancel")
                && result.presets.iter().all(|p| manifest::movies(p))),
            "--movies-only accepts install/cancel with movie presets only"
        );
        Ok(Some(result))
    }
}

fn fetch_manifest(store: &Store, sources: &[Source], timeout: u64, movies_only: bool) -> Option<Manifest> {
    for source in sources {
        match source.manifest(Duration::from_secs(timeout)) {
            Ok((data, manifest)) => {
                if !store.compatible_manifest(&manifest, movies_only) {
                    store.log("manifest omits another pending part; use the previous complete list");
                    continue;
                }
                if let Err(e) = store.cache(&data) {
                    store.log(format!("manifest cache: {e:#}"));
                }
                return Some(manifest);
            }
            Err(e) => store.log(format!("source: {e:#}")),
        }
    }
    None
}

fn status(store: &Store, sources: &[Source], args: &Args) -> Result<String> {
    // A refresh may replace the cached list. Use the same nonblocking lock
    // as install/cancel so the queue and cache cannot change under its check.
    let fresh = if args.refresh {
        if let Some(_lock) = store.lock()? {
            fetch_manifest(store, sources, 4, true)
        } else {
            None
        }
    } else {
        None
    };
    let source = match (&fresh, sources.is_empty(), args.refresh) {
        (_, true, _) => "none",
        (Some(_), ..) => "ready",
        (None, _, true) => "offline",
        _ => "cached",
    };
    let manifest = fresh.or_else(|| store.cached());
    let presets = store.presets(manifest.as_ref());
    let (free, maps, wanted) = (store.free()?, store.map_bytes(), store.wanted());
    if args.json {
        let presets: Vec<_> = presets
            .iter()
            .map(|p| {
                serde_json::json!({"preset": p.name, "files": p.files, "bytes": p.bytes,
                    "needed": p.needed, "removable": p.removable,
                    "received": p.received})
            })
            .collect();
        let value = serde_json::json!({"source": source, "free": free, "maps": maps,
            "wanted": wanted, "presets": presets});
        return Ok(serde_json::to_string_pretty(&value)? + "\n");
    }
    let mut text = format!("source {source}\nfree {free}\nmaps {maps}\n");
    for name in wanted {
        text += &format!("wanted {name}\n");
    }
    for p in presets {
        text += &format!(
            "preset {} {} {} {} {} {}\n",
            p.name, p.files, p.bytes, p.needed, p.removable, p.received
        );
    }
    Ok(text)
}

fn install(store: &Store, sources: &[Source], args: &Args) -> Result<u8> {
    let mut wanted = store.wanted();
    // The newest request goes first; it is the one for the current screen.
    wanted.retain(|p| !args.presets.contains(p));
    wanted.splice(0..0, args.presets.iter().copied());
    let selected = |p: &&str| !args.movies_only || manifest::movies(p);
    if !wanted.iter().any(selected) {
        return Ok(0);
    }
    if sources.is_empty() {
        store.log("no source is configured");
        return Ok(UNAVAILABLE);
    }
    // Before anything is agreed to, given up or downloaded.
    store.check_drive()?;
    store.want(&wanted)?;
    // Before the source is asked, so that the movie is back without one too.
    for preset in manifest::PRESETS.into_iter().filter(selected) {
        if let Err(e) = store.settle(preset) {
            store.log(format!("settle {preset}: {e:#}"));
        }
    }
    store.progress("check", "-", 0, 0);
    let previous = store.cached();
    let Some(manifest) = fetch_manifest(store, sources, 15, args.movies_only) else {
        return Ok(UNAVAILABLE);
    };
    let listed = |p: &&str| manifest.of(p).next().is_some();
    // Pictures are no other size of the movies, so neither replaces the other.
    let size = |p: &&str| manifest::movies(p);
    if args.instead && args.presets.iter().any(size) && args.presets.iter().all(listed) {
        // Only now is the new choice known to be possible.
        let old: Vec<_> = wanted
            .iter()
            .copied()
            .filter(|p| size(p) && !args.presets.contains(p))
            .collect();
        for preset in &args.presets {
            store.check_replacement(&manifest, preset, &old)?;
        }
        for preset in old {
            let freed = store.cancel(preset)?;
            store.log(format!("cancel {preset} {freed}"));
        }
        wanted.retain(|p| !size(p) || args.presets.contains(p));
    }
    // A movie-only operation may not discard an unrelated partial.
    store.tidy(&manifest, previous.as_ref(), args.movies_only);
    let mut code = 0;
    // A preset the list no longer has must not hold up the others.
    wanted.retain(|p| {
        if !selected(p) {
            return true;
        }
        let listed = manifest.of(p).next().is_some();
        if !listed {
            store.log(format!("preset {p} is not available"));
            if args.presets.contains(p) {
                code = FAILED;
            }
        }
        listed
    });
    store.want(&wanted)?;
    while let Some(preset) = wanted.iter().copied().find(selected) {
        let result = store.install(sources, &manifest, preset);
        // Damaged at the source: asking again is the player's choice, or every
        // start would download it once more.
        let damaged = match result {
            Err(e) if exit_code(&e) == CHECKSUM => Some(e),
            other => {
                other?;
                None
            }
        };
        wanted.retain(|p| *p != preset);
        store.want(&wanted)?;
        if let Some(e) = damaged {
            store.log(format!("install {preset}: {e:#}"));
            code = CHECKSUM;
        } else {
            store.log(format!("installed {preset}"));
            println!("installed {preset}");
        }
    }
    Ok(code)
}

fn exit_code(error: &anyhow::Error) -> u8 {
    match error.downcast_ref::<Stop>() {
        Some(Stop::NoSpace { .. }) => NO_SPACE,
        Some(Stop::Checksum(_)) => CHECKSUM,
        Some(Stop::Network(_)) => UNAVAILABLE,
        Some(Stop::UnsafeDrive) => UNSAFE_DRIVE,
        None if error.chain().any(|e| e.downcast_ref().is_some_and(store::is_full)) => NO_SPACE,
        None => FAILED,
    }
}

pub fn run(args: &Args) -> Result<u8> {
    let mut store = store::context(args.game.as_deref().context("--game is required")?)?;
    store.assume_free = args.assume_free;
    let chosen = args
        .source
        .clone()
        .or_else(|| std::env::var(source::OVERRIDE).ok());
    let sources = source::configured(chosen.as_deref())?;
    if args.command == "status" {
        print!("{}", status(&store, &sources, args)?);
        return Ok(0);
    }
    let Some(_lock) = store.lock()? else {
        eprintln!("another download is running");
        return Ok(BUSY);
    };
    if matches!(args.command.as_str(), "cancel" | "remove") {
        let mut presets = args.presets.clone();
        if presets.is_empty() {
            presets = store.wanted();
        }
        for preset in presets.into_iter().filter(|p| !args.movies_only || manifest::movies(p)) {
            let freed = match args.command.as_str() {
                "cancel" => store.cancel(preset)?,
                _ => store.remove(preset)?,
            };
            store.log(format!("{} {preset} {freed}", args.command));
            println!("{} {preset} {freed}", args.command);
        }
        return Ok(0);
    }
    let code = install(&store, &sources, args).unwrap_or_else(|e| {
        store.log(format!("install: {e:#}"));
        exit_code(&e)
    });
    store.progress(if code == 0 { "done" } else { "failed" }, "-", 0, 0);
    Ok(code)
}

fn main() -> ExitCode {
    let args = match Args::parse(std::env::args().skip(1)) {
        Ok(Some(args)) => args,
        Ok(None) => {
            print!("{HELP}");
            return ExitCode::SUCCESS;
        }
        Err(e) => {
            eprintln!("{e:#}\n\n{HELP}");
            return ExitCode::from(USAGE);
        }
    };
    if args.watch {
        // The game holds the other end, so a closed or crashed game stops us.
        // Every byte already written stays usable for the next start.
        std::thread::spawn(|| {
            let mut byte = [0];
            while matches!(std::io::stdin().read(&mut byte), Ok(n) if n > 0) {}
            std::process::exit(STOPPED);
        });
    }
    match run(&args) {
        Ok(code) => ExitCode::from(code),
        Err(e) => {
            eprintln!("{e:#}");
            ExitCode::from(exit_code(&e))
        }
    }
}
