//! The HD set that the game opens at its start: the check of its index, and
//! the switch to it. The game's side is hd_set.c and hd_store.c.
use crate::manifest::digest;
use crate::part::{self, image_rows, path, Described, Node, MANIFEST};
use crate::store::Store;
use anyhow::{ensure, Context, Result};
use std::collections::BTreeSet;

/// HD_SET_READER_LEVEL of the game this helper is shipped with.
const READER_LEVEL: u64 = 1;

/// The rules of hd_set_parse, and some limits below its own (depth, size of a
/// real number), so that the pointer never names a set that the
/// game refuses.
fn readable(set: &[u8]) -> Result<()> {
    let doc: Node = serde_json::from_slice(set)?;
    ensure!(doc.get("schema").size(1, 1).is_some(), "schema");
    let level = |name| doc.get("engine").get(name).size(1, i64::MAX as u64).context("engine");
    let (min, below) = (level("min")?, level("below")?);
    ensure!(min < below, "engine");
    ensure!((min..below).contains(&READER_LEVEL), "it is for another version of the game");

    let (parts, arts) = (doc.get("parts").list(), doc.get("arts").list());
    ensure!(!parts.is_empty() && !arts.is_empty(), "no parts or no resources");
    let mut unnamed = BTreeSet::new();
    let mut last = "";
    for part in parts {
        let id = part.get("id").text();
        let sound = digest(id) && part.get("manifest_bytes").size(1, MANIFEST).is_some();
        ensure!(sound && matches!(part.get("starter"), Node::Flag(_)) && last < id, "part {id:?}");
        unnamed.insert(id);
        last = id;
    }
    let ids = unnamed.clone();
    let mut last = "";
    for art in arts {
        let (name, part) = (art.get("path").text(), art.get("part").text());
        let sound = path(name, "art/", ".art", "_-.") && digest(art.get("source_sha256").text());
        ensure!(sound && last < name && ids.contains(part), "resource {name:?}");
        unnamed.remove(part);
        last = name;
    }
    ensure!(unnamed.is_empty(), "a part without a resource");
    Ok(())
}

/// The parts of a verified set that both the game and this helper can use.
pub fn check(set: &[u8]) -> Result<Vec<Described>> {
    readable(set)?;
    Described::all(set)
}

fn starters(set: &[u8]) -> Result<Vec<String>> {
    let doc: Node = serde_json::from_slice(set)?;
    let starters = doc.get("parts").list().iter().filter(|p| matches!(p.get("starter"), Node::Flag(true)));
    Ok(starters.map(|p| p.get("id").text().to_owned()).collect())
}

/// The game could show all of this set, or older pack, now.
pub fn complete(store: &Store, sha: &str) -> Result<bool> {
    if let Some(manifest) = store.older_pack(sha)? {
        return Ok(manifest.len() as u64 <= MANIFEST && image_rows(&manifest).is_ok());
    }
    let Some(set) = store.set_read(sha)? else { return Ok(false) };
    for part in check(&set)? {
        if !store.part_present(&part.id)? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn starters_present(store: &Store, set: &[u8]) -> Result<()> {
    for id in starters(set)? {
        ensure!(store.part_present(&id)?, "part {id} of the beginning is missing");
    }
    Ok(())
}

/// What the game may open of these sets. An older pack has no parts. A set that
/// cannot be read now is an error: its parts may be needed.
fn needed(store: &Store, sets: &[String]) -> Result<BTreeSet<String>> {
    let mut needed: BTreeSet<_> = sets.iter().cloned().collect();
    for sha in sets {
        if store.older_pack(sha)?.is_some() {
            continue;
        }
        if let Some(set) = store.set_read(sha)? {
            let doc: Node = serde_json::from_slice(&set)?;
            needed.extend(doc.get("parts").list().iter().map(|p| p.get("id").text().to_owned()));
        }
    }
    Ok(needed)
}

/// Deletes the parts and sets of ours that these sets do not need. What is in
/// use stays recorded for the next time.
fn delete_others(store: &Store, sets: &[String]) -> Result<u64> {
    let (needed, mut owned) = (needed(store, sets)?, store.owned()?);
    let (mut freed, mut trouble) = (0, None);
    for name in owned.clone().difference(&needed) {
        let gone = store.set_take_away(name)
            .and_then(|size| Ok(size + store.part_take_away(name)?))
            .and_then(|size| store.unmark(name).map(|()| size));
        match gone {
            Ok(size) => {
                freed += size;
                owned.remove(name);
            }
            Err(e) => {
                store.log(format!("not deleted: {name}: {e:#}"));
                trouble.get_or_insert(e);
            }
        }
    }
    if owned != store.owned()? {
        store.record_owned(&owned)?;
    }
    trouble.map_or(Ok(freed), Err)
}

/// About the bytes that `remove` would free now. Changes nothing.
pub fn removable(store: &Store) -> Result<u64> {
    let (mut sets, owned) = (store.pointer()?, store.owned()?);
    if sets.first().is_some_and(|active| owned.contains(active)) {
        sets.clear();
    }
    sets.retain(|sha| !owned.contains(sha));
    let needed = needed(store, &sets)?;
    Ok(store.received_bytes() + owned.difference(&needed).map(|name| store.bytes_in_store(name)).sum::<u64>())
}

/// After an update. The set before this one stays for `rollback`.
pub fn tidy(store: &Store) -> Result<()> {
    delete_others(store, &store.pointer()?).map(drop)
}

/// On a full disk neither the note nor the files that test the drive can be
/// written. Until they can, first what was received goes, then parts are deleted
/// where they are.
fn delete_until_there_is_room(store: &Store, sets: &[String], mut trouble: anyhow::Error) -> Result<u64> {
    let (needed, owned) = (needed(store, sets)?, store.owned()?);
    let mut freed = 0;
    for name in std::iter::once(None).chain(owned.difference(&needed).map(Some)) {
        if crate::exit_code(&trouble) != crate::NO_SPACE {
            return Err(trouble);
        }
        match name {
            None => {
                store.make_room()?;
                match store.texture_cancel(true) {
                    Ok(size) => freed += size,
                    Err(e) => store.log(format!("removal: {e:#}")),
                }
            }
            Some(name) => match store.part_delete_in_place(name) {
                Ok(size) => freed += size,
                // Another one may do.
                Err(e) => store.log(format!("not deleted: {name}: {e:#}")),
            },
        }
        match store.set_removing(true).and_then(|()| store.check_drive()) {
            Ok(()) => return Ok(freed),
            Err(e) => trouble = e,
        }
    }
    Err(trouble)
}

/// Back to the original graphics. An interrupted removal goes on at the next
/// start. Returns the bytes freed.
pub fn remove(store: &Store) -> Result<u64> {
    let owned = match store.owned() {
        Ok(owned) => owned,
        Err(e) => {
            // The original graphics at least. What is ours is not known.
            store.end_agreement()?;
            store.pointer_clear()?;
            return Err(e.context("HD is off, but its files stay"));
        }
    };
    if owned.is_empty() {
        let freed = store.texture_cancel(true)?;
        if store.removing()? {
            store.store_tidy()?;
        }
        store.set_removing(false)?;
        return Ok(freed);
    }
    // First what needs no space. No later start may go forward by itself.
    store.end_agreement()?;
    let noted = store.set_removing(true);
    let mut sets = store.pointer()?;
    match sets.first() {
        Some(active) if owned.contains(active) => {
            store.pointer_clear()?;
            sets.clear();
        }
        _ => {}
    }
    // Somebody else's set stays the active one.
    let before = sets.len();
    sets.retain(|sha| !owned.contains(sha));
    let mut freed = 0;
    if let Err(e) = noted.and_then(|()| store.check_drive()) {
        freed += delete_until_there_is_room(store, &sets, e)?;
    }
    freed += store.texture_cancel(true)?;
    if sets.len() < before {
        store.pointer_write(&sets)?;
    }
    freed += delete_others(store, &sets)?;
    store.store_tidy()?;
    store.set_removing(false)?;
    Ok(freed)
}

/// What is ours and has to come again: parts that the game could not read and
/// that are not whole, and of the active set its index and the parts of the
/// beginning, without which it was never active. A false alarm ends here.
/// Without an agreement only the active set counts.
pub fn damaged(store: &Store, active_only: bool) -> Result<BTreeSet<String>> {
    let owned = store.owned()?;
    if owned.is_empty() {
        return Ok(owned);
    }
    let mut damaged = store.marked()?;
    damaged.retain(|id| owned.contains(id));
    // Left by a removal on a full disk.
    for id in &owned {
        if store.part_cut(id)? {
            damaged.insert(id.clone());
        }
    }
    for id in damaged.clone() {
        if part::whole(store, &id) {
            store.log(format!("part {id} is whole"));
            store.unmark(&id)?;
            damaged.remove(&id);
        }
    }
    let active = store.pointer()?.into_iter().next();
    if active_only && !damaged.is_empty() {
        // One that only the set before needs may never be offered again.
        if let Ok(needed) = needed(store, active.as_slice()) {
            damaged.retain(|id| needed.contains(id));
        }
    }
    if let Some(active) = active.filter(|sha| owned.contains(sha)) {
        match store.set_read(&active) {
            Ok(Some(set)) => {
                for id in starters(&set)? {
                    if owned.contains(&id) && !store.part_present(&id)? {
                        damaged.insert(id);
                    }
                }
            }
            _ => drop(damaged.insert(active)),
        }
    }
    Ok(damaged)
}

/// Makes the next start of the game open this set. The one that was active is
/// kept beside it for `rollback`.
pub fn activate(store: &Store, sha: &str, set: &[u8]) -> Result<()> {
    check(set)?;
    starters_present(store, set)?;
    if let Err(e) = store.set_read(sha) {
        ensure!(store.owned()?.contains(sha), e);
        store.log(format!("{e:#}"));
        store.set_take_away(sha)?;
    }
    store.set_publish(sha, set)?;
    let pointer = store.pointer()?;
    let mut names = vec![sha.to_owned()];
    match pointer.first() {
        Some(active) if active == sha => return Ok(()),
        // A set with holes does not push out a complete one.
        _ => {
            let whole = |s: &&String| *s != sha && complete(store, s).unwrap_or(false);
            names.extend(pointer.iter().find(whole).or(pointer.first()).cloned());
        }
    }
    store.pointer_write(&names)?;
    store.log(format!("active set {sha}"));
    Ok(())
}

/// Swaps the two sets of the pointer. Uses nothing but the disk.
pub fn rollback(store: &Store) -> Result<String> {
    let mut names = store.pointer()?;
    ensure!(names.len() == 2, "there is no earlier HD set");
    names.reverse();
    if store.older_pack(&names[0])?.is_some() {
        ensure!(complete(store, &names[0])?, "the earlier HD pack is damaged");
    } else {
        let set = store.set_read(&names[0])?.context("the earlier HD set is gone")?;
        check(&set).context("the earlier HD set")?;
        starters_present(store, &set)?;
    }
    // Fails before the agreement is given up.
    store.check_drive()?;
    // Before the switch, so that no later start goes forward by itself.
    store.want(&[])?;
    store.pointer_write(&names)?;
    store.log(format!("rollback to set {}", names[0]));
    Ok(names.remove(0))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::Value;

    #[test]
    fn the_same_sets_as_in_the_game() {
        let shared: Value = serde_json::from_str(include_str!("../testdata/sets.json")).unwrap();
        let base = shared["base"].as_str().unwrap();
        assert!(readable(base.as_bytes()).is_ok());
        let cases = shared["cases"].as_array().unwrap();
        assert!(cases.len() > 60);
        for case in cases {
            let (old, new) = (case["old"].as_str().unwrap(), case["new"].as_str().unwrap());
            assert!(base.contains(old), "{}", case["name"]);
            let result = readable(base.replacen(old, new, 1).as_bytes());
            let expected = case.get("helper").unwrap_or(&case["game"]);
            assert_eq!(result.is_ok(), expected.as_bool().unwrap(), "{}: {result:?}", case["name"]);
            assert!(case["game"] == true || result.is_err());
        }
    }

    #[test]
    fn the_reader_level_is_the_games() {
        let header = include_str!("../../../source/first_party/tig/src/hd_set.h");
        let level = header.lines().find_map(|l| l.strip_prefix("#define HD_SET_READER_LEVEL ")).unwrap();
        assert_eq!(level.trim().parse::<u64>().unwrap(), READER_LEVEL);
    }
}
