//! An editor clipboard stores detached instance records, never prototype files.
//! All references within a group are remapped before insertion into the map.
use super::*;
use crate::document::ScriptData;
use base64::{engine::general_purpose::STANDARD, Engine as _};
use instances::{Instance, Record};
use serde::{Deserialize, Serialize};

type Tile = (i32, i32);
type Id = [u8; 24];
#[derive(Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Member {
    at: Tile,
    record: String,
    carried: bool,
}

#[derive(Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Prefab {
    version: u32,
    origin: Tile,
    members: Vec<Member>,
    ground: Vec<(Tile, u32, bool)>,
    roofs: Vec<(Tile, u32)>,
    lights: Vec<lighting::Light>,
    scripts: Vec<(Tile, ScriptData)>,
    jumps: Vec<(Tile, Jump)>,
}
impl Prefab {
    fn empty(origin: Tile) -> Self {
        Self {
            version: 1,
            origin,
            members: vec![],
            ground: vec![],
            roofs: vec![],
            lights: vec![],
            scripts: vec![],
            jumps: vec![],
        }
    }
    pub fn count(&self) -> usize {
        self.members.iter().filter(|r| !r.carried).count()
    }
    fn add(&mut self, m: &mut Map, a: &mut Assets, edit: Instance) -> Result<()> {
        let at = (edit.obj.x, edit.obj.y);
        self.members.push(Member {
            at,
            record: STANDARD.encode(edit.bytes()?),
            carried: false,
        });
        if matches!(edit.obj.kind, 2 | 16) {
            for (_, child) in m.contents(a, &edit)? {
                self.members.push(Member {
                    at,
                    record: STANDARD.encode(child.bytes()?),
                    carried: true,
                });
            }
        }
        Ok(())
    }
    pub fn selection(m: &mut Map, a: &mut Assets, objects: &[Object]) -> Result<Self> {
        let first = objects.first().context("Select objects first")?;
        let mut group = Self::empty((first.x, first.y));
        let mut visited = HashSet::new();
        for &o in objects {
            let (sx, sy) = (o.x >> 6, o.y >> 6);
            let slot = m
                .checked_objects(a, sx, sy)?
                .iter()
                .enumerate()
                .rfind(|(i, other)| **other == o && !visited.contains(&(sx, sy, *i)))
                .context("Selection has changed")?
                .0;
            visited.insert((sx, sy, slot));
            let edit = m.instance_at(a, sx, sy, slot)?;
            group.add(m, a, edit)?;
        }
        Ok(group)
    }
    pub fn area(m: &mut Map, a: &mut Assets, from: Tile, to: Tile, terrain: bool) -> Result<Self> {
        let (left, right) = (from.0.min(to.0), from.0.max(to.0));
        let (top, bottom) = (from.1.min(to.1), from.1.max(to.1));
        ensure!(
            m.inside(left, top) && m.inside(right, bottom),
            "Outside map"
        );
        ensure!(
            i64::from(right - left + 1) * i64::from(bottom - top + 1) <= 65536,
            "Prefab area too large"
        );
        let mut group = Self::empty((left, top));
        let inside = |x, y| (left..=right).contains(&x) && (top..=bottom).contains(&y);
        for sy in top >> 6..=bottom >> 6 {
            for sx in left >> 6..=right >> 6 {
                for (i, o) in m
                    .checked_objects(a, sx, sy)?
                    .to_vec()
                    .into_iter()
                    .enumerate()
                {
                    if inside(o.x, o.y) {
                        let edit = m.instance_at(a, sx, sy, i)?;
                        group.add(m, a, edit)?;
                    }
                }
                group
                    .lights
                    .extend(m.lights(a, sx, sy).into_iter().filter(|l| inside(l.x, l.y)));
            }
        }
        for y in top..=bottom {
            for x in left..=right {
                let p = (x, y);
                if terrain {
                    group.ground.push((
                        p,
                        m.tile(a, x, y).context("Cannot read terrain")?,
                        m.blocked(a, x, y),
                    ));
                }
                if x % 4 == 0 && y % 4 == 0 {
                    if let Some(art) = m.roof(a, x, y) {
                        group.roofs.push((p, art));
                    }
                }
                if m.has_script(a, x, y) {
                    group.scripts.push((p, ScriptData::read(m, a, x, y)));
                }
                if let Some(j) = m.jump(x, y) {
                    group.jumps.push((p, j));
                }
            }
        }
        Ok(group)
    }
    pub fn encode(&self) -> Result<String> {
        Ok(serde_json::to_string(self)?)
    }
    pub fn decode(text: &str) -> Result<Self> {
        ensure!(text.len() <= 32 * 1024 * 1024, "Prefab exceeds 32 MiB");
        let group: Self = serde_json::from_str(text)?;
        ensure!(group.version == 1, "Unknown prefab version");
        ensure!(
            group.members.len() <= 65536 && group.ground.len() <= 65536,
            "Prefab too large"
        );
        Ok(group)
    }
    pub fn paste(&self, m: &mut Map, a: &mut Assets, at: Tile) -> Result<Vec<Object>> {
        self.paste_at(m, a, at, (0, 0), None)
    }
    /// Keep the sampled instance's scripts and owned records, but place the
    /// root with the exact art and offsets displayed by the editor brush.
    pub(crate) fn paste_sample(
        &self,
        m: &mut Map,
        a: &mut Assets,
        pose: Object,
    ) -> Result<Vec<Object>> {
        ensure!(self.count() == 1, "Expected a single sampled object");
        self.paste_at(m, a, (pose.x, pose.y), (0, 0), Some(pose))
    }
    pub(crate) fn paste_at(
        &self,
        m: &mut Map,
        a: &mut Assets,
        at: Tile,
        delta: Tile,
        pose: Option<Object>,
    ) -> Result<Vec<Object>> {
        let (dx, dy) = (
            at.0.checked_sub(self.origin.0).context("Invalid origin")?,
            at.1.checked_sub(self.origin.1).context("Invalid origin")?,
        );
        ensure!(
            self.roofs.is_empty() || (dx % 4 == 0 && dy % 4 == 0),
            "Align the building to its four-tile roof grid"
        );
        let (w, h) = (m.width, m.height);
        let shift = |(x, y): Tile| -> Result<Tile> {
            let (u, v) = (
                x.checked_add(dx).context("Invalid x")?,
                y.checked_add(dy).context("Invalid y")?,
            );
            ensure!(
                (0..w).contains(&u) && (0..h).contains(&v),
                "Prefab exceeds map bounds"
            );
            Ok((u, v))
        };
        let mut records = vec![];
        let mut ids = HashMap::<Id, Id>::new();
        let mut children = HashSet::new();
        for r in &self.members {
            let bytes = STANDARD.decode(&r.record)?;
            let edit = Instance::from_bytes(bytes.clone(), a)?;
            let old = edit.object_id();
            ensure!(
                !a.list(&format!("proto/{:06}", edit.obj.proto)).is_empty(),
                "Missing prototype {}",
                edit.obj.proto
            );
            ensure!(
                !r.carried || (5..=14).contains(&edit.obj.kind),
                "Invalid inventory class"
            );
            ensure!(
                edit.obj.is_static() || matches!(edit.obj.kind, 2 | 4..=14 | 16),
                "Unsupported mobile"
            );
            let mut record = Record::parse(&bytes)?;
            let (guid, name) = mobile::new_id()?;
            let mut id = [0; 24];
            id[0] = 2;
            id[8..].copy_from_slice(&guid);
            if old[..2] != [0, 0] {
                ensure!(ids.insert(old, id).is_none(), "Duplicate object identifier");
            }
            if r.carried {
                children.insert(id);
            }
            record.header[28..52].copy_from_slice(&id);
            let (x, y) = shift(r.at)?;
            let mut loc = vec![1];
            loc.extend(x.to_le_bytes());
            loc.extend(y.to_le_bytes());
            if !r.carried {
                record.set(2, loc)?;
            }
            records.push((record, name, (x, y), r.carried));
        }
        let mut added = vec![];
        for (mut record, name, (x, y), carried) in records {
            for field in [70, 80, 88, 230, 232, 233, 234, 235, 236, 281, 283, 284, 294] {
                if let Some(bytes) = record.values.get_mut(&field).filter(|b| b.len() == 25) {
                    let old: Id = bytes[1..].try_into()?;
                    if let Some(id) = ids.get(&old) {
                        bytes[1..].copy_from_slice(id);
                    } else {
                        ensure!(!carried || field != 88, "Missing inventory owner");
                    }
                }
            }
            if record.kind == 16 {
                for field in [289, 290] {
                    if let Some(bytes) = record.values.get_mut(&field).filter(|b| b.len() == 9) {
                        let (u, v) = shift((
                            i32::from_le_bytes(bytes[1..5].try_into()?),
                            i32::from_le_bytes(bytes[5..9].try_into()?),
                        ))?;
                        bytes[1..5].copy_from_slice(&u.to_le_bytes());
                        bytes[5..9].copy_from_slice(&v.to_le_bytes());
                    }
                }
            }
            let mut edit = Instance::from_bytes(record.encode(), a)?;
            if !carried {
                if let Some(obj) = pose {
                    ensure!(obj.proto == edit.obj.proto, "Mismatched brush");
                    edit.set(1, obj.art as i32)?;
                    edit.set(3, obj.offset_x)?;
                    edit.set(4, obj.offset_y)?;
                } else if delta != (0, 0) && !matches!(edit.obj.kind, 15..=17) {
                    edit.set(3, edit.obj.offset_x.saturating_add(delta.0))?;
                    edit.set(4, edit.obj.offset_y.saturating_add(delta.1))?;
                }
            }
            if edit.obj.kind == 16 {
                let route = edit
                    .waypoints(false)?
                    .into_iter()
                    .map(shift)
                    .collect::<Result<Vec<_>>>()?;
                if !route.is_empty() {
                    edit.write_patrol(&route)?;
                }
            }
            for field in [60, 238, 241, 297, 304] {
                if !record.values.contains_key(&field) {
                    continue;
                }
                let mut links = edit.array(field)?;
                let mut changed = false;
                for (_, bytes) in &mut links {
                    let old: Id = bytes.as_slice().try_into()?;
                    if let Some(id) = ids.get(&old) {
                        if matches!(field, 60 | 238) {
                            ensure!(children.remove(id), "Inventory mismatch");
                        }
                        bytes.copy_from_slice(id);
                        changed = true;
                    } else {
                        ensure!(!matches!(field, 60 | 238), "Missing item");
                    }
                }
                if changed {
                    edit.set_array(field, &links)?;
                }
            }
            let mut obj = edit.obj;
            (obj.x, obj.y) = (x, y);
            let bytes = edit.bytes()?;
            if !carried {
                let sector = m.sector(a, x >> 6, y >> 6)?;
                if obj.is_static() {
                    sector.insert_record(obj, &bytes);
                } else {
                    sector.objects.push(obj);
                    m.mobile
                        .entry(sector_id(x >> 6, y >> 6))
                        .or_default()
                        .push(Mobile {
                            name: name.clone(),
                            pending: Some(name.clone()),
                            obj,
                        });
                }
                added.push(obj);
            }
            if !obj.is_static() {
                m.new_mobiles.insert(name, bytes);
            }
        }
        ensure!(children.is_empty(), "Unlinked inventory items");
        for &(p, art, blocked) in &self.ground {
            let (x, y) = shift(p)?;
            ensure!(matches!(art >> 28, 0 | 11), "Invalid ground art");
            m.set_tile(a, x, y, art)?;
            m.set_blocked(a, x, y, blocked)?;
        }
        for &(p, art) in &self.roofs {
            let (x, y) = shift(p)?;
            ensure!(art >> 28 == 10, "Invalid roof art");
            building::set_roof(m.sector(a, x >> 6, y >> 6)?, x, y, art);
        }
        for mut l in self.lights.iter().copied() {
            (l.x, l.y) = shift((l.x, l.y))?;
            m.add_light(a, l)?;
        }
        for &(p, script) in &self.scripts {
            let (x, y) = shift(p)?;
            script.apply(m, a, x, y)?;
        }
        for &(p, mut jump) in &self.jumps {
            let (x, y) = shift(p)?;
            if jump.map == -1 && self.jumps.iter().any(|e| e.0 == (jump.x, jump.y)) {
                (jump.x, jump.y) = shift((jump.x, jump.y))?;
            }
            m.set_jump(x, y, Some(jump))?;
        }
        Ok(added)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn copied_chest_keeps_custom_fields_inventory_and_trigger_across_sector_boundary() -> Result<()>
    {
        let tmp = tempfile::tempdir()?;
        let root = tmp.path().join("data");
        fs::create_dir_all(root.join("proto"))?;
        fs::create_dir_all(root.join("terrain"))?;
        fs::write(root.join("terrain/terrain.mes"), b"{0}{grass}")?;
        for (kind, id, art) in [(2, 3044, 0x50000000), (5, 6049, 0x60000000)] {
            fs::write(
                root.join(format!("proto/{id:06}test.pro")),
                instances::tests::prototype_bytes(kind, id, art)?,
            )?;
        }
        let mut a = Assets::open(tmp.path(), "demo")?;
        let mut m = Map::new(
            MapInfo {
                id: 1,
                name: "sample".into(),
                x: 65,
                y: 65,
            },
            128,
            128,
            0,
        )?;
        m.place(&mut a, 62, 65, 3044, 0x50000000)?;
        let mut chest = m.instance(&mut a, 62, 65)?;
        let id = chest.object_id();
        chest.set_property(57, Some(12))?;
        m.update_instance(&mut a, chest)?;
        m.replace_inventory(
            &mut a,
            62,
            65,
            &[instances::inventory::Item {
                id: [0; 24],
                slot: -1,
                proto: 6049,
            }],
        )?;
        let item = m.inventory(&mut a, 62, 65)?[0];
        let trigger = ScriptData {
            id: 101,
            flags: 4,
            counters: [2, 4, 6, 9],
        };
        trigger.apply(&mut m, &mut a, 62, 65)?;
        m.set_tile(&mut a, 63, 65, 0x1c0)?;
        let group = Prefab::area(&mut m, &mut a, (62, 65), (63, 65), true)?;
        let group = Prefab::decode(&group.encode()?)?;
        assert_eq!(group.count(), 1);
        let added = group.paste(&mut m, &mut a, (66, 65))?;
        assert_eq!(added.len(), 1);
        assert_eq!(m.tile(&mut a, 67, 65), Some(0x1c0));
        assert_eq!(ScriptData::read(&mut m, &mut a, 66, 65), trigger);
        let mut copy = m.instance(&mut a, 66, 65)?;
        assert_ne!(copy.object_id(), id);
        assert_eq!(copy.get(57), 12);
        copy.set_property(57, None)?;
        assert!(!Record::parse(&copy.bytes()?)?.values.contains_key(&57));
        let other = m.inventory(&mut a, 66, 65)?[0];
        assert_ne!(item.id, other.id);
        assert_eq!(item.proto, other.proto);
        let sample = Prefab::selection(&mut m, &mut a, &added)?;
        let mut pose = added[0];
        (pose.x, pose.y) = (68, 70);
        pose.art = 0x50001000;
        pose.offset_x = 9;
        pose.offset_y = -4;
        sample.paste_sample(&mut m, &mut a, pose)?;
        let after = m.instance(&mut a, 68, 70)?;
        assert_eq!(after.obj.art, pose.art);
        assert_eq!((after.obj.offset_x, after.obj.offset_y), (9, -4));
        assert_eq!(after.get(57), 12);
        assert_eq!(m.inventory(&mut a, 68, 70)?[0].proto, item.proto);
        Ok(())
    }
}
