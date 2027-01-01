//! WorldEd 0046e2d0, 00488fa0, 00486fa0. Mobiles are separate records.
//! ID 1 references a prototype, ID 2 identifies the instance by a Windows GUID.
use super::*;

#[derive(Clone)]
pub(super) struct Mobile {
    pub name: String,
    pub obj: Object,
    pub pending: Option<String>,
}

pub(super) fn new_id() -> Result<([u8; 16], String)> {
    let guid = crate::guid()?;
    let [d0, d1, d2, d3, d4, d5, d6, d7, d8, d9, da, db, dc, dd, de, df] = guid;
    let name=format!("g_{d3:02x}{d2:02x}{d1:02x}{d0:02x}_{d5:02x}{d4:02x}_{d7:02x}{d6:02x}_{d8:02x}{d9:02x}_{da:02x}{db:02x}{dc:02x}{dd:02x}{de:02x}{df:02x}.mob");
    Ok((guid, name))
}

pub(super) fn record(obj: Object, guid: [u8; 16]) -> Result<Vec<u8>> {
    let mut bytes = vec![0; 58 + 4 * bitmap_words(obj.kind)?];
    bytes[..4].copy_from_slice(&119u32.to_le_bytes());
    bytes[4] = 1;
    bytes[12..16].copy_from_slice(&obj.proto.to_le_bytes());
    bytes[28] = 2;
    bytes[36..52].copy_from_slice(&guid);
    bytes[52..56].copy_from_slice(&obj.kind.to_le_bytes());
    // Location, horizontal and vertical offsets. Other fields inherit defaults.
    bytes[56] = 3;
    bytes[58] = 0x0e;
    let mut location = vec![1];
    location.extend(obj.x.to_le_bytes());
    location.extend(obj.y.to_le_bytes());
    bytes.extend(&location);
    bytes.extend(obj.offset_x.to_le_bytes());
    bytes.extend(obj.offset_y.to_le_bytes());
    if obj.kind == 16 {
        // NPC daytime and night-time standpoints (bits 9 and 10 of NPC).
        bytes[56] += 2;
        bytes[58 + 4 * 4 + 1] = 6;
        bytes.extend(&location);
        bytes.extend(&location);
    }
    Ok(bytes)
}

impl Map {
    pub(super) fn place_mobile(
        &mut self,
        assets: &mut Assets,
        obj: Object,
        field: Option<(usize, u32)>,
    ) -> Result<()> {
        ensure!(
            matches!(obj.kind, 2 | 4..=14 | 16) && obj.flags & 0x3200 == 0,
            "Invalid mobile prototype"
        );
        let (sx, sy) = (obj.x / SIDE, obj.y / SIDE);
        let (guid, name) = new_id()?;
        let mut bytes = record(obj, guid)?;
        if let Some((id, value)) = field {
            let mut r = instances::Record::parse(&bytes)?;
            r.set(id, value.to_le_bytes().to_vec())?;
            if id == 24 {
                r.set(1, obj.art.to_le_bytes().to_vec())?;
            }
            bytes = r.encode();
        }
        if obj.art != self.protos.load(assets, obj.proto).art {
            let mut r = instances::Record::parse(&bytes)?;
            r.set(1, obj.art.to_le_bytes().to_vec())?;
            bytes = r.encode();
        }
        ensure!(
            !assets.contains(&format!("maps/{}/{name}", self.info.name)),
            "Duplicate mobile"
        );
        self.sector(assets, sx, sy)?.objects.push(obj);
        self.new_mobiles.insert(name.clone(), bytes);
        self.mobile
            .entry(sector_id(sx, sy))
            .or_default()
            .push(Mobile {
                name: name.clone(),
                obj,
                pending: Some(name),
            });
        Ok(())
    }

    pub(super) fn remove_pending(
        &mut self,
        assets: &mut Assets,
        x: i32,
        y: i32,
        pos: usize,
    ) -> Result<bool> {
        let (sx, sy) = (x / SIDE, y / SIDE);
        let id = sector_id(sx, sy);
        let Some(list) = self.mobile.get(&id) else {
            return Ok(false);
        };
        if !list
            .get(pos)
            .is_some_and(|m| m.obj.x == x && m.obj.y == y && m.pending.is_some())
        {
            return Ok(false);
        }
        let sector = self.sector(assets, sx, sy)?;
        sector.objects.remove(sector.records.len() + pos);
        let entry = self.mobile.get_mut(&id).unwrap().remove(pos);
        self.new_mobiles.remove(&entry.pending.unwrap());
        Ok(true)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn overlapping_piles_pick_the_lower_filename_but_fill_the_upper_one_first() -> Result<()> {
        use super::super::instances::{inventory::Item, tests::prototype_bytes, Instance};
        let temp = tempfile::tempdir()?;
        let root = temp.path();
        let module = root.join("modules/demo");
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        fs::create_dir_all(root.join("data/proto"))?;
        for (kind, id, art) in [
            (2, 3043, 0x70000000),
            (2, 3044, 0x70000040),
            (5, 6049, 0x60080080),
        ] {
            fs::write(
                root.join(format!("data/proto/{id:06} - fixture.pro")),
                prototype_bytes(kind, id, art)?,
            )?;
        }
        let info = MapInfo {
            id: 1,
            name: "loot".into(),
            x: 65,
            y: 66,
        };
        let mut a = Assets::open(root, "demo")?;
        let mut m = Map::new(info.clone(), 128, 128, 0)?;
        let mut ids = Vec::new();
        for _ in 0..2 {
            m.place(&mut a, 65, 66, 3043, 0x70000000)?;
            let id = m.instance(&mut a, 65, 66)?.object_id();
            ids.push((instances::inventory::filename(&id)?, id));
        }
        ids.sort();
        m.save(&module)?;
        a.index_map(&module, "loot")?;
        let mut m = Map::open(&mut a, info.clone())?;
        let pile = m.instance(&mut a, 65, 66)?;
        assert_eq!(pile.object_id(), ids[0].1);
        m.damage_object(&mut a, pile)?;
        m.place(&mut a, 65, 66, 3044, 0x70000040)?;
        m.replace_inventory(
            &mut a,
            65,
            66,
            &[Item {
                id: [0; 24],
                proto: 6049,
                slot: -1,
            }],
        )?;
        let chest = m.instance(&mut a, 65, 66)?;
        m.damage_object(&mut a, chest)?;
        m.save(&module)?;
        a.index_map(&module, "loot")?;
        for (i, (name, id)) in ids.iter().enumerate() {
            let item =
                Instance::from_bytes(fs::read(module.join("maps/loot").join(name))?, &mut a)?;
            assert_eq!(item.object_id(), *id);
            assert_eq!(item.get(59), i as i32);
        }
        let mut reopened = Map::open(&mut a, info)?;
        assert_eq!(reopened.instance(&mut a, 65, 66)?.object_id(), ids[0].1);
        Ok(())
    }

    #[test]
    fn mobile_instance_layouts_and_removal() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-mob-{}", std::process::id()));
        fs::create_dir(&root)?;
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        let mut assets = Assets::open(&root, "")?;
        let mut map = Map::new(
            MapInfo {
                id: 0,
                name: "Test".into(),
                x: 65,
                y: 66,
            },
            128,
            128,
            0,
        )?;
        for kind in [2, 5, 16] {
            let obj = Object {
                kind,
                proto: kind * 1000,
                art: 0x20000000,
                x: 65,
                y: 66,
                ..Object::blank()
            };
            map.protos.defaults.insert(obj.proto, obj);
            map.place_mobile(&mut assets, obj, None)?;
            let (name, bytes) = map.new_mobiles.iter().next().unwrap();
            assert!(name.starts_with("g_") && name.ends_with(".mob"));
            assert_eq!(name.len(), 42);
            assert_eq!(bytes[28], 2);
            let mut cursor = bytes.as_slice();
            let copy = map.protos.instance(&mut assets, &mut cursor)?.unwrap();
            assert!(cursor.is_empty());
            assert_eq!(
                (copy.kind, copy.proto, copy.x, copy.y),
                (kind, obj.proto, 65, 66)
            );
            map.delete_object(&mut assets, 65, 66)?;
            assert!(map.new_mobiles.is_empty());
            assert!(map.objects(&mut assets, 1, 1).is_empty());
        }
        fs::remove_dir_all(root)?;
        Ok(())
    }
    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_mobile_prototypes() -> Result<()> {
        let root = PathBuf::from(std::env::var("WORLDED_GAME")?);
        let module = std::env::var("WORLDED_MODULE")?;
        let mut assets = Assets::open(&root, &module)?;
        let tmp = std::env::temp_dir().join(format!("worlded-roundtrip-{}", std::process::id()));
        fs::create_dir(&tmp)?;
        let info = MapInfo {
            id: 0,
            name: "Test".into(),
            x: 65,
            y: 66,
        };
        let mut map = Map::new(info.clone(), 128, 128, 0)?;
        let prototypes = crate::palette::objects(&mut assets);
        let mut ids = Vec::new();
        for kind in [2, 5, 6, 7, 8, 9, 10, 11, 13, 14, 16] {
            let obj = prototypes
                .iter()
                .filter(|p| p.kind == kind)
                .map(|p| map.protos.load(&mut assets, p.id))
                .find(|obj| obj.proto != 0 && obj.flags & 0x3200 == 0 && obj.art != u32::MAX)
                .with_context(|| format!("missing kind {kind}"))?;
            map.place(&mut assets, 65, 66, obj.proto, obj.art)?;
            ids.push(obj.proto);
        }
        map.save(&tmp)?;
        assert!(!map.dirty());
        assets.index_map(&tmp, "Test")?;
        let mut reopened = Map::open(&mut assets, info)?;
        let objects = reopened.objects(&mut assets, 1, 1);
        for id in ids {
            assert!(objects
                .iter()
                .any(|o| o.proto == id && o.x == 65 && o.y == 66));
        }
        fs::remove_dir_all(tmp)?;
        Ok(())
    }
}
