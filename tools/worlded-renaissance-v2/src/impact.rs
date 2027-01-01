//! Review inherited values before writing a module-wide prototype override.
use super::*;
use serde::Serialize;
use sha2::{Digest, Sha256};
use std::collections::BTreeSet;

#[derive(Serialize)]
pub(crate) struct Change {
    pub field: usize,
    pub name: &'static str,
    pub before: String,
    pub after: String,
    pub inherited: usize,
}
#[derive(Default, Serialize)]
pub(crate) struct Counts {
    pub name: String,
    pub uses: usize,
    pub affected: usize,
}
#[derive(Serialize)]
pub(crate) struct Impact {
    pub proto: u32,
    pub changes: Vec<Change>,
    pub maps: Vec<Counts>,
    pub scanned: usize,
    pub errors: Vec<String>,
    pub confirmation: String,
}
fn describe(field: usize, value: &[u8]) -> String {
    if field_type(field) == Type::Int && value.len() == 4 {
        i32::from_le_bytes(value.try_into().unwrap()).to_string()
    } else {
        format!(
            "{} bytes ({:08x})",
            value.len(),
            u32::from_le_bytes(Sha256::digest(value)[..4].try_into().unwrap())
        )
    }
}

impl Instance {
    pub(crate) fn impact(
        &self,
        a: &mut Assets,
        maps: &[MapInfo],
        open: Vec<Map>,
        cancelled: impl Fn() -> bool,
    ) -> Result<Impact> {
        ensure!(self.current.proto, "Select a prototype");
        let before = Record::parse(&self.original)?;
        let mut report = Impact {
            proto: self.obj.proto,
            changes: self
                .current
                .values
                .iter()
                .filter_map(|(&field, after)| {
                    let old = before.values.get(&field)?;
                    (old != after).then(|| Change {
                        field,
                        name: crate::operations::OBJECT_FIELDS
                            .get(field)
                            .copied()
                            .unwrap_or("UNKNOWN"),
                        before: describe(field, old),
                        after: describe(field, after),
                        inherited: 0,
                    })
                })
                .collect(),
            maps: vec![],
            scanned: 0,
            errors: vec![],
            confirmation: String::new(),
        };
        let mut seen = BTreeSet::new();
        for mut m in open {
            seen.insert(m.info.name.to_ascii_lowercase());
            report.scan(a, &mut m, &cancelled)?;
        }
        for info in maps {
            ensure!(!cancelled(), "Review cancelled");
            if seen.insert(info.name.to_ascii_lowercase()) {
                match Map::open(a, info.clone()) {
                    Ok(mut m) => report.scan(a, &mut m, &cancelled)?,
                    Err(e) => report.errors.push(format!("{} · {e:#}", info.name)),
                }
            }
        }
        report.maps.sort_by(|l, r| l.name.cmp(&r.name));
        let mut hash = Sha256::new();
        hash.update(&self.original);
        hash.update(self.bytes()?);
        hash.update(serde_json::to_vec(&report)?);
        report.confirmation = format!("{:x}", hash.finalize());
        Ok(report)
    }
}

impl Impact {
    fn record(&mut self, counts: &mut Counts, bytes: &[u8]) -> Result<()> {
        if bytes.get(12..16) != Some(&self.proto.to_le_bytes()) {
            return Ok(());
        }
        let record = Record::parse(bytes)?;
        counts.uses += 1;
        let mut affected = false;
        for change in &mut self.changes {
            if !record.values.contains_key(&change.field) {
                affected = true;
                change.inherited += 1;
            }
        }
        counts.affected += usize::from(affected);
        Ok(())
    }
    fn scan(&mut self, a: &mut Assets, m: &mut Map, cancelled: &impl Fn() -> bool) -> Result<()> {
        let mut counts = Counts {
            name: m.info.name.clone(),
            ..Default::default()
        };
        // Static records belong to sectors. Read MOB files separately to
        // include carried items and never count the rendered mobile twice.
        for (sx, sy) in m.populated_sectors() {
            ensure!(!cancelled(), "Review cancelled");
            match m.sector(a, sx, sy) {
                Ok(s) => {
                    if s.records.is_empty() {
                        continue;
                    }
                    let base = s.bytes.len() - 4 - s.object_bytes;
                    for range in &s.records {
                        self.record(&mut counts, &s.bytes[base + range.start..base + range.end])?;
                    }
                }
                Err(e) => self
                    .errors
                    .push(format!("{} ({sx}, {sy}) · {e:#}", m.info.name)),
            }
        }
        let files: BTreeSet<_> = m
            .mobile_digests
            .keys()
            .filter_map(|p| p.rsplit('/').next())
            .chain(m.new_mobiles.keys().map(String::as_str))
            .filter(|n| n.ends_with(".mob"))
            .collect();
        for name in files {
            ensure!(!cancelled(), "Review cancelled");
            if m.new_mobiles
                .contains_key(&format!("{}.del", name.trim_end_matches(".mob")))
            {
                continue;
            }
            match m
                .mobile_record(a, name)
                .and_then(|b| self.record(&mut counts, &b))
            {
                Ok(()) => {}
                Err(e) => self.errors.push(format!("{name} · {e:#}")),
            }
        }
        self.scanned += 1;
        if counts.uses > 0 {
            self.maps.push(counts);
        }
        Ok(())
    }
}

impl crate::document::Document {
    pub(crate) fn write_prototype(&mut self, edit: Instance) -> Result<()> {
        ensure!(
            valid_name(&self.module) && !self.campaign(),
            "Choose an editable module"
        );
        ensure!(
            !self.history.in_transaction(),
            "Finish the map transaction before editing a prototype"
        );
        let id = edit.obj.proto;
        let dir = self.root.join("modules").join(&self.module);
        edit.save_prototype(&mut self.assets, &dir)?;
        self.pending_pack = true;
        self.history.prototype_changed(id);
        if let Some(m) = &mut self.map {
            m.invalidate_prototype(&mut self.assets, id)?;
        }
        self.renderer = Default::default();
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{commands_api::Session, document::Document};
    use serde_json::json;

    #[test]
    fn module_edit_requires_a_current_preview_and_preserves_overrides() -> Result<()> {
        let root = tempfile::tempdir()?;
        let data = root.path().join("data");
        fs::create_dir_all(data.join("proto"))?;
        fs::create_dir_all(data.join("terrain"))?;
        fs::write(data.join("terrain/terrain.mes"), b"{0}{grass}")?;
        for (kind, id, art) in [
            (2, 3001, 0x70000000),
            (5, 5050, 0x60000000),
            (0, 1020, 0x10000000),
        ] {
            fs::write(
                data.join(format!("proto/{id:06} - object.pro")),
                super::super::tests::prototype_bytes(kind, id, art)?,
            )?;
        }
        let mut d = Document::open(root.path(), "Demo")?;
        d.blank()?;
        d.edit_map("Place", |m, a, _| {
            m.place(a, 65, 66, 3001, 0x70000000)?;
            m.replace_inventory(
                a,
                65,
                66,
                &[inventory::Item {
                    id: [0; 24],
                    proto: 5050,
                    slot: -1,
                }],
            )?;
            for x in [63, 64] {
                m.place(a, x, 66, 1020, 0x10000000)?;
            }
            Ok(())
        })?;
        let mut s = Session::default();
        let change = |id: u32, key: Option<&str>| {
            serde_json::from_value(
                json!({"op":"edit_prototype","proto":id,"fields":[{"field":12,"value":85}],"confirmation":key}),
            )
        };
        let carried = s.execute(&mut d, change(5050, None)?)?;
        assert_eq!(carried["impact"]["maps"][0]["uses"], 1);
        let first = s.execute(&mut d, change(1020, None)?)?;
        assert_eq!(first["impact"]["changes"][0]["inherited"], 2);
        let key = first["impact"]["confirmation"].as_str().unwrap();
        assert!(s.execute(&mut d, change(1020, Some(key))?).is_err());
        s.allow_save = true;
        d.edit_map("Override", |m, a, _| {
            let mut wall = m.instance(a, 63, 66)?;
            wall.set_explicit(12, 100)?;
            m.update_instance(a, wall)
        })?;
        assert!(s.execute(&mut d, change(1020, Some(key))?).is_err());
        let next = s.execute(&mut d, change(1020, None)?)?;
        assert_eq!(next["impact"]["changes"][0]["inherited"], 1);
        assert_eq!(next["impact"]["maps"][0]["affected"], 1);
        let key = next["impact"]["confirmation"].as_str().unwrap();
        s.execute(&mut d, change(1020, Some(key))?)?;
        let scale = |d: &mut Document, x| -> Result<i32> {
            Ok(d.map
                .as_mut()
                .unwrap()
                .instance(&mut d.assets, x, 66)?
                .get(12))
        };
        assert_eq!(scale(&mut d, 63)?, 100);
        assert_eq!(scale(&mut d, 64)?, 85);
        d.undo()?;
        assert_eq!(scale(&mut d, 63)?, 85);
        d.redo()?;
        assert_eq!(scale(&mut d, 63)?, 100);
        assert_eq!(
            Instance::prototype(&mut Assets::open(root.path(), "Demo")?, 1020)?.get(12),
            85
        );
        assert_eq!(
            Instance::prototype(&mut Assets::open(root.path(), "")?, 1020)?.get(12),
            100
        );
        Ok(())
    }
}
