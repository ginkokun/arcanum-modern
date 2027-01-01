//! WorldEd 00412f80 walks every sector and then the mobile object table.
//! Stage both passes before changing the document. An object ID, not a
//! tile, identifies the record to remove when several occupy one location.
use super::*;
use instances::Instance;

const DESTROYED: u32 = 1;
const INVENTORY: u32 = 0x1000;
const DYNAMIC: u32 = 0x2000;
type Guid = [u8; 16];

fn static_kind(kind: u32) -> bool {
    matches!(kind, 0 | 1 | 3 | 17)
}

fn guid(id: &[u8]) -> Result<Guid> {
    ensure!(
        id.len() == 24 && id[..2] == [2, 0],
        "expected a mobile GUID"
    );
    Ok(id[8..].try_into()?)
}

// Sector::records only indexes visible objects. Walk the raw stream so
// hidden objects and objects without a corresponding ART are preserved or
// removed according to their own flags.
fn purge_sector(
    s: &Sector,
    a: &mut Assets,
    protos: &mut Prototypes,
    sx: i32,
    sy: i32,
) -> Result<Option<(Sector, usize)>> {
    let end = s.bytes.len() - 4;
    let base = end - s.object_bytes;
    let count = s.value(end) as usize;
    let mut data = &s.bytes[base..end];
    let mut cuts = Vec::new();
    for _ in 0..count {
        let start = end - data.len();
        let obj = protos.instance(a, &mut data)?;
        let stop = end - data.len();
        let (kind, flags) = if let Some(obj) = obj {
            (obj.kind, obj.flags)
        } else {
            let record = Record::parse(&s.bytes[start..stop])?;
            let proto = word(&mut &record.header[12..])?;
            let flags = match record.values.get(&19) {
                Some(field) => word(&mut field.as_slice())?,
                None => protos.load(a, proto).flags,
            };
            (record.kind, flags)
        };
        if flags & DESTROYED != 0 && static_kind(kind) {
            cuts.push(start..stop);
        }
    }
    ensure!(data.is_empty(), "sector object count mismatch");
    if cuts.is_empty() {
        return Ok(None);
    }
    let mut out = Vec::with_capacity(s.bytes.len());
    let mut from = 0;
    for cut in &cuts {
        out.extend_from_slice(&s.bytes[from..cut.start]);
        from = cut.end;
    }
    out.extend_from_slice(&s.bytes[from..end]);
    out.extend(((count - cuts.len()) as u32).to_le_bytes());
    let mut result = Sector::decode(out, sx, sy, a, protos)?;
    result.dirty = true;
    Ok(Some((result, cuts.len())))
}

struct Entry {
    name: String,
    obj: Object,
    parent: Option<Guid>,
}

struct Mobiles {
    by_id: HashMap<Guid, Entry>,
    removed: HashSet<Guid>,
    edits: HashMap<String, Vec<u8>>,
}

impl Mobiles {
    fn read(
        a: &mut Assets,
        prefix: &str,
        pending: &HashMap<String, Vec<u8>>,
        fresh: bool,
        protos: &mut Prototypes,
    ) -> Result<Self> {
        let mut names = HashSet::new();
        if !fresh {
            for path in a.list(prefix) {
                if path.ends_with(".mob") {
                    let name = path.rsplit('/').next().unwrap();
                    ensure!(
                        path == format!("{}{name}", prefix.to_lowercase()),
                        "ambiguous mobile path"
                    );
                    names.insert(name.to_owned());
                }
            }
        }
        names.extend(pending.keys().filter(|n| n.ends_with(".mob")).cloned());
        let mut by_id = HashMap::new();
        for name in names {
            ensure!(valid_name(&name), "invalid mobile name");
            let marker = format!("{}.del", name.trim_end_matches(".mob"));
            if pending.contains_key(&marker) || (!fresh && a.contains(&format!("{prefix}{marker}")))
            {
                continue;
            }
            let bytes = if let Some(data) = pending.get(&name) {
                data.clone()
            } else {
                a.read(&format!("{prefix}{name}"))?
            };
            let record = Record::parse(&bytes).with_context(|| name.clone())?;
            ensure!(!record.proto, "unexpected prototype in {name}");
            let proto = word(&mut &record.header[12..])?;
            let mut obj = protos.load(a, proto);
            obj.kind = record.kind;
            for (&field, value) in record.values.range(..=36) {
                read_common(&mut value.as_slice(), field - 1, &mut obj)?;
            }
            let id = guid(&record.header[28..52])?;
            let parent = record
                .values
                .get(&88)
                .and_then(|v| v.get(1..25))
                .filter(|p| p[..2] == [2, 0])
                .map(guid)
                .transpose()?;
            ensure!(
                by_id.insert(id, Entry { name, obj, parent }).is_none(),
                "duplicate mobile GUID"
            );
        }
        Ok(Self {
            by_id,
            removed: HashSet::new(),
            edits: HashMap::new(),
        })
    }

    fn remove(
        &mut self,
        select: impl Fn(&Object) -> bool,
        a: &mut Assets,
        prefix: &str,
        pending: &HashMap<String, Vec<u8>>,
    ) -> Result<()> {
        for (&id, entry) in &self.by_id {
            if select(&entry.obj) {
                self.removed.insert(id);
            }
        }
        if self.removed.is_empty() {
            return Ok(());
        }
        let mut affected = HashSet::new();
        for id in &self.removed {
            let entry = &self.by_id[id];
            if matches!(entry.obj.kind, 2 | 15 | 16) {
                affected.insert(*id);
            }
            if let Some(owner) = entry.parent {
                affected.insert(owner);
            }
        }
        // 00412f80 and 00415180 explicitly remove owned items for a
        // deleted container or critter. Verify both directions before
        // cascading, so stale handles cannot erase another owner's items.
        for id in affected {
            let entry = self.by_id.get(&id).context("missing inventory owner")?;
            let field = match entry.obj.kind {
                2 => 60,
                15 | 16 => 238,
                _ => bail!("invalid inventory owner"),
            };
            let deleting = self.removed.contains(&id);
            let name = &entry.name;
            let bytes = if let Some(b) = pending.get(name) {
                b.clone()
            } else {
                a.read(&format!("{prefix}{name}"))?
            };
            let mut owner = Instance::from_bytes(bytes, a)?;
            let items = owner.array(field)?;
            ensure!(
                owner.get(field - 1) == items.len() as i32,
                "inconsistent inventory count"
            );
            let mut retained = Vec::new();
            let mut seen = HashSet::new();
            for (_, handle) in &items {
                let child = guid(handle)?;
                ensure!(seen.insert(child), "duplicate inventory handle");
                let target = self.by_id.get(&child).context("missing inventory item")?;
                ensure!(
                    target.obj.flags & INVENTORY != 0
                        && (5..=14).contains(&target.obj.kind)
                        && target.parent == Some(id),
                    "inventory owner mismatch"
                );
                if deleting {
                    self.removed.insert(child);
                } else if self.removed.contains(&child) {
                    if field == 238 {
                        for f in 232..=236 {
                            if owner.reference(f).is_some_and(|p| p[8..] == child) {
                                owner.set_ref(f, [0; 24])?;
                            }
                        }
                    }
                } else {
                    retained.push((retained.len(), handle.clone()));
                }
            }
            if !deleting && retained.len() != items.len() {
                owner.set(field - 1, retained.len() as i32)?;
                owner.set_array(field, &retained)?;
                self.edits.insert(name.clone(), owner.bytes()?);
            }
        }
        for (&id, entry) in &self.by_id {
            if entry.parent.is_some_and(|p| self.removed.contains(&p)) {
                ensure!(self.removed.contains(&id), "unlisted inventory item");
            }
        }
        Ok(())
    }

    fn deleted_names(&self) -> HashSet<String> {
        self.removed
            .iter()
            .map(|id| self.by_id[id].name.clone())
            .collect()
    }
}

impl Map {
    pub fn purge_destroyed(&mut self, assets: &mut Assets) -> Result<usize> {
        let prefix = format!("maps/{}/", self.info.name);
        let mut staged = Vec::new();
        let mut ids = self.explicit.clone();
        ids.extend(
            self.sectors
                .iter()
                .filter_map(|(&id, s)| s.as_ref().is_ok_and(|s| s.dirty).then_some(id)),
        );
        let mut count = 0;
        for id in ids {
            let (sx, sy) = ((id & 0x03ffffff) as i32, (id >> 26) as i32);
            if !(0..self.width / SIDE).contains(&sx) || !(0..self.height / SIDE).contains(&sy) {
                continue;
            }
            self.sector(assets, sx, sy)?;
            let sector = self.sectors[&id]
                .as_ref()
                .map_err(|e| anyhow::anyhow!("{e}"))?;
            if let Some((new, n)) = purge_sector(sector, assets, &mut self.protos, sx, sy)? {
                count += n;
                staged.push((id, new));
            }
        }
        let mut mobiles = Mobiles::read(
            assets,
            &prefix,
            &self.new_mobiles,
            self.fresh,
            &mut self.protos,
        )?;
        mobiles.remove(
            |o| o.flags & DESTROYED != 0 && (!static_kind(o.kind) || o.flags & DYNAMIC != 0),
            assets,
            &prefix,
            &self.new_mobiles,
        )?;
        let deleted = mobiles.deleted_names();
        count += deleted.len();
        if count == 0 {
            return Ok(0);
        }
        for (id, s) in staged {
            self.sectors.insert(id, Ok(s));
        }
        self.new_mobiles.extend(mobiles.edits);
        for name in &deleted {
            self.patrols.forget(name);
            self.new_mobiles.remove(name);
            if assets.contains(&format!("{prefix}{name}")) {
                self.new_mobiles
                    .insert(format!("{}.del", name.trim_end_matches(".mob")), vec![1]);
            }
        }
        for list in self.mobile.values_mut() {
            list.retain(|entry| !deleted.contains(&entry.name));
        }
        for (&id, s) in &mut self.sectors {
            if let Ok(s) = s {
                s.objects.truncate(s.records.len());
                if let Some(list) = self.mobile.get(&id) {
                    s.objects.extend(list.iter().map(|m| m.obj));
                }
            }
        }
        Ok(count)
    }
}

// 00415180 compares the inclusive upper limits from 00418f40 and 0041eed0.
// The original code explicitly exempts this one sector from pruning.
const SPECIAL_SECTOR: u64 = 0x1f400007d1;

#[derive(Default)]
struct Invalid {
    sectors: usize,
    objects: usize,
    maps: usize,
    writes: Vec<(String, String, Vec<u8>)>,
}

fn invalid_plan(a: &mut Assets) -> Result<Invalid> {
    let mut plan = Invalid::default();
    let mut protos = Prototypes::default();
    let pending = HashMap::new();
    for info in maps(a)? {
        let prefix = format!("maps/{}/", info.name.to_lowercase());
        let properties = a.read(&format!("{prefix}map.prp"))?;
        let mut reader = properties.as_slice();
        take(&mut reader, 8)?;
        let (width, height) = (dimension(&mut reader)?, dimension(&mut reader)?);
        ensure!(
            width > 0 && height > 0 && width % SIDE == 0 && height % SIDE == 0,
            "invalid dimensions for {}",
            info.name
        );
        let mut sectors = HashSet::new();
        for path in a.list(&prefix) {
            let Some(name) = path
                .strip_prefix(&prefix)
                .and_then(|s| s.strip_suffix(".sec"))
            else {
                continue;
            };
            let id = name.parse::<u64>().context("invalid sector name")?;
            ensure!(name == id.to_string(), "non-canonical sector filename");
            let outside =
                (id & 0x03ffffff) > (width / SIDE) as u64 || id >> 26 > (height / SIDE) as u64;
            if outside && id != SPECIAL_SECTOR {
                plan.writes
                    .push((info.name.clone(), format!("{id}.sec.del"), vec![1]));
                plan.sectors += 1;
            } else {
                sectors.insert(id);
            }
        }
        let mut mobiles = Mobiles::read(a, &prefix, &pending, false, &mut protos)?;
        mobiles.remove(
            |o| {
                if o.flags & INVENTORY != 0 {
                    return false;
                }
                o.x < 0
                    || o.y < 0
                    || o.x > width
                    || o.y > height
                    || !sectors.contains(&sector_id(o.x / SIDE, o.y / SIDE))
            },
            a,
            &prefix,
            &pending,
        )?;
        for name in mobiles.deleted_names() {
            let marker = format!("{}.del", name.trim_end_matches(".mob"));
            plan.writes.push((info.name.clone(), marker, vec![1]));
            plan.objects += 1;
        }
        plan.maps += 1;
    }
    Ok(plan)
}

pub fn remove_invalid(
    map: &mut Map,
    a: &mut Assets,
    module_dir: &Path,
) -> Result<(usize, usize, usize)> {
    ensure!(!map.dirty(), "save the current map first");
    let plan = invalid_plan(a)?;
    let mut changed = HashSet::new();
    let result = (|| -> Result<()> {
        for (name, file, bytes) in plan.writes {
            let target = Map::destination(module_dir, &name)?;
            fs::create_dir_all(&target)?;
            write_file(target.join(file), &bytes)?;
            changed.insert(name);
        }
        Ok(())
    })();
    for name in &changed {
        a.index_map(module_dir, name)?;
    }
    if changed
        .iter()
        .any(|name| name.eq_ignore_ascii_case(&map.info.name))
    {
        *map = Map::open(a, map.info.clone())?;
    }
    result?;
    Ok((plan.sectors, plan.objects, plan.maps))
}

#[cfg(test)]
mod tests {
    use super::*;
    fn map() -> Result<Map> {
        Map::new(
            MapInfo {
                id: 1,
                x: 32,
                y: 32,
                name: "sample".into(),
            },
            64,
            64,
            0,
        )
    }
    fn mob(kind: u32, id: u8, flags: u32) -> Result<Record> {
        let obj = Object {
            kind,
            proto: kind * 1000,
            x: 32,
            y: 32,
            ..Object::blank()
        };
        let mut r = Record::parse(&mobile::record(obj, [id; 16])?)?;
        r.set(19, flags.to_le_bytes().to_vec())?;
        r.set(1, 0x40000000u32.to_le_bytes().to_vec())?;
        Ok(r)
    }
    fn static_bytes(flags: u32) -> Result<Vec<u8>> {
        let obj = Object {
            kind: 3,
            proto: 3001,
            art: 0x40000000,
            x: 32,
            y: 32,
            ..Object::blank()
        };
        let mut r = Record::parse(&obj.static_record())?;
        r.set(19, flags.to_le_bytes().to_vec())?;
        Ok(r.encode())
    }
    fn sector(flags: &[u32]) -> Result<Vec<u8>> {
        let mut bytes = Sector::blank();
        bytes.truncate(bytes.len() - 4);
        for &f in flags {
            bytes.extend(static_bytes(f)?);
        }
        bytes.extend((flags.len() as u32).to_le_bytes());
        Ok(bytes)
    }
    #[test]
    fn purge_by_record_preserves_stacked_and_hidden_objects() -> Result<()> {
        let mut m = map()?;
        let mut a = Assets::default();
        let data = sector(&[1, 2, 0x201, 0x200, 0, 3])?;
        let mut s = Sector::decode(data, 0, 0, &mut a, &mut m.protos)?;
        s.dirty = true;
        m.sectors.insert(0, Ok(s));
        m.new_mobiles
            .insert("gone.mob".into(), mob(5, 1, 1)?.encode());
        m.new_mobiles
            .insert("safe.mob".into(), mob(5, 2, 2)?.encode());
        assert_eq!(m.purge_destroyed(&mut a)?, 4);
        assert_eq!(m.sector(&mut a, 0, 0)?.bytes, sector(&[2, 0x200, 0])?);
        assert_eq!(m.new_mobiles.len(), 1);
        assert_eq!(m.new_mobiles["safe.mob"], mob(5, 2, 2)?.encode());
        assert_eq!(m.purge_destroyed(&mut a)?, 0);
        Ok(())
    }
    #[test]
    fn inconsistent_inventory_aborts_before_static_changes() -> Result<()> {
        let mut m = map()?;
        let mut a = Assets::default();
        let source = sector(&[1, 0])?;
        let mut s = Sector::decode(source.clone(), 0, 0, &mut a, &mut m.protos)?;
        s.dirty = true;
        m.sectors.insert(0, Ok(s));
        let mut owner = mob(2, 7, DESTROYED)?;
        let mut child = mob(5, 8, INVENTORY)?;
        let mut list = vec![1];
        for v in [24u32, 1, 0] {
            list.extend(v.to_le_bytes());
        }
        list.extend(&child.header[28..52]);
        list.extend(1u32.to_le_bytes());
        list.extend(1u32.to_le_bytes());
        owner.set(59, 1u32.to_le_bytes().to_vec())?;
        owner.set(60, list)?;
        m.new_mobiles.insert("owner.mob".into(), owner.encode());
        m.new_mobiles.insert("child.mob".into(), child.encode());
        assert!(m.purge_destroyed(&mut a).is_err());
        assert_eq!(m.sector(&mut a, 0, 0)?.bytes, source);
        assert_eq!(m.new_mobiles.len(), 2);
        let mut parent = vec![1];
        parent.extend(&owner.header[28..52]);
        child.set(88, parent)?;
        m.new_mobiles.insert("child.mob".into(), child.encode());
        assert_eq!(m.purge_destroyed(&mut a)?, 3);
        assert!(m.new_mobiles.is_empty());

        // A destroyed child on its own must not leave the live owner
        // dangling or discard its remaining inventory.
        owner.set(19, 0u32.to_le_bytes().to_vec())?;
        let kept = child.clone();
        let mut removed = child;
        removed.header[36..52].fill(9);
        removed.set(19, (INVENTORY | DESTROYED).to_le_bytes().to_vec())?;
        let mut list = vec![1];
        for n in [24u32, 2, 0] {
            list.extend(n.to_le_bytes());
        }
        list.extend(&removed.header[28..52]);
        list.extend(&kept.header[28..52]);
        list.extend(1u32.to_le_bytes());
        list.extend(3u32.to_le_bytes());
        owner.set(59, 2u32.to_le_bytes().to_vec())?;
        owner.set(60, list)?;
        m.new_mobiles.insert("owner.mob".into(), owner.encode());
        m.new_mobiles.insert("kept.mob".into(), kept.encode());
        m.new_mobiles.insert("removed.mob".into(), removed.encode());
        assert_eq!(m.purge_destroyed(&mut a)?, 1);
        assert_eq!(m.new_mobiles["kept.mob"], kept.encode());
        let edited = Instance::from_bytes(m.new_mobiles["owner.mob"].clone(), &mut a)?;
        assert_eq!(edited.get(59), 1);
        assert_eq!(edited.array(60)?, [(0, kept.header[28..52].to_vec())]);
        Ok(())
    }
    #[test]
    fn invalid_sector_markers_survive_archive_round_trip() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-invalid-{}", std::process::id()));
        fs::create_dir(&root)?;
        let dir = root.join("modules/demo");
        let folder = dir.join("maps/sample");
        fs::create_dir_all(&folder)?;
        fs::create_dir_all(dir.join("rules"))?;
        fs::write(
            dir.join("rules/maplist.mes"),
            b"{5000}{sample, 32, 32, Type: START_MAP}",
        )?;
        let mut prp = 0u64.to_le_bytes().to_vec();
        prp.extend(64u64.to_le_bytes());
        prp.extend(64u64.to_le_bytes());
        fs::write(folder.join("map.prp"), prp)?;
        for id in [0, 1, 2, SPECIAL_SECTOR] {
            fs::write(folder.join(format!("{id}.sec")), Sector::blank())?;
        }
        fs::write(folder.join("kept.mob"), mob(5, 1, 0)?.encode())?;
        let mut outside = mob(5, 2, 0)?;
        let mut point = vec![1];
        point.extend(129u32.to_le_bytes());
        point.extend(0u32.to_le_bytes());
        outside.set(2, point)?;
        fs::write(folder.join("outside.mob"), outside.encode())?;
        Assets::pack_module(&root, "demo", false)?;
        let mut a = Assets::open(&root, "demo")?;
        let mut m = Map::open(&mut a, map()?.info)?;
        assert_eq!(remove_invalid(&mut m, &mut a, &dir)?, (1, 1, 1));
        assert_eq!(remove_invalid(&mut m, &mut a, &dir)?, (0, 0, 1));
        assert!(!a.contains("maps/sample/2.sec"));
        assert!(a.read("maps/sample/2.sec").is_err());
        assert!(folder.join("2.sec").is_file());
        drop(a);
        Assets::pack_module(&root, "demo", true)?;
        fs::rename(&dir, root.join("loose"))?;
        let a = Assets::open(&root, "demo")?;
        assert!(!a.contains("maps/sample/2.sec"));
        assert!(!a.contains("maps/sample/outside.mob"));
        assert!(a.contains("maps/sample/kept.mob"));
        assert!(a.contains("maps/sample/1.sec"));
        assert!(a.contains(&format!("maps/sample/{SPECIAL_SECTOR}.sec")));
        drop(a);
        fs::remove_dir_all(root)?;
        Ok(())
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_read_only_purge_plan() -> Result<()> {
        let mut a = Assets::open(Path::new(&std::env::var("WORLDED_GAME")?), "Arcanum")?;
        let plan = invalid_plan(&mut a)?;
        eprintln!(
            "cleanup plan only: {} maps, {} sectors, {} objects",
            plan.maps, plan.sectors, plan.objects
        );
        let info = maps(&mut a)?
            .into_iter()
            .find(|m| m.name.eq_ignore_ascii_case("Arcanum1-024-fixed"))
            .context("missing map")?;
        let mut m = Map::open(&mut a, info)?;
        let n = m.purge_destroyed(&mut a)?;
        eprintln!("in-memory purge: {n} objects");
        assert_eq!(m.purge_destroyed(&mut a)?, 0);
        Ok(())
    }
}
