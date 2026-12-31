//! Downloads, checks, installs and removes HD movies and pictures. The game starts it
//! and reads its output; docs/hd-media.md describes the same commands for people.
// The game has no console on Windows; without this each start would flash one.
// Redirected output still works.
#![cfg_attr(all(windows, not(test)), windows_subsystem = "windows")]
mod catalogue;
mod folder;
mod manifest;
mod part;
mod platform;
mod set;
mod source;
mod store;
mod textures;
#[cfg(test)]
mod tests;
#[cfg(test)]
mod interruptions;
#[cfg(test)]
mod catalogues;

use anyhow::{bail, ensure, Context, Result};
use catalogue::{Answer, Answers, Origin};
use manifest::{Component, Manifest};
use source::Source;
use std::io::Read;
use std::path::PathBuf;
use std::process::ExitCode;
use std::rc::Rc;
use std::time::Duration;
use store::{Stop, Store};

pub const FAILED: u8 = 1;
const USAGE: u8 = 2;
pub const BUSY: u8 = 3;
pub const NO_SPACE: u8 = 4;
pub const UNAVAILABLE: u8 = 5;
pub const CHECKSUM: u8 = 6;
pub const UNSAFE_DRIVE: u8 = 8;
pub const OVERLOADED: u8 = 9;
const STOPPED: i32 = 7;

/// What the game offers together. The light pictures come before the movies.
const MEDIA: [Component; 3] = [Component::Portraits, Component::Slides, Component::Movies];

const HELP: &str = "Usage: hd-media-helper COMMAND --game DIR [options]

Commands:
  status             report the source, free space and each preset
  install            download, verify and enable presets; without --preset,
                     continue the ones already agreed to
  cancel             give up unfinished presets and delete what was received;
                     a preset that was complete before the update stays
  remove             delete the files this helper installed for a preset
  rollback           textures: go back to the set that was active before

Options:
  --component NAME   movies (default), portraits, slides, textures,
                     or media: the pictures and then the movies, as one job
  --preset NAME      a preset of the selected component; repeat for several
  --movies-only      legacy alias for default movie install/cancel
  --instead          install: then cancel the other unfinished movie sizes;
                     with media and no size, cancel all unfinished ones
  --pictures-only    media install: leave the movies alone, also agreed ones
  --source PLACE     absolute folder or localhost address
                     (movie default: ARCANUM_HD_MEDIA_SOURCE, then project list)
  --refresh          status: read the file list from the source again
  --json             status: print JSON
  --watch-stdin      stop when standard input closes; progress is kept
  --assume-free N    treat the disk as having N free bytes (for trials)

Exit codes: 0 done, 1 failed, 2 usage, 3 already running, 4 disk full,
5 source unavailable, 6 checksum mismatch, 7 stopped,
8 the drive cannot move files safely,
9 the service is overloaded or paused, try again later
";

#[derive(Clone, Default)]
pub struct Args {
    command: String,
    game: Option<PathBuf>,
    presets: Vec<&'static str>,
    component: Component,
    /// All of `MEDIA` instead of one component.
    media: bool,
    source: Option<String>,
    instead: bool,
    pictures_only: bool,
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
            matches!(result.command.as_str(), "status" | "install" | "cancel" | "remove" | "rollback"),
            "unknown command: {:?}",
            result.command
        );
        while let Some(flag) = args.next() {
            let mut value = || args.next().with_context(|| format!("{flag} needs a value"));
            match flag.as_str() {
                "--game" => result.game = Some(value()?.into()),
                "--preset" => {
                    let name = value()?;
                    let preset = if name == "textures" { "textures" } else { manifest::preset(&name)? };
                    if !result.presets.contains(&preset) {
                        result.presets.push(preset);
                    }
                }
                "--source" => result.source = Some(value()?),
                "--component" => {
                    let name = value()?;
                    result.media = name == "media";
                    result.component = if result.media { Component::Movies } else { Component::parse(&name)? };
                }
                "--assume-free" => result.assume_free = Some(value()?.parse()?),
                "--instead" => result.instead = true,
                "--movies-only" => result.movies_only = true,
                "--pictures-only" => result.pictures_only = true,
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
        let included = |p: &&str| if result.media { MEDIA.iter().any(|c| c.includes(p)) } else { result.component.includes(p) };
        ensure!(result.presets.iter().all(|p| included(&p)), "preset is not in the selected component");
        ensure!(!result.instead || result.component == Component::Movies, "--instead is for movies only");
        ensure!(!result.movies_only || (!result.media && result.component == Component::Movies
            && matches!(result.command.as_str(), "install" | "cancel")), "--movies-only is for movie install/cancel");
        ensure!(!result.pictures_only || (result.media && result.command == "install" && !result.instead
            && !result.presets.iter().any(|p| Component::Movies.includes(p))), "--pictures-only is for media install without movies");
        ensure!(result.command != "rollback" || result.component == Component::Textures, "rollback is for textures only");
        ensure!(result.component != Component::Textures || result.source.is_none(), "textures need a signed catalogue");
        Ok(Some(result))
    }
}

fn fetch_manifest(store: &Store, sources: &[Source], timeout: u64, component: Component, cache_required: bool) -> Result<Option<(Vec<u8>, Manifest)>> {
    for source in sources {
        // Movies are asked from every source, so the list must suit them all.
        let list = source.manifest(Duration::from_secs(timeout), component);
        match list.and_then(|l| sources.iter().try_for_each(|s| s.suits(&l.1)).map(|()| l)) {
            Ok((data, manifest)) => {
                if let Err(e) = store.cache(&data) {
                    store.log(format!("manifest cache: {e:#}"));
                    // Status still shows a valid list on a full disk. Install
                    // must not change partials under a list it could not record.
                    if cache_required {
                        return Err(e);
                    }
                }
                return Ok(Some((data, manifest)));
            }
            Err(e) => {
                store.log(format!("source: {e:#}"));
                if matches!(e.downcast_ref(), Some(Stop::Overloaded(_))) {
                    return Err(e);
                }
                if e.is::<Stop>() {
                    return Ok(None);
                }
            }
        }
    }
    Ok(None)
}

#[derive(Debug, PartialEq)]
struct Status {
    source: &'static str,
    free: u64,
    maps: u64,
    wanted: Vec<&'static str>,
    presets: Vec<store::Preset>,
    problems: Vec<String>,
    stale: u64,
    /// The source of each component, in an answer about several.
    components: Vec<(&'static str, &'static str)>,
}

fn status(store: &Store, origin: &Origin, args: &Args) -> Result<Status> {
    let mut source = match (origin.possible(), args.refresh) {
        (false, _) => "none",
        (_, true) => "offline",
        _ => "cached",
    };
    // A refresh may replace the cached list. Use the same nonblocking lock
    // as install/cancel so the queue and cache cannot change under its check.
    let fresh = if args.refresh {
        if let Some(_lock) = store.lock()? {
            store.validate_namespace()?;
            store.validate_volumes()?;
            match origin.ask(store, Duration::from_secs(3), false)? {
                // The project offers nothing now. The next refresh asks again.
                Answer::Known(Some(sources)) if sources.is_empty() => {
                    source = "none";
                    None
                }
                Answer::Known(Some(sources)) => match fetch_manifest(store, &sources, 4, args.component, false) {
                    Err(e) if exit_code(&e) == OVERLOADED => {
                        source = "busy";
                        None
                    }
                    other => other?,
                },
                Answer::Known(None) | Answer::Conflict => None,
            }
        } else {
            None
        }
    } else {
        None
    };
    if fresh.is_some() {
        source = "ready";
    }
    let manifest = fresh.map(|(_, manifest)| manifest).or_else(|| store.cached());
    let presets = store.presets(manifest.as_ref());
    let problems: Vec<_> = args.component.presets().iter().flat_map(|p| store.problems(p)).collect();
    Ok(Status {
        source,
        free: store.free()?,
        maps: store.map_bytes(),
        wanted: store.wanted(),
        presets,
        problems,
        stale: store.stale_partials(),
        components: Vec::new(),
    })
}

impl Status {
    /// One answer about several components.
    fn join(&mut self, other: Self) {
        const ORDER: [&str; 5] = ["none", "offline", "busy", "cached", "ready"];
        let rank = |s: &str| ORDER.iter().position(|o| *o == s);
        if rank(other.source) > rank(self.source) {
            self.source = other.source;
        }
        self.wanted.extend(other.wanted);
        self.presets.extend(other.presets);
        self.problems.extend(other.problems);
        self.stale += other.stale;
        self.components.extend(other.components);
    }

    fn text(self, json: bool) -> Result<String> {
        let Self { source, free, maps, wanted, presets, problems, stale, components } = self;
        if json {
            let presets: Vec<_> = presets
                .iter()
                .map(|p| {
                    serde_json::json!({"preset": p.name, "files": p.files, "bytes": p.bytes,
                        "needed": p.needed, "removable": p.removable,
                        "received": p.received})
                })
                .collect();
            let mut value = serde_json::json!({"source": source, "free": free, "maps": maps,
                "wanted": wanted, "presets": presets});
            if stale > 0 {
                value["removable"] = stale.into();
            }
            if !components.is_empty() {
                value["components"] = components.into_iter().collect::<std::collections::BTreeMap<_, _>>().into_iter().collect();
            }
            if !problems.is_empty() {
                value["unresolved"] = problems.into();
            }
            return Ok(serde_json::to_string_pretty(&value)? + "\n");
        }
        // The game reads the other output line by line.
        problems.iter().for_each(|p| eprintln!("{p}"));
        let mut text = format!("source {source}\nfree {free}\nmaps {maps}\n");
        for (name, source) in components {
            text += &format!("component {name} {source}\n");
        }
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
}

/// What is left to do once every choice is recorded and the list is known.
struct Job {
    sources: Vec<Source>,
    manifest_bytes: Vec<u8>,
    manifest: Manifest,
    wanted: Vec<&'static str>,
}

/// What the player has agreed to, before and with this request.
struct Choice {
    before: Vec<&'static str>,
    wanted: Vec<&'static str>,
    /// Recorded already. Otherwise nobody knows yet whether anything is offered.
    known: bool,
}

fn install(store: &Store, origin: &Origin, args: &Args) -> Result<u8> {
    let Some(choice) = choose(store, origin, args)? else {
        return Ok(0);
    };
    match prepare(store, origin, args, choice)? {
        Ok(job) => download(store, args, job),
        Err(code) => Ok(code),
    }
}

/// Before anything is agreed to, given up or downloaded.
fn agree(store: &Store, wanted: &[&'static str]) -> Result<()> {
    store.check_drive()?;
    store.want(wanted)
}

/// Records the request without asking the source. Nothing, if there is nothing to do.
fn choose(store: &Store, origin: &Origin, args: &Args) -> Result<Option<Choice>> {
    let before = store.wanted();
    let mut wanted = before.clone();
    // The newest request goes first; it is the one for the current screen.
    wanted.retain(|p| !args.presets.contains(p));
    wanted.splice(0..0, args.presets.iter().copied());
    // What was begun is ended also without an agreement or a listed preset.
    if wanted.is_empty() && !unfinished(store, args) {
        return Ok(None);
    }
    let known = origin.known(store)?.is_some_and(|s| !s.is_empty());
    if known {
        agree(store, &wanted)?;
    }
    Ok(Some(Choice { before, wanted, known }))
}

fn unfinished(store: &Store, args: &Args) -> bool {
    args.component.presets().iter().any(|p| store.unfinished(p))
}

/// Everything before the first download. The inner error is an exit code: there
/// is nothing to download, or not now.
fn prepare(store: &Store, origin: &Origin, args: &Args, choice: Choice) -> Result<Result<Job, u8>> {
    let Choice { before, mut wanted, known } = choice;
    // Before the source is asked, so that the movie is back without one too.
    for preset in args.component.presets().iter().copied() {
        if let Err(e) = store.settle(preset) {
            if matches!(e.downcast_ref::<Stop>(), Some(Stop::UnsafeDrive)) {
                return Err(e);
            }
            store.log(format!("settle {preset}: {e:#}"));
        }
        store.problems(preset).into_iter().for_each(|p| store.log(p));
    }
    if wanted.is_empty() && origin.possible() {
        return Ok(Err(if unfinished(store, args) { FAILED } else { 0 }));
    }
    let sources = match origin.ask(store, Duration::from_secs(15), true)? {
        Answer::Known(sources) => sources.unwrap_or_default(),
        Answer::Conflict => {
            // Unlike without a connection, this request is not kept for later:
            // nobody can say what it would agree to.
            if known && wanted != before {
                store.want(&before)?;
            }
            return Ok(Err(UNAVAILABLE));
        }
    };
    if sources.is_empty() {
        store.log("no source is offered");
        return Ok(Err(UNAVAILABLE));
    }
    if !known {
        agree(store, &wanted)?;
    }
    store.progress("check", "-", 0, 0);
    let Some((manifest_bytes, manifest)) = fetch_manifest(store, &sources, 15, args.component, true)? else {
        return Ok(Err(UNAVAILABLE));
    };
    let listed = |p: &&str| manifest.of(p).next().is_some();
    // Pictures are no other size of the movies, so neither replaces the other.
    if args.instead && args.presets.iter().all(listed) {
        // Only now is the new choice known to be possible.
        let old: Vec<_> = wanted
            .iter()
            .copied()
            .filter(|p| !args.presets.contains(p))
            .collect();
        for preset in &args.presets {
            store.check_replacement(&manifest, preset, &old)?;
        }
        for preset in old {
            store.verify_cached_bytes(&manifest_bytes)?;
            let freed = store.cancel(preset)?;
            store.log(format!("cancel {preset} {freed}"));
        }
        wanted.retain(|p| args.presets.contains(p));
    }
    // A component only owns the partials in its private state.
    store.verify_cached_bytes(&manifest_bytes)?;
    store.tidy(&manifest)?;
    Ok(Ok(Job { sources, manifest_bytes, manifest, wanted }))
}

fn download(store: &Store, args: &Args, job: Job) -> Result<u8> {
    let Job { sources, manifest_bytes, manifest, mut wanted } = job;
    let mut code = 0;
    // Agreed to, but only the player can let them go on.
    let mut held = Vec::new();
    // A preset the list no longer has must not hold up the others.
    wanted.retain(|p| {
        let listed = manifest.of(p).next().is_some();
        if !listed {
            store.log(format!("preset {p} is not available"));
            if store.unfinished(p) {
                held.push(*p);
            }
            if args.presets.contains(p) || held.contains(p) {
                code = FAILED;
            }
        }
        listed
    });
    store.verify_cached_bytes(&manifest_bytes)?;
    store.want(&[&wanted[..], &held].concat())?;
    while let Some(preset) = wanted.first().copied() {
        store.verify_cached_bytes(&manifest_bytes)?;
        let result = store.install(&sources, &manifest, preset);
        // Damaged at the source: asking again is the player's choice, or every
        // start would download it once more.
        let damaged = match result {
            Err(e) if exit_code(&e) == CHECKSUM => Some(e),
            Err(e) if matches!(e.downcast_ref(), Some(Stop::Unresolved(_))) => {
                store.log(format!("install {preset}: {e:#}"));
                held.push(preset);
                Some(e)
            }
            other => {
                other?;
                None
            }
        };
        wanted.retain(|p| *p != preset);
        store.want(&[&wanted[..], &held].concat())?;
        if held.contains(&preset) {
            code = FAILED;
        } else if let Some(e) = damaged {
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
        Some(Stop::Overloaded(_)) => OVERLOADED,
        Some(Stop::UnsafeDrive) => UNSAFE_DRIVE,
        Some(Stop::Unresolved(_)) => FAILED,
        None if error.chain().any(|e| e.downcast_ref().is_some_and(store::is_full)) => NO_SPACE,
        None => FAILED,
    }
}

/// This component's share of a request about all media.
fn share(args: &Args, component: Component) -> Args {
    let mut share = Args { component, media: false, ..args.clone() };
    share.presets.retain(|p| component.includes(p));
    share.instead &= component == Component::Movies && !share.presets.is_empty();
    // A trial source holds the movies, and the pictures in folders beside them.
    let chosen = args.source.clone().or_else(|| std::env::var(source::OVERRIDE).ok()).filter(|s| !s.is_empty());
    share.source = chosen.map(|place| match component {
        Component::Movies => place,
        other => format!("{}/pictures/{}", place.trim_end_matches('/'), other.presets()[0]),
    });
    share
}

fn context(args: &Args, answers: &Rc<Answers>) -> Result<(Store, Origin)> {
    let mut store = store::context(args.game.as_deref().context("--game is required")?, args.component)?;
    store.assume_free = args.assume_free;
    let origin = Origin::new(args.source.as_deref(), args.component)?.sharing(answers);
    store.validate_namespace()?;
    Ok((store, origin))
}

fn media_status(args: &Args) -> Result<Status> {
    let game = args.game.as_deref().context("--game is required")?;
    let answers = Rc::default();
    let mut all: Option<Status> = None;
    let mut failed = None;
    // The movies come first here, because their list is the one most often needed.
    for component in MEDIA.into_iter().rev() {
        let mut share = share(args, component);
        // Without a connection each component would wait for its own timeout. One
        // that answered shows that there is a connection. An overloaded service
        // is not asked for the others either.
        let unreached = all.as_ref().map(|s| s.source).filter(|s| matches!(*s, "offline" | "busy"));
        share.refresh &= unreached.is_none();
        let part = context(&share, &answers).and_then(|(store, origin)| status(&store, &origin, &share));
        let mut part = match part {
            Ok(part) => part,
            // One unusable component does not hide the others.
            Err(e) => {
                let note = format!("status: {}: {e:#}", component.name());
                eprintln!("{note}");
                if let Ok(log) = store::context(game, Component::Movies) {
                    log.log(note);
                }
                failed = Some(e);
                continue;
            }
        };
        if let Some(source) = unreached.filter(|_| args.refresh && part.source == "cached") {
            part.source = source;
        }
        part.components.push((component.name(), part.source));
        match &mut all {
            Some(all) => all.join(part),
            None => all = Some(part),
        }
    }
    all.ok_or_else(|| failed.unwrap_or_else(|| anyhow::anyhow!("no component")))
}

/// The first failure of several components, none of which stops the others.
#[derive(Default)]
struct Outcome(u8);

impl Outcome {
    fn take<T>(&mut self, log: &Store, component: Component, result: Result<T>) -> Option<T> {
        result.inspect_err(|e| {
            eprintln!("{}: {e:#}", component.name());
            log.log(format!("{}: {e:#}", component.name()));
            self.note(exit_code(e));
        }).ok()
    }

    fn note(&mut self, code: u8) {
        if self.0 == 0 {
            self.0 = code;
        }
    }
}

fn run_media(args: &Args) -> Result<u8> {
    ensure!(args.command != "rollback", "rollback is for textures only");
    if args.command == "status" {
        print!("{}", media_status(args)?.text(args.json)?);
        return Ok(0);
    }
    // All components share one lock and one folder for the log and the progress.
    let shared = store::context(args.game.as_deref().context("--game is required")?, Component::Movies)?;
    let Some(_lock) = shared.lock()? else {
        eprintln!("another download is running");
        return Ok(BUSY);
    };
    let answers = Rc::default();
    let mut outcome = Outcome::default();
    if args.command != "install" {
        for share in MEDIA.map(|c| share(args, c)) {
            if args.presets.is_empty() || !share.presets.is_empty() {
                let result = context(&share, &answers).and_then(|(store, _)| give_up(&store, &share));
                outcome.take(&shared, share.component, result);
            }
        }
        return Ok(outcome.0);
    }
    // Everything asked for is recorded before the first question to a source, so
    // that all of it goes on after the player quits. The largest part goes first.
    let mut chosen = Vec::new();
    for share in MEDIA.map(|c| share(args, c)).into_iter().rev() {
        let movies = share.component == Component::Movies;
        if movies && args.pictures_only {
            continue;
        }
        let result = context(&share, &answers).and_then(|(store, origin)| {
            if movies && args.instead && share.presets.is_empty() {
                give_up(&store, &Args { command: "cancel".into(), ..share.clone() })?;
            }
            let choice = choose(&store, &origin, &share)?;
            Ok(choice.map(|c| (store, origin, c)))
        });
        if let Some(Some((store, origin, choice))) = outcome.take(&shared, share.component, result) {
            chosen.push((store, origin, share, choice));
        }
    }
    let mut jobs = Vec::new();
    for (store, origin, share, choice) in chosen {
        match outcome.take(&shared, share.component, prepare(&store, &origin, &share, choice)) {
            Some(Ok(job)) => jobs.push((store, share, job)),
            Some(Err(code)) => outcome.note(code),
            None => {}
        }
    }
    while let Some((store, share, job)) = jobs.pop() {
        let code = outcome.take(&shared, share.component, download(&store, &share, job)).unwrap_or_default();
        outcome.note(code);
    }
    shared.progress(if outcome.0 == 0 { "done" } else { "failed" }, "-", 0, 0);
    Ok(outcome.0)
}

pub fn run(args: &Args) -> Result<u8> {
    if args.media {
        return run_media(args);
    }
    let mut store = store::context(args.game.as_deref().context("--game is required")?, args.component)?;
    store.assume_free = args.assume_free;
    if args.component == Component::Textures {
        return textures::run(args, &store, &catalogue::Trust::compiled()?);
    }
    let chosen = args
        .source
        .clone()
        .or_else(|| (args.component == Component::Movies).then(|| std::env::var(source::OVERRIDE).ok()).flatten());
    run_with(args, &store, &Origin::new(chosen.as_deref(), args.component)?)
}

/// Cancels or removes what is named, or cancels all that was agreed to.
fn give_up(store: &Store, args: &Args) -> Result<()> {
    store.validate_volumes()?;
    let mut presets = args.presets.clone();
    if presets.is_empty() {
        presets = store.wanted();
    }
    if !presets.is_empty() {
        store.prepare()?;
    }
    for preset in presets {
        let freed = match args.command.as_str() {
            "cancel" => store.cancel(preset)?,
            _ => store.remove(preset)?,
        };
        store.log(format!("{} {preset} {freed}", args.command));
        println!("{} {preset} {freed}", args.command);
        store.problems(preset).into_iter().for_each(|p| store.log(p));
    }
    Ok(())
}

fn run_with(args: &Args, store: &Store, origin: &Origin) -> Result<u8> {
    if args.command == "status" {
        store.validate_namespace()?;
        print!("{}", status(store, origin, args)?.text(args.json)?);
        return Ok(0);
    }
    let Some(_lock) = store.lock()? else {
        eprintln!("another download is running");
        return Ok(BUSY);
    };
    store.validate_namespace()?;
    if matches!(args.command.as_str(), "cancel" | "remove") {
        give_up(store, args)?;
        return Ok(0);
    }
    let code = install(store, origin, args).unwrap_or_else(|e| {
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
