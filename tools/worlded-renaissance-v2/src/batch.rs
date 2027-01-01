//! WorldEd's module-wide tools operate on explicit sector files. Never
//! materialize procedural terrain or modify the original DAT archives.
use super::instances::{layout, Record};
use super::*;
#[path = "damage.rs"]
mod damage;
#[path = "purge.rs"]
mod purge;
pub use purge::remove_invalid;

// These commands only edit the open map. The original shows the
// result immediately, with one counter per category for Align Inventory.
pub(crate) fn inventory_report(
    map: &mut Map,
    assets: &mut Assets,
    id: u32,
    reference: &[u8],
) -> Result<(String, String)> {
    ensure!(
        reference.len() > 0x17890e,
        "Missing WorldEd inventory messages"
    );
    let (offset, counts) = match id {
        40133 => (0x178854, map.align_inventory(assets)?.to_vec()),
        40172 => (0x1788c4, vec![map.respawn_inventory(assets)?]),
        40167 => {
            map.relevel(assets)?;
            (0x1788fc, vec![])
        }
        _ => bail!("invalid inventory command"),
    };
    let text = |at: usize| {
        let bytes = reference[at..].split(|b| *b == 0).next().unwrap();
        encoding_rs::WINDOWS_1252.decode(bytes).0.into_owned()
    };
    let message = counts
        .iter()
        .fold(text(offset), |s, n| s.replacen("%d", &n.to_string(), 1));
    Ok((text(0x17884c), message))
}

/// The UI handles the original save prompt and operation confirmation.
/// Return number of changed records, duplicate pairs or missing art entries.
/// The destination is the module directory for edits or the game's working
/// directory for the original badart.log diagnostic.
pub fn run(map: &mut Map, assets: &mut Assets, destination: &Path, cmd: u32) -> Result<usize> {
    if (40203..=40206).contains(&cmd) {
        return wandering(map, assets, cmd);
    }
    ensure!(
        matches!(cmd, 40182 | 40191 | 40192 | 40195 | 40196 | 40202),
        "unsupported batch command"
    );
    ensure!(!map.dirty(), "save the current map first");
    let list = maps(assets)?;
    if cmd == 40195 {
        return Ok(duplicates(assets, &list));
    }
    let mut batch = Batch::default();
    let mut writes = Vec::new();
    for info in list {
        let prefix = format!("maps/{}/", info.name);
        let files = assets.list(&prefix);
        if cmd == 40196 {
            batch.check_mobiles(assets, &info.name, &files)?;
        }
        for path in files {
            let Some(name) = path.rsplit('/').next().and_then(|s| s.strip_suffix(".sec")) else {
                continue;
            };
            let Ok(id) = name.parse::<u64>() else {
                continue;
            };
            ensure!(
                path == format!("maps/{}/{id}.sec", info.name.to_lowercase()),
                "ambiguous sector path {path}"
            );
            let sx = (id & 0x03ffffff) as i32;
            let sy = (id >> 26) as i32;
            ensure!(
                sx <= i32::MAX / SIDE && (id >> 26) <= (i32::MAX / SIDE) as u64,
                "invalid sector coordinates"
            );
            let mut s = Sector::decode(assets.read(&path)?, sx, sy, assets, &mut batch.protos)
                .with_context(|| path.clone())?;
            s.order_loaded_statics();
            if batch
                .sector(assets, &info.name, &mut s, cmd)
                .with_context(|| path.clone())?
            {
                // Verify the rewritten trailer, record count and field masks
                // before committing the first file in a module-wide edit.
                let verified = Sector::decode(s.bytes, sx, sy, assets, &mut batch.protos)
                    .with_context(|| path.clone())?;
                writes.push((info.name.clone(), id, verified.bytes));
            }
        }
    }
    if cmd == 40196 {
        fs::create_dir_all(destination)?;
        write_file(destination.join("badart.log"), batch.log.as_bytes())?;
    }
    // A parse error above leaves every map untouched. Each file is replaced
    // atomically and reindexed even if a later file cannot be saved.
    let mut changed = HashSet::new();
    let result = (|| -> Result<()> {
        for (name, id, data) in writes {
            let target = Map::destination(destination, &name)?;
            fs::create_dir_all(&target)?;
            let path = target.join(format!("{id}.sec"));
            write_file(path.clone(), &data)?;
            if name.eq_ignore_ascii_case(&map.info.name) {
                map.saved_files.insert(id, path);
                map.sectors.remove(&id);
                map.cached.retain(|&key| key != id);
            }
            changed.insert(name);
        }
        Ok(())
    })();
    for name in changed {
        assets.index_map(destination, &name)?;
    }
    result?;
    Ok(batch.count)
}

fn mobile_files<'a>(a: &'a Assets, files: &'a [String]) -> impl Iterator<Item = &'a str> {
    files.iter().filter_map(move |path| {
        let stem = path.strip_suffix(".mob")?;
        (!a.contains(&format!("{stem}.del"))).then_some(path.as_str())
    })
}

// 004154e0: compare each instance GUID to the remaining maps, so three
// copies in three different maps produce three matches.
fn duplicates(a: &Assets, list: &[MapInfo]) -> usize {
    let mut seen = HashMap::<String, usize>::new();
    let mut count = 0;
    for info in list {
        let prefix = format!("maps/{}/", info.name);
        for path in mobile_files(a, &a.list(&prefix)) {
            let name = path.rsplit('/').next().unwrap();
            if name.starts_with("g_") && name.len() == 42 {
                let previous = seen.entry(name.to_owned()).or_default();
                count += *previous;
                *previous += 1;
            }
        }
    }
    count
}

fn npc_bytes(map: &Map, a: &mut Assets, name: &str) -> Result<Vec<u8>> {
    ensure!(
        valid_name(name) && name.ends_with(".mob"),
        "invalid mobile name"
    );
    if let Some(bytes) = map.new_mobiles.get(name) {
        return Ok(bytes.clone());
    }
    a.read(&format!("maps/{}/{name}", map.info.name))
}

// 00416be0: only NPCs loaded for the current map. Stage changes so an
// invalid mobile cannot leave a partial edit in the document.
fn wandering(map: &mut Map, a: &mut Assets, cmd: u32) -> Result<usize> {
    let flag = if cmd <= 40204 { 0x1000 } else { 0x2000 };
    let enable = cmd % 2 == 1;
    let mut pending = Vec::new();
    let mut defaults = HashMap::new();
    for m in map.mobile.values().flatten().filter(|m| m.obj.kind == 16) {
        let key = m.obj.proto;
        let base = match defaults.get(&key) {
            Some(&v) => v,
            None => {
                let v = instances::Instance::prototype(a, key)?.get(280) as u32;
                defaults.insert(key, v);
                v
            }
        };
        let bytes = npc_bytes(map, a, &m.name)?;
        let mut record = Record::parse(&bytes)?;
        ensure!(record.kind == 16 && !record.proto, "invalid NPC record");
        let old = if let Some(value) = record.values.get(&280) {
            word(&mut value.as_slice())?
        } else {
            base
        };
        let new = if enable { old | flag } else { old & !flag };
        if new != old {
            record.set(280, new.to_le_bytes().to_vec())?;
            pending.push((m.name.clone(), record.encode()));
        }
    }
    let count = pending.len();
    map.new_mobiles.extend(pending);
    Ok(count)
}

#[derive(Default)]
struct Batch {
    protos: Prototypes,
    defaults: HashMap<u32, Record>,
    art: HashMap<u32, Option<String>>,
    count: usize,
    log: String,
}

impl Batch {
    // 00415710 / 00415870. Inventory objects have no independent map
    // position. The parent handle at OBJ_F_ITEM_PARENT identifies it.
    fn check_mobiles(&mut self, a: &mut Assets, name: &str, files: &[String]) -> Result<()> {
        let mut positions = HashMap::new();
        let mut items = Vec::new();
        for path in files {
            let Some(stem) = path.strip_suffix(".mob") else {
                continue;
            };
            if a.contains(&format!("{stem}.del")) {
                continue;
            }
            let b = a.read(path)?;
            let record = Record::parse(&b).with_context(|| path.to_owned())?;
            ensure!(!record.proto, "expected mobile at {path}");
            let proto = word(&mut &record.header[12..])?;
            let mut obj = self.protos.load(a, proto);
            obj.kind = record.kind;
            for (&field, value) in record.values.range(..=36) {
                read_common(&mut value.as_slice(), field - 1, &mut obj)?;
            }
            if obj.flags & 0x1000 != 0 {
                let owner = record
                    .values
                    .get(&88)
                    .and_then(|v| v.get(1..25))
                    .map(<[u8; 24]>::try_from)
                    .transpose()?;
                items.push((obj, owner));
            } else {
                let id: [u8; 24] = record.header[28..52].try_into()?;
                positions.insert(id, (obj.x, obj.y));
                self.check_art(a, name, obj, false);
            }
        }
        for (mut obj, owner) in items {
            if let Some(&pos) = owner.and_then(|id| positions.get(&id)) {
                (obj.x, obj.y) = pos;
            }
            self.check_art(a, name, obj, true);
        }
        Ok(())
    }

    fn check_art(&mut self, a: &mut Assets, name: &str, obj: Object, parent: bool) {
        use std::fmt::Write as _;
        let id = obj.art;
        let problem = self
            .art
            .entry(id)
            .or_insert_with(|| match a.sprite_path(id) {
                Ok(path) if a.contains(&path) => None,
                Ok(path) => Some(format!("Error: art file {path} does not exist ({id:08x})")),
                Err(_) => Some(format!("Error getting file name for art id {id:08x}")),
            });
        if let Some(message) = problem {
            self.count += 1;
            let label = if parent { "parent " } else { "" };
            let _ = write!(
                self.log,
                "{message}\r\n{label}object is of type {}, located at ({}, {}) in {name}\r\n",
                obj.kind, obj.x, obj.y
            );
        }
    }

    fn sector(&mut self, a: &mut Assets, name: &str, s: &mut Sector, cmd: u32) -> Result<bool> {
        if cmd == 40182 {
            // 00414670 clears sector + 0x4648, not the point light array.
            let mut props = s.properties(false);
            if props.light != 0 {
                props.light = 0;
                s.set_properties(props)?;
                self.count += 1;
            }
            return Ok(s.dirty);
        }
        let base = s.bytes.len() - 4 - s.object_bytes;
        for (index, r) in s.records.iter().enumerate().rev() {
            let obj = s.objects[index];
            if cmd == 40196 {
                self.check_art(a, name, obj, false);
                continue;
            }
            if cmd == 40192 {
                if obj.kind != 1 {
                    continue;
                }
            } else if obj.kind != 3 || obj.light_art == u32::MAX || obj.light_flags & 2 != 0 {
                continue;
            }
            let at = base + r.start..base + r.end;
            let mut record = Record::parse(&s.bytes[at.clone()])?;
            self.adjust(a, &mut record, obj, cmd)?;
            let data = record.encode();
            if s.bytes[at.clone()] != data {
                self.count += 1;
                s.bytes.splice(at, data);
                s.dirty = true;
            }
        }
        Ok(s.dirty)
    }

    fn defaults(&mut self, a: &mut Assets, id: u32) -> Result<&Record> {
        if let std::collections::hash_map::Entry::Vacant(slot) = self.defaults.entry(id) {
            let path = self
                .protos
                .files
                .get(&id)
                .context("missing batch prototype")?;
            slot.insert(Record::parse(&a.read(path)?)?);
        }
        Ok(&self.defaults[&id])
    }

    fn adjust(&mut self, a: &mut Assets, record: &mut Record, obj: Object, cmd: u32) -> Result<()> {
        let key = (obj.art >> 19 & 511) + (obj.art >> 6 & 31) * 1000;
        match cmd {
            40191 => {
                if let Some(id) = description(key) {
                    if obj.description != id {
                        record.set(23, id.to_le_bytes().to_vec())?;
                    }
                }
            }
            40202 if reset_light(key) => {
                let defaults = self.defaults(a, obj.proto)?;
                for (field, mask) in [(33, u32::MAX), (69, 0x1c0)] {
                    let value = record
                        .values
                        .get(&field)
                        .or_else(|| defaults.values.get(&field))
                        .context("missing scenery field")?;
                    let flags = word(&mut value.as_slice())?;
                    if flags & mask != 0 {
                        record.set(field, (flags & !mask).to_le_bytes().to_vec())?;
                    }
                }
            }
            40192 => {
                ensure!(obj.art >> 28 == 3, "invalid portal art");
                let key = (obj.art >> 19 & 511) as i32 + if obj.art & 1024 == 0 { 1001 } else { 0 };
                let id = a
                    .table("art/portal/portal.mes")?
                    .get(&key)
                    .and_then(|s| s.split_whitespace().nth(1))
                    .context("missing portal entry")?
                    .parse::<u32>()?;
                let defaults = self.defaults(a, id)?;
                ensure!(
                    defaults.kind == 1 && defaults.proto,
                    "invalid portal prototype"
                );
                let flags = defaults.values.get(&46).context("missing portal flags")?;
                reset_portal(record, id, word(&mut flags.as_slice())? & 2 != 0)?;
            }
            _ => {}
        }
        Ok(())
    }
}

// 00414fd0 retains location, art, names, scripts and portal locks. The
// window flag comes from the reassigned prototype.
fn reset_portal(record: &mut Record, id: u32, window: bool) -> Result<()> {
    ensure!(record.kind == 1 && !record.proto, "not a placed portal");
    record.header[12..16].copy_from_slice(&id.to_le_bytes());
    for (field, bit) in layout(1)? {
        if matches!(field,5..=21|23..=31|33..=45|50..) || (field == 46 && window) {
            record.values.remove(&field);
            record.header[58 + bit / 8] &= !(1 << (bit % 8));
        }
    }
    Ok(())
}

// The first 48 scenery IDs in the description table at 00416480 are
// exactly the list used by 00416090 to clear old lighting flags.
fn reset_light(key: u32) -> bool {
    matches!(key,6006..=6009|6014..=6018|6055..=6056|7006..=7009|7020..=7023|7121..=7122|7127..=7134|10065|13156..=13163|21000..=21001|21004..=21009|21017..=21018)
}
fn description(key: u32) -> Option<i32> {
    Some(match key {
        16004 | 21002..=21003 | 21010..=21016 | 21019..=21022 | 21031 => 30033,
        15012 => 30034,
        6025..=6027 | 10027 | 10033 | 10066 | 12022 | 13101 | 16043 | 21025 => 30035,
        10029 | 13126 => 30036,
        7002..=7005 => 30037,
        _ if reset_light(key) => 30035,
        _ => return None,
    })
}
// 00412ea0 and 00498b80. A patrol is a closed loop; the distance
// measured by 0041ede0 is the larger of the two tile deltas.
pub(crate) fn valid_route(points: &[(i32, i32)]) -> bool {
    points.len() != 1
        && points
            .iter()
            .zip(points.iter().cycle().skip(1))
            .all(|(&(x, y), &(u, v))| x.abs_diff(u).max(y.abs_diff(v)) <= 31)
}

pub fn check_waypoints(map: &mut Map, a: &mut Assets) -> Result<Vec<(i32, i32)>> {
    let mut edits = Vec::new();
    let mut removed = Vec::new();
    for m in map.mobile.values().flatten().filter(|m| m.obj.kind == 16) {
        let bytes = npc_bytes(map, a, &m.name)?;
        let mut npc = instances::Instance::from_bytes(bytes, a)?;
        if !valid_route(&npc.waypoints(false)?) {
            // The original clears only OBJ_F_NPC_WAYPOINTS_IDX.
            npc.set_array(287, &[])?;
            edits.push((m.name.clone(), npc.bytes()?));
            removed.push((m.obj.x, m.obj.y));
        }
    }
    for (name, _) in &edits {
        map.patrols.forget(name);
    }
    map.new_mobiles.extend(edits);
    Ok(removed)
}

// A clean sector entering or leaving the render cache must not advance
// the search cursor. Include dirty records and pending .mob files only.
pub fn revision(m: &Map) -> u64 {
    use std::hash::{DefaultHasher, Hash, Hasher};
    let hash = |id: u64, bytes: &[u8]| {
        let mut h = DefaultHasher::new();
        id.hash(&mut h);
        bytes.hash(&mut h);
        h.finish()
    };
    let mut h = DefaultHasher::new();
    // Each newly opened map owns a new hash builder, even when reloading
    // the same name after another editor changed it on disk.
    m.sectors.hasher().hash_one(0u8).hash(&mut h);
    (
        m.info.id,
        m.width,
        m.height,
        m.is_fresh(),
        m.explicit.len(),
        m.mobile.len(),
        m.saved_files.len(),
    )
        .hash(&mut h);
    let mut result = h.finish();
    for (&id, s) in &m.sectors {
        if let Ok(s) = s {
            if s.dirty {
                result ^= hash(id, &s.bytes);
            }
        }
    }
    for (name, bytes) in &m.new_mobiles {
        result ^= hash(hash(0, name.as_bytes()), bytes);
    }
    for mob in m.mobile.values().flatten().filter(|mob| mob.obj.kind == 2) {
        let location = mob.obj.x as u64 | (mob.obj.y as u64) << 32;
        result ^= hash(location, mob.name.as_bytes());
    }
    result
}

pub fn search(m: &mut Map, a: &mut Assets, containers: bool) -> Result<Vec<(i32, i32)>> {
    let mut found = Vec::new();
    if containers {
        // 00415d60. A second container or any scenery counts even if its
        // normal collision flag is off.
        let mut candidates = m
            .mobile
            .values()
            .flatten()
            .filter(|mob| mob.obj.kind == 2)
            .map(|mob| (mob.obj.x, mob.obj.y))
            .collect::<Vec<_>>();
        candidates.sort_unstable_by_key(|&(x, y)| sector_id(x >> 6, y >> 6));
        for (x, y) in candidates {
            let tile = m.tile(a, x, y).context("missing container sector")?;
            let material = if tile >> 28 == 11 {
                (tile >> 11 & 63) << 22 | (tile >> 25 & 1) << 8 | (tile >> 26 & 1) << 7
            } else {
                tile
            };
            if (tile >> 28 == 11 && tile & 1 == 0)
                || a.tile_blocks(material)
                || m.blocked(a, x, y)
                || m.objects(a, x >> 6, y >> 6)
                    .iter()
                    .filter(|o| o.x == x && o.y == y && matches!(o.kind, 2 | 3))
                    .nth(1)
                    .is_some()
            {
                found.push((x, y));
            }
        }
    } else {
        // 004159e0. Check script array slot 1 (use), including inherited
        // scripts. Avoid opening a prototype per scenery object.
        let mut defaults = HashMap::<u32, bool>::new();
        let mut ids = m.explicit.clone();
        ids.extend(
            m.sectors
                .iter()
                .filter_map(|(&id, s)| s.as_ref().is_ok_and(|s| s.dirty).then_some(id)),
        );
        for id in ids {
            let (sx, sy) = ((id & 0x03ffffff) as i32, (id >> 26) as i32);
            if !(0..m.width / SIDE).contains(&sx) || !(0..m.height / SIDE).contains(&sy) {
                continue;
            }
            let s = m.sector(a, sx, sy)?;
            let base = s.bytes.len() - 4 - s.object_bytes;
            for (obj, r) in s
                .objects
                .iter()
                .zip(&s.records)
                .filter(|(o, _)| o.kind == 3)
            {
                let script = |edit: instances::Instance| -> Result<bool> {
                    Ok(edit
                        .array(32)?
                        .iter()
                        .any(|(i, b)| *i == 1 && b.get(8..12).is_some_and(|id| id != [0, 0, 0, 0])))
                };
                let bytes = &s.bytes[base + r.start..base + r.end];
                let useable = if bytes[58 + 3] & 0x80 != 0 {
                    script(instances::Instance::from_bytes(bytes.to_vec(), a)?)?
                } else if let Some(&cached) = defaults.get(&obj.proto) {
                    cached
                } else {
                    let val = script(instances::Instance::prototype(a, obj.proto)?)?;
                    defaults.insert(obj.proto, val);
                    val
                };
                if useable {
                    found.push((obj.x, obj.y));
                }
            }
        }
    }
    found.sort_unstable_by_key(|&(x, y)| (y, x));
    Ok(found)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn patrol_checks_the_return_leg_and_diagonals() {
        assert!(valid_route(&[]));
        assert!(!valid_route(&[(0, 1)]));
        assert!(valid_route(&[(0, 0), (31, 31)]));
        assert!(!valid_route(&[(0, 0), (31, 31), (32, 30)]));
        assert!(!valid_route(&[(0, 0), (32, 0), (24, 24)]));
    }

    #[test]
    fn invalid_patrol_clears_only_the_waypoint_array() -> Result<()> {
        let mut a = Assets::default();
        let mut m = Map::new(
            MapInfo {
                id: 0,
                x: 32,
                y: 32,
                name: "map".into(),
            },
            64,
            64,
            0,
        )?;
        let obj = Object {
            kind: 16,
            x: 32,
            y: 32,
            proto: 16001,
            ..Object::blank()
        };
        let mut r = Record::parse(&mobile::record(obj, [0; 16])?)?;
        let mut points = vec![1];
        for value in [8u32, 1, 0, 32, 32, 1, 1] {
            points.extend(value.to_le_bytes());
        }
        r.set(287, points)?;
        r.set(280, 0x1002u32.to_le_bytes().to_vec())?;
        let name = "npc.mob".to_owned();
        m.mobile.entry(0).or_default().push(Mobile {
            name: name.clone(),
            obj,
            pending: None,
        });
        m.new_mobiles.insert(name.clone(), r.encode());
        assert_eq!(check_waypoints(&mut m, &mut a)?, [(32, 32)]);
        r.set(287, vec![0])?;
        assert_eq!(m.new_mobiles[&name], r.encode());
        assert!(check_waypoints(&mut m, &mut a)?.is_empty());
        Ok(())
    }

    #[test]
    fn portal_reset_preserves_scripts_and_locks() -> Result<()> {
        let obj = Object {
            kind: 1,
            proto: 2029,
            x: 22,
            y: 63,
            art: 0x32482c00,
            ..Object::blank()
        };
        let mut r = Record::parse(&obj.static_record())?;
        for (f, v) in [
            (19, 52u32),
            (22, 754),
            (23, 435),
            (46, 32),
            (49, 1001),
            (50, 1),
        ] {
            r.set(f, v.to_le_bytes().to_vec())?;
        }
        r.set(32, vec![0])?;
        reset_portal(&mut r, 2028, false)?;
        let mut r = Record::parse(&r.encode())?;
        assert_eq!(word(&mut &r.header[12..])?, 2028);
        assert_eq!(
            r.values.keys().copied().collect::<Vec<_>>(),
            [1, 2, 22, 32, 46, 49]
        );
        reset_portal(&mut r, 2036, true)?;
        assert!(!Record::parse(&r.encode())?.values.contains_key(&46));
        Ok(())
    }

    #[test]
    fn sector_light_scheme_only() -> Result<()> {
        let mut a = Assets::default();
        let mut b = Batch::default();
        let mut s = Sector::decode(Sector::blank(), 0, 0, &mut a, &mut b.protos)?;
        let original = s.bytes.clone();
        let props = SectorProperties {
            light: 12,
            ..Default::default()
        };
        s.set_properties(props)?;
        s.dirty = false;
        assert!(b.sector(&mut a, "Map", &mut s, 40182)?);
        assert_eq!(s.bytes, original);
        assert_eq!(b.count, 1);
        assert_eq!((0..32000).filter(|&i| reset_light(i)).count(), 48);
        assert_eq!((0..32000).filter(|&i| description(i).is_some()).count(), 80);
        Ok(())
    }

    #[test]
    fn duplicate_pairs_ignore_deleted_mobiles() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-duplicate-{}", std::process::id()));
        fs::create_dir(&root)?;
        let name = "g_00000000_0000_0000_0000_000000000001";
        for map in ["a", "b", "c", "d"] {
            let folder = root.join("data/maps").join(map);
            fs::create_dir_all(&folder)?;
            fs::write(folder.join("map.prp"), [])?;
            fs::write(folder.join(format!("{name}.mob")), [])?;
            if map == "d" {
                fs::write(folder.join(format!("{name}.del")), [])?;
            }
        }
        let mut a = Assets::open(&root, "")?;
        let list = maps(&mut a)?;
        assert_eq!(duplicates(&a, &list), 3);
        fs::remove_dir_all(root)?;
        Ok(())
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_batch() -> Result<()> {
        let mut a = Assets::open(Path::new(&std::env::var("WORLDED_GAME")?), "Arcanum")?;
        let info = maps(&mut a)?
            .into_iter()
            .find(|m| m.name.eq_ignore_ascii_case("Arcanum1-024-fixed"))
            .context("missing main map")?;
        let mut m = Map::open(&mut a, info)?;
        let root = std::env::temp_dir().join(format!("worlded-batch-{}", std::process::id()));
        fs::create_dir(&root)?;
        let check = (|| -> Result<()> {
            let before = revision(&m);
            for containers in [false, true] {
                let matches = search(&mut m, &mut a, containers)?;
                eprintln!("{} matches, containers = {containers}", matches.len());
                assert!(matches.iter().all(|&(x, y)| m.inside(x, y)));
                assert_eq!(before, revision(&m));
            }
            for cmd in [40195, 40196, 40182, 40191, 40192, 40202] {
                let n = run(&mut m, &mut a, &root, cmd)?;
                eprintln!("{cmd} -> {n}");
                if cmd == 40196 {
                    let log = fs::read_to_string(root.join("badart.log"))?;
                    assert_eq!(log.lines().count(), 2 * n);
                }
                if !matches!(cmd, 40195 | 40196) {
                    assert_eq!(run(&mut m, &mut a, &root, cmd)?, 0);
                }
            }
            for cmd in [40203, 40204, 40205, 40206] {
                let n = run(&mut m, &mut a, &root, cmd)?;
                eprintln!("{cmd} -> {n}");
                assert_eq!(run(&mut m, &mut a, &root, cmd)?, 0);
            }
            assert!(m.dirty());
            assert_ne!(before, revision(&m));
            let points = check_waypoints(&mut m, &mut a)?;
            eprintln!("{} invalid routes", points.len());
            assert!(check_waypoints(&mut m, &mut a)?.is_empty());
            Ok(())
        })();
        fs::remove_dir_all(root)?;
        check
    }
}
