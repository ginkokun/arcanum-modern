//! A review item represents a single ground, roof or collision cell, or
//! all changes to one object. Keep object fields and their move together.
use super::*;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, serde::Serialize)]
pub struct PatchRow {
    pub key: String,
    pub x: i32,
    pub y: i32,
    pub prototype: Option<u32>,
    pub changes: Vec<String>,
}

fn sector_xy(id: u64) -> (i32, i32) {
    ((id & 0x3ffffff) as i32, (id >> 26) as i32)
}
impl Operation {
    fn key(&self) -> String {
        let t = &self.target;
        if matches!(self.kind, 5..=7) {
            format!("{}:{}:{}", KINDS[self.kind], self.sector, self.index)
        } else if t.mobile.is_some() {
            format!("mobile:{}", t.guid)
        } else if let Some(n) = t.ordinal {
            format!("static:{}:{n}", self.sector)
        } else {
            format!("new:{}:{}", self.sector, t.slot.unwrap_or_default())
        }
    }
    fn at(&self) -> (i32, i32) {
        if !matches!(self.kind, 5..=7) {
            return self.target.at;
        }
        let (sx, sy) = sector_xy(self.sector);
        let step = if self.kind == 6 { 4 } else { 1 };
        let width = 64 / step;
        let i = self.index as i32;
        (sx * 64 + (i % width) * step, sy * 64 + (i / width) * step)
    }
    fn description(&self) -> String {
        let before = self.before[0];
        let after = self.after[0];
        match self.kind {
            1 => "Add object".into(),
            2 => format!(
                "Move  {}, {} → {}, {}",
                before as u32,
                before >> 32,
                after as u32,
                after >> 32
            ),
            3 => format!("{}  {} → {}", self.field, before as i32, after as i32),
            4 => format!("Flags {:#x}  {before:#x} → {after:#x}", self.mask),
            5 | 6 => format!(
                "{}  {before:#010x} → {after:#010x}",
                if self.kind == 5 { "Ground" } else { "Roof" }
            ),
            7 => if after == 0 {
                "Unblock tile"
            } else {
                "Block tile"
            }
            .into(),
            _ => "Hide scenery".into(),
        }
    }
}
impl Update {
    pub fn rows(&self) -> Vec<PatchRow> {
        self.operations
            .chunk_by(|x, y| x.key() == y.key())
            .map(|ops| {
                let first = &ops[0];
                let (x, y) = first.at();
                PatchRow {
                    key: first.key(),
                    x,
                    y,
                    prototype: (first.target.prototype != 0).then_some(first.target.prototype),
                    changes: ops.iter().map(Operation::description).collect(),
                }
            })
            .collect()
    }
    fn check_keys(&self, keys: &BTreeSet<String>) -> Result<()> {
        ensure!(!keys.is_empty(), "Choose at least one change");
        let all: BTreeSet<_> = self.operations.iter().map(Operation::key).collect();
        ensure!(
            keys.is_subset(&all),
            "Selection no longer matches the campaign. Refresh changes."
        );
        Ok(())
    }
    pub fn selected(mut self, keys: &BTreeSet<String>) -> Result<Self> {
        self.check_keys(keys)?;
        self.operations.retain(|op| keys.contains(&op.key()));
        let files: BTreeSet<_> = self.operations.iter().map(|o| o.payload.as_str()).collect();
        self.files.retain(|path, _| files.contains(path.as_str()));
        Ok(self)
    }
}
impl Map {
    /// Work on a checkpoint. Only swap the result into the document after
    /// checking that all unselected operations can still be exported.
    pub(crate) fn without_patch_rows(
        &self,
        a: &mut Assets,
        keys: &BTreeSet<String>,
    ) -> Result<Map> {
        let mut next = self.checkpoint();
        let update = next.campaign_update(a, "review")?;
        update.check_keys(keys)?;
        let mut sectors: BTreeMap<u64, Vec<&Operation>> = BTreeMap::new();
        let mut retained = BTreeSet::new();
        let mut count = 0;
        for ops in update.operations.chunk_by(|x, y| x.key() == y.key()) {
            let op = &ops[0];
            if keys.contains(&op.key()) {
                sectors.entry(op.sector).or_default().push(op);
            } else {
                count += ops.len();
                if op.target.mobile.is_none() {
                    retained.insert(op.sector);
                }
            }
        }
        for (id, ops) in sectors {
            let (sx, sy) = sector_xy(id);
            for op in &ops {
                if let Some(file) = &op.target.mobile {
                    let list = next.mobile.get_mut(&id).context("Missing mobile list")?;
                    let i = list
                        .iter()
                        .position(|v| &v.name == file)
                        .context("Missing mobile")?;
                    if op.kind == 1 {
                        list.remove(i);
                    } else {
                        let path = format!("maps/{}/{file}", update.map);
                        let old = Instance::from_bytes(a.read(&path)?, a)?;
                        ensure!(
                            guid(&old)? == op.target.guid && sector_of(old.obj)? == id,
                            "Mobile identity changed"
                        );
                        list[i].obj = old.obj;
                    }
                    next.new_mobiles.remove(file);
                }
            }
            // Reload the clean sector with its current mobile index. If the
            // entire SEC change was dropped this also clears dirty flags.
            if !retained.contains(&id) {
                next.sectors.remove(&id);
                continue;
            }
            let original = next.load(a, sx, sy)?;
            let s = next.sector(a, sx, sy)?;
            ensure!(
                s.base_digest == original.base_digest,
                "Sector changed during review"
            );
            s.objects.truncate(s.records.len());
            s.objects
                .extend_from_slice(&original.objects[original.records.len()..]);
            let mut remove = BTreeSet::new();
            let mut restore = BTreeSet::new();
            for op in ops {
                let i = op.index as usize;
                match op.kind {
                    5 => s.put(s.tiles + 4 * i, cell(&original, 5, i)),
                    6 => {
                        let off = s.roofs.context("Missing roof")? + 4 * i;
                        s.put(
                            off,
                            original
                                .roofs
                                .map_or(u32::MAX, |p| original.value(p + 4 * i)),
                        );
                    }
                    7 => {
                        let off = s.blocks.context("Missing collision mask")? + i / 8;
                        let mask = 1u8 << (i % 8);
                        s.bytes[off] =
                            (s.bytes[off] & !mask) | ((cell(&original, 7, i) as u8) << (i % 8));
                    }
                    _ if op.target.mobile.is_none() => {
                        if let Some(slot) = op.target.slot {
                            remove.insert(slot);
                        }
                        if let Some(n) = op.target.ordinal {
                            restore.insert(n);
                        }
                    }
                    _ => {}
                }
            }
            for i in remove.into_iter().rev() {
                s.remove_object(i)?;
            }
            for ordinal in restore {
                let i = original
                    .ordinals
                    .iter()
                    .position(|n| *n == Some(ordinal))
                    .context("Original record unavailable")?;
                let obj = original.objects[i];
                let pos = s.insert_ordered(obj, static_data(&original, i), &obj);
                s.ordinals[pos] = Some(ordinal);
            }
        }
        if count > 0 {
            let check = next.campaign_update(a, "review")?;
            ensure!(
                check.operations.len() == count,
                "Reversion would affect another edit"
            );
        }
        Ok(next)
    }
}
