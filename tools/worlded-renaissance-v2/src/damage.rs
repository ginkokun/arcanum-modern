//! WorldEd 004102F0 command 40090. Resolve map-wide effects here and
//! single-record effects in Instance::damage.
use super::*;
use crate::map::instances::{inventory::filename, Instance};

impl Map {
    pub fn damage_object(&mut self, a: &mut Assets, mut edit: Instance) -> Result<()> {
        if edit.obj.flags & 1 != 0 {
            return Ok(());
        }
        let point = (edit.obj.x, edit.obj.y);
        if edit.obj.kind == 0 || (edit.obj.kind == 1 && edit.obj.is_static()) {
            return building::damage(self, a, edit.obj);
        }
        // 00452360 returns the on-disk prototype number minus twenty.
        // 0045EB10 exempts the junk pile (basic prototype 3023).
        if edit.obj.kind != 2 || edit.obj.proto == 3023 + 20 {
            edit.damage()?;
            if edit.obj.flags & 1 != 0 {
                return self.remove_destroyed(a, edit);
            }
            return self.update_instance(a, edit);
        }

        // 0045EB10 destroys the chest. 0048BFB0 releases its contents
        // backwards. 0048F770 uses a junk pile once two items share a tile.
        let (x, y) = point;
        let (sx, sy) = (x >> 6, y >> 6);
        let key = sector_id(sx, sy);
        let contents = self.contents(a, &edit)?;
        // All changes stay in this sector. Restore it and the pending
        // records if another container or loose item proves unreadable.
        let objects = self.sector(a, sx, sy)?.objects.clone();
        let mobiles = self.mobile.get(&key).context("missing chest")?.clone();
        let selected = self.selected.replace(edit.obj);
        let writes = self.new_mobiles.clone();
        let result = (|| {
            let target = self.instance(a, x, y)?;
            ensure!(
                target.object_id() == edit.object_id() && target.bytes()? == edit.bytes()?,
                "chest changed"
            );
            self.delete_with_drop(a, x, y)?;
            if contents.is_empty() {
                return Ok(());
            }
            // 0048F770 tries every pile for each item, then collects the
            // loose objects into a new pile if there is another item on the
            // ground. Already dropped objects have ground coordinates. A
            // direct transfer into a pile keeps its inventory coordinates.
            let mut targets = HashMap::new();
            let mut piles = Vec::new();
            let mut loose = Vec::new();
            // Keep sector-list order for flat items and equal-depth piles.
            for entry in &mobiles {
                let obj = entry.obj;
                if (obj.x, obj.y) != point || obj.flags & 0x1001 != 0 {
                    continue;
                }
                if obj.kind == 2 && obj.proto == 3043 {
                    piles.push((obj, entry.name.clone()));
                } else if (5..=14).contains(&obj.kind) {
                    loose.push(entry.name.clone());
                }
            }
            piles.sort_by_key(|(o, _)| (!o.flat, o.depth()));
            let can_create = !a.list("proto/003043").is_empty();
            'items: for (item, child) in contents.iter().rev() {
                let name = filename(&item.id)?;
                let obj = child.obj;
                let origin = Some(((obj.x, obj.y), (obj.offset_x, obj.offset_y)));
                for (_, pile) in &piles {
                    if self.collect_drop(a, point, &name, pile, &mut targets, origin)? {
                        continue 'items;
                    }
                }
                if !loose.is_empty() && can_create {
                    let (obj, pile) = self.new_junk_pile(a, x, y)?;
                    let mut remaining = Vec::new();
                    for entry in loose.drain(..) {
                        if !self.collect_drop(a, point, &entry, &pile, &mut targets, None)? {
                            remaining.push(entry);
                        }
                    }
                    loose = remaining;
                    let collected =
                        self.collect_drop(a, point, &name, &pile, &mut targets, origin)?;
                    let at = piles.partition_point(|(other, _)| {
                        (!other.flat, other.depth()) <= (!obj.flat, obj.depth())
                    });
                    piles.insert(at, (obj, pile));
                    if collected {
                        continue;
                    }
                }
                loose.push(name);
            }
            for inventory in targets.into_values() {
                inventory.commit(self, a)?;
            }
            Ok(())
        })();
        if result.is_err() {
            self.new_mobiles = writes;
            self.mobile.insert(key, mobiles);
            self.sector(a, sx, sy)?.objects = objects;
            self.selected = selected;
        } else {
            self.selected = selected.filter(|o| *o != edit.obj);
        }
        result
    }

    fn new_junk_pile(&mut self, a: &mut Assets, x: i32, y: i32) -> Result<(Object, String)> {
        let proto = Instance::prototype(a, 3043)?;
        let mut obj = proto.obj;
        ensure!(obj.kind == 2, "invalid junk pile");
        (obj.x, obj.y, obj.offset_x, obj.offset_y) = (x, y, 0, 0);
        let (guid, name) = mobile::new_id()?;
        ensure!(
            !self.new_mobiles.contains_key(&name)
                && !a.contains(&format!("maps/{}/{name}", self.info.name)),
            "duplicate mobile"
        );
        // Automatically generated piles inherit offsets and the complete
        // prototype reference, including its reserved bytes.
        let mut pile = Record::parse(&mobile::record(obj, guid)?)?;
        pile.header[4..28].copy_from_slice(&proto.object_id());
        pile.values.remove(&3);
        pile.values.remove(&4);
        pile.header[58] &= !0x0c;
        pile.set(19, obj.flags.to_le_bytes().to_vec())?;
        self.new_mobiles.insert(name.clone(), pile.encode());
        self.sector(a, x >> 6, y >> 6)?.objects.push(obj);
        self.mobile
            .entry(sector_id(x >> 6, y >> 6))
            .or_default()
            .push(Mobile {
                name: name.clone(),
                obj,
                pending: Some(name.clone()),
            });
        Ok((obj, name))
    }
}
