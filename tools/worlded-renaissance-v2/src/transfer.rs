//! Selector drop into a container or NPC (0040FE50 / 00411C80).
use super::*;

enum Transfer {
    Drag { copy: bool, equip: bool },
    Spill,
}

// A damaged chest can release hundreds of items onto the same pile.
// Keep its grid and object records for the whole operation, then write
// each changed record once. Ordinary drag-and-drop uses a single insert.
pub(in crate::map) struct TransferTarget {
    owner: Instance,
    field: usize,
    stock: restock::Stock,
    original_count: usize,
    grid_ready: bool,
    remove: Vec<(u64, String, bool)>,
}

impl TransferTarget {
    fn new(map: &Map, a: &mut Assets, owner: Instance) -> Result<Self> {
        let field = list_field(&owner)?;
        let mut stock = restock::Stock::new(&owner, a);
        for (item, existing) in map.contents(a, &owner)? {
            stock.items.push((filename(&item.id)?, existing));
        }
        Ok(Self {
            owner,
            field,
            original_count: stock.items.len(),
            stock,
            grid_ready: false,
            remove: Vec::new(),
        })
    }

    pub(in crate::map) fn commit(mut self, map: &mut Map, a: &mut Assets) -> Result<()> {
        let mut refs = Vec::with_capacity(self.stock.items.len());
        let mut writes = Vec::new();
        for (name, item) in self.stock.items {
            refs.push((refs.len(), item.object_id().to_vec()));
            let bytes = item.bytes()?;
            if bytes != item.original {
                writes.push((name, bytes));
            }
        }
        if refs.len() != self.original_count {
            self.owner.set(self.field - 1, refs.len().try_into()?)?;
            self.owner.set_array(self.field, &refs)?;
        }
        map.update_instance(a, self.owner)?;
        for (key, name, merged) in self.remove {
            let list = map.mobile.get_mut(&key).context("missing source sector")?;
            let pos = list
                .iter()
                .position(|m| m.name == name)
                .context("missing transferred item")?;
            list.remove(pos);
            if let Some(Ok(sector)) = map.sectors.get_mut(&key) {
                sector.objects.remove(sector.records.len() + pos);
            }
            if merged {
                map.forget_item(a, &name);
            }
        }
        map.new_mobiles.extend(writes);
        Ok(())
    }
}

impl Map {
    // Identify both objects by sprite so a dropped item and its owner may
    // occupy the very same tile. No mutation until the records are complete.
    fn transfer_index(&mut self, a: &mut Assets, o: Object) -> Result<usize> {
        self.sector(a, o.x >> 6, o.y >> 6)?
            .objects
            .iter()
            .rposition(|other| *other == o)
            .context("changed drop target")
    }

    pub fn transfer_item(
        &mut self,
        a: &mut Assets,
        from: Object,
        to: Object,
        copy: bool,
        equip: bool,
    ) -> Result<bool> {
        self.transfer_at(a, from, to, ((to.x, to.y), (0, 0)), copy, equip)
    }

    pub(crate) fn transfer_at(
        &mut self,
        a: &mut Assets,
        from: Object,
        to: Object,
        drop_position: ((i32, i32), (i32, i32)),
        copy: bool,
        equip: bool,
    ) -> Result<bool> {
        if !(5..=14).contains(&from.kind) || !matches!(to.kind, 2 | 16) {
            return Ok(false);
        }
        let index = self.transfer_index(a, from)?;
        let target = self.transfer_index(a, to)?;
        let owner = self.instance_at(a, to.x >> 6, to.y >> 6, target)?;
        let mut inventory = TransferTarget::new(self, a, owner)?;
        let accepted = self.transfer_indexed(
            a,
            (from, index),
            &mut inventory,
            drop_position,
            Transfer::Drag { copy, equip },
        )?;
        if accepted {
            inventory.commit(self, a)?;
        }
        Ok(accepted)
    }

    // Duplicate sprites can share a tile. Identify each item and pile
    // by its mobile file instead of matching the displayed object.
    pub(in crate::map) fn collect_drop(
        &mut self,
        a: &mut Assets,
        (x, y): (i32, i32),
        item: &str,
        pile: &str,
        targets: &mut HashMap<String, TransferTarget>,
        original: Option<((i32, i32), (i32, i32))>,
    ) -> Result<bool> {
        let (sx, sy) = (x >> 6, y >> 6);
        let start = self.sector(a, sx, sy)?.records.len();
        let list = self
            .mobile
            .get(&sector_id(sx, sy))
            .context("missing dropped objects")?;
        let pos = |name: &str| {
            list.iter()
                .position(|m| m.name == name)
                .context("missing dropped object")
        };
        let index = pos(item)?;
        let from = list[index].obj;
        let target = start + pos(pile)?;
        let inventory = match targets.entry(pile.to_owned()) {
            std::collections::hash_map::Entry::Vacant(slot) => {
                let owner = self.instance_at(a, sx, sy, target)?;
                slot.insert(TransferTarget::new(self, a, owner)?)
            }
            std::collections::hash_map::Entry::Occupied(slot) => slot.into_mut(),
        };
        let (position, mode) = match original {
            Some(p) => (p, Transfer::Spill),
            None => (
                ((x, y), (from.offset_x, from.offset_y)),
                Transfer::Drag {
                    copy: false,
                    equip: false,
                },
            ),
        };
        self.transfer_indexed(a, (from, start + index), inventory, position, mode)
    }

    fn transfer_indexed(
        &mut self,
        a: &mut Assets,
        (from, index): (Object, usize),
        target: &mut TransferTarget,
        drop_position: ((i32, i32), (i32, i32)),
        mode: Transfer,
    ) -> Result<bool> {
        let copy = matches!(mode, Transfer::Drag { copy: true, .. });
        let equip = matches!(mode, Transfer::Drag { equip: true, .. });
        let (sx, sy) = (from.x >> 6, from.y >> 6);
        let source_key = sector_id(sx, sy);
        let mut child = self.instance_at(a, sx, sy, index)?;
        let Target::Mobile(name) = &child.source else {
            return Ok(false);
        };
        let name = name.clone();
        let pos = index
            .checked_sub(self.sector(a, sx, sy)?.records.len())
            .context("invalid item index")?;
        ensure!(
            self.mobile
                .get(&source_key)
                .and_then(|v| v.get(pos))
                .is_some_and(|m| m.name == name),
            "item moved during drag"
        );
        let owner = &mut target.owner;
        let stock = &mut target.stock;
        let field = target.field;
        if !stock.can_carry(&child, stock.items.iter().map(|(_, item)| item)) {
            return Ok(false);
        }
        let stack_target = stack_fields(&child).and_then(|fields| {
            stock
                .items
                .iter()
                .position(|(_, i)| i.obj.proto == from.proto)
                .map(|i| (fields, i))
        });
        if !target.grid_ready && (stack_target.is_none() || matches!(mode, Transfer::Spill)) {
            for (_, existing) in &stock.items {
                if (0..1000).contains(&existing.get(94)) {
                    stock
                        .grid
                        .reserve(a, existing, Some(existing.get(94) as usize))?;
                }
            }
            target.grid_ready = true;
        }
        if let Some(((qty, handle), i)) = stack_target {
            // 0048F770 checks for an empty rectangle before 0048EEC0,
            // even for gold. A merge itself does not occupy that rectangle.
            if matches!(mode, Transfer::Spill)
                && Grid(stock.grid.0.clone()).reserve(a, &child, None).is_err()
            {
                return Ok(false);
            }
            let stack = &mut stock.items[i].1;
            stack.set(
                qty,
                stack
                    .get(qty)
                    .checked_add(child.get(qty))
                    .context("stack overflow")?,
            )?;
            if field == 238 {
                owner.set_ref(handle, stack.object_id())?;
            }
            if !copy {
                target.remove.push((source_key, name, true));
            }
            return Ok(true);
        }
        let Ok(slot) = stock.grid.reserve(a, &child, None) else {
            return Ok(false);
        };
        let name = if copy {
            let (guid, name) = mobile::new_id()?;
            ensure!(
                !self.new_mobiles.contains_key(&name)
                    && !a.contains(&format!("maps/{}/{name}", self.info.name)),
                "duplicate mobile"
            );
            child.current.header[36..52].copy_from_slice(&guid);
            name
        } else {
            name
        };
        pickup(&mut child, owner)?;
        let ((x, y), (dx, dy)) = drop_position;
        let mut location = vec![1];
        location.extend(x.to_le_bytes());
        location.extend(y.to_le_bytes());
        child.current.set(2, location)?;
        child.set_explicit(3, dx)?;
        child.set_explicit(4, dy)?;
        child.set_explicit(94, slot as i32)?;
        if field == 238 {
            if let Some((_, handle)) = stack_fields(&child) {
                owner.set_ref(handle, child.object_id())?;
            }
        }
        if !copy {
            target.remove.push((source_key, name.clone(), false));
        }
        stock.append(a, owner, name, child)?;
        if equip && owner.obj.kind == 16 {
            stock.equip_last(a, owner)?;
        }
        Ok(true)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn encumbrance_follows_weight_thresholds_and_clears_on_drop() -> Result<()> {
        use crate::map::{instances::tests::prototype_bytes, levels};
        let temp = tempfile::tempdir()?;
        let root = temp.path();
        for folder in ["terrain", "rules", "proto"] {
            fs::create_dir_all(root.join("data").join(folder))?;
        }
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        fs::write(
            root.join("data/rules/effect.mes"),
            b"{158}{speed -2}{75}{st -2}",
        )?;
        fs::write(
            root.join("data/rules/userlevel.mes"),
            b"{1}{st 20, dx 20, cn 20, wp 20}",
        )?;
        fs::write(root.join("data/rules/xp_level.mes"), b"{25}{236500}")?;
        fs::create_dir_all(root.join("modules/demo/rules"))?;
        fs::write(
            root.join("modules/demo/rules/userlevel.mes"),
            b"{1}{dx 20, cn 20, wp 20}",
        )?;
        for (kind, id, art) in [(5, 6049, 0x60080080), (16, 17087, 0x20002000)] {
            fs::write(
                root.join(format!("data/proto/{id:06} - object.pro")),
                prototype_bytes(kind, id, art)?,
            )?;
        }
        let mut a = Assets::open(root, "demo")?;
        let info = MapInfo {
            id: 1,
            name: "weight".into(),
            x: 64,
            y: 64,
        };
        let mut map = Map::new(info.clone(), 128, 128, 0)?;
        map.place(&mut a, 64, 64, 17087, 0x20002000)?;
        let mut npc = map.instance(&mut a, 64, 64)?;
        npc.put_array_int(220, 0, 8)?;
        npc.put_array_int(220, 1, 8)?;
        npc.put_array_int(228, 0, 75)?;
        npc.put_array_int(229, 0, 2)?;
        assert_eq!(levels::effective(&npc, &mut a, 8), 3000);
        map.update_instance(&mut a, npc)?;
        let check = |owner: &Instance, a: &mut Assets, count: usize| -> Result<()> {
            for (field, first, extra) in [(228, 75i32, 158i32), (229, 2, 5)] {
                let rows = owner.array(field)?;
                assert_eq!(rows.len(), 1 + count);
                for (i, (index, value)) in rows.iter().enumerate() {
                    assert_eq!(*index, i);
                    assert_eq!(*value, (if i == 0 { first } else { extra }).to_le_bytes());
                }
            }
            assert_eq!(
                levels::effective(owner, a, 11),
                (8 - 2 * count as i32).max(1)
            );
            Ok(())
        };
        // At exactly 15, 45 and 90 percent WorldEd saves 1, 3 and 8 effects.
        for (weight, count) in [(449, 0), (1, 1), (900, 3), (1350, 8)] {
            map.place(&mut a, 63, 64, 6049, 0x60080080)?;
            let mut item = map.instance(&mut a, 63, 64)?;
            item.set(89, weight)?;
            let from = item.obj;
            map.update_instance(&mut a, item)?;
            let to = map.instance(&mut a, 64, 64)?.obj;
            assert!(map.transfer_item(&mut a, from, to, false, false)?);
            check(&map.instance(&mut a, 64, 64)?, &mut a, count)?;
        }
        // The global scheme raises strength while all four items stay in place.
        let mut leveled = map.instance(&mut a, 64, 64)?;
        leveled.set(245, 1)?;
        levels::set_level_on_map(Some(&map), &mut leveled, &mut a, 25)?;
        assert_eq!(levels::effective(&leveled, &mut a, 8), 9000);
        for (field, values) in [(228, [75i32, 330, 64, 158, 158]), (229, [2, 9, 0, 5, 5])] {
            let rows = leveled.array(field)?;
            assert_eq!(rows.len(), values.len());
            for (i, v) in values.into_iter().enumerate() {
                assert_eq!(rows[i], (i, v.to_le_bytes().to_vec()));
            }
        }
        let dir = root.join("modules/demo");
        map.save_registered(&mut a, &dir, None)?;
        let mut map = Map::open(&mut a, info)?;
        let mut items = map.inventory(&mut a, 64, 64)?;
        items.pop();
        map.replace_inventory(&mut a, 64, 64, &items)?;
        check(&map.instance(&mut a, 64, 64)?, &mut a, 3)?;
        map.drop_inventory(&mut a, 64, 64)?;
        check(&map.instance_at(&mut a, 1, 1, 0)?, &mut a, 0)?;
        Ok(())
    }

    #[test]
    fn shift_drop_swaps_equipment_and_preserves_drop_coordinates() -> Result<()> {
        use crate::map::instances::tests::prototype_bytes;
        let temp = tempfile::tempdir()?;
        let root = temp.path();
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        fs::create_dir_all(root.join("data/proto"))?;
        for (kind, id, art) in [(5, 6049, 0x60080080), (16, 17087, 0x20002000)] {
            fs::write(
                root.join(format!("data/proto/{id:06} - object.pro")),
                prototype_bytes(kind, id, art)?,
            )?;
        }
        let mut a = Assets::open(root, "demo")?;
        let mut m = Map::new(
            MapInfo {
                id: 1,
                name: "trade".into(),
                x: 64,
                y: 64,
            },
            128,
            128,
            0,
        )?;
        m.place(&mut a, 64, 64, 17087, 0x20002000)?;
        let mut ids = Vec::new();
        // Luminous weapon, ordinary replacement, then a blocked replacement.
        for (x, y, flags, positions, color) in [
            (66, 62, 0x800, &[1004][..], 0xffd6ac),
            (62, 66, 0, &[0, 1004], 0),
            (66, 66, 0x1020, &[0, 1004, 1], 0),
        ] {
            m.place(&mut a, x, y, 6049, 0x60080080)?;
            let mut item = m.instance(&mut a, x, y)?;
            item.set(87, flags)?;
            ids.push(item.object_id());
            let from = item.obj;
            m.update_instance(&mut a, item)?;
            let actor = m.instance(&mut a, 64, 64)?;
            assert!(m.transfer_at(&mut a, from, actor.obj, ((63, 63), (0, 11)), false, true)?);
            let owner = m.instance(&mut a, 64, 64)?;
            assert_eq!(owner.get(280) & 0x40, 0x40);
            assert_eq!(owner.obj.light_color, color);
            let entries = m.contents(&mut a, &owner)?;
            assert_eq!(
                entries.iter().map(|(_, i)| i.get(94)).collect::<Vec<_>>(),
                positions
            );
            assert!(entries.iter().map(|(i, _)| i.id).eq(ids.iter().copied()));
        }
        let dir = root.join("modules/demo");
        m.save(&dir)?;
        a.index_map(&dir, "trade")?;
        let mut loaded = Map::open(&mut a, m.info.clone())?;
        let owner = loaded.instance(&mut a, 64, 64)?;
        assert_eq!(owner.obj.light_art, u32::MAX);
        for (_, child) in loaded.contents(&mut a, &owner)? {
            assert_eq!(child.reference(88), Some(owner.object_id()));
            assert_eq!(
                (child.obj.x, child.obj.y, child.get(3), child.get(4)),
                (63, 63, 0, 11)
            );
            assert_eq!(child.get(14), -1);
            assert_eq!(
                child.array(17)?,
                (0..4).map(|i| (i, vec![255; 4])).collect::<Vec<_>>()
            );
        }
        let mut items = loaded.inventory(&mut a, 64, 64)?;
        assert_eq!(
            items.iter().map(|i| i.slot).collect::<Vec<_>>(),
            [-1, 1004, -1]
        );
        items[0].slot = 1004;
        items[1].slot = -1;
        loaded.replace_inventory(&mut a, 64, 64, &items)?;
        let lit = loaded.instance(&mut a, 64, 64)?;
        assert_eq!(
            (lit.obj.light_art, lit.obj.light_color),
            (0x90080000, 0xffd6ac)
        );
        loaded.drop_inventory(&mut a, 64, 64)?;
        let npc = loaded
            .objects(&mut a, 1, 1)
            .iter()
            .find(|o| o.kind == 16)
            .unwrap();
        assert_eq!((npc.light_art, npc.light_color), (u32::MAX, 0));

        // Deleting the selected lit owner changes its appearance while
        // spilling the weapons. The original selection must still be removed.
        let mut erased = Map::open(&mut a, m.info.clone())?;
        erased.replace_inventory(&mut a, 64, 64, &items)?;
        erased.selected = Some(erased.instance(&mut a, 64, 64)?.obj);
        erased.delete_object(&mut a, 64, 64)?;
        assert_eq!(erased.objects(&mut a, 1, 1).len(), 3);
        for (i, id) in ids.iter().rev().enumerate() {
            let item = erased.instance_at(&mut a, 1, 1, i)?;
            assert_eq!(item.object_id(), *id);
            assert_eq!(item.get(94), -1);
            assert_eq!(item.reference(88), Some(owner.object_id()));
            assert_eq!(item.get(19) & 0x1000, 0);
        }
        let removed = dir.join("maps/trade").join(filename(&owner.object_id())?);
        assert!(removed.exists());
        erased.save(&dir)?;
        assert!(!removed.exists());
        assert!(removed.with_extension("del").exists());
        a.index_map(&dir, "trade")?;
        let mut reloaded = Map::open(&mut a, m.info.clone())?;
        let objects = reloaded.objects(&mut a, 1, 1);
        assert_eq!(objects.len(), 3);
        assert!(objects
            .iter()
            .all(|obj| obj.kind == 5 && obj.flags & 0x1000 == 0));
        Ok(())
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_transfer_item() -> Result<()> {
        let root = PathBuf::from(std::env::var("WORLDED_GAME")?);
        let module = std::env::var("WORLDED_MODULE").unwrap_or_else(|_| "Arcanum".into());
        let mut a = Assets::open(&root, &module)?;
        let mut m = Map::new(
            MapInfo {
                id: 0,
                name: "transfer".into(),
                x: 65,
                y: 66,
            },
            128,
            128,
            0,
        )?;
        let protos = crate::palette::objects(&mut a);
        let chest = protos.iter().find(|p| p.id == 3044).unwrap();
        let weapon = protos.iter().find(|p| p.kind == 5).unwrap();
        let gold = protos.iter().find(|p| p.kind == 8).unwrap();
        m.place(&mut a, 65, 66, chest.id, chest.art)?;
        m.place(&mut a, 11, 12, weapon.id, weapon.art)?;
        let owner = m.hit(&mut a, 65, 66).unwrap();
        let mut item = m.instance(&mut a, 11, 12)?;
        item.set(89, 33)?;
        let id = item.object_id();
        m.update_instance(&mut a, item)?;
        let from = m.hit(&mut a, 11, 12).unwrap();
        assert!(!m.transfer_item(&mut a, owner, from, false, false)?);
        assert!(m.transfer_item(&mut a, from, owner, true, true)?);
        let dupe = m.inventory(&mut a, 65, 66)?[0];
        assert_ne!(dupe.id, id);
        assert_eq!(m.instance(&mut a, 11, 12)?.object_id(), id);
        assert!(m.transfer_item(&mut a, from, owner, false, false)?);
        assert_ne!(m.hit(&mut a, 11, 12), Some(from));
        let mut brush = m.prototype_brush(&mut a, gold, None, 37)?;
        brush.position((65, 66), (-2, 3));
        m.commit_brush(&mut a, brush)?;
        let coins = m.hit(&mut a, 65, 66).unwrap();
        assert!(m.transfer_item(&mut a, coins, owner, true, false)?);
        assert!(m.transfer_item(&mut a, coins, owner, false, false)?);
        // Shift-drop uses the first legal equipment slot on a critter.
        let npc = protos
            .iter()
            .filter(|p| p.kind == 16)
            .map(|p| m.protos.load(&mut a, p.id))
            .find(|o| o.flags & 0x3200 == 0 && o.art >> 28 == 2)
            .context("no humanoid")?;
        m.place(&mut a, 70, 71, npc.proto, npc.art)?;
        let actor = m.instance(&mut a, 70, 71)?;
        let weapon = protos
            .iter()
            .filter(|p| p.kind == 5)
            .find(|p| {
                Instance::prototype(&mut a, p.id).is_ok_and(|item| {
                    can_wield(&mut a, &actor, &item, 1004, &[])
                        && item_weight(&item, crate::map::levels::effective(&actor, &mut a, 16))
                            <= i64::from(crate::map::levels::effective(&actor, &mut a, 8))
                })
            })
            .context("no matching weapon")?;
        m.place(&mut a, 73, 71, weapon.id, weapon.art)?;
        let source = m.hit(&mut a, 73, 71).context("missing weapon")?;
        assert!(m.transfer_item(&mut a, source, actor.obj, false, true)?);
        assert_eq!(m.inventory(&mut a, 70, 71)?[0].slot, 1004);
        let dir = std::env::temp_dir().join(format!("worlded-transfer-{}", std::process::id()));
        fs::create_dir(&dir)?;
        m.save(&dir)?;
        a.index_map(&dir, "transfer")?;
        let mut loaded = Map::open(&mut a, m.info.clone())?;
        let owner = loaded.instance(&mut a, 65, 66)?;
        let children = loaded.contents(&mut a, &owner)?;
        assert_eq!(loaded.inventory(&mut a, 70, 71)?[0].slot, 1004);
        assert_eq!(children.len(), 3);
        assert_eq!(children[0].0, dupe);
        assert_eq!(children[1].0.id, id);
        assert_eq!(children[0].1.get(89), 33);
        assert_eq!(children[1].1.get(89), 33);
        assert_eq!(children[2].1.get(165), 74);
        assert!(children.iter().all(|(_, c)| c.obj.flags & 0x1000 != 0));
        assert_ne!(loaded.hit(&mut a, 11, 12), Some(from));
        fs::remove_dir_all(dir)?;
        Ok(())
    }
}
