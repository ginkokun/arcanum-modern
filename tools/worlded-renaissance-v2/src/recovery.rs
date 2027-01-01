//! Private per-map recovery data. Paths are derived from the open module.
//! Only game records are restored, never renderer state or arbitrary files.
use super::*;
use base64::{engine::general_purpose::STANDARD as B64, Engine};
use serde::{Deserialize, Serialize};
use std::time::UNIX_EPOCH;

fn stamp(dir: &Path, map: &str) -> Result<[u8; 32]> {
    let path = dir.join("maps").join(map);
    let mut files = BTreeMap::new();
    let mut add = |path: PathBuf| -> Result<()> {
        if path.try_exists()? {
            let meta = path.metadata()?;
            if meta.is_file() {
                files.insert(
                    path.file_name().unwrap().to_string_lossy().to_string(),
                    (
                        meta.len(),
                        meta.modified()?
                            .duration_since(UNIX_EPOCH)
                            .unwrap_or_default()
                            .as_nanos(),
                    ),
                );
            }
        }
        Ok(())
    };
    if path.try_exists()? {
        for entry in fs::read_dir(path)? {
            add(entry?.path())?;
        }
    }
    if let Some(name) = dir.file_name() {
        for suffix in std::iter::once("dat".to_owned()).chain((0..10).map(|i| format!("patch{i}")))
        {
            add(dir.with_file_name(format!("{}.{suffix}", name.to_string_lossy())))?;
        }
    }
    Ok(updates::digest(&serde_json::to_vec(&files)?))
}

#[derive(Serialize, Deserialize)]
struct Change {
    bytes: String,
    ordinals: Vec<Option<u32>>,
    base: [u8; 32],
}
#[derive(Serialize, Deserialize)]
struct Draft {
    version: u32,
    info: MapInfo,
    width: i32,
    height: i32,
    base: u32,
    disk: Option<[u8; 32]>,
    fresh: bool,
    moved: bool,
    set_as_start: bool,
    terrain: Option<String>,
    jumps: Option<Vec<JumpEntry>>,
    blocks: Option<Vec<u64>>,
    reset: HashSet<u64>,
    sectors: BTreeMap<u64, Change>,
    mobiles: BTreeMap<String, String>,
    order: Vec<(String, usize, bool)>,
}
impl Map {
    pub(crate) fn refresh_disk(&mut self, dir: &Path) -> Result<()> {
        self.disk = Some(stamp(dir, &self.info.name)?);
        Ok(())
    }
    pub(crate) fn check_disk(&self, dir: &Path) -> Result<()> {
        if let Some(disk) = self.disk {
            ensure!(
                disk == stamp(dir, &self.info.name)?,
                "Map files changed outside WorldEd. Save a copy or reopen {} before saving.",
                self.info.name
            );
        }
        Ok(())
    }
    pub(crate) fn draft(&self) -> Result<Vec<u8>> {
        let d = Draft {
            version: 1,
            info: self.info.clone(),
            width: self.width,
            height: self.height,
            base: self.terrain.base,
            disk: self.disk,
            fresh: self.fresh,
            moved: self.moved,
            set_as_start: self.set_as_start,
            terrain: if self.fresh || self.terrain_dirty {
                Some(B64.encode(self.terrain.encode(self.width / SIDE, self.height / SIDE)?))
            } else {
                None
            },
            jumps: self.jumps_changed.then(|| self.jumps.clone()),
            blocks: self.world_blocks_changed.then(|| self.world_blocks.clone()),
            reset: self.reset_sectors.clone(),
            sectors: self
                .sectors
                .iter()
                .filter_map(|(&id, s)| {
                    let s = s.as_ref().ok().filter(|s| s.needs_write())?;
                    Some((
                        id,
                        Change {
                            bytes: B64.encode(&s.bytes),
                            ordinals: s.ordinals.clone(),
                            base: s.base_digest,
                        },
                    ))
                })
                .collect(),
            mobiles: self
                .new_mobiles
                .iter()
                .map(|(k, v)| (k.clone(), B64.encode(v)))
                .collect(),
            order: self
                .mobile
                .values()
                .flat_map(|list| list.iter().enumerate())
                .filter(|(_, m)| self.new_mobiles.contains_key(&m.name))
                .map(|(i, m)| (m.name.clone(), i, m.pending.is_some()))
                .collect(),
        };
        let mut writer = ZlibEncoder::new(Vec::new(), Compression::fast());
        serde_json::to_writer(&mut writer, &d)?;
        Ok(writer.finish()?)
    }

    pub(crate) fn recover(&self, assets: &mut Assets, bytes: &[u8]) -> Result<Self> {
        ensure!(!self.has_edits(), "Save the current changes first");
        let mut json = Vec::new();
        ZlibDecoder::new(bytes)
            .take(256 * 1024 * 1024)
            .read_to_end(&mut json)?;
        let d: Draft = serde_json::from_slice(&json)?;
        ensure!(
            d.version == 1
                && d.fresh == self.fresh
                && d.info.name == self.info.name
                && d.info.id == self.info.id
                && d.disk == self.disk,
            "The original map changed. The recovery copy has been kept."
        );
        if let Some(dir) = &assets.module_dir {
            self.check_disk(dir)?;
        }
        let mut m = if self.fresh {
            Self::allocate(d.info.clone(), d.width, d.height, d.base)?
        } else {
            self.checkpoint()
        };
        ensure!(
            (m.width, m.height, m.terrain.base) == (d.width, d.height, d.base)
                && m.inside(d.info.x, d.info.y),
            "Inconsistent map dimensions"
        );
        m.info = d.info;
        m.moved = d.moved;
        m.set_as_start = d.set_as_start;
        if let Some(t) = d.terrain {
            m.terrain
                .decode(&B64.decode(t)?, m.width / SIDE, m.height / SIDE)?;
            m.terrain_dirty = true;
        }
        if let Some(j) = d.jumps {
            m.jumps = j;
            m.jumps_changed = true;
        }
        if let Some(b) = d.blocks {
            m.world_blocks = b;
            m.world_blocks_changed = true;
        }
        let coords = |id: u64| -> Result<(i32, i32)> {
            let sx = (id & 0x3ffffff) as i32;
            let sy = (id >> 26) as i32;
            ensure!(
                sector_id(sx, sy) == id
                    && (0..d.width / SIDE).contains(&sx)
                    && (0..d.height / SIDE).contains(&sy),
                "Invalid sector"
            );
            Ok((sx, sy))
        };
        for id in d.reset {
            coords(id)?;
            m.saved_files.remove(&id);
            m.explicit.remove(&id);
            m.reset_sectors.insert(id);
        }
        let mut touched = HashSet::new();
        for (name, data) in d.mobiles {
            let (stem, ext) = name.rsplit_once('.').context("Missing extension")?;
            ensure!(
                valid_name(stem)
                    && matches!(ext, "mob" | "del")
                    && !stem.ends_with(".sec")
                    && touched.insert(format!("{stem}.mob")),
                "Invalid or duplicate mobile"
            );
            let bytes = B64.decode(data)?;
            if ext == "mob" {
                instances::Record::parse(&bytes)?;
            } else {
                ensure!(bytes == [1], "Invalid mobile marker");
            }
            m.new_mobiles.insert(name, bytes);
        }
        if !touched.is_empty() {
            for entries in m.mobile.values_mut() {
                entries.retain(|e| !touched.contains(&e.name));
            }
            for (name, i, pending) in d.order {
                ensure!(touched.remove(&name), "Unexpected mobile");
                let bytes = m.new_mobiles.get(&name).context("Missing mobile")?;
                let obj = m
                    .protos
                    .instance(assets, &mut bytes.as_slice())?
                    .context("Unavailable mobile prototype")?;
                ensure!(m.inside(obj.x, obj.y), "Mobile out of bounds");
                let list = m
                    .mobile
                    .entry(sector_id(obj.x / SIDE, obj.y / SIDE))
                    .or_default();
                ensure!(i <= list.len(), "Invalid mobile ordering");
                list.insert(
                    i,
                    Mobile {
                        name: name.clone(),
                        obj,
                        pending: pending.then_some(name),
                    },
                );
            }
        }
        for (id, change) in d.sectors {
            let (sx, sy) = coords(id)?;
            let mut s = Sector::decode(B64.decode(change.bytes)?, sx, sy, assets, &mut m.protos)?;
            ensure!(
                s.records.len() == change.ordinals.len(),
                "Sector prototype list changed"
            );
            s.base_digest = change.base;
            s.ordinals = change.ordinals;
            s.dirty = true;
            if let Some(mobile) = m.mobile.get(&id) {
                s.objects.extend(mobile.iter().map(|o| o.obj));
            }
            m.sectors.insert(id, Ok(s));
        }
        Ok(m)
    }
}

impl Map {
    // Before changing the backing store, make each history entry independent
    // of the old files that are about to disappear. Untouched sectors stay lazy.
    pub(crate) fn relative_to(&self, saved: &Self, a: &mut Assets) -> Result<Self> {
        let mut m = self.checkpoint();
        let mut ids = saved.reset_sectors.clone();
        ids.extend(
            saved
                .sectors
                .iter()
                .filter(|(_, r)| r.as_ref().is_ok_and(Sector::needs_write))
                .map(|(&id, _)| id),
        );
        for id in ids {
            let after = saved
                .sectors
                .get(&id)
                .and_then(|s| s.as_ref().ok())
                .filter(|s| s.needs_write());
            let before = m.sectors.get(&id).and_then(|s| s.as_ref().ok());
            if before.is_none() && m.explicit.contains(&id) {
                let mut s = m.load(a, (id & 0x3ffffff) as i32, (id >> 26) as i32)?;
                s.dirty = true;
                m.sectors.insert(id, Ok(s));
            }
            m.saved_files.remove(&id);
            if let Some(after) = after {
                m.reset_sectors.remove(&id);
                if let Some(Ok(s)) = m.sectors.get(&id) {
                    if s.bytes == after.bytes {
                        m.sectors.remove(&id);
                        m.explicit.insert(id);
                    }
                } else {
                    m.reset_sectors.insert(id);
                    m.explicit.remove(&id);
                }
            } else {
                m.reset_sectors.remove(&id);
                m.explicit.remove(&id);
            }
        }
        m.terrain_dirty = m.terrain != saved.terrain;
        m.jumps_changed = m.jumps != saved.jumps;
        m.world_blocks_changed = m.world_blocks != saved.world_blocks;
        m.moved = (m.info.x, m.info.y) != (saved.info.x, saved.info.y);
        m.set_as_start = m.moved && (m.set_as_start || saved.set_as_start);
        if !saved.new_mobiles.is_empty() {
            for (file, bytes) in &saved.new_mobiles {
                let (stem, ext) = file.rsplit_once('.').context("Missing extension")?;
                let name = format!("{stem}.mob");
                let marker = format!("{stem}.del");
                let path = format!("maps/{}/{name}", m.info.name);
                let deleted = format!("maps/{}/{marker}", m.info.name);
                let old = if m.new_mobiles.remove(&marker).is_some() {
                    None
                } else if let Some(b) = m.new_mobiles.remove(&name) {
                    Some(b)
                } else if a.contains(&path) && !a.contains(&deleted) {
                    Some(a.read(&path)?)
                } else {
                    None
                };
                if let Some(b) = old {
                    if ext != "mob" || &b != bytes {
                        m.new_mobiles.insert(name, b);
                    }
                } else if ext == "mob" {
                    m.new_mobiles.insert(marker, vec![1]);
                }
            }
            for entry in m.mobile.values_mut().flatten() {
                let name = &entry.name;
                if saved.new_mobiles.contains_key(name) {
                    entry.pending = None;
                }
                if saved
                    .new_mobiles
                    .contains_key(&format!("{}.del", name.trim_end_matches(".mob")))
                {
                    entry.pending = Some(name.clone());
                }
            }
        }
        Ok(m)
    }
    pub(crate) fn use_saved_disk(&mut self, saved: &Self) {
        self.disk = saved.disk;
        self.info.id = saved.info.id;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::document::Document;
    fn setup() -> Result<(tempfile::TempDir, Document)> {
        let root = tempfile::tempdir()?;
        let dir = root.path().join("modules/demo");
        fs::create_dir_all(root.path().join("data/terrain"))?;
        fs::write(root.path().join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        fs::create_dir_all(root.path().join("data/proto"))?;
        fs::write(
            root.path().join("data/proto/017087 - NPC.pro"),
            instances::tests::prototype_bytes(16, 17087, 0x20002000)?,
        )?;
        let mut a = Assets::open(root.path(), "demo")?;
        let mut m = Map::new(
            MapInfo {
                id: 0,
                name: "Village".into(),
                x: 65,
                y: 66,
            },
            128,
            128,
            0,
        )?;
        m.set_tile(&mut a, 1, 1, 123)?;
        m.save_registered(&mut a, &dir, None)?;
        let mut d = Document::open(root.path(), "demo")?;
        d.load("Village")?;
        Ok((root, d))
    }
    fn edit(d: &mut Document) -> Result<()> {
        d.edit_map("Shore", |m, a, _| {
            m.set_tile(a, 1, 1, 456)?;
            m.set_script(a, 65, 66, Some(300))?;
            m.set_script_data(a, 65, 66, 42, [1, 2, 3, 4])?;
            m.set_jump(
                3,
                3,
                Some(Jump {
                    map: -1,
                    x: 4,
                    y: 4,
                    flags: 0,
                }),
            )?;
            m.set_blocked(a, 64, 67, true)?;
            m.set_start(62, 60)
        })
    }
    #[test]
    fn recovery_restores_sparse_records_without_writing_the_module() -> Result<()> {
        let (root, mut d) = setup()?;
        edit(&mut d)?;
        let bytes = d.map.as_ref().unwrap().draft()?;
        let mut clean = Document::open(root.path(), "demo")?;
        clean.load("Village")?;
        let original = clean.map.as_mut().unwrap();
        assert!(original
            .recover(&mut clean.assets, &bytes[..bytes.len() / 2])
            .is_err());
        let mut restored = original.recover(&mut clean.assets, &bytes)?;
        assert_eq!(original.tile(&mut clean.assets, 1, 1), Some(123));
        assert_eq!(restored.tile(&mut clean.assets, 1, 1), Some(456));
        assert_eq!(
            restored.script_data(&mut clean.assets, 65, 66),
            Some((42, [1, 2, 3, 4]))
        );
        assert!(restored.has_jump(3, 3));
        assert!(restored.blocked(&mut clean.assets, 64, 67));
        assert_eq!((restored.info.x, restored.info.y), (62, 60));
        assert!(restored.has_edits());
        Ok(())
    }
    #[test]
    fn mobile_recovery_and_redo_preserve_identity_across_a_saved_deletion() -> Result<()> {
        let (root, mut d) = setup()?;
        d.edit_map("NPC", |m, a, _| m.place(a, 66, 67, 17087, 0x20002000))?;
        let m = d.map.as_mut().unwrap();
        let original = m.instance(&mut d.assets, 66, 67)?.bytes()?;
        let copy = m.draft()?;
        let mut clean = Document::open(root.path(), "demo")?;
        clean.load("Village")?;
        let mut recovered = clean
            .map
            .as_ref()
            .unwrap()
            .recover(&mut clean.assets, &copy)?;
        assert_eq!(
            recovered.instance(&mut clean.assets, 66, 67)?.bytes()?,
            original
        );
        d.save(None)?;
        d.undo()?;
        d.save(None)?;
        let mut clean = Document::open(root.path(), "demo")?;
        clean.load("Village")?;
        assert!(clean
            .map
            .as_mut()
            .unwrap()
            .instance(&mut clean.assets, 66, 67)
            .is_err());
        d.redo()?;
        d.save(None)?;
        let mut reopened = Document::open(root.path(), "demo")?;
        reopened.load("Village")?;
        assert_eq!(
            reopened
                .map
                .as_mut()
                .unwrap()
                .instance(&mut reopened.assets, 66, 67)?
                .bytes()?,
            original
        );
        Ok(())
    }
    #[test]
    fn layer_locks_reject_composite_edits_and_leave_other_layers_editable() -> Result<()> {
        use crate::map::layers::Layer;
        let (_root, mut d) = setup()?;
        d.view.locks.set(Layer::Scripts, true);
        assert!(edit(&mut d).unwrap_err().to_string().contains("Scripts"));
        assert!(!d.map.as_ref().unwrap().has_edits());
        d.edit_map("Tile", |m, a, _| m.set_tile(a, 1, 1, 234))?;
        let changes = d.changes()?;
        assert_eq!(changes.len(), 1);
        assert_eq!(
            (changes[0].layer, changes[0].x, changes[0].y),
            (Layer::Terrain, 1, 1)
        );
        d.begin_transaction("Composite")?;
        edit(&mut d)?;
        assert!(d.commit_transaction().is_err());
        assert_eq!(d.map.as_mut().unwrap().tile(&mut d.assets, 1, 1), Some(234));
        d.view.locks.set(Layer::Critters, true);
        assert!(d
            .edit_map("NPC", |m, a, _| m.place(a, 66, 67, 17087, 0x20002000))
            .is_err());
        assert_eq!(d.history.actions().count(), 1);
        d.undo()?;
        assert!(d.changes()?.is_empty());
        Ok(())
    }
    #[test]
    fn changed_backing_store_blocks_save_and_restore() -> Result<()> {
        let (root, mut d) = setup()?;
        edit(&mut d)?;
        let bytes = d.map.as_ref().unwrap().draft()?;
        let p = root.path().join("modules/demo/maps/Village/0.sec");
        fs::write(&p, b"external writer")?;
        assert!(d
            .save(None)
            .unwrap_err()
            .to_string()
            .contains("outside WorldEd"));
        d.undo()?;
        assert!(d
            .map
            .as_ref()
            .unwrap()
            .recover(&mut d.assets, &bytes)
            .is_err());
        assert_eq!(fs::read(p)?, b"external writer");
        Ok(())
    }
    #[test]
    fn undo_and_redo_across_saves_preserve_inherited_and_explicit_sectors() -> Result<()> {
        let (root, mut d) = setup()?;
        edit(&mut d)?;
        d.save(None)?;
        d.undo()?;
        let m = d.map.as_mut().unwrap();
        assert_eq!(m.tile(&mut d.assets, 1, 1), Some(123));
        assert_eq!(m.script(&mut d.assets, 65, 66), None);
        assert!(!m.has_jump(3, 3));
        assert!(m.has_edits());
        d.save(None)?;
        let mut reopened = Document::open(root.path(), "demo")?;
        reopened.load("Village")?;
        let m = reopened.map.as_mut().unwrap();
        assert!(!m.has_sector(1, 1));
        assert_eq!(m.tile(&mut reopened.assets, 1, 1), Some(123));
        d.redo()?;
        d.save(None)?;
        let mut reopened = Document::open(root.path(), "demo")?;
        reopened.load("Village")?;
        let m = reopened.map.as_mut().unwrap();
        assert_eq!(m.tile(&mut reopened.assets, 1, 1), Some(456));
        assert_eq!(
            m.script_data(&mut reopened.assets, 65, 66),
            Some((42, [1, 2, 3, 4]))
        );
        assert_eq!((m.info.x, m.info.y), (62, 60));
        Ok(())
    }
}
