//! Guarded campaign edits for Renaissance world-update ABI 1.
//! Only the changed values and newly authored objects leave the editor.
use super::{
    instances::{Instance, Record},
    *,
};
use serde_json::{json, Value};
#[path = "housing.rs"]
pub mod housing;
#[path = "patch_selection.rs"]
mod selection;
pub use selection::PatchRow;
use sha2::{Digest, Sha256};

pub(super) fn digest(b: &[u8]) -> [u8; 32] {
    Sha256::digest(b).into()
}
fn hex(b: &[u8]) -> String {
    use std::fmt::Write;
    b.iter().fold(String::new(), |mut s, v| {
        write!(s, "{v:02x}").unwrap();
        s
    })
}
fn identifier(s: &str) -> bool {
    s.len() <= 63
        && s.as_bytes().first().is_some_and(u8::is_ascii_alphanumeric)
        && s.bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"_.-".contains(&c))
        && !s.ends_with('.')
}
fn xyz(v: u32) -> [u64; 3] {
    [v.into(), 0, 0]
}
fn pos(o: Object) -> [u64; 3] {
    [
        o.x as u32 as u64 | (o.y as u32 as u64) << 32,
        o.offset_x as u32 as u64,
        o.offset_y as u32 as u64,
    ]
}
fn sector_of(o: Object) -> Result<u64> {
    ensure!(
        (0..128000).contains(&o.x) && (0..128000).contains(&o.y),
        "Invalid location"
    );
    Ok(sector_id(o.x / 64, o.y / 64))
}
fn guid(e: &Instance) -> Result<String> {
    let id = e.object_id();
    ensure!(
        id[..2] == [2, 0] && id[8..] != [0; 16],
        "Missing persistent ID"
    );
    Ok(format!("0200{}", hex(&id[8..])))
}
#[derive(Clone, Default)]
struct Target {
    // Working-copy addresses for review. These are never serialized to ABI 1.
    mobile: Option<String>,
    slot: Option<usize>,
    at: (i32, i32),
    guid: String,
    ordinal: Option<u32>,
    prototype: u32,
    kind: u32,
    base: String,
    hash: [u8; 32],
}
impl Target {
    fn with_object(mut self, obj: Object) -> Result<Self> {
        ensure!(
            obj.proto > 0 && obj.kind <= 17 && obj.kind != 15,
            "Invalid object identity"
        );
        self.at = (obj.x, obj.y);
        self.prototype = obj.proto;
        self.kind = obj.kind;
        Ok(self)
    }
}
const KINDS: [&str; 9] = [
    "",
    "add_object",
    "move_object",
    "set_field",
    "set_flags",
    "set_ground",
    "set_roof",
    "set_block",
    "hide_scenery",
];
#[derive(Default)]
struct Operation {
    kind: usize,
    sector: u64,
    target: Target,
    field: &'static str,
    index: u32,
    mask: u32,
    before: [u64; 3],
    after: [u64; 3],
    payload: String,
}
impl Operation {
    fn cell(kind: usize, index: usize, a: u32, b: u32, sector: u64, target: &Target) -> Self {
        Self {
            kind,
            index: index as u32,
            before: xyz(a),
            after: xyz(b),
            sector,
            target: target.clone(),
            ..Self::default()
        }
    }
}
pub struct Update {
    name: String,
    map: String,
    operations: Vec<Operation>,
    files: BTreeMap<String, Vec<u8>>,
}
fn put(w: &mut Vec<u8>, n: u32) {
    w.extend(n.to_le_bytes());
}
fn string(w: &mut Vec<u8>, s: &str) {
    put(w, s.len() as u32);
    w.extend(s.as_bytes());
}

impl Update {
    pub fn summary(&self) -> String {
        let mut counts = BTreeMap::new();
        for op in &self.operations {
            *counts.entry(KINDS[op.kind]).or_insert(0) += 1;
        }
        counts
            .iter()
            .map(|(op, n)| format!("{op} × {n}"))
            .collect::<Vec<_>>()
            .join(", ")
    }
    fn encode(&self) -> Result<(Value, Vec<u8>)> {
        ensure!(!self.operations.is_empty(), "No exportable changes");
        ensure!(
            self.operations.len() <= 8192 && self.files.len() <= 4096,
            "ABI 1 package limits exceeded"
        );
        let mut w = b"RWPKG01\0".to_vec();
        put(&mut w, 1);
        string(&mut w, &self.name);
        string(&mut w, "1.0");
        for _ in 0..3 {
            put(&mut w, 1);
        }
        string(&mut w, "Arcanum");
        put(&mut w, 0);
        put(&mut w, self.files.len() as u32);
        let mut resources = Vec::new();
        for (path, b) in &self.files {
            let hash = digest(b);
            string(&mut w, path);
            w.extend(hash);
            resources.push(json!({"path":path,"sha256":hex(&hash)}));
        }
        let mut operations = Vec::new();
        put(&mut w, self.operations.len() as u32);
        for (n, o) in self.operations.iter().enumerate() {
            let id = format!("op-{:05}", n + 1);
            let t = &o.target;
            let selector = if t.ordinal.is_some() {
                2
            } else {
                u32::from(!t.guid.is_empty())
            };
            let ordinal = t.ordinal.unwrap_or(0);
            string(&mut w, &id);
            for v in [1, o.kind as u32, 0] {
                put(&mut w, v);
            }
            string(&mut w, &self.map);
            w.extend(o.sector.to_le_bytes());
            put(&mut w, selector);
            string(&mut w, &t.guid);
            for v in [ordinal, t.prototype, t.kind] {
                put(&mut w, v);
            }
            string(&mut w, &t.base);
            w.extend(t.hash);
            string(&mut w, o.field);
            put(&mut w, o.index);
            w.extend(u64::from(o.mask).to_le_bytes());
            for v in o.before.into_iter().chain(o.after) {
                w.extend(v.to_le_bytes());
            }
            string(&mut w, &o.payload);
            operations.push(json!({
                "id":id,"revision":1,"kind":KINDS[o.kind],"policy":"conditional","map":self.map,
                "sector":o.sector.to_string(),"selector":{"kind":(["none","guid","static"][selector as usize]),
                    "guid":t.guid,"ordinal":ordinal,"prototype":t.prototype,"type":t.kind,
                    "base_path":t.base,"base_sha256":hex(&t.hash)},
                "field":o.field,"index":o.index,"mask":o.mask.to_string(),
                "before":o.before.map(|v|v.to_string()),"after":o.after.map(|v|v.to_string()),"payload":o.payload
            }));
        }
        Ok((
            json!({"format":"renaissance-world-update","format_version":1,
            "package_id":self.name,"version":"1.0","revision":1,"module":"Arcanum","min_abi":1,"max_abi":1,
            "requires":[],"resources":resources,"operations":operations}),
            w,
        ))
    }
    pub fn manifest(&self) -> Result<Value> {
        Ok(self.encode()?.0)
    }
    pub fn export(&self, folder: &Path) -> Result<()> {
        let (manifest, runtime) = self.encode()?;
        let mut contents = self.files.clone();
        contents.insert(
            "manifest.json".into(),
            serde_json::to_vec_pretty(&manifest)?,
        );
        contents.insert("runtime.rwp".into(), runtime);
        publish(folder, &contents)
    }
    fn push(&mut self, op: Operation) -> Result<()> {
        ensure!(
            self.operations.len() < 8192,
            "More than 8192 changes. Split this contribution."
        );
        self.operations.push(op);
        Ok(())
    }
}
fn publish(folder: &Path, files: &BTreeMap<String, Vec<u8>>) -> Result<()> {
    let parent = folder.parent().context("Select a destination")?;
    ensure!(
        !folder.try_exists()? && !folder.is_symlink(),
        "Choose a new folder. Published packages are immutable."
    );
    let dir = tempfile::Builder::new()
        .prefix(".worlded-")
        .tempdir_in(parent)?;
    for (name, data) in files {
        ensure!(
            Path::new(name)
                .components()
                .all(|c| matches!(c, std::path::Component::Normal(_))),
            "Unsafe resource name"
        );
        let path = dir.path().join(name);
        fs::create_dir_all(path.parent().unwrap())?;
        fs::File::create_new(path)?.write_all(data)?;
    }
    fs::rename(dir.path(), folder)?;
    Ok(())
}

fn static_data(s: &Sector, i: usize) -> &[u8] {
    let start = s.bytes.len() - 4 - s.object_bytes;
    &s.bytes[start..][s.records[i].clone()]
}
fn metadata(s: &Sector) -> &[u8] {
    let start = s.tiles + TILES * 4 + 4 + if s.roofs.is_some() { 1024 } else { 0 };
    &s.bytes[start..s.blocks.unwrap_or(s.bytes.len() - 4 - s.object_bytes)]
}
fn cell(s: &Sector, kind: usize, i: usize) -> u32 {
    match kind {
        5 => s.value(s.tiles + 4 * i),
        6 => {
            let value = s.roofs.map_or(u32::MAX, |at| s.value(at + i * 4));
            if value >> 28 == 10 {
                value & !0x3000
            } else {
                value
            }
        }
        _ => s
            .blocks
            .map_or(0, |at| u32::from(s.bytes[at + i / 8] >> (i % 8) & 1)),
    }
}
impl Map {
    pub fn campaign_update(&mut self, a: &mut Assets, name: &str) -> Result<Update> {
        let u = self.campaign_delta(a, name)?;
        ensure!(!u.operations.is_empty(), "No exportable changes");
        Ok(u)
    }
    fn campaign_delta(&mut self, a: &mut Assets, name: &str) -> Result<Update> {
        ensure!(
            identifier(name) && name == name.to_ascii_lowercase() && valid_name(name),
            "Use a short lowercase package ID"
        );
        let map = self.info.name.to_ascii_lowercase();
        ensure!(
            identifier(&map) && !self.fresh,
            "Open an existing campaign map"
        );
        ensure!(
            self.reset_sectors.is_empty(),
            "Deleting sectors is not supported by update ABI 1"
        );
        ensure!(!self.terrain_dirty&&!self.world_blocks_changed&&!self.jumps_changed&&!self.moved,"World terrain, start locations, world blocks and jumps are not supported by update ABI 1");
        let mut u = Update {
            name: name.into(),
            map: map.clone(),
            operations: Vec::new(),
            files: BTreeMap::new(),
        };
        let mut ids: Vec<_> = self
            .sectors
            .iter()
            .filter_map(|(&k, v)| v.as_ref().is_ok_and(|s| s.dirty).then_some(k))
            .collect();
        ids.sort_unstable();
        for id in ids {
            let (x, y) = ((id & 0x3ffffff) as i32, (id >> 26) as i32);
            ensure!(x < 2000 && y < 2000, "Invalid sector");
            let s = self.sectors[&id].as_ref().unwrap();
            let sec = format!("maps/{map}/{id}.sec");
            let base = if a.contains(&sec) {
                sec
            } else {
                self.terrain
                    .template(a, (y * (self.width / 64) + x) as usize)?
                    .context("No base SEC for this sector")?
                    .to_ascii_lowercase()
            };
            let bytes = a.read(&base)?;
            ensure!(
                base.is_ascii()
                    && base.len() < 260
                    && !base.contains(['\\', ':'])
                    && !base.split('/').any(|p| matches!(p, "" | "." | "..")),
                "Invalid reference path"
            );
            ensure!(
                digest(&bytes) == s.base_digest,
                "Sector {x},{y} changed since it was opened or was reset"
            );
            let src = Sector::decode_source(
                bytes,
                x,
                y,
                a,
                &mut self.protos,
                base.starts_with("terrain/"),
            )?;
            u.compare_sector(
                a,
                id,
                Target {
                    base,
                    hash: s.base_digest,
                    ..Default::default()
                },
                &src,
                s,
            )
            .with_context(|| format!("Sector {x},{y}"))?;
        }
        for (file, data) in self.new_mobiles.iter().collect::<BTreeMap<_, _>>() {
            ensure!(
                file.ends_with(".mob"),
                "Deleting a mobile is not migration-safe"
            );
            let path = format!("maps/{map}/{file}").to_ascii_lowercase();
            let start = u.operations.len();
            let edit = Instance::from_bytes(data.clone(), a)?;
            let id = sector_of(edit.obj)?;
            if let Some(hash) = self.mobile_digests.get(&path) {
                let before = a.read(&path)?;
                ensure!(digest(&before) == *hash, "Mobile changed since opening");
                u.change(
                    a,
                    id,
                    Target {
                        guid: guid(&edit)?,
                        ..Default::default()
                    },
                    &before,
                    data,
                )?;
            } else {
                ensure!(!a.contains(&path), "Mobile name collision");
                u.add(a, id, data)?;
            }
            for op in &mut u.operations[start..] {
                op.target.mobile = Some(file.clone());
                op.target.at = (edit.obj.x, edit.obj.y);
            }
        }
        Ok(u)
    }
}
impl Update {
    fn compare_sector(
        &mut self,
        a: &mut Assets,
        id: u64,
        base: Target,
        src: &Sector,
        s: &Sector,
    ) -> Result<()> {
        ensure!(
            src.bytes[..src.tiles] == s.bytes[..s.tiles] && metadata(src) == metadata(s),
            "Unsupported light, sector setting or script change"
        );
        for (k, n) in [(5, TILES), (6, 256), (7, TILES)] {
            for i in 0..n {
                let (v, w) = (cell(src, k, i), cell(s, k, i));
                if v != w {
                    self.push(Operation::cell(k, i, v, w, id, &base))?;
                }
            }
        }
        let mut left: BTreeMap<_, _> = src
            .ordinals
            .iter()
            .enumerate()
            .map(|(i, o)| (o.unwrap(), i))
            .collect();
        for (i, &ordinal) in s.ordinals.iter().enumerate() {
            let bytes = static_data(s, i);
            if let Some(n) = ordinal {
                let j = left.remove(&n).context("Lost original record identity")?;
                let original = static_data(src, j);
                if original != bytes {
                    self.change(
                        a,
                        id,
                        Target {
                            slot: Some(i),
                            ordinal,
                            ..base.clone()
                        },
                        original,
                        bytes,
                    )?;
                }
            } else {
                let mut record = Record::parse(bytes)?;
                let mut seed = Sha256::new();
                seed.update(format!("{}:{}:{id}:{i}", self.name, self.map));
                seed.update(bytes);
                let mut uid = seed.finalize();
                uid[7] = uid[7] & 15 | 0x40;
                uid[8] = uid[8] & 63 | 0x80;
                record.header[28..52].fill(0);
                record.header[28] = 2;
                record.header[36..52].copy_from_slice(&uid[..16]);
                let mut location = vec![1];
                location.extend(pos(s.objects[i])[0].to_le_bytes());
                record.set(2, location)?;
                self.add(a, id, &record.encode())?;
                self.operations.last_mut().unwrap().target.slot = Some(i);
            }
        }
        for (ordinal, i) in left {
            let o = src.objects[i];
            ensure!(
                o.kind == 3,
                "Only scenery can be hidden. Removing prototype {} is unsupported",
                o.proto
            );
            let target = Target {
                ordinal: Some(ordinal),
                ..base.clone()
            }
            .with_object(o)?;
            self.push(Operation {
                kind: 8,
                sector: id,
                target,
                before: xyz(o.flags & 2),
                after: xyz(2),
                ..Default::default()
            })?;
        }
        Ok(())
    }
    fn add(&mut self, a: &mut Assets, sector: u64, data: &[u8]) -> Result<()> {
        let mut e = Instance::from_bytes(data.to_owned(), a)?;
        let obj = e.obj;
        ensure!(
            e.get(19) as u32 & 0x801001 == 0 && obj.kind != 4 && sector_of(obj)? == sector,
            "Unsupported object, inventory or location"
        );
        ensure!(
            Instance::prototype(a, obj.proto)?.obj.kind == obj.kind,
            "Unknown prototype"
        );
        let guid = guid(&e)?;
        let payload = format!("objects/{guid}.mob");
        let target = Target {
            guid,
            ..Default::default()
        }
        .with_object(obj)?;
        e.set(19, e.get(19) | 0x2000)?;
        let bytes = e.bytes()?;
        ensure!(
            Record::parse(&bytes)?.encode() == bytes
                && self.files.insert(payload.clone(), bytes).is_none(),
            "Invalid or duplicate MOB"
        );
        self.push(Operation {
            kind: 1,
            sector,
            target,
            payload,
            ..Default::default()
        })
    }
    fn change(
        &mut self,
        a: &mut Assets,
        sector: u64,
        target: Target,
        old: &[u8],
        new: &[u8],
    ) -> Result<()> {
        let (r, s) = (Record::parse(old)?, Record::parse(new)?);
        ensure!(
            r.header[..56] == s.header[..56],
            "A record changed identity"
        );
        let (x, y) = (
            Instance::from_bytes(old.to_vec(), a)?,
            Instance::from_bytes(new.to_vec(), a)?,
        );
        let target = target.with_object(x.obj)?;
        if pos(x.obj) != pos(y.obj) {
            ensure!(
                !target.guid.is_empty()
                    && matches!(target.kind, 2 | 3)
                    && sector_of(x.obj)? == sector
                    && sector_of(y.obj)? == sector,
                "Only mobile containers or scenery can move within one sector"
            );
            self.push(Operation {
                kind: 2,
                sector,
                target: target.clone(),
                before: pos(x.obj),
                after: pos(y.obj),
                ..Default::default()
            })?;
        }
        for &idx in r
            .values
            .keys()
            .chain(s.values.keys())
            .collect::<std::collections::BTreeSet<_>>()
        {
            if matches!(idx, 2..=4) || r.values.get(&idx) == s.values.get(&idx) {
                continue;
            }
            let mut op = Operation {
                kind: 3,
                sector,
                target: target.clone(),
                ..Default::default()
            };
            let (mut from, mut to) = (x.get(idx) as u32, y.get(idx) as u32);
            op.field = match (idx, target.kind) {
                (19, 0..=3 | 17) => {
                    op.kind = 4;
                    op.mask = from ^ to;
                    ensure!(op.mask & !0xd02 == 0, "Unsupported flag changes");
                    from &= op.mask;
                    to &= op.mask;
                    "FLAGS"
                }
                (22, _) => "NAME",
                (23, _) => "DESCRIPTION",
                (33, _) => "SOUND_EFFECT",
                (47, 1) => "PORTAL_LOCK_DIFFICULTY",
                (48, 1) => "PORTAL_KEY_ID",
                (57, 2) => "CONTAINER_LOCK_DIFFICULTY",
                (58, 2) => "CONTAINER_KEY_ID",
                (240, 16) => "CRITTER_DESCRIPTION_UNKNOWN",
                _ => bail!("Unsupported field {idx} on prototype {}", target.prototype),
            };
            if from != to {
                op.before = xyz(from);
                op.after = xyz(to);
                self.push(op)?;
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn verify(folder: &Path) -> Result<()> {
        if let Some(codec) = std::env::var_os("WORLDED_TEST_CODEC") {
            ensure!(
                std::process::Command::new(codec)
                    .arg(folder)
                    .status()?
                    .success(),
                "Native package reader rejected the update"
            );
        }
        if let Some(python) = std::env::var_os("WORLDED_TEST_PYTHON") {
            let script = Path::new(env!("CARGO_MANIFEST_DIR")).join("../world-updates/package.py");
            ensure!(
                std::process::Command::new(python)
                    .arg(script)
                    .arg("check")
                    .arg(folder)
                    .status()?
                    .success(),
                "Renaissance rejected the update"
            );
        }
        Ok(())
    }
    #[test]
    fn guarded_campaign_changes() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let root = dir.path();
        let mut d = crate::document::Document::open(root, "Arcanum")?;
        d.blank()?;
        assert!(d.save(Some("protected")).is_err());
        let data = root.join("data");
        let sec = data.join("maps/arcanum1-024-fixed/0.sec");
        fs::create_dir_all(sec.parent().unwrap())?;
        fs::create_dir_all(data.join("proto"))?;
        for (kind, id, art) in [(3, 4021, 0x40000000), (2, 3043, 0x70000000)] {
            fs::write(
                data.join(format!("proto/{id:06} - object.pro")),
                instances::tests::prototype_bytes(kind, id, art)?,
            )?;
        }
        let mut a = Assets::open(root, "Arcanum")?;
        let mut s = Sector::decode(Sector::blank(), 0, 0, &mut a, &mut Prototypes::default())?;
        for x in [9, 20] {
            let mut o = Instance::prototype(&mut a, 4021)?.obj;
            (o.x, o.y) = (x, 10);
            s.insert_object(o);
        }
        fs::write(&sec, &s.bytes)?;
        let mut chest = Instance::prototype(&mut a, 3043)?.obj;
        (chest.x, chest.y) = (4, 4);
        fs::write(
            sec.with_file_name("chest.mob"),
            mobile::record(chest, [7; 16])?,
        )?;
        // Open the fixture through the real sector and mobile index.
        fs::write(
            sec.with_file_name("map.prp"),
            [0u64, 64, 64]
                .into_iter()
                .flat_map(u64::to_le_bytes)
                .collect::<Vec<_>>(),
        )?;
        let mut a = Assets::open(root, "Arcanum")?;
        let mut m = Map::open(
            &mut a,
            MapInfo {
                id: 1,
                name: "Arcanum1-024-Fixed".into(),
                x: 2,
                y: 2,
            },
        )?;
        m.set_tile(&mut a, 3, 7, 222)?;
        m.set_blocked(&mut a, 1, 1, true)?;
        building::set_roof(m.sector(&mut a, 0, 0)?, 4, 8, 0xa0003000);
        m.place(&mut a, 1, 1, 4021, 0x40000000)?;
        m.check_plot(&mut a, [0, 0])?;
        assert!(m.check_plot(&mut a, [1, 0]).is_err());
        assert!(m.check_plot(&mut a, [0, 2000]).is_err());
        let draft = m.campaign_update(&mut a, "housing.draft")?;
        let source =
            Path::new(env!("CARGO_MANIFEST_DIR")).join("../../resources/house/catalog.json");
        let mut catalog: Value = serde_json::from_slice(&fs::read(source)?)?;
        let mut l = housing::Listing::suggest(&catalog)?;
        l.id = "test_garden".into();
        l.text = [
            ["Garden", "Modest", "Test garden", "No guard", "Garden key"].map(String::from),
            ["Jardin", "Modeste", "Jardin de test", "Sans garde", "Clé"].map(String::from),
        ];
        let output = root.join("contribution");
        let slot = l.slot;
        draft.validate_house(&catalog, &l)?;
        let key = l.key;
        for reserved in [61002, 61005] {
            l.key = reserved;
            assert!(draft.validate_house(&catalog, &l).is_err());
        }
        l.key = key;
        l.guards.insert("unknown".to_owned());
        assert!(draft.validate_house(&catalog, &l).is_err());
        l.guards.clear();
        l.slot = catalog["properties"][0]["slot"].as_u64().unwrap() as u32;
        assert!(draft.export_house(&output, &catalog, &l).is_err());
        assert!(!output.exists());
        l.slot = slot;
        // Test the new listing in isolation. Keep existing catalogue identities reserved.
        catalog["properties"] = json!([]);
        draft.export_house(&output, &catalog, &l)?;
        let scenes = output.join("resources/house");
        assert!(scenes.join("test_garden/update-template.json").is_file());
        if let Some(python) = std::env::var_os("WORLDED_TEST_PYTHON") {
            let script = Path::new(env!("CARGO_MANIFEST_DIR")).join("../house/build-content.py");
            let build = root.join("built");
            ensure!(
                std::process::Command::new(python)
                    .arg(script)
                    .arg("--catalog")
                    .arg(scenes.join("catalog.json"))
                    .arg("--scenes")
                    .arg(&scenes)
                    .arg("--output")
                    .arg(&build)
                    .status()?
                    .success(),
                "Housing build failed"
            );
            verify(&build.join(format!("base/world-updates/housing.{slot}/1")))?;
        }
        let mut obj = m.instance(&mut a, 20, 10)?;
        obj.set(19, 0x400)?;
        obj.set(23, 300)?;
        m.update_instance(&mut a, obj)?;
        m.delete_instance(&mut a, 9, 10)?;
        // A real drag also writes the inherited FLAGS. This must export
        // just one move, without an empty flag operation.
        let source = m.drag_target(&mut a, 4, 4).context("missing chest")?;
        m.drag_to(&mut a, source, (5, 4), (0, 0), false)?;
        assert!(m.campaign_update(&mut a, "../invalid").is_err());
        let u = m.campaign_update(&mut a, "test.garden")?;
        let (manifest, runtime) = u.encode()?;
        assert_eq!(u.operations.len(), 8);
        for k in 1..=8 {
            assert!(u.operations.iter().any(|o| o.kind == k), "kind {k}");
        }
        assert_eq!(
            u.operations
                .iter()
                .find(|o| o.kind == 4)
                .unwrap()
                .target
                .ordinal,
            Some(1)
        );
        assert_eq!(
            u.operations.iter().find(|o| o.kind == 6).unwrap().after[0],
            0xa0000000
        );
        assert_eq!(
            m.campaign_update(&mut a, "test.garden")?.encode()?,
            (manifest, runtime)
        );
        let rows = u.rows();
        assert_eq!(rows.len(), 7);
        let all: std::collections::BTreeSet<_> = rows.iter().map(|r| r.key.clone()).collect();
        for row in &rows {
            let key = [row.key.clone()].into_iter().collect();
            let part = m.campaign_update(&mut a, "test.garden")?.selected(&key)?;
            assert_eq!(part.operations.len(), row.changes.len());
            assert_eq!(part.files.len(), usize::from(row.key.starts_with("new:")));
            let mut left = m.without_patch_rows(&mut a, &key)?;
            let remaining = left.campaign_update(&mut a, "test.garden")?;
            assert_eq!(remaining.operations.len() + part.operations.len(), 8);
            assert!(remaining.rows().iter().all(|r| r.key != row.key));
            let keep = all.difference(&key).cloned().collect();
            let mut only = m.without_patch_rows(&mut a, &keep)?;
            let one = only.campaign_update(&mut a, "test.garden")?;
            assert_eq!(one.operations.len(), part.operations.len());
            assert_eq!(one.rows()[0].changes, row.changes);
        }
        let restored = m.without_patch_rows(&mut a, &all)?;
        assert!(restored.pending_files().is_empty());
        assert_eq!(
            m.campaign_update(&mut a, "test.garden")?.operations.len(),
            8
        );
        let folder = root.join("test.garden");
        u.export(&folder)?;
        assert!(u.export(&folder).is_err());
        verify(&folder)?;
        assert_eq!(fs::read(&sec)?, s.bytes);
        m.set_script(&mut a, 5, 5, Some(27))?;
        assert!(m.campaign_update(&mut a, "unsupported").is_err());
        Ok(())
    }
    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_campaign_update() -> Result<()> {
        let root = PathBuf::from(std::env::var("WORLDED_GAME")?);
        let mut d = crate::document::Document::open(&root, "Arcanum")?;
        d.load("arcanum1-024-fixed")?;
        let m = d.map.as_mut().unwrap();
        let a = &mut d.assets;
        // Optional isolated engine probe. The game created these three
        // identities in its disposable pre-installation save.
        if std::env::var_os("WORLDED_PROBE_FIXTURE").is_some() {
            ensure!(
                root.join(".renaissance-house-test").is_file(),
                "Unmarked installation"
            );
            let info: Value =
                serde_json::from_slice(&fs::read(root.join("world-update-fixture.json"))?)?;
            let sid = info["sector"].as_u64().context("Missing fixture sector")?;
            let (x, y) = ((sid & 0x3ffffff) as i32 * 64, (sid >> 26) as i32 * 64);
            let block = m.blocked(a, x, y);
            ensure!(
                json!(u32::from(block)) == info["block_before"],
                "Block baseline mismatch"
            );
            m.set_blocked(a, x, y, !block)?;
            let mut u = m.campaign_update(a, "native-regression")?;
            ensure!(
                json!(hex(&u.operations[0].target.hash)) == info["base_sha256"],
                "Engine and editor resolved different sector files"
            );
            let proto = info["chest_prototype"].as_u64().unwrap_or(3064) as u32;
            let mut chest = Instance::prototype(a, proto)?.obj;
            ensure!(chest.kind == 2, "Not a chest");
            let uid = std::array::from_fn(|i| 128 + i as u8);
            (chest.x, chest.y) = (x + 30, y + 30);
            let before = mobile::record(chest, uid)?;
            chest.x += 2;
            let after = mobile::record(chest, uid)?;
            u.change(
                a,
                sid,
                Target {
                    guid: format!("0200{}", hex(&uid)),
                    ..Default::default()
                },
                &before,
                &after,
            )?;
            u.add(
                a,
                sid,
                &fs::read(root.join("modules/Arcanum/world-update-decor.mob"))?,
            )?;
            let out = root.join("editor-probe");
            u.export(&out)?;
            return verify(&out);
        }
        let (x, y) = (61991, 65620);
        let b = m.blocked(a, x, y);
        m.set_blocked(a, x, y, !b)?;
        let p = crate::palette::objects(a)
            .into_iter()
            .find(|p| p.id == 3044)
            .context("No chest")?;
        let mut brush = m.prototype_brush(a, &p, None, 50)?;
        brush.position((x, y), (0, 0));
        m.commit_brush(a, brush)?;
        let u = m.campaign_update(a, "test.tarant")?;
        let folder = tempfile::tempdir()?;
        u.export(&folder.path().join("test.tarant"))?;
        verify(&folder.path().join("test.tarant"))?;
        assert_eq!(u.operations.len(), 2);

        Ok(())
    }
}
