//! Finds the original game in the Steam libraries of a Linux player. It reads
//! Steam's own lists and changes nothing. What it cannot tell stays with the
//! player, who can always name the folder.
use crate::has_game_archive;
use anyhow::{bail, ensure, Context, Result};
use std::{
    fs::File,
    io::Read,
    path::{Component, Path, PathBuf},
};

const APP: &str = "500810";
/// Real lists have a few kilobytes.
const MAX_LIST: u64 = 4 << 20;
const MAX_DEPTH: usize = 32;
/// The game is one folder below the one of the app, beside the old launcher.
const GAME_FOLDER: &str = "Arcanum";
/// Bits of `StateFlags`: an update is waiting, installed, the game is running.
/// Valve has no public list; these are the names of the SteamRE project.
const INSTALLED: u32 = 4;
const HARMLESS: u32 = 2 | INSTALLED | 8192;

/// Where Steam keeps its data below the home folder: its own links first, then
/// the packages of the distributions, Flatpak and Snap.
const ROOTS: [&str; 7] = [
    ".steam/root",
    ".steam/steam",
    ".steam/debian-installation",
    ".local/share/Steam",
    ".var/app/com.valvesoftware.Steam/.local/share/Steam",
    ".var/app/com.valvesoftware.Steam/data/Steam",
    "snap/steam/common/.local/share/Steam",
];

#[derive(Debug, Default, PartialEq)]
pub struct Search {
    /// Folders with the original game, without duplicates.
    pub games: Vec<PathBuf>,
    /// Why a library or a copy of the game was passed over.
    pub notes: Vec<String>,
}

impl Search {
    /// The only game. If there are or may be more copies, the player decides.
    pub fn only(&self) -> Result<&Path> {
        match self.games.as_slice() {
            [game] if self.notes.is_empty() => Ok(game),
            [game] => bail!(
                "Steam may have another Arcanum. To use this one: --install-to {}",
                quoted_folder(game)
            ),
            [] => bail!("Arcanum was not found in Steam. Name its folder: --install-to <game folder>"),
            games => {
                let list: Vec<_> = games.iter().map(|g| format!("\n  {}", g.display())).collect();
                bail!(
                    "Steam has more than one Arcanum. Choose its folder: --install-to <game folder>{}",
                    list.concat()
                )
            }
        }
    }
}

/// Both folders must be absolute: the current folder says nothing about Steam.
pub fn find(home: &Path, data_home: Option<&Path>) -> Search {
    let mut found = Search::default();
    let mut libraries: Vec<PathBuf> = Vec::new();
    // Another Steam may have listed a root before its own list is read.
    let mut roots: Vec<PathBuf> = Vec::new();
    // Libraries that have the game according to Steam.
    let mut promised = Vec::new();
    let own = data_home.map(|data| data.join("Steam"));
    for root in ROOTS.iter().map(|root| home.join(root)).chain(own) {
        // The usual names are links to one folder.
        let Ok(root) = root.canonicalize() else {
            continue;
        };
        if roots.contains(&root) {
            continue;
        }
        let list = root.join("steamapps/libraryfolders.vdf");
        if !libraries.contains(&root) {
            libraries.push(root.clone());
        }
        roots.push(root);
        match read_list(&list).and_then(|list| list.map_or(Ok(vec![]), |list| folders(&list, &mut found.notes))) {
            Ok(folders) => {
                for (folder, has_game) in folders {
                    match folder.canonicalize() {
                        Ok(folder) => {
                            if has_game == Some(true) {
                                promised.push(folder.clone());
                            }
                            if !libraries.contains(&folder) {
                                libraries.push(folder);
                            }
                        }
                        // A card or drive that is not connected.
                        Err(_) if has_game != Some(false) => found.notes.push(away(&folder)),
                        Err(_) => {}
                    }
                }
            }
            Err(e) => found.notes.push(format!("cannot read {}: {e:#}", list.display())),
        }
    }
    for library in libraries {
        match game(&library) {
            // The folder of a drive is there without the drive, too.
            Ok(games) if games.is_empty() && promised.contains(&library) => {
                found.notes.push(away(&library));
            }
            Ok(games) => {
                for game in games {
                    if !found.games.contains(&game) {
                        found.games.push(game);
                    }
                }
            }
            Err(e) => found.notes.push(format!("{}: {e:#}", library.display())),
        }
    }
    found
}

/// One word for a shell, whatever is in the name.
fn quoted_folder(folder: &Path) -> String {
    format!("'{}'", folder.display().to_string().replace('\'', r"'\''"))
}

fn away(library: &Path) -> String {
    format!(
        "Steam may keep Arcanum in {}, which is not available now.",
        library.display()
    )
}

/// The library folders, and whether the game is in them, if Steam says so.
fn folders(list: &[Entry], notes: &mut Vec<String>) -> Result<Vec<(PathBuf, Option<bool>)>> {
    let mut folders = Vec::new();
    for (name, value) in block(list, "libraryfolders")? {
        // Among them are other values, such as "contentstatsid".
        if name.is_empty() || !name.bytes().all(|b| b.is_ascii_digit()) {
            continue;
        }
        let (path, has_game) = match value {
            // Up to 2021.
            Value::Text(path) => (Ok(path.as_str()), None),
            Value::Block(library) => (
                text(library, "path"),
                block(library, "apps")
                    .ok()
                    .map(|apps| apps.iter().any(|(id, _)| id == APP)),
            ),
        };
        match path {
            Ok(path) if Path::new(path).is_absolute() => folders.push((path.into(), has_game)),
            Ok(path) => notes.push(format!("not a Steam library: {path}")),
            Err(e) => notes.push(format!("Steam library {name}: {e:#}")),
        }
    }
    Ok(folders)
}

/// The folders of this library with the original game.
fn game(library: &Path) -> Result<Vec<PathBuf>> {
    let apps = library.join("steamapps");
    let Some(list) = read_list(&apps.join(format!("appmanifest_{APP}.acf")))? else {
        return Ok(vec![]);
    };
    let state = block(&list, "AppState")?;
    ensure!(text(state, "appid")? == APP, "the list is for another game");
    let flags: u32 = text(state, "StateFlags")?.parse()?;
    ensure!(
        flags & INSTALLED != 0 && flags & !HARMLESS == 0,
        "Steam is not ready with Arcanum (state {flags})"
    );
    let name = text(state, "installdir")?;
    let mut parts = Path::new(name).components();
    ensure!(
        matches!((parts.next(), parts.next()), (Some(Component::Normal(part)), None) if part == name),
        "unexpected folder name: {name}"
    );
    let folder = apps.join("common").join(name);
    let folder = folder.canonicalize().context(name.to_owned())?;
    let mut games = Vec::new();
    for place in [folder.join(GAME_FOLDER), folder.clone()] {
        if has_game_archive(&place) {
            games.push(place.canonicalize()?);
        }
    }
    ensure!(
        !games.is_empty(),
        "no arcanum1.dat in {}",
        folder.join(GAME_FOLDER).display()
    );
    Ok(games)
}

type Entry = (String, Value);

#[derive(Debug, PartialEq)]
enum Value {
    Text(String),
    Block(Vec<Entry>),
}

/// Steam does not care about the case of names. A name that is there twice has
/// no clear value.
fn value<'a>(entries: &'a [Entry], name: &str) -> Result<&'a Value> {
    let mut all = entries.iter().filter(|(n, _)| n.eq_ignore_ascii_case(name));
    let first = all.next().with_context(|| format!("no \"{name}\""))?;
    ensure!(all.next().is_none(), "\"{name}\" is there twice");
    Ok(&first.1)
}

fn text<'a>(entries: &'a [Entry], name: &str) -> Result<&'a str> {
    match value(entries, name)? {
        Value::Text(text) => Ok(text),
        Value::Block(_) => bail!("\"{name}\" is not a text"),
    }
}

fn block<'a>(entries: &'a [Entry], name: &str) -> Result<&'a [Entry]> {
    match value(entries, name)? {
        Value::Block(block) => Ok(block),
        Value::Text(_) => bail!("\"{name}\" is not a block"),
    }
}

fn read_list(path: &Path) -> Result<Option<Vec<Entry>>> {
    match path.metadata() {
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(None),
        meta => ensure!(meta?.is_file(), "not a file: {}", path.display()),
    }
    let mut raw = Vec::new();
    File::open(path)?.take(MAX_LIST + 1).read_to_end(&mut raw)?;
    ensure!(raw.len() as u64 <= MAX_LIST, "the list is too long");
    parse(std::str::from_utf8(&raw)?).map(Some)
}

/// Valve's text format, as Steam writes it: quoted names, each with a quoted
/// text or a block in braces.
fn parse(list: &str) -> Result<Vec<Entry>> {
    let mut chars = list.strip_prefix('\u{feff}').unwrap_or(list).chars();
    // The blocks around the current one, each with its name.
    let mut outer: Vec<(String, Vec<Entry>)> = Vec::new();
    let mut entries = Vec::new();
    let mut name: Option<String> = None;
    while let Some(c) = chars.next() {
        match c {
            '"' => {
                let text = quoted(&mut chars)?;
                match name.take() {
                    None => name = Some(text),
                    Some(name) => entries.push((name, Value::Text(text))),
                }
            }
            '{' => {
                ensure!(outer.len() < MAX_DEPTH, "too many blocks");
                let name = name.take().context("a block without a name")?;
                outer.push((name, std::mem::take(&mut entries)));
            }
            '}' => {
                ensure!(name.is_none(), "a name without a value");
                let (name, before) = outer.pop().context("a block ends twice")?;
                let block = std::mem::replace(&mut entries, before);
                entries.push((name, Value::Block(block)));
            }
            c if c.is_whitespace() => {}
            c => bail!("unexpected {c:?}"),
        }
    }
    ensure!(outer.is_empty() && name.is_none(), "the list is cut off");
    Ok(entries)
}

fn quoted(chars: &mut std::str::Chars) -> Result<String> {
    let mut text = String::new();
    loop {
        match chars.next().context("the list is cut off")? {
            '"' => return Ok(text),
            '\\' => text.push(match chars.next().context("the list is cut off")? {
                'n' => '\n',
                't' => '\t',
                c @ ('\\' | '"') => c,
                c => bail!("unexpected \\{c}"),
            }),
            c => text.push(c),
        }
    }
}

#[cfg(test)]
#[path = "steam_tests.rs"]
mod tests;
