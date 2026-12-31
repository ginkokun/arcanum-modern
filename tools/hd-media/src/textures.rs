//! World textures: the separately signed catalogue, the download of the parts of
//! a set, and their way into the store of the game.
use crate::catalogue::{self, Trust};
use crate::manifest::{digest, Item, Manifest, MANIFEST_LIMIT};
use crate::source::{self, Source};
use crate::part::{self, Described, Fault, BLOCK};
use crate::set;
use crate::store::{fits, Stop, Store, SET_LIMIT};
use crate::{Args, BUSY, UNAVAILABLE};
use anyhow::{bail, ensure, Context, Result};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, BTreeSet};
use std::io::Read;
use std::ops::Range;
use std::sync::Arc;
use std::time::Duration;

const FILE_LIMIT: u64 = 8 << 30;
const TIMEOUT: Duration = Duration::from_secs(4);
/// A download in the background leaves this much, so that saving the game does
/// not fail because of HD.
const RESERVE: u64 = 2 << 30;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Catalogue {
    format: u32,
    revision: u64,
    expires: u64,
    textures: Option<Entry>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Entry {
    release: String,
    list_sha256: String,
    set_sha256: String,
    sources: Vec<Mirror>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Mirror {
    base: String,
    access: Option<String>,
}

fn matches_hash(data: &[u8], sha: &str) -> bool {
    hex::encode(Sha256::digest(data)) == sha
}

impl Entry {
    fn sources(&self, trust: &Trust) -> Result<Vec<Source>> {
        ensure!(self.release.starts_with("textures-") && self.release.len() <= 64
            && self.release.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || matches!(b, b'.' | b'-')),
            "invalid texture release name");
        ensure!(digest(&self.list_sha256) && digest(&self.set_sha256), "invalid texture digests");
        ensure!(!self.sources.is_empty(), "texture sources are empty");
        self.sources.iter().map(|mirror| {
            let base = source::base_url(&mirror.base)?;
            ensure!(base.password().is_none(), "a source is a plain base address");
            trust.approve(&base)?;
            let pin = Some(self.list_sha256.clone());
            match mirror.access.as_deref() {
                Some("session") => {
                    ensure!(base.path().trim_end_matches('/').rsplit('/').next() == Some(&self.release), "session base is for another release");
                    Ok(Source::Service { base, pin, token: Arc::default() })
                }
                None => Ok(Source::Server { base, pin, redirects: 0 }),
                Some(other) => bail!("unknown access: {other:?}"),
            }
        }).collect()
    }

    fn list(&self, data: &[u8]) -> Result<Manifest> {
        ensure!(data.len() as u64 <= MANIFEST_LIMIT && matches_hash(data, &self.list_sha256), "texture list checksum mismatch");
        // Do not widen the existing media parser or its file-name rules.
        let manifest: Manifest = serde_json::from_slice(data)?;
        ensure!(manifest.format == 1 && !manifest.files.is_empty(), "unsupported texture list");
        let mut seen = BTreeSet::new();
        let mut sum = 0u64;
        for item in &manifest.files {
            ensure!(item.preset == "textures" && (item.name == "set.json" || digest(&item.name)), "invalid texture transfer name or preset");
            ensure!((1..=FILE_LIMIT).contains(&item.bytes) && digest(&item.sha256), "invalid texture transfer size or digest");
            ensure!(seen.insert(&item.name), "duplicate texture transfer name");
            sum = sum.checked_add(item.bytes).context("texture list size overflow")?;
        }
        self.set(&manifest)?;
        Ok(manifest)
    }

    fn set<'a>(&self, list: &'a Manifest) -> Result<&'a Item> {
        let row = list.files.iter().find(|f| f.name == "set.json").context("set.json not listed")?;
        ensure!(row.sha256 == self.set_sha256 && row.bytes <= SET_LIMIT, "invalid set.json row");
        Ok(row)
    }

    fn check_set(&self, data: &[u8], row: &Item) -> Result<()> {
        ensure!(data.len() as u64 == row.bytes && matches_hash(data, &self.set_sha256), Stop::Checksum("texture set".into()));
        Ok(())
    }
}

fn open(trust: &Trust, data: &[u8]) -> Result<Catalogue> {
    let body = trust.texture_bytes(data)?;
    // Option by itself would also accept absent `textures`. The field is required.
    let value: serde_json::Value = serde_json::from_slice(body)?;
    ensure!(value.get("textures").is_some(), "texture answer is missing");
    let doc: Catalogue = serde_json::from_slice(body)?;
    ensure!(doc.format == 1 && doc.revision > 0, "unsupported texture catalogue");
    if let Some(entry) = &doc.textures {
        entry.sources(trust)?;
        let mirrors = value["textures"]["sources"].as_array().context("texture sources")?;
        ensure!(mirrors.iter().all(|m| m.get("access").is_some()), "texture access is missing");
    }
    Ok(doc)
}

// T1 reads only these fields after authenticating the exact set bytes. Other
// A3b members are deliberately ignored, not interpreted or re-serialized.
#[derive(Deserialize)]
struct SetView {
    schema: u32,
    parts: Vec<Part>,
}

#[derive(Deserialize)]
struct Part {
    id: String,
    starter: bool,
}

impl SetView {
    fn read(data: &[u8], list: &Manifest) -> Result<BTreeSet<String>> {
        let view: Self = serde_json::from_slice(data)?;
        ensure!(view.schema == 1 && !view.parts.is_empty(), "unsupported texture set schema or empty parts");
        ensure!(view.parts.iter().all(|p| digest(&p.id)), "invalid texture part id");
        ensure!(view.parts.windows(2).all(|p| p[0].id < p[1].id), "unordered or duplicate texture part id");
        let listed: BTreeSet<_> = list.files.iter().filter(|i| i.name != "set.json").map(|i| i.name.as_str()).collect();
        let declared: BTreeSet<_> = view.parts.iter().map(|p| p.id.as_str()).collect();
        ensure!(listed == declared, "texture list and set differ");
        Ok(view.parts.into_iter().filter(|p| p.starter).map(|p| p.id).collect())
    }
}

struct Offer {
    entry: Entry,
    sources: Vec<Source>,
    list: Manifest,
    starters: BTreeSet<String>,
    set: Vec<u8>,
    cached: bool,
}

impl Offer {
    fn parts(&self) -> impl Iterator<Item = &Item> {
        self.list.files.iter().filter(|i| i.name != "set.json")
    }

    fn ordered_parts(&self) -> Vec<&Item> {
        let mut parts: Vec<_> = self.parts().collect();
        // Keep list order within each group. Never begin a rest part before
        // both verification and completion of the preceding starter parts.
        parts.sort_by_key(|i| !self.starters.contains(&i.name));
        parts
    }
}

enum Answer {
    None,
    Unknown,
    UnreadableSet,
    Known(Offer),
}

/// Pick the newest valid signed document. A conflict at its revision (including
/// with the held bytes) is not known. Expired held bytes still prevent rollback.
fn catalogue(trust: &Trust, store: &Store, refresh: bool) -> Result<Option<Catalogue>> {
    let held = store.texture_read("catalogue", catalogue::LIMIT).ok().flatten()
        .and_then(|bytes| open(trust, &bytes).ok().map(|doc| (bytes, doc)));
    if !refresh { return Ok(held.map(|(_, doc)| doc)); }
    let mut candidates: Vec<(Vec<u8>, Catalogue)> = std::thread::scope(|scope| {
        let asks: Vec<_> = trust.texture_addresses.iter().map(|url| scope.spawn(move || catalogue::get(url, TIMEOUT))).collect();
        asks.into_iter().filter_map(|ask| ask.join().ok()?.ok()).filter_map(|bytes| open(trust, &bytes).ok().map(|doc| (bytes, doc))).collect()
    });
    let held_revision = held.as_ref().map_or(0, |(_, doc)| doc.revision);
    // A lower revision cannot displace the held one, even if it is not expired.
    candidates.retain(|(_, doc)| doc.revision >= held_revision && doc.expires > catalogue::now());
    if let Some((bytes, doc)) = held {
        candidates.push((bytes, doc));
    }
    let Some(newest) = candidates.iter().map(|(_, doc)| doc.revision).max() else { return Ok(None); };
    candidates.retain(|(_, doc)| doc.revision == newest);
    ensure!(!candidates.windows(2).any(|p| p[0].0[129..] != p[1].0[129..]), "conflicting texture catalogue revision {newest}");
    let (bytes, doc) = candidates.pop().unwrap();
    // Never use a fresh offer that could not be kept; an older revision could
    // otherwise become acceptable after restart.
    if store.texture_read("catalogue", catalogue::LIMIT).ok().flatten().as_deref() != Some(&bytes) {
        store.texture_write("catalogue", &bytes)?;
    }
    Ok(Some(doc))
}

fn read_set(source: &Source, entry: &Entry, row: &Item) -> Result<Vec<u8>> {
    let mut data = Vec::new();
    source.texture_get("set.json", 0, Some(row), TIMEOUT)?.reader.take(row.bytes + 1).read_to_end(&mut data)?;
    entry.check_set(&data, row)?;
    Ok(data)
}

fn verified(store: &Store, trust: &Trust, refresh: bool, install: bool) -> Result<Answer> {
    if trust.texture_addresses.is_empty() { return Ok(Answer::None); }
    let Some(doc) = catalogue(trust, store, refresh)? else { return Ok(Answer::Unknown); };
    if doc.expires <= catalogue::now() { return Ok(Answer::Unknown); }
    let Some(entry) = doc.textures else { return Ok(Answer::None); };
    let sources = entry.sources(trust)?;
    if refresh {
        let mut bad = false;
        for source in &sources {
            let bytes = match source.texture_list(TIMEOUT) {
                Ok(bytes) => bytes,
                Err(e) if matches!(e.downcast_ref::<Stop>(), Some(Stop::Checksum(_))) => { bad = true; continue; }
                Err(e) if e.downcast_ref::<Stop>().is_some() => return Err(e),
                Err(_) => continue,
            };
            let list = match entry.list(&bytes) { Ok(list) => list, Err(_) => { bad = true; continue; } };
            let row = entry.set(&list)?;
            let data = match if install {
                // The verified cached set is enough offline; otherwise use the
                // very same resumable transfer path as the part files.
                match store.texture_read("set.json", SET_LIMIT).ok().flatten() {
                    Some(data) if entry.check_set(&data, row).is_ok() => Ok(data),
                    _ => store.texture_fetch_set(source, row),
                }
            } else { read_set(source, &entry, row) } {
                Ok(data) => data,
                Err(e) if matches!(e.downcast_ref::<Stop>(), Some(Stop::Checksum(_))) => { bad = true; continue; }
                Err(e) if e.downcast_ref::<Stop>().is_some() => return Err(e),
                Err(e) if e.downcast_ref::<ureq::Error>().is_some() || e.downcast_ref::<std::io::Error>().is_some() => continue,
                Err(_) => { bad = true; continue; }
            };
            // The identical signed set cannot be made readable by a mirror.
            // Verify before parsing even when the bytes came from a cache.
            entry.check_set(&data, row)?;
            let Ok(starters) = SetView::read(&data, &list) else { return Ok(Answer::UnreadableSet); };
            store.texture_write("manifest.json", &bytes)?;
            store.texture_write("set.json", &data)?;
            // Do not return to a mirror that supplied bad metadata in this run.
            // A later start can try the signed mirrors again.
            return Ok(Answer::Known(Offer { entry, sources: vec![source.clone()], list, starters, set: data, cached: false }));
        }
        // A confirmed wrong list/set is not merely an offline address: do not
        // hide it behind an old cache on this refresh.
        if bad { return Ok(Answer::Unknown); }
    }
    let Some(bytes) = store.texture_read("manifest.json", MANIFEST_LIMIT)? else { return Ok(Answer::Unknown); };
    let list = entry.list(&bytes)?;
    let Some(data) = store.texture_read("set.json", SET_LIMIT)? else { return Ok(Answer::Unknown); };
    entry.check_set(&data, entry.set(&list)?)?;
    let Ok(starters) = SetView::read(&data, &list) else { return Ok(Answer::UnreadableSet); };
    Ok(Answer::Known(Offer { entry, sources, list, starters, set: data, cached: true }))
}

fn report(store: &Store, answer: &Answer, json: bool) -> Result<String> {
    let status = match answer { Answer::None => "none", Answer::Unknown | Answer::UnreadableSet => "cannot be said", Answer::Known(_) => "known" };
    let mut data = serde_json::json!({"source": status});
    if matches!(answer, Answer::UnreadableSet) {
        data["reason"] = serde_json::json!("this build cannot read the set");
    }
    if let Answer::Known(offer) = answer {
        let (mut starter_bytes, mut rest_bytes, mut received) = (0u64, 0u64, 0u64);
        let (mut starter_files, mut rest_files, mut installed) = (0usize, 0usize, 0usize);
        for item in offer.parts() {
            if offer.starters.contains(&item.name) {
                starter_bytes += item.bytes;
                starter_files += 1;
            } else {
                rest_bytes += item.bytes;
                rest_files += 1;
            }
            // The transfer file of a part in the store is gone.
            let there = store.part_present(&item.name)?;
            received += if there { item.bytes } else { store.texture_received(item)? };
            installed += usize::from(there);
        }
        let bytes = starter_bytes + rest_bytes;
        let free = store.free()?;
        data = serde_json::json!({"source": status, "cached": offer.cached, "release": offer.entry.release,
            "set_sha256": offer.entry.set_sha256, "bytes": bytes, "files": starter_files + rest_files,
            "starter": {"bytes": starter_bytes, "files": starter_files}, "rest": {"bytes": rest_bytes, "files": rest_files},
            "received": received, "free": free, "missing": (bytes - received).saturating_sub(free), "install_space": "unknown",
            "installed": installed, "usable": usable(offer).is_ok()});
    }
    if !store.wanted().is_empty() { data["wanted"] = serde_json::json!(true); }
    let marked = store.marked().unwrap_or_default();
    if !marked.is_empty() {
        data["damaged"] = serde_json::json!(marked.intersection(&store.owned().unwrap_or_default()).count());
    }
    // As for the other components: what a removal would give back.
    match set::removable(store) {
        Ok(0) => {}
        Ok(bytes) => data["removable"] = serde_json::json!(bytes),
        // Nobody can say. The removal reports why.
        Err(_) => data["removable"] = serde_json::Value::Null,
    }
    if store.removing().unwrap_or(false) { data["removing"] = serde_json::json!(true); }
    // What the game opens at its next start, whatever is offered now.
    if let Some(active) = store.pointer().unwrap_or_default().first() {
        data["active"] = serde_json::json!(active);
    }
    if json { return Ok(serde_json::to_string_pretty(&data)? + "\n"); }
    Ok(data.as_object().unwrap().iter().map(|(key, value)| {
        format!("{key} {}\n", value.as_str().map_or_else(|| value.to_string(), str::to_owned))
    }).collect())
}

pub(crate) fn run(args: &Args, store: &Store, trust: &Trust) -> Result<u8> {
    // No address means none, even if an old texture cache exists; no network or
    // state creation just to answer the question.
    if args.command == "status" && trust.texture_addresses.is_empty() {
        print!("{}", report(store, &Answer::None, args.json)?);
        return Ok(0);
    }
    let _lock = match store.lock() {
        Ok(Some(lock)) => lock,
        Ok(None) if args.command != "status" => return Ok(BUSY),
        Err(e) if args.command != "status" => return Err(e),
        _ => { print!("{}", report(store, &Answer::Unknown, args.json)?); return Ok(0); }
    };
    if let Err(e) = store.validate_namespace().and_then(|_| store.validate_volumes()) {
        if args.command != "status" { return Err(e); }
        store.log(format!("texture state: {e:#}"));
        print!("{}", report(store, &Answer::Unknown, args.json)?);
        return Ok(0);
    }
    if args.command == "cancel" {
        store.texture_cancel(false)?;
        return Ok(0);
    }
    if args.command == "install" {
        // Before the first note, which a full disk would refuse.
        if let Err(e) = store.part_clear() { store.log(format!("{e:#}")); }
    }
    if args.command == "remove" { return remove(store); }
    if args.command == "rollback" {
        store.prepare()?;
        println!("active {}", set::rollback(store)?);
        return Ok(0);
    }
    let start = args.command == "install" && args.presets.is_empty();
    if start && store.removing()? { return remove(store); }
    // What the game could not read, or would not find. It is repaired without being asked.
    let idle = start && store.wanted().is_empty();
    let damaged = match args.command.as_str() {
        "install" => match set::damaged(store, idle) {
            // Nobody has asked for anything.
            Err(e) if idle => { store.log(format!("textures: {e:#}")); return Ok(0); }
            damaged => damaged?,
        },
        _ => BTreeSet::new(),
    };
    if idle && damaged.is_empty() { return Ok(0); }
    let answer = match verified(store, trust, args.refresh || args.command == "install", args.command == "install") {
        Ok(answer) => answer,
        Err(e) => {
            if args.command == "install" && matches!(e.downcast_ref::<Stop>(), Some(Stop::NoSpace { .. } | Stop::UnsafeDrive | Stop::Overloaded(_))) { return Err(e); }
            store.log(format!("textures: {e:#}")); Answer::Unknown
        }
    };
    if args.command == "status" {
        // Do not publish partial numeric status if integrity/free-space checks fail.
        print!("{}", report(store, &answer, args.json).unwrap_or(report(store, &Answer::Unknown, args.json)?));
        return Ok(0);
    }
    let Answer::Known(offer) = answer else { return Ok(UNAVAILABLE); };
    // Before anything is agreed to or downloaded.
    let parts = match usable(&offer) {
        Ok(parts) => parts,
        Err(e) => {
            store.log(format!("this build cannot use the set: {e:#}"));
            return Ok(UNAVAILABLE);
        }
    };
    store.prepare()?;
    store.check_drive()?;
    // A new agreement ends a removal that was interrupted.
    store.set_removing(false)?;
    if idle { return repair(store, &offer, parts, damaged); }
    store.want(&["textures"])?;
    // An error keeps the agreement: the next start goes on, and a part with an
    // error of its publisher is not downloaded again for that.
    install(store, &offer, parts, damaged)?;
    store.want(&[])?;
    println!("installed textures");
    Ok(0)
}

/// Parts of the offered set on their way into the store.
struct Work<'a> {
    store: &'a Store,
    offer: &'a Offer,
    /// In the store, but to be replaced.
    damaged: BTreeSet<String>,
    /// Bytes of parts that are done, for the progress.
    done: u64,
    total: u64,
}

impl Work<'_> {
    fn ready(&self, part: &Described) -> Result<bool> {
        Ok(!self.damaged.contains(&part.id) && self.store.part_present(&part.id)?)
    }

    /// Free space that is certainly enough for these parts. Each transfer file
    /// is deleted before the next one begins.
    fn space(&self, parts: &[(&Item, Described)]) -> Result<u64> {
        let (mut parts_bytes, mut transfer) = (0, 0);
        for (item, part) in parts {
            if !self.ready(part)? {
                parts_bytes += part.bytes + part.files * BLOCK;
                transfer = transfer.max(item.bytes - self.store.texture_received(item)?);
            }
        }
        Ok(parts_bytes + transfer)
    }

    /// Fails when so little would be left that the game may not save.
    fn leaves_reserve(&self, parts: &[(&Item, Described)]) -> Result<()> {
        let free = self.store.free()?;
        let enough = |parts| Ok::<_, anyhow::Error>(match self.space(parts)? {
            0 => 0,
            needed => (needed + RESERVE).saturating_sub(free),
        });
        // What fits is installed; the message names what all of them need.
        if enough(&parts[..1])? > 0 {
            bail!(Stop::NoSpace { missing: enough(parts)? });
        }
        Ok(())
    }

    fn part(&mut self, item: &Item, part: &Described) -> Result<()> {
        let store = self.store;
        if !self.ready(part)? {
            if !store.texture_complete(item)? {
                store.fetch(&self.offer.sources, item, self.done, self.total)?;
                store.texture_finish(item)?;
            }
            store.progress("unpack", "textures", self.done, self.total);
            // The damaged one stays until its replacement has been received.
            if self.damaged.contains(&part.id) { store.part_take_away(&part.id)?; }
            part::lay_out(store, item, part)?;
            if self.damaged.remove(&part.id) { store.unmark(&part.id)?; }
        }
        // Also after a stop between the two.
        store.texture_drop(|sha| sha == item.sha256)?;
        self.done += item.bytes;
        Ok(())
    }

    /// These of all parts, in this order. A part that was published with an error does not hold up
    /// the others; the first such error is returned at the end.
    fn parts(&mut self, parts: &[(&Item, Described)], range: Range<usize>, reserve: bool) -> Result<()> {
        let mut fault = None;
        for n in range {
            let (item, part) = &parts[n];
            if reserve { self.leaves_reserve(&parts[n..])?; }
            match self.part(item, part) {
                Err(e) if matches!(e.downcast_ref(), Some(Fault::Release { .. })) => {
                    self.store.log(format!("{e:#}"));
                    fault.get_or_insert(e);
                }
                other => other.with_context(|| format!("part {}", part.id))?,
            }
        }
        fault.map_or(Ok(()), Err)
    }
}

/// Each part of the set with its transfer file, the beginning first. An error
/// when this build cannot use the set. Other sizes may be a mistake or a newer
/// form of the files; before the download nobody can tell.
fn usable(offer: &Offer) -> Result<Vec<(&Item, Described)>> {
    let mut described: BTreeMap<_, _> = set::check(&offer.set)?.into_iter().map(|p| (p.id.clone(), p)).collect();
    offer.ordered_parts().into_iter().map(|item| {
        let part = described.remove(&item.name).context("a part without a description")?;
        ensure!(item.bytes == part.transfer_bytes(), "part {}: the sizes do not fit the transfer form that this build knows", part.id);
        Ok((item, part))
    }).collect()
}

fn remove(store: &Store) -> Result<u8> {
    println!("remove textures {}", set::remove(store)?);
    if let Some(sha) = store.pointer()?.first() {
        println!("still active, not installed by this helper: {sha}");
    }
    Ok(0)
}

/// What a stop or an earlier offer has left would count against the space.
fn clean(store: &Store, parts: &[(&Item, Described)], damaged: &BTreeSet<String>) -> Result<()> {
    store.part_clear()?;
    let mut useful = BTreeSet::new();
    for (item, part) in parts {
        if damaged.contains(&part.id) || !store.part_present(&part.id)? { useful.insert(item.sha256.as_str()); }
    }
    store.texture_drop(|sha| !useful.contains(sha))
}

/// Replaces what is damaged. Installs nothing else and switches nothing.
fn repair(store: &Store, offer: &Offer, mut parts: Vec<(&Item, Described)>, mut damaged: BTreeSet<String>) -> Result<u8> {
    let sha = &offer.entry.set_sha256;
    if damaged.contains(sha) {
        // The lost index could not tell which parts of the beginning are lost, too.
        for (_, part) in &parts[..offer.starters.len()] {
            if !store.part_present(&part.id)? { damaged.insert(part.id.clone()); }
        }
        store.claim_in_store(damaged.iter().map(String::as_str))?;
    }
    clean(store, &parts, &damaged)?;
    parts.retain(|(_, part)| damaged.contains(&part.id));
    let total = parts.iter().map(|(i, _)| i.bytes).sum();
    let mut work = Work { store, offer, damaged, done: 0, total };
    work.parts(&parts, 0..parts.len(), true)?;
    if work.damaged.remove(sha) { set::activate(store, sha, &offer.set)?; }
    if let Some(id) = work.damaged.first() {
        store.log(format!("{id} is damaged, and this release does not have it"));
        return Ok(UNAVAILABLE);
    }
    println!("repaired textures");
    Ok(0)
}

/// The beginning of the game, then the switch to the set, then the rest. A set
/// that is active and complete stays until all of the new one is there: a
/// switch in between would take HD away from places that have it.
fn install(store: &Store, offer: &Offer, parts: Vec<(&Item, Described)>, damaged: BTreeSet<String>) -> Result<()> {
    let sha = &offer.entry.set_sha256;
    let first = offer.starters.len();

    clean(store, &parts, &damaged)?;

    let pointer = store.pointer()?;
    let keep = match pointer.first() {
        Some(active) if active != sha => set::complete(store, active).unwrap_or_else(|e| {
            store.log(format!("the active set: {e:#}"));
            false
        }),
        _ => false,
    };
    let mut missing = Vec::new();
    for (_, part) in &parts {
        if !store.part_present(&part.id)? { missing.push(part.id.as_str()); }
    }
    match store.set_read(sha) {
        Ok(None) => missing.push(sha),
        // One of ours is replaced before the switch.
        Err(e) if !store.owned()?.contains(sha) => return Err(e),
        _ => {}
    }
    store.claim_in_store(missing.into_iter())?;

    let mut work = Work { store, offer, damaged, done: 0, total: parts.iter().map(|(i, _)| i.bytes).sum() };
    // Without a set nobody plays in HD yet, and the player waits for this part.
    let waiting = pointer.is_empty();
    if waiting { fits(work.space(&parts[..first])?, store.free()?)?; }
    work.parts(&parts, 0..first, !waiting)?;
    if !keep { set::activate(store, sha, &offer.set)?; }
    work.parts(&parts, first..parts.len(), true)?;
    set::activate(store, sha, &offer.set)?;
    // Not a reason to call the new set incomplete.
    if let Err(e) = set::tidy(store) { store.log(format!("tidy: {e:#}")); }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::manifest::Component;
    use ring::signature::{Ed25519KeyPair, KeyPair};
    use serde_json::{json, Value};
    use std::{collections::BTreeMap, fs, io::{BufRead, BufReader, Write}, net::TcpListener, path::{Path, PathBuf}, sync::Mutex};

    const TEXTURE_PURPOSE: &[u8] = b"Arcanum Renaissance HD texture catalogue\n";
    const RELEASE: &str = "textures-2026.12.24-1";
    const EXPIRES: u64 = 4_102_444_800;
    // One part of the real packer, in a set of its own.
    const PART: &str = "47053f9db59312c51c0be9c6bcb781271937e691945b527aae8052abdbdab968";
    const DATA: &[u8] = include_bytes!("../testdata/builder-set/47053f9db59312c51c0be9c6bcb781271937e691945b527aae8052abdbdab968");
    const SET: &[u8] = b"{\"arts\":[{\"part\":\"47053f9db59312c51c0be9c6bcb781271937e691945b527aae8052abdbdab968\",\"path\":\"art/catalogue-static.art\",\"source_sha256\":\"cc568f0010731b0764e1662d19ecd8cd555af19385316ee3b45044ddd9e12f13\"}],\"engine\":{\"below\":2,\"min\":1},\"parts\":[{\"bytes\":610,\"files\":2,\"id\":\"47053f9db59312c51c0be9c6bcb781271937e691945b527aae8052abdbdab968\",\"manifest_bytes\":522,\"starter\":true}],\"schema\":1}\n";

    fn hash(data: &[u8]) -> String { hex::encode(Sha256::digest(data)) }
    fn key() -> Ed25519KeyPair { Ed25519KeyPair::from_seed_unchecked(&[7; 32]).unwrap() }
    fn sign(value: &Value, purpose: &[u8]) -> Vec<u8> {
        let data = serde_json::to_vec(value).unwrap();
        let signature = key().sign(&[purpose, &data].concat());
        [hex::encode(signature).as_bytes(), b"\n", &data].concat()
    }
    type Contents = Arc<Mutex<BTreeMap<String, Vec<u8>>>>;
    struct World {
        _dir: tempfile::TempDir,
        game: PathBuf,
        server: String,
        replies: Contents,
        requests: Arc<Mutex<Vec<Vec<String>>>>,
        cut: Arc<Mutex<Option<String>>>,
        offline: Arc<Mutex<bool>>,
        overloaded: Arc<Mutex<bool>>,
    }
    impl World {
        fn new() -> Self {
            let dir = tempfile::tempdir().unwrap();
            let game = dir.path().join("game");
            let state = game.join("modern-ui/hd-media");
            fs::create_dir_all(&state).unwrap();
            for name in ["lock", "catalogue", "progress", "helper.log"] { fs::write(state.join(name), b"media sentinel").unwrap(); }
            for component in ["portraits", "slides"] {
                fs::create_dir(state.join(component)).unwrap();
                fs::write(state.join(component).join("sentinel"), b"media sentinel").unwrap();
            }
            let listener = TcpListener::bind("127.0.0.1:0").unwrap();
            let world = Self { _dir: dir, game, server: format!("http://{}", listener.local_addr().unwrap()),
                replies: Arc::default(), requests: Arc::default(), cut: Arc::default(), offline: Arc::default(), overloaded: Arc::default() };
            let (replies, requests, cut, offline, overloaded) = (world.replies.clone(), world.requests.clone(), world.cut.clone(), world.offline.clone(), world.overloaded.clone());
            std::thread::spawn(move || {
                for stream in listener.incoming() {
                    let mut stream = stream.unwrap();
                    let lines: Vec<String> = BufReader::new(stream.try_clone().unwrap()).lines()
                        .map_while(|line| line.ok().filter(|l| !l.is_empty())).collect();
                    if lines.is_empty() { continue; }
                    let path = lines[0].split(' ').nth(1).unwrap().to_owned();
                    requests.lock().unwrap().push(lines.clone());
                    if *offline.lock().unwrap() { continue; }
                    if path.ends_with("/session") && *overloaded.lock().unwrap() {
                        let body = b"{\"error\":\"new_sessions_paused\"}";
                        let _ = write!(stream, "HTTP/1.1 503 Service Unavailable\r\nContent-Length: {}\r\nConnection: close\r\n\r\n", body.len());
                        let _ = stream.write_all(body);
                        continue;
                    }
                    let reply = replies.lock().unwrap().get(&path).cloned();
                    let Some(data) = reply else { let _ = write!(stream, "HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"); continue; };
                    let etag = format!("\"sha256-{}\"", hash(&data));
                    let range = lines.iter().find_map(|l| l.to_ascii_lowercase().strip_prefix("range: bytes=").and_then(|v| v.strip_suffix('-')).and_then(|n| n.parse::<usize>().ok()));
                    if let Some(offset) = range {
                        assert!(lines.iter().any(|l| l.to_ascii_lowercase() == format!("if-range: {etag}")));
                        let _ = write!(stream, "HTTP/1.1 206 Partial Content\r\nContent-Length: {}\r\nContent-Range: bytes {}-{}/{}\r\nETag: {}\r\nConnection: close\r\n\r\n", data.len()-offset, offset, data.len()-1, data.len(), etag);
                        let _ = stream.write_all(&data[offset..]);
                    } else {
                        let _ = write!(stream, "HTTP/1.1 200 OK\r\nContent-Length: {}\r\nETag: {}\r\nConnection: close\r\n\r\n", data.len(), etag);
                        let mut cut = cut.lock().unwrap();
                        let end = if cut.as_ref().is_some_and(|suffix| path.ends_with(suffix)) { *cut = None; 7 } else { data.len() };
                        let _ = stream.write_all(&data[..end]);
                    }
                }
            });
            world.put(&format!("/v1/packs/{RELEASE}/session"), format!("{{\"version\":\"{RELEASE}\",\"token\":\"t\"}}").as_bytes());
            world.put(&format!("/v1/packs/{RELEASE}/parts/{PART}"), DATA);
            world.put(&format!("/v1/packs/{RELEASE}/parts/set.json"), SET);
            let list = serde_json::to_vec(&json!({"format":1,"files":[
                {"preset":"textures","name":PART,"bytes":DATA.len(),"sha256":hash(DATA)},
                {"preset":"textures","name":"set.json","bytes":SET.len(),"sha256":hash(SET)}]})).unwrap();
            world.put(&format!("/v1/packs/{RELEASE}/parts/manifest.json"), &list);
            world.put("/texture", &sign(&world.doc(), TEXTURE_PURPOSE));
            world
        }
        fn put(&self, path: &str, data: &[u8]) { self.replies.lock().unwrap().insert(path.into(), data.to_vec()); }
        fn trust(&self, addresses: &[&str], media: bool) -> Trust {
            let addresses: Vec<_> = addresses.iter().map(|p| format!("{}{p}", self.server)).collect();
            let media_addresses: Vec<_> = if media { vec![format!("{}/media", self.server)] } else { vec![] };
            let keys: Vec<_> = if addresses.is_empty() && media_addresses.is_empty() { vec![] } else { vec![hex::encode(key().public_key())] };
            Trust::parse(&serde_json::to_vec(&json!({"format":1,"revision":1,"keys":keys,"addresses":media_addresses,"texture_addresses":addresses,"origins":[self.server]})).unwrap(), true).unwrap()
        }
        fn entry(&self) -> Value {
            let replies = self.replies.lock().unwrap();
            let list = &replies[&format!("/v1/packs/{RELEASE}/parts/manifest.json")];
            let set = &replies[&format!("/v1/packs/{RELEASE}/parts/set.json")];
            json!({"release":RELEASE,"list_sha256":hash(list),"set_sha256":hash(set),"sources":[{"base":format!("{}/v1/packs/{RELEASE}/",self.server),"access":"session"}]})
        }
        fn doc(&self) -> Value { json!({"format":1,"revision":1,"expires":EXPIRES,"textures":self.entry()}) }
        /// With room for the reserve also where the disk of the tests is small.
        fn store(&self) -> Store {
            let mut s=Store::for_component(&self.game, Component::Textures).unwrap();
            s.retry=Duration::ZERO; s.assume_free=Some(4 * RESERVE); s
        }
        fn exec(&self, command: &str, flags: &[&str], trust: &Trust) -> u8 {
            let args = [command,"--game",self.game.to_str().unwrap(),"--component","textures"].into_iter().chain(flags.iter().copied()).map(str::to_owned);
            let args = Args::parse(args).unwrap().unwrap();
            run(&args, &self.store(), trust).unwrap_or_else(|e| crate::exit_code(&e))
        }
        fn state(&self) -> PathBuf { self.game.join("modern-ui/hd-media/textures") }
        fn paths(&self) -> Vec<String> { self.requests.lock().unwrap().iter().map(|r| r[0].clone()).collect() }
        fn outside(&self) -> BTreeMap<PathBuf, Vec<u8>> {
            fn walk(root: &Path, path: &Path, found: &mut BTreeMap<PathBuf,Vec<u8>>) {
                for ent in fs::read_dir(path).unwrap().flatten() {
                    let p=ent.path(); let rel=p.strip_prefix(root).unwrap();
                    if rel.starts_with("modern-ui/hd-media/textures") || rel.starts_with("modern-ui/hd-store") { continue; }
                    if p.is_dir() { found.insert(rel.into(),vec![]); walk(root,&p,found); }
                    else { found.insert(rel.into(),fs::read(&p).unwrap()); }
                }
            }
            let mut found=BTreeMap::new(); walk(&self.game,&self.game,&mut found); found
        }
    }
    /// Three parts: starter, rest, starter. The expected bytes are written out, not added up.
    struct Fixture { set: Vec<u8>, list: Manifest, transfers: Vec<Vec<u8>>, starter: u64, rest: u64 }

    /// The architect's minimal set, and a full one of the real builder.
    fn fixtures() -> [Fixture; 2] { [agreed_fixture(), builder_fixture()] }

    fn agreed_fixture() -> Fixture {
        let ids = ["a", "b", "c"].map(|s| hash(format!("synthetic part {s}\n").as_bytes()));
        let set = format!("{{\"parts\":[{{\"id\":\"{}\",\"starter\":true}},{{\"id\":\"{}\",\"starter\":false}},{{\"id\":\"{}\",\"starter\":true}}],\"schema\":1}}\n",ids[0],ids[1],ids[2]);
        assert_eq!(set.len(),291);
        assert_eq!(hash(set.as_bytes()),"33b42f42264818cce00e41f3f241bd23729ecaa87bc1ca96df0c760a089f5e14");
        let mut rows = Vec::new();
        let mut transfers = Vec::new();
        for (i,s) in ["a","b","c"].iter().enumerate() {
            let data=format!("synthetic transfer {s}\n").repeat(i+1).into_bytes();
            rows.push(Item{preset:"textures".into(),name:ids[i].clone(),bytes:data.len() as u64,sha256:hash(&data)});
            transfers.push(data);
        }
        rows.push(Item{preset:"textures".into(),name:"set.json".into(),bytes:set.len() as u64,sha256:hash(set.as_bytes())});
        let list=Manifest{format:1,files:rows};
        let mut bytes=serde_json::to_vec(&list).unwrap(); bytes.push(b'\n');
        assert_eq!(bytes.len(),700); assert_eq!(hash(&bytes),"5d6cb2116ffd1e9dd206bc74973105b2fc85eff931beee57c8d441b5f9cd185d");
        Fixture{set:set.into_bytes(),list,transfers,starter:84,rest:42}
    }

    fn builder_fixture() -> Fixture {
        macro_rules! file { ($name:literal) => { include_bytes!(concat!("../testdata/builder-set/", $name)).to_vec() } }
        let (set,raw)=(file!("set.json"),file!("manifest.json"));
        assert_eq!((set.len(),hash(&set).as_str()),(1029,"2d9f4bab57c684a0bba1c55d9ade37d6cf462b4d67aa49f938110b07e5a94a74"));
        assert_eq!((raw.len(),hash(&raw).as_str()),(706,"4c8fc3090789a5ad739495449ea01d4986b6c6f6a76c9e504f004c4aa030160a"));
        let transfers=vec![file!("47053f9db59312c51c0be9c6bcb781271937e691945b527aae8052abdbdab968"),
            file!("983d7e6d24ded5f3ac5bc81b68d77e664f4edb5914e801222195a43bed70dc53"),
            file!("f542b1467d2396e14c7f180a7a2ed0c22c70812ea5faf9dd2ba8ea3e5ded293b")];
        Fixture{set,list:serde_json::from_slice(&raw).unwrap(),transfers,starter:1244,rest:11441}
    }

    fn serve_set(w: &World, data: &[u8], mut list: Manifest) {
        let row=list.files.iter_mut().find(|i|i.name=="set.json").unwrap();
        row.sha256=hash(data);row.bytes=data.len() as u64;
        let mut bytes=serde_json::to_vec(&list).unwrap();bytes.push(b'\n');
        w.put(&format!("/v1/packs/{RELEASE}/parts/set.json"),data);
        w.put(&format!("/v1/packs/{RELEASE}/parts/manifest.json"),&bytes);
        w.put("/texture",&sign(&w.doc(),TEXTURE_PURPOSE));
    }

    fn fixture_world(f: &Fixture) -> World {
        let w=World::new();
        for (row,data) in f.list.files.iter().zip(&f.transfers) {
            w.put(&format!("/v1/packs/{RELEASE}/parts/{}",row.name),data);
        }
        serve_set(&w,&f.set,f.list.clone());
        w
    }

    fn status_json(w: &World, trust: &Trust, refresh: bool, free: u64) -> Value {
        let mut store=w.store();store.assume_free=Some(free);
        let _lock=store.lock().unwrap().unwrap();
        let a=verified(&store,trust,refresh,false).unwrap_or(Answer::Unknown);
        serde_json::from_str(&report(&store,&a,true).unwrap()).unwrap()
    }

    fn assert_fixture_totals(f: &Fixture, r: &Value) {
        assert_eq!(r["source"],"known");
        assert_eq!(r["starter"],json!({"bytes":f.starter,"files":2}));
        assert_eq!(r["rest"],json!({"bytes":f.rest,"files":1}));
        assert_eq!(r["bytes"],f.starter+f.rest);assert_eq!(r["files"],3);
        assert_eq!(r["install_space"],"unknown");
    }

    #[test]
    fn fixture_starter_rest_download_only_totals() {
        for f in fixtures() {
            let w=fixture_world(&f);let trust=w.trust(&["/texture"],false);
            let report=status_json(&w,&trust,true,100);
            assert_fixture_totals(&f,&report);
            assert_eq!(report["cached"],false);assert_eq!(report["received"],0);
            assert_eq!(report["free"],100);assert_eq!(report["missing"],f.starter+f.rest-100);
            assert_eq!(report["set_sha256"],hash(&f.set));
            assert_eq!(fs::read(w.state().join("manifest.json")).unwrap(),w.replies.lock().unwrap()[&format!("/v1/packs/{RELEASE}/parts/manifest.json")]);
            assert_eq!(w.paths().iter().filter(|p|p.contains("/parts/") && !p.contains(".json ")).count(),0);
        }
    }

    #[test]
    fn unreadable_authenticated_sets_refuse_every_part_and_all_numbers() {
        for f in fixtures() {
            let original:Value=serde_json::from_slice(&f.set).unwrap();
            let bad_cases=["schema","missing_schema","fractional_schema","missing_starter","wrong_starter","empty_parts","unsorted","duplicate","uppercase","short_id","missing_id","missing_list_part","extra_list_part","repeated","empty_set_and_list"];
            for which in bad_cases {
                let w=fixture_world(&f);let trust=w.trust(&["/texture"],false);
                let mut view=original.clone();
                let mut list=f.list.clone();
                match which {
                    "schema"=>view["schema"]=json!(2),
                    "missing_schema"=>{view.as_object_mut().unwrap().remove("schema");},
                    "fractional_schema"=>view["schema"]=json!(1.0),
                    "missing_starter"=>{view["parts"][0].as_object_mut().unwrap().remove("starter");},
                    "wrong_starter"=>view["parts"][0]["starter"]=json!(1),
                    "empty_parts"=>view["parts"]=json!([]),
                    "unsorted"=>view["parts"].as_array_mut().unwrap().swap(0,1),
                    "duplicate"=>view["parts"][1]=view["parts"][0].clone(),
                    "uppercase"=>view["parts"][0]["id"]=json!("A".repeat(64)),
                    "short_id"=>view["parts"][0]["id"]=json!("abc"),
                    "missing_id"=>{view["parts"][0].as_object_mut().unwrap().remove("id");},
                    "missing_list_part"=>{list.files.remove(0);},
                    "extra_list_part"=>{view["parts"].as_array_mut().unwrap().pop();},
                    // Here the names in the list and the set agree.
                    "repeated"=>{let first=view["parts"][0].clone();view["parts"].as_array_mut().unwrap().insert(0,first);},
                    "empty_set_and_list"=>{view["parts"]=json!([]);list.files.retain(|i|i.name=="set.json");},
                    _=>unreachable!(),
                }
                serve_set(&w,&serde_json::to_vec(&view).unwrap(),list);
                let expected=json!({"source":"cannot be said","reason":"this build cannot read the set"});
                assert_eq!(status_json(&w,&trust,true,1000),expected,"{which}");
                assert_eq!(w.exec("install", &["--preset","textures"],&trust),UNAVAILABLE,"{which}");
                assert!(w.paths().iter().all(|p|!p.contains("/parts/") || p.contains(".json ")),"{which}");
                assert_eq!(status_json(&w,&trust,false,1000)["source"],"cannot be said","{which}");
            }
        }
    }

    #[test]
    fn verified_set_extra_members_ignored_and_preserved_exactly() {
        for f in fixtures() {
            let w=fixture_world(&f);let trust=w.trust(&["/texture"],false);
            let mut set:Value=serde_json::from_slice(&f.set).unwrap();
            set["future"]=json!({"extra":[1,2,"opaque"]});
            set["parts"][0]["extra"]=json!({"unknown":true});
            let bytes=serde_json::to_vec_pretty(&set).unwrap();
            serve_set(&w,&bytes,f.list.clone());
            let report=status_json(&w,&trust,true,1000);
            assert_fixture_totals(&f,&report);
            assert_eq!(report["set_sha256"],hash(&bytes));
            assert_eq!(fs::read(w.state().join("set.json")).unwrap(),bytes);
            // The minimal set lacks what the game needs. Nothing is agreed to.
            let usable=report["usable"]==true;
            assert_eq!(usable,f.set.len()!=291);
            assert_eq!(w.exec("install",&["--preset","textures"],&trust),if usable {0} else {UNAVAILABLE});
            assert_eq!(fs::read(w.state().join("set.json")).unwrap(),bytes);
            assert_eq!(w.game.join("modern-ui/hd-store").exists(),usable);
            assert_eq!(w.store().wanted().len(),0);
        }
    }

    #[test]
    fn all_starters_complete_before_first_rest_request() {
        {
            let f=builder_fixture();
            let w=fixture_world(&f);let trust=w.trust(&["/texture"],false);
            let list=&f.list;
            // Force one starter resume; neither rest request nor the completion
            // of the second starter may race ahead of this exact transfer.
            *w.cut.lock().unwrap()=Some(list.files[0].name.clone());
            assert_eq!(w.exec("install",&["--preset","textures"],&trust),0);
            let actual:Vec<_>=w.paths().iter().filter(|p|p.contains("/parts/")&&!p.contains(".json "))
                .map(|p|p.split_whitespace().nth(1).unwrap().rsplit('/').next().unwrap().to_owned()).collect();
            let expected=vec![list.files[0].name.clone(),list.files[0].name.clone(),list.files[2].name.clone(),list.files[1].name.clone()];
            assert_eq!(actual,expected);
            for item in &list.files[..3] { assert!(w.store().part_present(&item.name).unwrap()); assert!(!w.state().join(&item.sha256).exists()); }
            let r=status_json(&w,&trust,false,0);
            assert_fixture_totals(&f,&r);assert_eq!(r["received"],f.starter+f.rest);assert_eq!(r["missing"],0);

            // A digest failure in a starter refuses installation before rest.
            let w=fixture_world(&f);let trust=w.trust(&["/texture"],false);
            let bad=&list.files[2];
            w.put(&format!("/v1/packs/{RELEASE}/parts/{}",bad.name),&vec![b'x';bad.bytes as usize]);
            assert_ne!(w.exec("install",&["--preset","textures"],&trust),0);
            assert!(w.paths().iter().all(|p|!p.contains(&list.files[1].name)));
        }
    }

    #[test]
    fn remaining_bytes_and_free_have_no_install_estimate_or_reserve() {
        for f in fixtures() {
            let w=fixture_world(&f);let trust=w.trust(&["/texture"],false);
            let (list,transfers)=(&f.list,&f.transfers);
            let missing=f.starter+f.rest-transfers[0].len() as u64-7;
            assert_fixture_totals(&f,&status_json(&w,&trust,true,1000));
            // One valid completed transfer and seven claimed partial bytes.
            let a=&list.files[0];let c=&list.files[2];
            fs::write(w.state().join(&a.sha256),&transfers[0]).unwrap();
            fs::write(w.state().join(format!("{}.part",c.sha256)),&transfers[2][..7]).unwrap();
            fs::write(w.state().join("partials"),format!("{}\n",c.sha256)).unwrap();
            let before=w.outside();
            let r=status_json(&w,&trust,false,50);
            assert_fixture_totals(&f,&r);
            assert_eq!(r["received"],transfers[0].len()+7);assert_eq!(r["free"],50);assert_eq!(r["missing"],missing-50);
            assert_eq!(status_json(&w,&trust,false,missing)["missing"],0);
            assert_eq!(status_json(&w,&trust,false,missing+1000)["missing"],0);
            assert_eq!(w.outside(),before);
        }
    }

    #[test]
    fn offline_status_revalidates_both_cached_inputs_and_view() {
        for f in fixtures() {
            for file in ["manifest.json","set.json"] {
                let w=fixture_world(&f);let trust=w.trust(&["/texture"],false);
                assert_fixture_totals(&f,&status_json(&w,&trust,true,1000));
                *w.offline.lock().unwrap()=true;
                let good=status_json(&w,&trust,true,1000);
                assert_fixture_totals(&f,&good);assert_eq!(good["cached"],true);
                // Still the same JSON, so that only the hash can tell.
                let mut raw=fs::read(w.state().join(file)).unwrap();assert_eq!(raw.pop(),Some(b'\n'));raw.push(b' ');
                fs::write(w.state().join(file),raw).unwrap();
                assert_eq!(status_json(&w,&trust,true,1000),json!({"source":"cannot be said"}));
                assert_ne!(w.exec("install",&["--preset","textures"],&trust),0);
                assert!(w.paths().iter().all(|p|!p.contains("/parts/")||p.contains(".json ")));
            }
            // A previously kept, authentic opaque set from T1a must not be accepted
            // under T1b merely because its hashes still match.
            let w=fixture_world(&f);let trust=w.trust(&["/texture"],false);
            let mut set:Value=serde_json::from_slice(&f.set).unwrap();
            set["schema"]=json!(3);let data=serde_json::to_vec(&set).unwrap();
            serve_set(&w,&data,f.list.clone());
            assert_eq!(status_json(&w,&trust,true,1000)["source"],"cannot be said");
            let replies=w.replies.lock().unwrap();
            fs::write(w.state().join("manifest.json"),&replies[&format!("/v1/packs/{RELEASE}/parts/manifest.json")]).unwrap();
            fs::write(w.state().join("set.json"),&replies[&format!("/v1/packs/{RELEASE}/parts/set.json")]).unwrap();
            drop(replies);
            *w.offline.lock().unwrap()=true;
            assert_eq!(status_json(&w,&trust,true,1000),json!({"source":"cannot be said","reason":"this build cannot read the set"}));
        }
    }

    #[test]
    fn raw_routes_resume_and_private_namespace() {
        let w = World::new(); let trust = w.trust(&["/texture"],false); let outside=w.outside();
        assert_eq!(w.exec("status", &["--refresh","--json"], &trust),0);
        assert_eq!(w.outside(),outside);
        let store=w.store(); let _lock=store.lock().unwrap().unwrap();
        let a=verified(&store,&trust,false,false).unwrap();
        let report: Value=serde_json::from_str(&report(&store,&a,true).unwrap()).unwrap();
        assert_eq!(report["bytes"],DATA.len()); assert_eq!(report["received"],0); assert_eq!(report["install_space"],"unknown");
        drop(_lock);
        *w.cut.lock().unwrap()=Some(PART.into());
        assert_eq!(w.exec("install", &["--preset","textures"],&trust),0);
        assert!(w.store().part_present(PART).unwrap());
        assert!(!w.state().join(hash(DATA)).exists());
        assert_eq!(w.outside(),outside);
        let paths=w.paths();
        for path in &paths { assert!(path.contains("/texture ") || path.contains(&format!("/{RELEASE}/session ")) || path.contains(&format!("/{RELEASE}/parts/{PART} ")) || path.contains("/parts/manifest.json ") || path.contains("/parts/set.json "), "{path}"); }
        assert!(w.requests.lock().unwrap().iter().any(|lines| lines.iter().any(|l| l.to_ascii_lowercase()=="range: bytes=7-")));
        // A complete transfer that is not laid out yet.
        fs::write(w.state().join(hash(DATA)),DATA).unwrap();
        fs::write(w.state().join("partials"),format!("{}\n",hash(DATA))).unwrap();
        assert_eq!(w.exec("cancel", &["--preset","textures"],&trust),0);
        assert!(w.state().join(hash(DATA)).exists()); assert_eq!(w.outside(),outside);
        assert_eq!(w.exec("remove", &["--preset","textures"],&trust),0);
        assert!(!w.state().join(hash(DATA)).exists()); assert_eq!(w.outside(),outside);
    }
    #[test]
    fn first_texture_run_has_no_shared_lock_or_probe_and_private_lock_is_exclusive() {
        let w=World::new(); let trust=w.trust(&["/texture"],false);
        // This is a new synthetic game folder, not a pre-existing movie state.
        fs::remove_dir_all(w.game.join("modern-ui/hd-media")).unwrap();
        assert_eq!(w.exec("status", &["--refresh"],&w.trust(&[],false)),0);
        assert!(!w.game.join("modern-ui/hd-media").exists());
        assert!(w.paths().is_empty());
        assert_eq!(w.exec("status", &["--refresh"],&trust),0);
        let shared=w.game.join("modern-ui/hd-media");
        assert_eq!(fs::read_dir(&shared).unwrap().map(|e|e.unwrap().file_name()).collect::<Vec<_>>(),vec!["textures"]);
        assert!(w.state().join("lock").exists());
        let outside=w.outside();
        assert_eq!(w.exec("install", &["--preset","textures"],&trust),0);
        assert_eq!(w.outside(),outside);
        assert_eq!(w.exec("cancel", &["--preset","textures"],&trust),0);
        assert_eq!(w.exec("remove", &["--preset","textures"],&trust),0);
        assert_eq!(w.outside(),outside);
        // The two locks are intentionally independent; neither namespace can
        // write the other's state, and two texture writers still serialize.
        let media=Store::for_component(&w.game,Component::Movies).unwrap();
        // Create the shared lock before taking the baseline. Windows opens
        // it with share_mode(0), so snapshot its bytes only while unlocked.
        drop(media.lock().unwrap().unwrap());
        let outside=w.outside();
        let media_lock=media.lock().unwrap().unwrap();
        assert_eq!(w.exec("install", &["--preset","textures"],&trust),0);
        assert!(media.lock().unwrap().is_none());
        let own_lock=w.store().lock().unwrap().unwrap();
        assert_eq!(w.exec("remove", &["--preset","textures"],&trust),BUSY);
        assert_eq!(w.exec("rollback", &[],&trust),BUSY);
        assert!(w.store().part_present(PART).unwrap());
        drop(own_lock); drop(media_lock);
        assert_eq!(w.outside(),outside);
    }

    #[cfg(unix)]
    #[test]
    fn linked_texture_lock_and_partial_are_refused() {
        use std::os::unix::fs::symlink;
        let w=World::new(); let trust=w.trust(&["/texture"],false);
        let outside=w._dir.path().join("outside"); fs::write(&outside,b"do not touch").unwrap();
        fs::create_dir(w.state()).unwrap(); symlink(&outside,w.state().join("lock")).unwrap();
        assert_ne!(w.exec("install", &["--preset","textures"],&trust),0);
        assert_eq!(fs::read(&outside).unwrap(),b"do not touch"); assert!(w.paths().is_empty());
        fs::remove_file(w.state().join("lock")).unwrap();
        // Simulate a replaced partial under an existing claim. Neither a link
        // to an external file nor a hardlinked partial may receive bytes.
        for hard in [false,true] {
            let part=w.state().join(format!("{}.part",hash(DATA)));
            fs::write(w.state().join("partials"),format!("{}\n",hash(DATA))).unwrap();
            if hard {fs::hard_link(&outside,&part).unwrap();} else {symlink(&outside,&part).unwrap();}
            assert_ne!(w.exec("install", &["--preset","textures"],&trust),0);
            assert_eq!(fs::read(&outside).unwrap(),b"do not touch");
            assert!(!w.state().join(hash(DATA)).exists());
            fs::remove_file(&part).unwrap();
        }
    }

    #[test]
    fn bad_metadata_mirror_is_not_used_for_parts_in_this_run() {
        let a=World::new(); let b=World::new();
        let mut doc=a.doc();
        doc["textures"]["sources"].as_array_mut().unwrap().push(json!({"base":format!("{}/v1/packs/{RELEASE}/",b.server),"access":"session"}));
        a.put("/texture",&sign(&doc,TEXTURE_PURPOSE));
        a.put(&format!("/v1/packs/{RELEASE}/parts/manifest.json"),b"wrong list");
        let trust=Trust::parse(&serde_json::to_vec(&json!({"format":1,"revision":1,"keys":[hex::encode(key().public_key())],"addresses":[],"texture_addresses":[format!("{}/texture",a.server)],"origins":[a.server,b.server]})).unwrap(),true).unwrap();
        assert_eq!(a.exec("install", &["--preset","textures"],&trust),0);
        assert!(a.paths().iter().any(|p|p.contains("/parts/manifest.json")));
        assert!(a.paths().iter().all(|p|!p.contains(PART)));
        assert!(b.paths().iter().any(|p|p.contains(PART)));
        assert!(a.store().part_present(PART).unwrap());
    }

    #[test]
    fn plain_mirror_uses_raw_routes_and_never_asks_for_session() {
        let w=World::new(); let trust=w.trust(&["/texture"],false);
        let mut doc=w.doc(); doc["textures"]["sources"][0]["access"]=Value::Null;
        w.put("/texture",&sign(&doc,TEXTURE_PURPOSE));
        *w.cut.lock().unwrap()=Some(PART.into());
        assert_eq!(w.exec("install", &["--preset","textures"],&trust),0);
        assert!(w.paths().iter().all(|p|!p.contains("/session")));
        assert!(w.paths().iter().any(|p|p.contains(&format!("/parts/{PART} "))));
        assert!(w.store().part_present(PART).unwrap());
    }

    #[test]
    fn set_download_uses_same_resume_before_parts() {
        let w=World::new(); let trust=w.trust(&["/texture"],false);
        *w.cut.lock().unwrap()=Some("set.json".into());
        assert_eq!(w.exec("install", &["--preset","textures"],&trust),0);
        assert_eq!(fs::read(w.state().join("set.json")).unwrap(), SET);
        let requests=w.requests.lock().unwrap();
        let resumed=requests.iter().position(|r| r[0].contains("/parts/set.json ") && r.iter().any(|l|l.to_ascii_lowercase()=="range: bytes=7-")).unwrap();
        let first=requests.iter().position(|r| r[0].contains(PART)).unwrap();
        assert!(resumed < first);
    }

    #[test]
    fn wrong_session_version_and_bad_list_rows_are_refused() {
        let w=World::new(); let trust=w.trust(&["/texture"],false);
        w.put(&format!("/v1/packs/{RELEASE}/session"),b"{\"version\":\"other\",\"token\":\"t\"}");
        assert_ne!(w.exec("install", &["--preset","textures"],&trust),0);
        assert!(w.paths().iter().all(|p| !p.contains("/parts/")));
        let path=format!("/v1/packs/{RELEASE}/parts/manifest.json");
        let good: Value=serde_json::from_slice(&w.replies.lock().unwrap()[&path]).unwrap();
        for (field, replacement) in [("name",json!("../other")),("name",json!("A".repeat(64))),("preset",json!("movies")),("bytes",json!(0)),("sha256",json!("abc"))] {
            let mut list=good.clone(); list["files"][0][field]=replacement;
            let bytes=serde_json::to_vec(&list).unwrap();
            let entry=Entry{release:RELEASE.into(),list_sha256:hash(&bytes),set_sha256:hash(SET),sources:vec![]};
            assert!(entry.list(&bytes).is_err(),"{field}");
        }
        for error in ["duplicate","missing","oversize"] {
            let mut list=good.clone(); let rows=list["files"].as_array_mut().unwrap();
            match error { "duplicate"=>rows.push(rows[0].clone()), "missing"=>{rows.pop();}, _=>rows[1]["bytes"]=json!(SET_LIMIT+1) }
            let bytes=serde_json::to_vec(&list).unwrap();
            let entry=Entry{release:RELEASE.into(),list_sha256:hash(&bytes),set_sha256:hash(SET),sources:vec![]};
            assert!(entry.list(&bytes).is_err(),"{error}");
        }
    }

    #[test]
    fn overloaded_signed_texture_service_keeps_the_agreement() {
        let w = World::new();
        let trust = w.trust(&["/texture"], false);
        let store = w.store();
        store.prepare().unwrap();
        store.want(&["textures"]).unwrap();
        let before = w.outside();
        *w.overloaded.lock().unwrap() = true;
        assert_eq!(w.exec("install", &[], &trust), crate::OVERLOADED);
        assert_eq!(w.store().wanted(), vec!["textures"]);
        assert_eq!(w.outside(), before);
        assert!(!w.paths().iter().any(|path| path.contains("/parts/")));
    }

    #[test]
    fn media_output_does_not_read_texture_catalogue() {
        let w=World::new(); let trust=w.trust(&["/texture"],false);
        let media=|| [Component::Movies,Component::Portraits,Component::Slides].into_iter().map(|component| {
            let mut store=Store::for_component(&w.game,component).unwrap();
            store.assume_free = Some(1_000_000_000);
            let origin=crate::catalogue::Origin::with(vec![],component,Some(w.trust(&["/texture"],false)));
            let args=Args{component,json:true, ..Args::default()};
            crate::status(&store,&origin,&args).unwrap()
        }).collect::<Vec<_>>();
        let before=media(); assert_eq!(w.exec("status", &["--refresh"],&trust),0); assert_eq!(before,media());
    }
    #[test]
    fn strict_and_domain_separated_catalogues() {
        let w=World::new(); let trust=w.trust(&["/texture"],true);
        assert!(open(&trust,&sign(&w.doc(),TEXTURE_PURPOSE)).is_ok());
        assert!(open(&trust,&sign(&w.doc(),catalogue::PURPOSE)).is_err());
        w.put("/media", &sign(&w.doc(),TEXTURE_PURPOSE));
        let origin=crate::catalogue::Origin::with(vec![],Component::Movies,Some(trust));
        let store=Store::for_component(&w.game,Component::Movies).unwrap();
        assert!(matches!(origin.ask(&store,TIMEOUT,false).unwrap(),crate::catalogue::Answer::Known(None)));
        let trust=w.trust(&["/texture"],false);
        let bad: Vec<(&str,Value)>=vec![
            ("/format",json!(2)),("/revision",json!(0)),("/extra",json!(1)),
            ("/textures/extra",json!(1)),("/textures/release",json!("bad-1")),("/textures/release",json!("textures-UPPER")),("/textures/release",json!(format!("textures-{}","a".repeat(60)))),
            ("/textures/list_sha256",json!("A".repeat(64))),("/textures/set_sha256",json!("abc")),("/textures/sources",json!([])),
            ("/textures/sources/0/base",json!("https://unapproved.invalid/textures-2026.12.24-1/")),
            ("/textures/sources/0/base",json!(format!("{}/wrong-release/",w.server))),("/textures/sources/0/access",json!("other")),("/textures/sources/0/extra",json!(1))];
        for (path,value) in bad {
            let mut doc=w.doc();
            let (parent,field)=path.rsplit_once('/').unwrap(); doc.pointer_mut(parent).unwrap().as_object_mut().unwrap().insert(field.into(),value);
            assert!(open(&trust,&sign(&doc,TEXTURE_PURPOSE)).is_err(),"{path}");
        }
        for path in ["/textures","/textures/sources/0/access"] {
            let mut doc=w.doc(); let (parent,field)=path.rsplit_once('/').unwrap(); doc.pointer_mut(parent).unwrap().as_object_mut().unwrap().remove(field);
            assert!(open(&trust,&sign(&doc,TEXTURE_PURPOSE)).is_err(),"{path}");
        }
        let mut null=w.doc(); null["textures"]=Value::Null;
        w.put("/texture",&sign(&null,TEXTURE_PURPOSE)); let store=w.store(); let _lock=store.lock().unwrap().unwrap();
        assert!(matches!(verified(&store,&trust,true,false).unwrap(),Answer::None));
    }
    #[test]
    fn no_unverified_bytes_or_numbers() {
        for wrong in ["list","set","row","part"] {
            let w=World::new(); let trust=w.trust(&["/texture"],false);
            match wrong {
                "list"=>w.put(&format!("/v1/packs/{RELEASE}/parts/manifest.json"),b"wrong list"),
                "set"=>w.put(&format!("/v1/packs/{RELEASE}/parts/set.json"),&vec![b'x';SET.len()]),
                "row"=>{
                    let path=format!("/v1/packs/{RELEASE}/parts/manifest.json");
                    let mut list: Value=serde_json::from_slice(&w.replies.lock().unwrap()[&path]).unwrap();
                    list["files"][1]["sha256"]=json!("0".repeat(64));
                    w.put(&path,&serde_json::to_vec(&list).unwrap());
                    w.put("/texture",&sign(&w.doc(),TEXTURE_PURPOSE));
                },
                _=>w.put(&format!("/v1/packs/{RELEASE}/parts/{PART}"),&vec![b'x';DATA.len()]),
            }
            assert_ne!(w.exec("install", &["--preset","textures"],&trust),0);
            assert!(!w.state().join(hash(DATA)).exists());
            if wrong != "part" {
                let a=verified(&w.store(),&trust,true,false).unwrap_or(Answer::Unknown);
                assert_eq!(serde_json::from_str::<Value>(&report(&w.store(),&a,true).unwrap()).unwrap(),json!({"source":"cannot be said"}));
                assert!(!w.paths().iter().any(|p|p.contains(PART)));
            }
        }
    }
    #[test]
    fn cache_expiry_conflict_and_no_addresses() {
        let w=World::new(); let trust=w.trust(&["/texture"],false);
        assert_eq!(w.exec("status", &["--refresh"],&trust),0);
        let store=w.store(); let _lock=store.lock().unwrap().unwrap();
        assert!(matches!(verified(&store,&trust,false,false).unwrap(),Answer::Known(Offer{cached:true,..})));
        *w.offline.lock().unwrap()=true;
        assert!(matches!(verified(&store,&trust,true,false).unwrap(),Answer::Known(Offer{cached:true,..})));
        fs::write(w.state().join("set.json"),b"bad").unwrap();
        assert!(verified(&store,&trust,false,false).is_err());
        assert!(verified(&store,&trust,true,false).is_err());
        *w.offline.lock().unwrap()=false;
        assert!(matches!(verified(&store,&trust,true,false).unwrap(),Answer::Known(_)));
        fs::write(w.state().join("manifest.json"),b"bad").unwrap();
        assert!(verified(&store,&trust,false,false).is_err());
        assert!(matches!(verified(&store,&trust,true,false).unwrap(),Answer::Known(_)));
        let list_path=format!("/v1/packs/{RELEASE}/parts/manifest.json");
        let list=w.replies.lock().unwrap()[&list_path].clone();
        w.put(&list_path,b"wrong list");
        assert!(matches!(verified(&store,&trust,true,false).unwrap(),Answer::Unknown));
        w.put(&list_path,&list);
        let mut doc=w.doc(); doc["expires"]=json!(1); doc["revision"]=json!(2);
        fs::write(w.state().join("catalogue"),sign(&doc,TEXTURE_PURPOSE)).unwrap();
        assert!(matches!(verified(&store,&trust,false,false).unwrap(),Answer::Unknown));
        // Both valid new addresses, one revision, different contents.
        doc["expires"]=json!(EXPIRES);doc["revision"]=json!(3);
        w.put("/texture",&sign(&doc,TEXTURE_PURPOSE)); doc["textures"]=Value::Null;
        w.put("/other",&sign(&doc,TEXTURE_PURPOSE));
        assert!(verified(&store,&w.trust(&["/texture","/other"],false),true,false).is_err());
        let n=w.paths().len();
        assert!(matches!(verified(&store,&w.trust(&[],false),true,false).unwrap(),Answer::None));
        assert_eq!(n,w.paths().len());
        assert!(matches!(verified(&store,&w.trust(&[],true),true,false).unwrap(),Answer::None));
        assert_eq!(n,w.paths().len());
        assert!(Args::parse(["status","--game","/tmp","--component","textures","--source","/tmp"].into_iter().map(str::to_owned)).is_err());
    }

    mod installs;
}
