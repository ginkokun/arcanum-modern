//! The HD set that the game opens at its start: the check of its index, and
//! the switch to it. The game's side is hd_set.c and hd_store.c.
use crate::manifest::digest;
use crate::part::{image_rows, path, Described, Node, MANIFEST};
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

/// Makes the next start of the game open this set. The one that was active is
/// kept beside it for `rollback`.
pub fn activate(store: &Store, sha: &str, set: &[u8]) -> Result<()> {
    check(set)?;
    starters_present(store, set)?;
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
