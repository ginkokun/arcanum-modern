//! Selection drag (0040E720/00411670/00411DF0). Commit once on release.
use super::*;
use instances::Record;
type Tile = (i32, i32);
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Selection {
    Object(Object),
    Light(lighting::Light),
    Jump(Tile),
    Script(Tile),
}
impl Selection {
    pub fn at(self, dest: Tile, offset: Tile) -> Self {
        match self {
            Self::Object(mut o) => {
                (o.x, o.y) = dest;
                (o.offset_x, o.offset_y) = if matches!(o.kind, 15..=17) {
                    (0, 0)
                } else {
                    offset
                };
                Self::Object(o)
            }
            Self::Light(mut l) => {
                (l.x, l.y) = dest;
                (l.offset_x, l.offset_y) = offset;
                Self::Light(l)
            }
            Self::Jump(_) => Self::Jump(dest),
            Self::Script(_) => Self::Script(dest),
        }
    }

    pub fn location(self) -> Tile {
        match self {
            Self::Object(o) => (o.x, o.y),
            Self::Light(l) => (l.x, l.y),
            Self::Jump(t) | Self::Script(t) => t,
        }
    }
    pub fn offset(self) -> Tile {
        match self {
            Self::Object(o) => (o.offset_x, o.offset_y),
            Self::Light(l) => (l.offset_x, l.offset_y),
            _ => (0, 0),
        }
    }
}
impl Map {
    #[cfg(test)]
    pub fn drag_target(&mut self, assets: &mut Assets, x: i32, y: i32) -> Option<Selection> {
        if let Some(obj) = self.hit(assets, x, y) {
            return (obj.kind != 0).then_some(Selection::Object(obj));
        }
        if let Some(l) = self.light(assets, x, y) {
            return Some(Selection::Light(l));
        }
        if self.has_jump(x, y) {
            return Some(Selection::Jump((x, y)));
        }
        self.has_script(assets, x, y)
            .then_some(Selection::Script((x, y)))
    }
    pub fn drag_to(
        &mut self,
        a: &mut Assets,
        sel: Selection,
        dest: Tile,
        offset: Tile,
        copy: bool,
    ) -> Result<()> {
        let (x, y) = sel.location();
        let (u, v) = dest;
        ensure!(self.inside(u, v), "outside map");
        let same = (x, y) == dest;
        if same && !copy && offset == sel.offset() {
            return Ok(());
        }
        match sel {
            Selection::Jump(_) if !same => {
                ensure!(!self.has_jump(u, v), "occupied jump point");
                // 00482CB0 changes the source tile in place. Preserve both
                // padding words and the order of the other map.jmp entries.
                let index = self
                    .jumps
                    .iter()
                    .position(|j| j.source == (x, y))
                    .context("missing jump point")?;
                if copy {
                    let orig = &self.jumps[index];
                    self.jumps.push(super::JumpEntry {
                        source: dest,
                        dest: orig.dest,
                        padding: orig.padding,
                    });
                } else {
                    self.jumps[index].source = dest;
                }
                self.jumps_changed = true;
            }
            Selection::Script(_) if !same => {
                // 00482390 moves the entire script over any destination script.
                // Write the destination first so a malformed sector cannot lose the source.
                let id = self.script(a, x, y).context("missing tile script")?;
                let (flags, counters) = self.script_data(a, x, y).context("missing script data")?;
                self.set_script(a, u, v, Some(id))?;
                self.set_script_data(a, u, v, flags, counters)?;
                if !copy {
                    self.set_script(a, x, y, None)?;
                }
            }
            Selection::Light(source) => {
                let mut l = source;
                (l.x, l.y) = dest;
                (l.offset_x, l.offset_y) = offset;
                if same && !copy {
                    self.replace_light(a, source, Some(l))?;
                } else {
                    self.add_light(a, l)?;
                    if !copy {
                        self.replace_light(a, source, None)?;
                    }
                }
            }
            Selection::Object(mut obj) => {
                let old = self.instance(a, x, y)?;
                ensure!(
                    old.obj.proto == obj.proto && old.obj.art == obj.art && obj.kind != 0,
                    "selection changed"
                );
                let mut record = Record::parse(&old.bytes()?)?;
                (obj.x, obj.y) = dest;
                (obj.offset_x, obj.offset_y) = if matches!(obj.kind, 15..=17) {
                    (0, 0)
                } else {
                    offset
                };
                let mut loc = vec![1];
                loc.extend(u.to_le_bytes());
                loc.extend(v.to_le_bytes());
                record.set(2, loc)?;
                // 0045E0C0 calls 00463BC0 on a tile change. In editor
                // mode that writes the original flags even for an inherited
                // value. A pixel offset alone goes through 00461D30.
                if !same {
                    record.set(19, old.get(19).to_le_bytes().to_vec())?;
                }
                for (field, val) in [(3, obj.offset_x), (4, obj.offset_y)] {
                    record.set(field, val.to_le_bytes().to_vec())?;
                }
                let (sx, sy) = (x >> 6, y >> 6);
                let (dx, dy) = (u >> 6, v >> 6);
                self.sector(a, dx, dy)?;
                let src_id = sector_id(sx, sy);
                let dst_id = sector_id(dx, dy);
                let (idx, _) = self.picked(a, x, y)?;
                let sector = self.sector(a, sx, sy)?;
                if idx < sector.records.len() {
                    if !copy {
                        sector.remove_object(idx)?;
                    }
                    self.sector(a, dx, dy)?.insert_record(obj, &record.encode());
                } else {
                    let pos = idx - sector.records.len();
                    let entry = if copy {
                        let (guid, name) = mobile::new_id()?;
                        record.header[36..52].copy_from_slice(&guid);
                        if matches!(obj.kind, 2 | 15 | 16) {
                            let f = if obj.kind == 2 { 60 } else { 238 };
                            let mut rows = old.array(f)?;
                            let mut children = Vec::new();
                            for ((_, id), (item, mut child)) in
                                rows.iter_mut().zip(self.contents(a, &old)?)
                            {
                                ensure!(*id == item.id, "changed inventory");
                                child.set_ref(88, record.header[28..52].try_into()?)?;
                                let (guid, file) = mobile::new_id()?;
                                let mut bytes = child.bytes()?;
                                bytes[36..52].copy_from_slice(&guid);
                                id[8..].copy_from_slice(&guid);
                                children.push((file, bytes));
                            }
                            if !rows.is_empty() {
                                let mut owner =
                                    instances::Instance::from_bytes(record.encode(), a)?;
                                owner.set_array(f, &rows)?;
                                record = Record::parse(&owner.bytes()?)?;
                                self.new_mobiles.extend(children);
                            }
                        }
                        Mobile {
                            name: name.clone(),
                            pending: Some(name),
                            obj,
                        }
                    } else {
                        let list = self.mobile.get_mut(&src_id).context("missing mobiles")?;
                        ensure!(pos < list.len(), "mobile index");
                        let mut entry = list.remove(pos);
                        entry.obj = obj;
                        self.sector(a, sx, sy)?.objects.remove(idx);
                        entry
                    };
                    self.sector(a, dx, dy)?.objects.push(obj);
                    self.new_mobiles.insert(entry.name.clone(), record.encode());
                    if obj.kind == 16 && !copy {
                        self.patrols.moved(&entry.name, (dx, dy));
                    }
                    self.mobile.entry(dst_id).or_default().push(entry);
                }
            }
            _ => {}
        }
        Ok(())
    }
}

// WorldEd 004137B0, 004A1990. Sector decoding reconstructs absolute
// coordinates from the file's sector ID. Persist those coordinates only
// where the record still has a relative or stale location.
impl Map {
    pub fn flush_clean(&mut self) {
        self.sectors
            .retain(|_, s| s.as_ref().is_ok_and(Sector::needs_write));
        self.cached.clear();
    }
    pub fn reprocess_locations(&mut self, a: &mut Assets) -> Result<usize> {
        let mut pending = Vec::new();
        let mut keys = self.explicit.clone();
        keys.extend(
            self.sectors
                .iter()
                .filter(|(_, s)| s.as_ref().is_ok_and(Sector::needs_write))
                .map(|(&id, _)| id),
        );
        for id in keys {
            let (sx, sy) = ((id & 0x3ffffff) as i32, (id >> 26) as i32);
            let sector = self.sector(a, sx, sy)?;
            let base = sector.bytes.len() - 4 - sector.object_bytes;
            for (obj, range) in sector.objects.iter().zip(&sector.records) {
                let raw = &sector.bytes[base + range.start..base + range.end];
                let record = Record::parse(raw)?;
                let Some(loc) = record.values.get(&2).filter(|v| v.len() == 9) else {
                    continue;
                };
                let mut corrected = [0u8; 8];
                corrected[..4].copy_from_slice(&obj.x.to_le_bytes());
                corrected[4..].copy_from_slice(&obj.y.to_le_bytes());
                if loc[1..] != corrected {
                    let at = base
                        + range.start
                        + record.header.len()
                        + record.values.get(&1).map_or(0, Vec::len)
                        + 1;
                    ensure!(
                        sector.bytes[at..at + 8] == loc[1..],
                        "object location mismatch"
                    );
                    pending.push((sx, sy, at, corrected));
                }
            }
        }
        for &(sx, sy, at, bytes) in &pending {
            let sector = self.sector(a, sx, sy)?;
            sector.bytes[at..at + 8].copy_from_slice(&bytes);
            sector.dirty = true;
        }
        Ok(pending.len())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::map::instances::inventory::Item;
    fn info() -> MapInfo {
        MapInfo {
            id: 1,
            name: "sample".into(),
            x: 65,
            y: 65,
        }
    }
    #[test]
    fn drag_materializes_flags_only_when_changing_tiles() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let root = temp.path();
        fs::create_dir_all(root.join("data/proto"))?;
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        fs::write(
            root.join("data/proto/006049 - item.pro"),
            instances::tests::prototype_bytes(5, 6049, 0x60000000)?,
        )?;
        let mut a = Assets::open(root, "demo")?;
        let mut m = Map::new(info(), 128, 128, 0)?;
        m.place(&mut a, 62, 65, 6049, 0x60000000)?;
        let item = m.drag_target(&mut a, 62, 65).unwrap();
        m.drag_to(&mut a, item, (62, 65), (-11, 2), false)?;
        let original = m.instance(&mut a, 62, 65)?;
        assert!(!Record::parse(&original.bytes()?)?.values.contains_key(&19));
        let item = m.drag_target(&mut a, 62, 65).unwrap();
        for (x, copy) in [(63, true), (65, false)] {
            m.drag_to(&mut a, item, (x, 65), (0, 0), copy)?;
            let moved = m.instance(&mut a, x, 65)?;
            let record = Record::parse(&moved.bytes()?)?;
            assert_eq!(record.values[&19], original.get(19).to_le_bytes());
            assert_eq!(original.object_id() != moved.object_id(), copy);
            if copy {
                assert_eq!(m.instance(&mut a, 62, 65)?.bytes()?, original.bytes()?);
            }
        }
        Ok(())
    }

    #[test]
    fn jump_move_preserves_entry_order_and_opaque_fields() -> Result<()> {
        let mut assets = Assets::default();
        let mut m = Map::new(info(), 1024, 1024, 0)?;
        let dest = Jump {
            map: 1,
            x: 107,
            y: 72,
            flags: 0,
        };
        for pos in [(512, 512), (512, 513), (513, 512)] {
            m.set_jump(pos.0, pos.1, Some(dest))?;
        }
        let first = Selection::Jump((512, 512));
        assert!(m
            .drag_to(&mut assets, first, (512, 513), (0, 0), false)
            .is_err());
        m.drag_to(&mut assets, first, (514, 514), (0, 0), false)?;
        m.set_jump(512, 514, Some(dest))?;
        m.set_jump(513, 512, None)?;
        let temp = tempfile::tempdir()?;
        m.save(temp.path())?;
        let path = temp.path().join("maps").join(&m.info.name).join("map.jmp");
        let bytes = fs::read(path)?;
        // WorldEd 1.0.7.4 after the same placements, move and cancellation.
        let words: [u32; 25] = [
            3, 0, 0, 514, 514, 1, 0, 107, 72, 0, 0, 512, 513, 1, 0, 107, 72, 0, 0, 512, 514, 1, 0,
            107, 72,
        ];
        assert_eq!(
            bytes,
            words
                .into_iter()
                .flat_map(u32::to_le_bytes)
                .collect::<Vec<_>>()
        );
        m.jumps[0].padding = [42, 7];
        m.jumps[0].dest.flags = 11;
        m.drag_to(
            &mut assets,
            Selection::Jump((514, 514)),
            (10, 11),
            (0, 0),
            false,
        )?;
        assert_eq!(m.jumps[0].padding, [42, 7]);
        assert_eq!(m.jumps[0].dest.flags, 11);
        assert!(m.dirty());
        Ok(())
    }
    #[test]
    fn drag_across_sector_edge_keeps_script_and_jump_data() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-drag-{}", std::process::id()));
        fs::create_dir_all(root.join("modules/demo"))?;
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        let mut a = Assets::open(&root, "demo")?;
        let mut m = Map::new(info(), 128, 128, 0)?;
        m.set_script(&mut a, 70, 62, Some(56))?;
        m.set_script_data(&mut a, 70, 62, 198, [29, 9, 71, 4])?;
        m.set_script(&mut a, 72, 65, Some(12))?;
        let sel = m.drag_target(&mut a, 70, 62).unwrap();
        m.drag_to(&mut a, sel, (72, 65), (0, 0), false)?;
        assert!(m.script(&mut a, 70, 62).is_none());
        assert_eq!(m.script(&mut a, 72, 65), Some(56));
        assert_eq!(m.script_data(&mut a, 72, 65), Some((198, [29, 9, 71, 4])));
        let j = Jump {
            map: 120,
            x: 1,
            y: 2,
            flags: 5,
        };
        m.set_jump(1, 2, Some(j))?;
        m.drag_to(&mut a, Selection::Jump((1, 2)), (125, 94), (0, 0), true)?;
        assert_eq!(m.jump(125, 94).unwrap().map, 120);
        assert!(m.jump(1, 2).is_some());
        m.reset_sector(&mut a, 72, 65)?;
        assert!(m.script(&mut a, 72, 65).is_none());
        fs::remove_dir_all(root)?;
        Ok(())
    }
    #[test]
    #[ignore = "requires local Arcanum prototypes"]
    fn installed_copy_and_move_owners_and_scenery() -> Result<()> {
        let mut a = Assets::open(&PathBuf::from(std::env::var("WORLDED_GAME")?), "Arcanum")?;
        let mut m = Map::new(info(), 128, 128, 0)?;
        let initial: Vec<_> = m
            .objects(&mut a, 0, 0)
            .iter()
            .map(|o| (o.x, o.y, o.proto))
            .collect();
        let all = crate::palette::objects(&mut a);
        let proto = |kind| {
            all.iter()
                .find(|p| p.kind == kind && p.art != u32::MAX)
                .unwrap()
        };
        for kind in [3, 2, 16] {
            let p = proto(kind);
            let y = (2..63)
                .find(|&y| {
                    [51, 53, 82]
                        .into_iter()
                        .all(|x| m.hit(&mut a, x, y).is_none())
                })
                .context("test area")?;
            m.place(&mut a, 51, y, p.id, p.art)?;
            if kind != 3 {
                let item = Item {
                    id: [0; 24],
                    slot: -1,
                    proto: proto(5).id,
                };
                m.replace_inventory(&mut a, 51, y, &[item])?;
                let before = m.instance(&mut a, 51, y)?;
                let mut changed = before.clone();
                changed.set(26, before.get(26) + 2)?;
                let bad = Item {
                    proto: u32::MAX,
                    ..item
                };
                assert!(m
                    .edit_with_inventory(&mut a, changed.clone(), &[bad])
                    .is_err());
                assert_eq!(m.instance(&mut a, 51, y)?.bytes()?, before.bytes()?);
                let items = m.inventory(&mut a, 51, y)?;
                m.edit_with_inventory(&mut a, changed, &items)?;
                m.selected = None;
                assert_eq!(m.instance(&mut a, 51, y)?.get(26), before.get(26) + 2);
            }
            let source = m.drag_target(&mut a, 51, y).unwrap();
            m.drag_to(&mut a, source, (82, y), (5, 4), true)?;
            let id = m.instance(&mut a, 82, y)?.object_id();
            if kind != 3 {
                assert_ne!(id, m.instance(&mut a, 51, y)?.object_id());
                assert_ne!(
                    m.inventory(&mut a, 82, y)?[0].id,
                    m.inventory(&mut a, 51, y)?[0].id
                );
            }
            let copied = m.drag_target(&mut a, 82, y).unwrap();
            m.drag_to(&mut a, copied, (53, y), (-9, 2), false)?;
            assert!(m.hit(&mut a, 82, y).is_none());
            let moved = m.instance(&mut a, 53, y)?;
            assert_eq!(moved.obj.offset_x, if kind == 16 { 0 } else { -9 });
            assert_eq!(moved.object_id(), id);
            assert_eq!(moved.obj.x, 53);
            assert_eq!(moved.obj.proto, p.id);
            if kind != 3 {
                assert_eq!(m.inventory(&mut a, 53, y)?.len(), 1);
            }
        }
        m.reset_sector(&mut a, 53, 35)?;
        assert_eq!(
            initial,
            m.objects(&mut a, 0, 0)
                .iter()
                .map(|o| (o.x, o.y, o.proto))
                .collect::<Vec<_>>()
        );
        Ok(())
    }
}
