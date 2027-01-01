//! WorldEd 00470110, 00470460 and 00470720. The game enumerates consecutive
//! MES keys, stopping at the first hole. Do not renumber other maps or jumps.
use super::*;
use encoding_rs::WINDOWS_1252;

pub(crate) const FILE: &str = crate::assets::MAP_REGISTRY;
const TOMBSTONE: &str = "*** Deleted Map ***";
const START: &str = "Type: START_MAP";

fn is_start(field: &str) -> bool {
    field.split_once(':').is_some_and(|(key, value)| {
        key.trim().eq_ignore_ascii_case("type") && value.trim().eq_ignore_ascii_case("start_map")
    })
}

// 004064E0 enumerates the MapList, including entries without map.prp
// (for example the initial "start" entry in a new module).
pub(crate) fn destinations(assets: &mut Assets) -> Result<Vec<(u32, String)>> {
    let mut list = vec![(u32::MAX, "<this map>".to_owned())];
    if assets.contains(FILE) {
        let table = assets.table(FILE)?;
        for id in 1..=200 {
            let Some(entry) = table.get(&(id + 4999)) else {
                break;
            };
            let name = entry.split(',').next().unwrap_or_default().trim();
            list.push((id as u32, name.to_owned()));
        }
        list[1..].sort_by_cached_key(|(_, name)| name.to_lowercase());
    }
    Ok(list)
}

pub fn start_map(assets: &mut Assets) -> Result<Option<String>> {
    if !assets.contains(FILE) {
        return Ok(None);
    }
    let table = mes(&assets.read(FILE)?);
    Ok(table.range(5000..5200).find_map(|(_, value)| {
        let mut parts = value.split(',');
        let name = parts.next()?.trim();
        parts.any(is_start).then(|| name.to_owned())
    }))
}

fn entries(text: &str) -> Result<BTreeMap<i32, std::ops::Range<usize>>> {
    let mut ranges = BTreeMap::new();
    let mut tail = text;
    while let Some((_, rest)) = tail.split_once('{') {
        let (key, rest) = rest.split_once('}').context("Truncated MapList key")?;
        tail = rest;
        let Ok(id) = key.trim().parse::<i32>() else {
            continue;
        };
        let (_, rest) = rest.split_once('{').context("Missing MapList value")?;
        let pos = text.len() - rest.len();
        let (value, rest) = rest.split_once('}').context("Truncated MapList value")?;
        tail = rest;
        if (5000..5200).contains(&id) {
            ensure!(
                ranges.insert(id, pos..pos + value.len()).is_none(),
                "Duplicate MapList key {id}"
            );
        }
    }
    Ok(ranges)
}

// 0040DF00 and 00470340. Leave a reusable record in the registry so
// that the map numbers stored in other maps keep their meaning.
pub(crate) fn delete(assets: &mut Assets, dir: &Path, info: &MapInfo) -> Result<()> {
    ensure!(
        valid_name(&info.name) && !dir.is_symlink() && !dir.parent().is_some_and(Path::is_symlink),
        "Invalid module path"
    );
    let rules = dir.join("rules");
    let file = dir.join(FILE);
    ensure!(
        !rules.is_symlink() && !file.is_symlink(),
        "Linked map registry"
    );
    let updated = if info.id > 0 {
        let bytes = if file.try_exists()? {
            fs::read(&file)?
        } else {
            assets.read(FILE)?
        };
        let mut text = WINDOWS_1252
            .decode_without_bom_handling(&bytes)
            .0
            .into_owned();
        let range = entries(&text)?
            .remove(&(info.id + 4999))
            .context("Map is no longer registered")?;
        ensure!(
            text[range.clone()]
                .split(',')
                .next()
                .unwrap_or_default()
                .trim()
                .to_lowercase()
                == info.name.to_lowercase(),
            "Map number has changed"
        );
        text.replace_range(range, &format!("{TOMBSTONE}, 0, 0"));
        let (encoded, _, errors) = WINDOWS_1252.encode(&text);
        ensure!(!errors, "MapList requires Windows-1252");
        fs::create_dir_all(&rules)?;
        Some(encoded.into_owned())
    } else {
        None
    };
    let maps = dir.join("maps");
    ensure!(!maps.is_symlink(), "Linked maps directory");
    fs::create_dir_all(&maps)?;
    let mut folder = None;
    for entry in fs::read_dir(&maps)? {
        let entry = entry?;
        if entry.file_name().to_string_lossy().to_lowercase() == info.name.to_lowercase() {
            ensure!(
                entry.file_type()?.is_dir() && folder.is_none(),
                "Ambiguous or linked map folder"
            );
            folder = Some(entry.path());
        }
    }
    let marker = maps.join(format!("{}.map.del", info.name.to_lowercase()));
    ensure!(!marker.is_symlink(), "Linked map marker");
    let existed = marker.try_exists()?;
    if existed {
        ensure!(marker.is_file(), "Invalid map marker");
    }
    // Move the loose directory out of the map list before committing the MES.
    let staging = tempfile::tempdir_in(dir)?;
    let old = staging.path().join("old");
    if let Some(path) = &folder {
        fs::rename(path, &old)?;
    }
    let result = (|| -> Result<()> {
        if !existed {
            write_file(marker.clone(), &[])?;
        }
        if let Some(data) = updated {
            write_file(file.clone(), &data)?;
            assets.index_registry(file);
        }
        Ok(())
    })();
    if let Err(e) = result {
        if !existed {
            let _ = fs::remove_file(&marker);
        }
        if let Some(path) = folder {
            if let Err(err) = fs::rename(&old, path) {
                let saved = staging.keep();
                bail!(
                    "Cannot restore map: {err}. Files retained in {}",
                    saved.display()
                );
            }
        }
        return Err(e);
    }
    assets.forget_map(&info.name);
    Ok(())
}

fn update(input: &[u8], name: &str, x: i32, y: i32, start: bool) -> Result<(i32, Vec<u8>)> {
    ensure!(
        valid_name(name) && !name.contains([',', '{', '}']) && name.trim() == name,
        "Invalid map name"
    );
    let mut text = WINDOWS_1252
        .decode_without_bom_handling(input)
        .0
        .into_owned();
    let ranges = entries(&text)?;
    let mut id = None;
    let mut deleted = None;
    let mut edits = Vec::new();
    let mut next = 5000;
    for (&key, range) in &ranges {
        ensure!(key == next, "Missing MapList entry {next}");
        next += 1;
        let mut parts = text[range.clone()].split(',');
        let entry = parts.next().unwrap_or_default().trim();
        if entry == TOMBSTONE {
            deleted.get_or_insert(key);
            continue;
        }
        let current = entry.to_lowercase() == name.to_lowercase();
        let mut fields: Vec<_> = parts.collect();
        let old_start = fields.iter().any(|f| is_start(f));
        if !(current || start && old_start) {
            continue;
        }
        if start {
            fields.retain(|f| !is_start(f));
        }
        if current {
            ensure!(id.replace(key).is_none(), "Duplicate map name");
            ensure!(fields.len() >= 2, "Missing map coordinates");
            let mut value = format!("{name}, {x}, {y}");
            if start {
                value.push_str(", Type: START_MAP");
            }
            for field in &fields[2..] {
                value.push(',');
                value.push_str(field);
            }
            edits.push((range.clone(), value));
        } else {
            edits.push((range.clone(), format!("{entry},{}", fields.join(","))));
        }
    }
    let key = id.or(deleted).unwrap_or(next);
    ensure!(key < 5200, "MapList is full");
    if id.is_none() {
        let mut value = format!("{name}, {x}, {y}");
        if start {
            value.push_str(", ");
            value.push_str(START);
        }
        if let Some(range) = ranges.get(&key) {
            edits.push((range.clone(), value));
        } else {
            if !text.is_empty() && !text.ends_with('\n') {
                text.push_str("\r\n");
            }
            text.push_str(&format!("{{{key}}}{{{value}}}\r\n"));
        }
    }
    edits.sort_by_key(|(range, _)| range.start);
    for (range, value) in edits.into_iter().rev() {
        text.replace_range(range, &value);
    }
    let (bytes, _, errors) = WINDOWS_1252.encode(&text);
    ensure!(!errors, "MapList requires Windows-1252");
    Ok((key - 4999, bytes.into_owned()))
}

impl Map {
    pub fn save_registered(
        &mut self,
        assets: &mut Assets,
        dir: &Path,
        name: Option<&str>,
    ) -> Result<()> {
        ensure!(!dir.is_symlink(), "Linked module directory");
        let target = name.unwrap_or(&self.info.name);
        let registration = if name.is_some() || self.info.id == 0 || self.moved {
            let rules = dir.join("rules");
            let path = dir.join(FILE);
            ensure!(
                !rules.is_symlink() && !path.is_symlink(),
                "Linked map registry"
            );
            let input = if path.try_exists()? {
                fs::read(&path)?
            } else if assets.contains(FILE) {
                assets.read(FILE)?
            } else {
                Vec::new()
            };
            let (id, output) = update(&input, target, self.info.x, self.info.y, self.set_as_start)?;
            fs::create_dir_all(&rules)?;
            Some((id, path, output))
        } else {
            None
        };
        self.resolve_ground_parents(assets)?;
        if let Some(name) = name {
            self.save_as(assets, dir, name)?;
        } else {
            self.save(dir)?;
            assets.index_map(dir, &self.info.name)?;
        }
        if let Some((id, path, output)) = registration {
            // If the second file cannot be committed, keep the document dirty so
            // the next Save retries registration without recreating the map.
            self.moved = true;
            write_file(path.clone(), &output).context("Map saved, registration failed")?;
            assets.index_registry(path);
            self.info.id = id;
            self.moved = false;
            self.set_as_start = false;
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn move_start_preserves_other_metadata_and_reuses_deleted_id() -> Result<()> {
        let bytes=b"// keep\r\n{5000}{First, 3, 5, Type: START_MAP, WorldMap: 4, Area: 2}\r\n{5001}{*** Deleted Map ***, 0, 0}\r\n{5002}{Shop, 3, 4, Type: SHOPPING_MAP}\r\n";
        let (id, out) = update(bytes, "Port", 9, 3, true)?;
        assert_eq!(id, 2);
        let table = mes(&out);
        assert!(out.starts_with(b"// keep\r\n"));
        assert_eq!(table[&5000], "First, 3, 5, WorldMap: 4, Area: 2");
        assert_eq!(table[&5001], "Port, 9, 3, Type: START_MAP");
        assert_eq!(table[&5002], mes(bytes)[&5002]);
        assert_eq!(update(&out, "Port", 9, 3, true)?.1, out);
        assert!(update(b"{5001}{gap, 1, 2}", "test", 1, 2, false).is_err());
        assert!(update(bytes, "x,y", 1, 2, false).is_err());
        assert!(update(bytes, "{x}", 1, 2, false).is_err());
        Ok(())
    }
    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_registry() -> Result<()> {
        let root = std::env::var("WORLDED_GAME")?;
        let module = std::env::var("WORLDED_MODULE")?;
        let mut assets = Assets::open(Path::new(&root), &module)?;
        let bytes = assets.read(FILE)?;
        let before = mes(&bytes);
        let old = start_map(&mut assets)?.context("missing module start")?;
        let (id, out) = update(&bytes, "WorldEd registry test", 37, 17, true)?;
        let after = mes(&out);
        let mut starts = 0;
        for (&key, entry) in after.range(5000..5200) {
            if entry.split(',').any(is_start) {
                starts += 1;
                assert_eq!(key, id + 4999);
            }
            if key != id + 4999 && !entry.starts_with(&format!("{old},")) {
                assert_eq!(&before[&key], entry);
            }
        }
        assert_eq!(starts, 1);
        for map in maps(&mut assets)? {
            if map.id != 0 {
                let (same, _) = update(&bytes, &map.name, map.x, map.y, false)?;
                assert_eq!(map.id, same);
            }
        }
        Ok(())
    }

    #[test]
    fn register_reopen_and_move_start() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-registry-{}", std::process::id()));
        fs::create_dir(&root)?;
        let dir = root.join("modules/demo");
        let mut assets = Assets::open(&root, "demo")?;
        let mut draft = Map::new(
            MapInfo {
                id: 0,
                name: "untitled".into(),
                x: 43,
                y: 42,
            },
            128,
            128,
            0,
        )?;
        draft.set_start(7, 11)?;
        draft.save_registered(&mut assets, &dir, Some("Rivière"))?;
        assert_eq!(draft.info.id, 1);
        assert_eq!(start_map(&mut assets)?.as_deref(), Some("Rivière"));
        draft.save_registered(&mut assets, &dir, Some("Second"))?;
        assert_eq!(draft.info.id, 2);
        assert_eq!(start_map(&mut assets)?.as_deref(), Some("Rivière"));
        draft.set_start(18, 73)?;
        draft.save_registered(&mut assets, &dir, None)?;
        let mut reopened = Assets::open(&root, "demo")?;
        let list = maps(&mut reopened)?;
        assert_eq!(list.len(), 2);
        assert_eq!(list[0].name, "Rivière");
        assert_eq!((list[1].id, list[1].x, list[1].y), (2, 18, 73));
        assert_eq!(start_map(&mut reopened)?.as_deref(), Some("Second"));
        assert!(!Map::open(&mut reopened, list[1].clone())?.dirty());
        fs::remove_dir_all(root)?;
        Ok(())
    }
}
