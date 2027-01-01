//! Original object records. A prototype stores every field in inheritance
//! order. A placed object stores only the fields in its override bitmap.
//! Keep raw field slices, including opaque IDs, pointer placeholders, bitset
//! identifiers, and alignment bytes. See WorldEd 004102f0 and 00465bc0.
use super::*;
#[path = "impact.rs"]
pub(crate) mod impact;
#[path = "inventory.rs"]
pub mod inventory;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Type {
    Int,
    Point,
    Handle,
    Text,
    Array(usize),
}

// Numerical OBJ_F_* identifiers from obj.h, not packed bitmap indices.
fn field_type(field: usize) -> Type {
    match field {
        2 | 242 | 289 | 290 => Type::Point,
        70 | 80 | 88 | 230 | 232..=236 | 281 | 283 | 284 | 294 => Type::Handle,
        270 => Type::Text,
        32 => Type::Array(12),
        60 | 238 | 241 | 297 | 304 => Type::Array(24),
        259 => Type::Array(16),
        36 | 43 | 53 | 66 | 74 | 84 | 109 | 138 | 147 | 161 | 169 | 176 | 183 | 190 | 198 | 208
        | 215 | 250 | 256 | 261 | 263 | 265 | 277 | 287 | 311 => Type::Array(8),
        6..=8
        | 16..=18
        | 31
        | 35
        | 42
        | 52
        | 65
        | 73
        | 83
        | 108
        | 116..=118
        | 137
        | 146
        | 154
        | 155
        | 160
        | 168
        | 175
        | 182
        | 189
        | 194
        | 197
        | 207
        | 214
        | 220..=223
        | 228
        | 229
        | 249
        | 255
        | 260
        | 262
        | 266..=268
        | 272
        | 273
        | 276
        | 298
        | 299
        | 303
        | 310 => Type::Array(4),
        _ => Type::Int,
    }
}

// Each field group starts on a new bitmap word. The first 36 fields are
// shared. The middle groups exist only for items and critters.
pub(super) fn layout(kind: u32) -> Result<impl Iterator<Item = (usize, usize)>> {
    const GROUPS: [(usize, usize); 18] = [
        (39, 44),
        (46, 54),
        (56, 67),
        (69, 75),
        (77, 85),
        (112, 139),
        (141, 148),
        (150, 162),
        (164, 170),
        (172, 177),
        (179, 184),
        (186, 191),
        (193, 199),
        (201, 209),
        (211, 216),
        (253, 278),
        (280, 305),
        (307, 312),
    ];
    let &(first, end) = GROUPS.get(kind as usize).context("invalid object class")?;
    let (parent, offset) = match kind {
        5..=14 => (87..110, 96),
        15 | 16 => (218..251, 128),
        _ => (0..0, 64),
    };
    Ok((1..37)
        .zip(0..)
        .chain(parent.zip(64..))
        .chain((first..end).zip(offset..)))
}

fn consume(input: &mut &[u8], field: usize) -> Result<()> {
    match field_type(field) {
        Type::Int => {
            take(input, 4)?;
        }
        Type::Array(_) => skip_array(input)?,
        ty => {
            if take(input, 1)?[0] != 0 {
                let n = match ty {
                    Type::Handle => 24,
                    Type::Point => 8,
                    Type::Text => word(input)? as usize + 1,
                    _ => unreachable!(),
                };
                take(input, n)?;
            }
        }
    }
    Ok(())
}

#[derive(Clone)]
pub(super) struct Record {
    pub(super) header: Vec<u8>,
    pub(super) kind: u32,
    pub(super) proto: bool,
    pub(super) values: BTreeMap<usize, Vec<u8>>,
}

impl Record {
    pub(super) fn parse(bytes: &[u8]) -> Result<Self> {
        let mut data = bytes;
        ensure!(word(&mut data)? == 119, "object format");
        let proto = take(&mut data, 48)?[..2] == [255, 255];
        let kind = word(&mut data)?;
        let count = if proto {
            None
        } else {
            Some(u16::from_le_bytes(take(&mut data, 2)?.try_into()?) as usize)
        };
        let masks = take(&mut data, bitmap_words(kind)? * 4)?;
        let header = bytes[..bytes.len() - data.len()].to_vec();
        let mut values = BTreeMap::new();
        for (field, bit) in layout(kind)? {
            if proto || masks[bit / 8] & (1 << (bit % 8)) != 0 {
                let start = data;
                consume(&mut data, field)?;
                values.insert(field, start[..start.len() - data.len()].to_vec());
            }
        }
        ensure!(
            count.is_none_or(|n| n == values.len()) && data.is_empty(),
            "inconsistent object layout"
        );
        Ok(Self {
            header,
            kind,
            proto,
            values,
        })
    }

    pub(super) fn set(&mut self, field: usize, bytes: Vec<u8>) -> Result<()> {
        let (_, bit) = layout(self.kind)?
            .find(|&(id, _)| id == field)
            .context("invalid class field")?;
        let offset = if self.proto { 56 } else { 58 };
        self.header[offset + bit / 8] |= 1 << (bit % 8);
        self.values.insert(field, bytes);
        Ok(())
    }

    pub(super) fn encode(&self) -> Vec<u8> {
        let mut bytes = self.header.clone();
        if !self.proto {
            bytes[56..58].copy_from_slice(&(self.values.len() as u16).to_le_bytes());
        }
        for data in self.values.values() {
            bytes.extend_from_slice(data);
        }
        bytes
    }
}

#[derive(Clone)]
enum Target {
    Prototype(String),
    Detached,
    Sector(usize),
    Mobile(String),
}

#[derive(Clone)]
pub struct Instance {
    pub obj: Object,
    // This is a property of the location. Never serialize it in the object.
    pub(super) sector_aptitude: i32,
    source: Target,
    original: Vec<u8>,
    current: Record,
    defaults: Option<Record>,
    check_palette: bool,
}

fn prototype_path(assets: &Assets, id: u32) -> Result<String> {
    assets
        .list(&format!("proto/{id:06}"))
        .into_iter()
        .find(|p| p.ends_with(".pro"))
        .context("missing object prototype")
}

// Only share decoded defaults for the duration of a read-only scan.
// An inspector must see freshly edited loose prototypes.
#[derive(Default)]
pub(crate) struct ScanDefaults(HashMap<u32, (Object, Option<Record>)>);
impl Instance {
    pub fn prototype(assets: &mut Assets, id: u32) -> Result<Self> {
        let path = prototype_path(assets, id)?;
        let original = assets.read(&path)?;
        let current = Record::parse(&original)?;
        let obj = super::prototype(&original)?;
        ensure!(current.proto && obj.proto == id, "prototype ID mismatch");
        Ok(Self {
            obj,
            sector_aptitude: 0,
            source: Target::Prototype(path),
            original,
            current,
            defaults: None,
            check_palette: false,
        })
    }

    pub fn from_bytes(bytes: Vec<u8>, assets: &mut Assets) -> Result<Self> {
        Self::decode_instance(bytes, assets, None)
    }
    fn decode_instance(
        bytes: Vec<u8>,
        assets: &mut Assets,
        cache: Option<&mut ScanDefaults>,
    ) -> Result<Self> {
        let record = Record::parse(&bytes)?;
        ensure!(!record.proto, "expected object instance");
        let id = u32::from_le_bytes(record.header[12..16].try_into()?);
        // Some editions ship mobiles for which no prototype exists. Their
        // explicit data still round trips. Do not invent inherited values.
        let cached = cache.as_ref().and_then(|c| c.0.get(&id)).cloned();
        let (obj, defaults) = if let Some(pair) = cached {
            pair
        } else if prototype_path(assets, id).is_ok() {
            let proto = Self::prototype(assets, id)?;
            ensure!(record.kind == proto.obj.kind, "prototype class mismatch");
            (proto.obj, Some(proto.current))
        } else {
            (
                Object {
                    proto: id,
                    kind: record.kind,
                    ..Object::blank()
                },
                None,
            )
        };
        if let Some(cache) = cache {
            cache.0.entry(id).or_insert_with(|| (obj, defaults.clone()));
        }
        ensure!(record.kind == obj.kind, "prototype class mismatch");
        let mut edit = Self {
            obj,
            sector_aptitude: 0,
            defaults,
            source: Target::Detached,
            current: record,
            original: bytes,
            check_palette: false,
        };
        for (&field, value) in edit.current.values.range(..=36) {
            read_common(&mut value.as_slice(), field - 1, &mut edit.obj)?;
        }
        match edit.obj.kind {
            0 => edit.obj.type_flags = edit.get(39) as u32,
            3 => edit.obj.type_flags = edit.get(69) as u32,
            _ => {}
        }
        edit.obj.update_flags();
        Ok(edit)
    }

    pub fn bytes(&self) -> Result<Vec<u8>> {
        Ok(self.current.encode())
    }

    pub fn save_prototype(mut self, assets: &mut Assets, dir: &Path) -> Result<()> {
        let Target::Prototype(path) = &self.source else {
            bail!("expected prototype")
        };
        let name = path
            .strip_prefix("proto/")
            .filter(|p| valid_name(p))
            .context("invalid prototype name")?
            .to_owned();
        ensure!(
            assets.read(path)? == self.original,
            "prototype changed since opening"
        );
        self.validate_palette(assets)?;
        let folder = dir.join("proto");
        ensure!(!folder.is_symlink(), "linked prototype directory");
        fs::create_dir_all(&folder)?;
        let dest = folder.join(name);
        write_file(dest.clone(), &self.bytes()?)?;
        assets.index_prototype(dest);
        Ok(())
    }

    fn value(&self, field: usize) -> Option<&[u8]> {
        self.current
            .values
            .get(&field)
            .or_else(|| self.defaults.as_ref()?.values.get(&field))
            .map(Vec::as_slice)
    }

    pub(crate) fn properties(&self) -> Vec<(usize, &'static str, i32, Option<i32>, bool)> {
        use crate::schema::{numbers, selectors, Property};
        let k = self.obj.kind;
        let mut fields = vec![3, 4, 12, 22, 23, 26, 27, 28, 29, 30, 33];
        for p in numbers(k)
            .into_iter()
            .map(|r| r.2)
            .chain(selectors(k).into_iter().map(|r| r.3))
        {
            if let Property::Number(n) = p {
                fields.push(n);
            }
        }
        fields.sort_unstable();
        fields.dedup();
        fields
            .into_iter()
            .filter_map(|field| {
                if field_type(field) != Type::Int || self.value(field)?.len() != 4 {
                    return None;
                }
                let fallback = self
                    .defaults
                    .as_ref()
                    .and_then(|b| b.values.get(&field))
                    .and_then(|b| b.as_slice().try_into().ok())
                    .map(i32::from_le_bytes);
                Some((
                    field,
                    *crate::operations::OBJECT_FIELDS.get(field)?,
                    self.get(field),
                    fallback,
                    self.current.values.contains_key(&field),
                ))
            })
            .collect()
    }
    pub(crate) fn set_property(&mut self, field: usize, value: Option<i32>) -> Result<()> {
        let (_, _, _, fallback, _) = self
            .properties()
            .into_iter()
            .find(|r| r.0 == field)
            .context("Not an editable scalar for this object")?;
        if let Some(value) = value {
            if field == 12 {
                ensure!((1..=1000).contains(&value), "Scale outside 1..1000");
            }
            if matches!(field, 3 | 4) {
                ensure!(
                    (-32768..=32767).contains(&value),
                    "Offset outside signed 16-bit range"
                );
            }
            self.set_explicit(field, value)
        } else {
            ensure!(!self.current.proto, "Cannot reset a prototype");
            self.set(field, fallback.context("No prototype value")?)?;
            let bit = layout(self.obj.kind)?
                .find(|r| r.0 == field)
                .context("Unknown field")?
                .1;
            self.current.values.remove(&field);
            self.current.header[58 + bit / 8] &= !(1 << (bit % 8));
            Ok(())
        }
    }

    pub fn get(&self, field: usize) -> i32 {
        self.value(field)
            .and_then(|b| b.try_into().ok())
            .map(i32::from_le_bytes)
            .unwrap_or_default()
    }

    pub fn set(&mut self, field: usize, value: i32) -> Result<()> {
        ensure!(
            field_type(field) == Type::Int && self.value(field).is_some(),
            "not a scalar property"
        );
        if self.get(field) != value {
            let bytes = value.to_le_bytes();
            self.current.set(field, bytes.to_vec())?;
            if field <= 36 {
                read_common(&mut bytes.as_slice(), field - 1, &mut self.obj)?;
                self.obj.update_flags();
            } else if matches!((self.obj.kind, field), (0, 39) | (3, 69)) {
                self.obj.type_flags = value as u32;
            }
        }
        Ok(())
    }

    // Some original editor operations write an override even when it
    // currently equals the prototype. Keep that value on later reloads.
    pub(crate) fn set_explicit(&mut self, field: usize, value: i32) -> Result<()> {
        self.set(field, value)?;
        if !self.current.values.contains_key(&field) {
            self.current.set(field, value.to_le_bytes().to_vec())?;
        }
        Ok(())
    }

    pub fn array(&self, field: usize) -> Result<Vec<(usize, Vec<u8>)>> {
        let Type::Array(width) = field_type(field) else {
            bail!("not an array")
        };
        let mut input = self.value(field).context("absent array field")?;
        if take(&mut input, 1)?[0] == 0 {
            return Ok(vec![]);
        }
        ensure!(
            word(&mut input)? as usize == width,
            "invalid array element size"
        );
        let count = word(&mut input)? as usize;
        take(&mut input, 4)?;
        let mut payload = take(
            &mut input,
            count.checked_mul(width).context("array overflow")?,
        )?;
        let mut rows = Vec::new();
        for i in 0..word(&mut input)? as usize {
            let mut mask = word(&mut input)?;
            while mask != 0 {
                let key = i * 32 + mask.trailing_zeros() as usize;
                rows.push((key, take(&mut payload, width)?.to_vec()));
                mask &= mask - 1;
            }
        }
        ensure!(
            payload.is_empty() && input.is_empty(),
            "invalid array index"
        );
        Ok(rows)
    }

    // Numeric controls keep an explicit slot when a value returns to zero.
    pub(crate) fn put_array_int(&mut self, field: usize, index: usize, value: i32) -> Result<()> {
        let mut rows = self.array(field)?;
        let bytes = value.to_le_bytes().to_vec();
        if let Some((_, v)) = rows.iter_mut().find(|r| r.0 == index) {
            *v = bytes;
        } else {
            rows.push((index, bytes));
        }
        self.set_array(field, &rows)
    }

    pub fn set_array(&mut self, field: usize, items: &[(usize, Vec<u8>)]) -> Result<()> {
        self.write_array(field, items, false)
    }

    pub(super) fn write_array(
        &mut self,
        field: usize,
        items: &[(usize, Vec<u8>)],
        explicit: bool,
    ) -> Result<()> {
        let Type::Array(width) = field_type(field) else {
            bail!("not an array")
        };
        let mut rows: Vec<_> = items.iter().collect();
        rows.sort_by_key(|r| r.0);
        ensure!(
            rows.iter().all(|(i, b)| *i <= 0xffff && b.len() == width)
                && rows.windows(2).all(|p| p[0].0 != p[1].0),
            "invalid array entries"
        );
        let prior = self.array(field)?;
        if !explicit && prior.iter().eq(rows.iter().copied()) {
            return Ok(());
        }
        if rows.is_empty() && !explicit {
            return self.current.set(field, vec![0]);
        }
        let old = self.value(field).unwrap();
        let mut out = vec![1];
        out.extend((width as u32).to_le_bytes());
        out.extend((rows.len() as u32).to_le_bytes());
        // Preserve existing instance IDs, never copy a prototype's runtime index.
        out.extend(
            self.current
                .values
                .get(&field)
                .and_then(|b| b.get(9..13))
                .unwrap_or(&[0; 4]),
        );
        let bits = rows.last().map_or(0, |row| row.0 / 32 + 1);
        let old_words = old
            .get(13 + prior.len() * width..17 + prior.len() * width)
            .map(|b| u32::from_le_bytes(b.try_into().unwrap()) as usize)
            .unwrap_or(2);
        let mut words = vec![0u32; bits.max(old_words)];
        for (i, bytes) in rows {
            out.extend_from_slice(bytes);
            words[*i / 32] |= 1 << (*i % 32);
        }
        out.extend((words.len() as u32).to_le_bytes());
        for v in words {
            out.extend(v.to_le_bytes());
        }
        self.current.set(field, out)
    }

    pub fn stand(&mut self, night: bool, x: i32, y: i32) -> Result<()> {
        ensure!(
            self.obj.kind == 16 && x >= 0 && y >= 0,
            "invalid NPC standpoint"
        );
        let mut bytes = vec![1];
        bytes.extend(x.to_le_bytes());
        bytes.extend(y.to_le_bytes());
        self.current.set(if night { 290 } else { 289 }, bytes)
    }

    pub fn waypoints(&self, _night: bool) -> Result<Vec<(i32, i32)>> {
        self.array(287)?
            .into_iter()
            .map(|(_, b)| {
                Ok((
                    i32::from_le_bytes(b[..4].try_into()?),
                    i32::from_le_bytes(b[4..].try_into()?),
                ))
            })
            .collect()
    }

    pub(super) fn mobile_name(&self) -> Option<&str> {
        if let Target::Mobile(name) = &self.source {
            Some(name)
        } else {
            None
        }
    }

    // The map command changes only the route. AI flags and the current
    // waypoint are independent properties edited on the NPC sheet.
    pub(super) fn write_patrol(&mut self, points: &[(i32, i32)]) -> Result<()> {
        ensure!(
            points.iter().all(|&(x, y)| x >= 0 && y >= 0),
            "invalid waypoint"
        );
        let rows: Vec<_> = points
            .iter()
            .enumerate()
            .map(|(i, (x, y))| {
                let mut bytes = x.to_le_bytes().to_vec();
                bytes.extend(y.to_le_bytes());
                (i, bytes)
            })
            .collect();
        self.write_array(287, &rows, true)
    }

    pub fn set_waypoints(&mut self, night: bool, points: &[(i32, i32)]) -> Result<()> {
        self.write_patrol(points)?;
        self.set(288, 0)?;
        let flags = self.get(280);
        self.set(
            280,
            if points.is_empty() {
                flags & !6
            } else {
                flags | if night { 4 } else { 2 }
            },
        )
    }
    pub fn object_id(&self) -> [u8; 24] {
        self.current.header[28..52].try_into().unwrap()
    }

    // 00486FA0. Menu 137 displays the serialized ID without a file suffix.
    pub(crate) fn id_label(&self) -> Option<String> {
        let id = self.object_id();
        let kind = u16::from_le_bytes(id[..2].try_into().ok()?);
        let word = |offset: usize| u32::from_le_bytes(id[offset..offset + 4].try_into().unwrap());
        match kind {
            1 => Some(format!("A_{:08X}", word(8))),
            2 => Some(
                inventory::filename(&id)
                    .ok()?
                    .trim_end_matches(".mob")
                    .to_ascii_uppercase(),
            ),
            3 => Some(format!(
                "P_{:08X}_{:08X}_{:08X}_{:08X}",
                word(8),
                word(12),
                word(16),
                word(20)
            )),
            _ => None,
        }
    }

    pub fn reference(&self, field: usize) -> Option<[u8; 24]> {
        if field_type(field) != Type::Handle {
            return None;
        }
        self.value(field)?.get(1..25)?.try_into().ok()
    }

    // 004920C0 explicitly stores the leader, even if null, and clears
    // combat focus when a critter dies without an attacker in the editor.
    pub(super) fn record_death(&mut self, second: i32, constitution: i32) -> Result<()> {
        if self.get(218) & 0x04000000 == 0 {
            self.set_explicit(226, self.get(226).max(0))?;
        }
        // 004D8FC0 calls 0041D070 even when there is no poison damage.
        // This materializes the inherited stat array in the MOB.
        let mut stats = self.array(220)?;
        if let Some((_, bytes)) = stats.iter_mut().find(|r| r.0 == 24) {
            let poison = i32::from_le_bytes(bytes.as_slice().try_into()?);
            *bytes = if constitution >= 20 {
                0
            } else {
                poison.clamp(0, 1000)
            }
            .to_le_bytes()
            .to_vec();
        } else {
            stats.push((24, vec![0; 4]));
        }
        self.write_array(220, &stats, true)?;
        self.set_explicit(244, second)?;
        self.current
            .set(281, self.value(281).unwrap_or(&[0]).to_vec())?;
        self.current.set(283, vec![0])
    }

    pub fn set_ref(&mut self, field: usize, id: [u8; 24]) -> Result<()> {
        ensure!(field_type(field) == Type::Handle, "not an object reference");
        ensure!(
            u16::from_le_bytes([id[0], id[1]]) <= 3,
            "invalid object reference"
        );
        if self.reference(field).unwrap_or_default() == id {
            return Ok(());
        }
        if id[..2] == [0, 0] {
            return self.current.set(field, vec![0]);
        }
        let mut bytes = vec![1];
        bytes.extend(id);
        self.current.set(field, bytes)
    }

    // WorldEd 0045f630 / 0051b730. Wall corners turn with their cardinal
    // direction. The two damage bits follow the exposed sides of the wall.
    pub fn rotate(&mut self) -> Result<()> {
        self.set(1, Self::rotated_art(self.obj) as i32)
    }
    pub(crate) fn rotated_art(obj: Object) -> u32 {
        let mut art = obj.art;
        let kind = art >> 28;
        if obj.flags & 1 != 0
            || matches!(kind, 0 | 5 | 6 | 8 | 10 | 11)
            || (kind == 9 && art & 1 != 0)
        {
            return art;
        }
        let shift = if matches!(kind, 9 | 14) { 9 } else { 11 };
        let rotation = (art >> shift) & 7;
        let next = (rotation + 1) & 7;
        art = (art & !(7 << shift)) | (next << shift);
        let old = (rotation / 2) as usize;
        let new = (next / 2) as usize;
        if kind == 1 && old != new {
            let piece = art >> 14 & 63;
            for (table, offset) in [
                ([6, 1, 3, 2], 0),
                ([2, 4, 1, 5], 0),
                ([6, 1, 3, 2], 2),
                ([2, 4, 1, 5], 2),
            ] {
                if piece == table[(old + offset) % 4] {
                    art = (art & !(63 << 14)) | (table[(new + offset) % 4] << 14);
                    break;
                }
            }
            if matches!(old, 0 | 3) != matches!(new, 0 | 3) {
                art = (art & !0x480) | ((art & 0x80) << 3) | ((art & 0x400) >> 3);
            }
        }
        if kind == 1 || kind == 3 {
            art = (art & !0x3f) | ((new as u32 & 1) * 0x11);
        }
        art
    }

    pub fn variant(&mut self) -> Result<()> {
        ensure!(self.obj.kind == 0, "not a wall");
        let art = self.obj.art;
        self.set(
            1,
            ((art & !0x300) | (art.wrapping_add(0x100) & 0x300)) as i32,
        )
    }

    pub fn palette(&mut self) -> Result<()> {
        let art = self.obj.art;
        if self.obj.flags & 1 == 0 && !matches!(art >> 28, 9 | 11) {
            self.set(1, ((art & !0x30) | (art.wrapping_add(0x10) & 0x30)) as i32)?;
            self.check_palette = true;
        }
        Ok(())
    }

    fn validate_palette(&mut self, assets: &mut Assets) -> Result<()> {
        if self.check_palette && !assets.palette_available(self.obj.art) {
            self.set(1, (self.obj.art & !0x30) as i32)?;
        }
        Ok(())
    }

    // 0045EB10. Map::damage_object handles wall propagation and inventory.
    pub fn damage(&mut self) -> Result<()> {
        if self.obj.flags & 1 != 0 {
            return Ok(());
        }
        match self.obj.kind {
            0 => self.set(1, self.get(1) | 0x480),
            1 if self.obj.art & 0x400 != 0 => self.set(19, self.get(19) | 1),
            1 => {
                self.set(46, self.get(46) | 0x80)?;
                // 004A2690 resets the window frame on the first hit.
                if self.obj.art & 0x200 == 0 {
                    self.set(1, (self.get(1) & !0x7c000) | 0x200)?;
                }
                Ok(())
            }
            2 if self.obj.proto == 3023 + 20 => self.set_explicit(29, 0),
            2 => {
                ensure!(self.get(59) == 0, "container still holds items");
                self.set(19, self.get(19) | 1)
            }
            3 if self.get(69) & 0x20 != 0 => {
                self.set_explicit(69, self.get(69) | 0x400)?;
                self.set_explicit(19, self.get(19) | 2)?;
                self.set_explicit(29, 0)
            }
            3 if self.get(69) & 2 == 0 => {
                if self.get(25) != -1 {
                    self.set(1, self.get(25))?;
                }
                self.set_explicit(29, self.get(27).saturating_add(self.get(28)).max(0))?;
                self.set(69, self.get(69) | 2)?;
                self.set_explicit(19, self.get(19) | 0x400000)
            }
            // 0051D3A0 / 0051D3C0 use bit 10 only for item AIDs.
            5..=14 if self.obj.art >> 28 != 6 || self.obj.art & 0x400 == 0 => {
                for field in [1, 93] {
                    if self.get(field) >> 28 == 6 {
                        self.set(field, self.get(field) | 0x400)?;
                    }
                }
                self.set(29, 0)
            }
            17 if self.get(25) != -1 && self.get(307) & 2 == 0 => {
                self.set(1, self.get(25))?;
                self.set(29, 0)?;
                self.set(307, self.get(307) | 2)
            }
            3 | 5..=14 | 17 => self.set(19, self.get(19) | 1),
            _ => Ok(()),
        }
    }
}

impl Map {
    pub(super) fn picked(
        &mut self,
        assets: &mut Assets,
        x: i32,
        y: i32,
    ) -> Result<(usize, Object)> {
        let selected = self.selected.filter(|obj| obj.x == x && obj.y == y);
        let slot = self.selected_slot;
        let s = self.sector(assets, x >> 6, y >> 6)?;
        let index = match selected {
            Some(found) => slot
                .filter(|&i| s.objects.get(i) == Some(&found))
                .or_else(|| s.objects.iter().rposition(|obj| *obj == found)),
            None => s.objects.iter().rposition(|obj| obj.x == x && obj.y == y),
        }
        .context("no object on tile")?;
        Ok((index, s.objects[index]))
    }

    pub fn hit(&mut self, assets: &mut Assets, x: i32, y: i32) -> Option<Object> {
        self.picked(assets, x, y).ok().map(|(_, obj)| obj)
    }

    fn mobile_record(&self, assets: &mut Assets, name: &str) -> Result<Vec<u8>> {
        ensure!(
            valid_name(name) && name.ends_with(".mob"),
            "invalid mobile filename"
        );
        if let Some(data) = self.new_mobiles.get(name) {
            return Ok(data.clone());
        }
        assets.read(&format!("maps/{}/{name}", self.info.name))
    }

    pub fn instance(&mut self, assets: &mut Assets, x: i32, y: i32) -> Result<Instance> {
        let (index, _) = self.picked(assets, x, y)?;
        self.instance_at(assets, x >> 6, y >> 6, index)
    }

    // 004102F0 calls obj_get_id (00466E10) before showing menu 137.
    // In editor mode this allocates a GUID even when the menu is dismissed.
    pub(crate) fn assign_object_id(&mut self, a: &mut Assets, x: i32, y: i32) -> Result<String> {
        let id = self
            .menu_instance(a, x, y, false)?
            .id_label()
            .context("No object ID")?;
        self.sector(a, x >> 6, y >> 6)?.dirty = true;
        Ok(id)
    }

    pub(crate) fn menu_instance(
        &mut self,
        assets: &mut Assets,
        x: i32,
        y: i32,
        campaign: bool,
    ) -> Result<Instance> {
        let mut edit = self.instance(assets, x, y)?;
        if let Target::Sector(index) = edit.source {
            if !campaign && edit.object_id()[..2] == [0, 0] {
                let mut id = [0; 24];
                id[0] = 2;
                id[8..].copy_from_slice(&crate::guid()?);
                let sector = self.sector(assets, x >> 6, y >> 6)?;
                let start =
                    sector.bytes.len() - 4 - sector.object_bytes + sector.records[index].start;
                sector.bytes[start + 28..start + 52].copy_from_slice(&id);
                sector.assigned_ids = true;
                edit.original[28..52].copy_from_slice(&id);
                edit.current.header[28..52].copy_from_slice(&id);
            }
        }
        Ok(edit)
    }

    pub(crate) fn instance_at(
        &mut self,
        assets: &mut Assets,
        sx: i32,
        sy: i32,
        index: usize,
    ) -> Result<Instance> {
        self.scan_instance(assets, sx, sy, index, None)
    }
    pub(crate) fn scan_instance(
        &mut self,
        assets: &mut Assets,
        sx: i32,
        sy: i32,
        index: usize,
        cache: Option<&mut ScanDefaults>,
    ) -> Result<Instance> {
        let sector = self.sector(assets, sx, sy)?;
        let obj = *sector.objects.get(index).context("missing object")?;
        let sector_aptitude = sector.properties(false).aptitude;
        let (bytes, source) = if let Some(range) = sector.records.get(index) {
            let base = sector.bytes.len() - 4 - sector.object_bytes;
            (
                sector.bytes[base + range.start..base + range.end].to_vec(),
                Target::Sector(index),
            )
        } else {
            let pos = index - sector.records.len();
            let name = self
                .mobile
                .get(&sector_id(sx, sy))
                .and_then(|list| list.get(pos))
                .context("missing mobile")?
                .name
                .clone();
            (self.mobile_record(assets, &name)?, Target::Mobile(name))
        };
        let mut edit = Instance::decode_instance(bytes, assets, cache)?;
        edit.source = source;
        edit.sector_aptitude = sector_aptitude;
        edit.obj.x = obj.x;
        edit.obj.y = obj.y;
        Ok(edit)
    }

    pub fn update_instance(&mut self, assets: &mut Assets, mut edit: Instance) -> Result<()> {
        edit.validate_palette(assets)?;
        let bytes = edit.bytes()?;
        if bytes == edit.original {
            return Ok(());
        }
        let obj = edit.obj;
        let (sx, sy) = (obj.x >> 6, obj.y >> 6);
        ensure!(self.inside(obj.x, obj.y), "outside map");
        match edit.source {
            Target::Sector(index) => {
                let s = self.sector(assets, sx, sy)?;
                let range = s.records.get(index).context("missing object")?.clone();
                let base = s.bytes.len() - 4 - s.object_bytes;
                let location = base + range.start..base + range.end;
                ensure!(
                    s.bytes[location.clone()] == edit.original,
                    "object changed since opening"
                );
                let len = bytes.len();
                s.bytes.splice(location, bytes);
                s.object_bytes = s.object_bytes - range.len() + len;
                s.records[index].end = range.start + len;
                for r in &mut s.records[index + 1..] {
                    r.start = r.start - range.len() + len;
                    r.end = r.end - range.len() + len;
                }
                s.objects[index] = obj;
                s.dirty = true;
            }
            Target::Mobile(name) => {
                ensure!(
                    self.mobile_record(assets, &name)? == edit.original,
                    "mobile changed since opening"
                );
                let key = sector_id(sx, sy);
                let pos = self
                    .mobile
                    .get(&key)
                    .and_then(|list| list.iter().position(|m| m.name == name))
                    .context("missing mobile")?;
                let s = self.sector(assets, sx, sy)?;
                s.objects[s.records.len() + pos] = obj;
                self.mobile.get_mut(&key).unwrap()[pos].obj = obj;
                self.new_mobiles.insert(name, bytes);
            }
            _ => bail!("not a placed object"),
        }
        Ok(())
    }

    // 0045ED9A and 0045C5F0. In editor mode destruction removes
    // the record. Other objects on the same tile must keep their slots.
    pub(super) fn remove_destroyed(&mut self, assets: &mut Assets, edit: Instance) -> Result<()> {
        let (x, y) = (edit.obj.x, edit.obj.y);
        let (sx, sy) = (x >> 6, y >> 6);
        let index = match &edit.source {
            Target::Sector(index) => *index,
            Target::Mobile(name) => {
                let pos = self
                    .mobile
                    .get(&sector_id(sx, sy))
                    .and_then(|list| list.iter().position(|m| &m.name == name))
                    .context("missing mobile")?;
                self.sector(assets, sx, sy)?.records.len() + pos
            }
            _ => bail!("not a placed object"),
        };
        let current = self.instance_at(assets, sx, sy, index)?;
        ensure!(
            current.original == edit.original,
            "object changed since opening"
        );
        self.delete_instance_at(assets, x, y, index)?;
        if self.selected == Some(current.obj) {
            self.selected = None;
        }
        Ok(())
    }

    pub fn delete_instance(&mut self, assets: &mut Assets, x: i32, y: i32) -> Result<()> {
        let (index, _) = self.picked(assets, x, y)?;
        self.delete_instance_at(assets, x, y, index)
    }

    fn delete_instance_at(
        &mut self,
        assets: &mut Assets,
        x: i32,
        y: i32,
        index: usize,
    ) -> Result<()> {
        let (sx, sy) = (x >> 6, y >> 6);
        let id = sector_id(sx, sy);
        let s = self.sector(assets, sx, sy)?;
        if index < s.records.len() {
            return s.remove_object(index);
        }
        let pos = index - s.records.len();
        let entry = self
            .mobile
            .get(&id)
            .and_then(|list| list.get(pos))
            .context("missing mobile")?;
        let pending = entry.pending.is_some();
        let name = entry.name.clone();
        ensure!(
            valid_name(&name) && name.ends_with(".mob"),
            "invalid mobile filename"
        );
        if matches!(entry.obj.kind, 2 | 15 | 16) {
            let owner = self.instance_at(assets, sx, sy, index)?;
            self.remove_contents(assets, &owner)?;
        }
        if pending {
            ensure!(
                self.remove_pending(assets, x, y, pos)?,
                "missing new mobile"
            );
        } else {
            let marker = format!("{}.del", name.trim_end_matches(".mob"));
            self.sector(assets, sx, sy)?.objects.remove(index);
            self.mobile.get_mut(&id).unwrap().remove(pos);
            self.new_mobiles.remove(&name);
            self.new_mobiles.insert(marker, vec![1]);
        }
        self.patrols.forget(&name);
        Ok(())
    }
}

#[cfg(test)]
pub(super) mod tests {
    use super::*;
    use inventory::Item;

    pub(in crate::map) fn prototype_bytes(kind: u32, id: u32, art: u32) -> Result<Vec<u8>> {
        let mut header = vec![0; 56 + 4 * bitmap_words(kind)?];
        header[..4].copy_from_slice(&119u32.to_le_bytes());
        header[4..6].fill(0xff);
        header[28] = 1;
        header[36..40].copy_from_slice(&id.to_le_bytes());
        header[52..56].copy_from_slice(&kind.to_le_bytes());
        let mut values = BTreeMap::new();
        for (f, _) in layout(kind)? {
            let data = if field_type(f) == Type::Int {
                let n = match f {
                    1 | 24 => art,
                    12 => 100,
                    27 => 75,
                    _ => 0,
                };
                n.to_le_bytes().to_vec()
            } else {
                vec![0]
            };
            values.insert(f, data);
        }
        Ok(Record {
            header,
            kind,
            proto: true,
            values,
        }
        .encode())
    }

    #[test]
    fn sheet_flags_match_object_classes_and_survive_mobile_roundtrip() -> Result<()> {
        use crate::schema::{flag_ids, Property};
        let common = [1, 2, 3, 4, 5, 6, 7, 8, 10, 11];
        for (kind, extra) in [
            (0, vec![]),
            (1, (12..=20).collect()),
            (2, (12..=20).collect()),
            (3, (21..=25).collect()),
            (5, (26..=45).collect()),
            (12, std::iter::once(46).chain(26..=39).collect()),
            (14, (26..=39).chain([47]).collect()),
            (16, (48..=68).collect()),
            (17, vec![]),
        ] {
            let ids = flag_ids(kind).into_iter().map(|(id, _, _)| id);
            assert!(ids.eq(common.into_iter().chain(extra)), "kind {kind}");
        }
        let tmp = tempfile::tempdir()?;
        let dir = tmp.path().join("data/proto");
        fs::create_dir_all(&dir)?;
        for (kind, id, key, field) in [(12, 13081, 46, 193), (14, 15085, 47, 211)] {
            fs::write(
                dir.join(format!("{id:06} - Item.pro")),
                prototype_bytes(kind, id, 0x60020000)?,
            )?;
            let mut a = Assets::open(tmp.path(), "demo")?;
            let p = Instance::prototype(&mut a, id)?;
            let mut item =
                Instance::from_bytes(crate::map::mobile::record(p.obj, [1; 16])?, &mut a)?;
            item.set(20, 0x4000)?;
            item.set(field, 0x14)?;
            let (_, f, shift) = flag_ids(kind).into_iter().find(|row| row.0 == key).unwrap();
            let checkbox = Property::Bits(f, shift, 1);
            for value in [1, 0] {
                checkbox.write(&mut item, value)?;
                item = Instance::from_bytes(item.bytes()?, &mut a)?;
                assert_eq!(item.get(field), 0x14 | value);
                assert_eq!(item.get(20), 0x4000);
                if kind == 14 {
                    assert_eq!(inventory::fits_equipment(&item, 1005), value != 0);
                }
            }
        }
        Ok(())
    }

    #[test]
    fn weapon_sheet_retains_explicit_zero_damage_and_resistances() -> Result<()> {
        use crate::schema::{damage_positions, numbers, summaries};
        let tmp = tempfile::tempdir()?;
        let root = tmp.path();
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::create_dir_all(root.join("data/proto"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        fs::write(
            root.join("data/proto/006001 - weapon.pro"),
            prototype_bytes(5, 6001, 0x40000000)?,
        )?;
        let mut a = Assets::open(root, "demo")?;
        let proto = Instance::prototype(&mut a, 6001)?;
        let mut dagger =
            Instance::from_bytes(crate::map::mobile::record(proto.obj, [1; 16])?, &mut a)?;
        let fields = numbers(5);
        assert_eq!(fields.len(), 22);
        for (i, &(_, id, p)) in fields.iter().take(5).enumerate() {
            assert_eq!(id, 7017 + 2 * i as i32);
            p.write(&mut dagger, -7)?;
            p.write(&mut dagger, 0)?;
        }
        let values = [1, 1000, 99, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12];
        for ((p, id, _, _), v) in damage_positions().zip(values) {
            p.write(&mut dagger, v)?;
            if id == 7105 {
                p.write(&mut dagger, 0)?;
            }
        }
        assert_eq!(
            summaries(&dagger, &mut a, 1082)?[&1082],
            "  0   1   4   7  10\n1000   2   5   8  11\n 99   3   6   9  12\n"
        );
        for (p, _, _, _) in damage_positions() {
            p.write(&mut dagger, 0)?;
        }
        let loaded = Instance::from_bytes(dagger.bytes()?, &mut a)?;
        for f in [31, 116, 117, 118] {
            let entries = loaded.array(f)?;
            assert_eq!(entries.len(), 5);
            for (i, (index, bytes)) in entries.iter().enumerate() {
                assert_eq!(*index, i);
                assert_eq!(bytes, &[0; 4]);
            }
        }
        Ok(())
    }

    #[test]
    fn generator_and_blend_match_npc_serialization() -> Result<()> {
        use crate::schema::{Blend, Generator};
        let tmp = tempfile::tempdir()?;
        let root = tmp.path();
        fs::create_dir_all(root.join("data/proto"))?;
        fs::create_dir_all(root.join("modules/demo"))?;
        fs::write(
            root.join("data/proto/017087 - NPC.pro"),
            prototype_bytes(16, 17087, 0x20002000)?,
        )?;
        let mut a = Assets::open(root, "demo")?;
        let mut obj = Instance::prototype(&mut a, 17087)?.obj;
        (obj.x, obj.y) = (512, 512);
        let b = mobile::record(obj, [1; 16])?;
        let mut npc = Instance::from_bytes(b.clone(), &mut a)?;
        let mut last = 0;
        let mut g = Generator::load(&npc, &mut last);
        let mut blend = Blend::load(&npc);
        assert!(!g.enabled && !blend.enabled);
        g.save(&mut npc, &mut last)?;
        blend.save(&mut npc)?;
        assert_eq!(npc.bytes()?, b);
        g.enabled = true;
        g.total = 999; // Ignore Total forces 1, even for out-of-range text.
        g.save(&mut npc, &mut last)?;
        assert_eq!(npc.get(301) as u32, 0xb8010080);
        assert_eq!(npc.get(280) & 0xe80000, 0x480000);
        assert_eq!(npc.get(19) & 0x400002, 0x400002);
        g.time = 2;
        g.all = true;
        g.rate = 7;
        g.inactive = false;
        g.unlimited = false;
        g.id = 198;
        g.concurrent = 31;
        let before = npc.bytes()?;
        assert!(g.save(&mut npc, &mut last).is_err());
        assert_eq!(last, 0);
        blend.enabled = true;
        blend.alpha = 256;
        assert!(blend.save(&mut npc).is_err());
        assert_eq!(npc.bytes()?, before);
        blend.alpha = 72;
        blend.save(&mut npc)?;
        g.total = 108;
        g.save(&mut npc, &mut last)?;
        assert_eq!(npc.get(301), 0x5637f600);
        assert_eq!(last, 198);
        let mut npc = Instance::from_bytes(npc.bytes()?, &mut a)?;
        assert_eq!(Generator::load(&npc, &mut last), g);
        assert!(Blend::load(&npc).enabled);
        npc.set(301, npc.get(301) | 53)?;
        g.save(&mut npc, &mut last)?;
        assert_eq!(npc.get(301) & 127, 53);
        g.enabled = false;
        g.save(&mut npc, &mut last)?;
        blend.enabled = false;
        blend.alpha = 0;
        blend.save(&mut npc)?;
        assert_eq!(npc.get(11), 72);
        assert_eq!(npc.get(9) & 256, 0);
        assert_eq!(npc.get(301), 0x5637f635);
        assert_eq!(npc.get(280) & 0xe80000, 0xe00000);
        assert_eq!(npc.get(19) & 0x400002, 0);
        let mut reset = Generator::load(&npc, &mut last);
        reset.enabled = true;
        reset.save(&mut npc, &mut last)?;
        assert_eq!(npc.get(301) as u32, 0xbe310080);
        Ok(())
    }

    #[test]
    fn object_script_events_preserve_empty_rows_and_local_counters() -> Result<()> {
        use crate::schema::{Attachment, SCRIPT_WARNING};
        let tmp = tempfile::tempdir()?;
        let root = tmp.path();
        fs::create_dir_all(root.join("data/proto"))?;
        fs::create_dir_all(root.join("modules/demo/scr"))?;
        fs::write(
            root.join("data/proto/017087 - NPC.pro"),
            prototype_bytes(16, 17087, 0x20002000)?,
        )?;
        fs::write(
            root.join("modules/demo/scr/30001Use.scr"),
            [1, 0, 0, 128, 10, 30, 0, 0],
        )?;
        let mut a = Assets::open(root, "demo")?;
        let mut obj = Instance::prototype(&mut a, 17087)?.obj;
        (obj.x, obj.y) = (512, 512);
        let b = mobile::record(obj, [1; 16])?;
        let mut npc = Instance::from_bytes(b.clone(), &mut a)?;
        let mut examine = Attachment::load(&npc, 0)?;
        examine.save(&mut npc)?;
        assert_eq!(npc.bytes()?, b);
        assert_eq!(examine.assign(&mut a, 894), Some(SCRIPT_WARNING));
        assert_eq!(examine.inputs, [0; 4]);
        examine.data.flags = 0x80000001;
        for (i, n) in [201, 10, 22, 36].into_iter().enumerate() {
            examine.set_counter(i, n);
        }
        assert!(examine.assign(&mut a, 894).is_none());
        examine.save(&mut npc)?;
        assert_eq!(npc.bytes()?.len(), 150);
        assert_eq!(
            npc.array(32)?[0].1,
            [1, 0, 0, 128, 201, 10, 22, 36, 126, 3, 0, 0]
        );
        let mut use_event = Attachment::load(&npc, 1)?;
        assert_eq!(use_event.assign(&mut a, 30001), None);
        assert_eq!(use_event.data.flags, 0x80000001);
        assert_eq!(use_event.inputs, [10, 30, 0, 0]);
        use_event.save(&mut npc)?;
        assert_eq!(npc.bytes()?.len(), 162);
        assert_eq!(Attachment::load(&npc, 0)?.data, examine.data);
        for mut event in [examine, use_event] {
            assert_eq!(event.assign(&mut a, 0), None);
            event.save(&mut npc)?;
            assert_eq!(npc.bytes()?.len(), 162);
        }
        let reopened = Instance::from_bytes(npc.bytes()?, &mut a)?;
        assert_eq!(reopened.array(32)?, [(0, vec![0; 12]), (1, vec![0; 12])]);
        Ok(())
    }

    #[test]
    fn object_script_counters_follow_signed_spinner_and_packed_word() {
        let mut event = crate::schema::Attachment::default();
        event.set_counter(0, 10);
        event.set_counter(1, 30);
        event.set_counter(0, 256);
        assert_eq!(event.data.counters, [0, 31, 0, 0]);
        event.set_counter(2, -1);
        assert_eq!(event.data.counters, [0, 31, 255, 255]);
        event.set_counter(3, -28336);
        assert_eq!(event.data.counters, [0, 31, 255, 80]);
    }

    #[test]
    fn scenery_damage_writes_overrides_then_removes_only_the_target() -> Result<()> {
        let root = tempfile::tempdir()?;
        let data = root.path().join("data");
        fs::create_dir_all(data.join("proto"))?;
        fs::create_dir_all(data.join("terrain"))?;
        fs::write(data.join("terrain/terrain.mes"), b"{0}{grass}")?;
        for id in [4027, 4038] {
            let bytes = prototype_bytes(3, id, 0x40000080)?;
            let mut proto = Record::parse(&bytes)?;
            proto.set(19, 0x400800_i32.to_le_bytes().to_vec())?;
            if id == 4038 {
                proto.set(69, 0x20_i32.to_le_bytes().to_vec())?;
            }
            fs::write(
                data.join(format!("proto/{id:06} - fixture.pro")),
                proto.encode(),
            )?;
        }
        let mut a = Assets::open(root.path(), "")?;
        let mut m = Map::new(
            MapInfo {
                id: 1,
                name: "scenery".into(),
                x: 32,
                y: 32,
            },
            64,
            64,
            0,
        )?;
        for proto in [4027, 4038] {
            m.place(&mut a, 32, 32, proto, 0x40000080)?;
        }
        let find = |m: &mut Map, a: &mut Assets, proto| -> Result<Instance> {
            m.selected = m
                .objects(a, 0, 0)
                .iter()
                .copied()
                .find(|o| o.proto == proto);
            ensure!(m.selected.is_some(), "missing target");
            m.menu_instance(a, 32, 32, false)
        };
        let tree = find(&mut m, &mut a, 4027)?;
        m.damage_object(&mut a, tree)?;
        let broken = find(&mut m, &mut a, 4027)?;
        assert_eq!(broken.bytes()?.len(), 95);
        assert_eq!((broken.get(69), broken.get(29)), (2, 75));
        assert_eq!(broken.current.values[&19], 0x400800_i32.to_le_bytes());
        let other = find(&mut m, &mut a, 4038)?;
        m.damage_object(&mut a, other)?;
        let other = find(&mut m, &mut a, 4038)?;
        assert_eq!((other.get(69), other.get(19)), (0x420, 0x400802));
        assert_eq!(other.current.values[&29], [0; 4]);
        let broken = find(&mut m, &mut a, 4027)?;
        let stale = broken.clone();
        m.damage_object(&mut a, broken)?;
        assert!(m.selected.is_none());
        assert!(m.damage_object(&mut a, stale).is_err());
        assert_eq!(m.objects(&mut a, 0, 0).len(), 1);
        assert_eq!(find(&mut m, &mut a, 4038)?.bytes()?, other.bytes()?);
        Ok(())
    }

    #[test]
    fn damage_respects_class_art_and_second_hit() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-damage-{}", std::process::id()));
        fs::create_dir(&root)?;
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        fs::create_dir_all(root.join("data/proto"))?;
        for (kind, id, art) in [
            (1, 2021, 0x30030000),
            (2, 3043, 0x70000000),
            (3, 4021, 0x40000000),
            (5, 5050, 0x60000800),
            (16, 17001, 0x20000000),
            (17, 18021, 0x40000000),
        ] {
            fs::write(
                root.join(format!("data/proto/{id:06} - object.pro")),
                prototype_bytes(kind, id, art)?,
            )?;
        }
        let mut a = Assets::open(&root, "")?;
        let mut npc = Instance::prototype(&mut a, 17001)?;
        let original = npc.bytes()?;
        npc.damage()?;
        assert_eq!(npc.bytes()?, original);
        let mut pile = Instance::prototype(&mut a, 3043)?;
        pile.set(29, 23)?;
        pile.damage()?;
        assert_eq!((pile.get(29), pile.obj.flags & 1), (0, 0));
        let mut window = Instance::prototype(&mut a, 2021)?;
        let mut door = window.clone();
        door.set(1, 0x30000400)?;
        door.damage()?;
        assert_eq!(door.obj.flags & 1, 1);
        window.damage()?;
        assert_eq!((window.obj.art, window.get(46)), (0x30000200, 0x80));
        let mut scenery = Instance::prototype(&mut a, 4021)?;
        let mut tree = scenery.clone();
        tree.set(69, 0x20)?;
        tree.set(29, 20)?;
        tree.damage()?;
        assert_eq!((tree.get(69), tree.get(29), tree.obj.flags), (0x420, 0, 2));
        assert_eq!(tree.obj.type_flags, 0x420);
        scenery.set(25, 0x40010000)?;
        scenery.set(28, -2)?;
        scenery.damage()?;
        assert_eq!(
            (
                scenery.obj.art,
                scenery.get(69),
                scenery.get(29),
                scenery.obj.flags
            ),
            (0x40010000, 2, 73, 0x400000)
        );
        let mut trap = Instance::prototype(&mut a, 18021)?;
        let mut no_art = trap.clone();
        no_art.set(25, -1)?;
        no_art.damage()?;
        assert_eq!(no_art.obj.flags & 1, 1);
        trap.set(25, 0x40001000)?;
        trap.damage()?;
        assert_eq!((trap.obj.art, trap.get(307)), (0x40001000, 2));
        let mut weapon = Instance::prototype(&mut a, 5050)?;
        weapon.set(93, 0x60010000)?;
        weapon.set(29, 16)?;
        weapon.damage()?;
        assert_eq!(
            (weapon.obj.art, weapon.get(93), weapon.get(29)),
            (0x60000c00, 0x60010400, 0)
        );
        for mut broken in [trap, weapon, scenery] {
            assert_eq!(broken.obj.flags & 1, 0);
            broken.damage()?;
            assert_eq!(broken.obj.flags & 1, 1);
            let bytes = broken.bytes()?;
            broken.damage()?;
            assert_eq!(broken.bytes()?, bytes);
        }
        fs::remove_dir_all(&root)?;
        Ok(())
    }

    #[test]
    fn damage_chest_collects_in_reverse_and_reuses_pile() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let root = temp.path();
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        fs::create_dir_all(root.join("data/proto"))?;
        for (kind, id, art) in [
            (2, 3043, 0x70000000),
            (2, 3044, 0x70000040),
            (5, 6049, 0x60080080),
        ] {
            fs::write(
                root.join(format!("data/proto/{id:06} - object.pro")),
                prototype_bytes(kind, id, art)?,
            )?;
        }
        let mut a = Assets::open(root, "demo")?;
        let info = MapInfo {
            id: 1,
            name: "loot".into(),
            x: 65,
            y: 66,
        };
        let mut map = Map::new(info.clone(), 128, 128, 0)?;
        let item = Item {
            id: [0; 24],
            proto: 6049,
            slot: -1,
        };
        let mut expected = Vec::new();
        let mut pile_id = None;
        for count in [1, 2, 1] {
            map.place(&mut a, 65, 66, 3044, 0x70000040)?;
            map.replace_inventory(&mut a, 65, 66, &vec![item; count])?;
            expected.extend(
                map.inventory(&mut a, 65, 66)?
                    .into_iter()
                    .rev()
                    .map(|i| i.id),
            );
            let chest = map.instance(&mut a, 65, 66)?;
            map.selected = Some(chest.obj);
            map.damage_object(&mut a, chest)?;
            assert_eq!(map.objects(&mut a, 1, 1).len(), 1);
            let result = map.instance(&mut a, 65, 66)?;
            if expected.len() == 1 {
                assert_eq!(result.object_id(), expected[0]);
                assert_eq!(result.get(94), -1);
            } else {
                assert_eq!(result.obj.proto, 3043);
                assert_eq!(
                    result.object_id(),
                    *pile_id.get_or_insert(result.object_id())
                );
                let contents = map.contents(&mut a, &result)?;
                assert!(contents
                    .iter()
                    .map(|(i, _)| i.id)
                    .eq(expected.iter().copied()));
                for (idx, (_, child)) in contents.iter().enumerate() {
                    assert_eq!(child.get(94), idx as i32);
                    assert_eq!(child.reference(88), pile_id);
                    assert_ne!(child.get(19) & 0x1000, 0);
                }
            }
        }
        let dir = root.join("modules/demo");
        map.save(&dir)?;
        a.index_map(&dir, "loot")?;
        let mut loaded = Map::open(&mut a, info)?;
        assert_eq!(loaded.objects(&mut a, 1, 1).len(), 1);
        assert!(loaded
            .inventory(&mut a, 65, 66)?
            .iter()
            .map(|i| i.id)
            .eq(expected));
        Ok(())
    }

    #[test]
    fn full_pile_does_not_absorb_gold_and_overflow_forms_another_pile() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let root = temp.path();
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        fs::create_dir_all(root.join("data/proto"))?;
        for (kind, id, art) in [
            (2, 3043, 0x70000000),
            (2, 3044, 0x70000040),
            (5, 6049, 0x60080080),
            (8, 9076, 0x60000000),
        ] {
            fs::write(
                root.join(format!("data/proto/{id:06} - fixture.pro")),
                prototype_bytes(kind, id, art)?,
            )?;
        }
        let mut a = Assets::open(root, "demo")?;
        let mut m = Map::new(
            MapInfo {
                id: 1,
                name: "loot".into(),
                x: 65,
                y: 66,
            },
            128,
            128,
            0,
        )?;
        let dagger = Item {
            id: [0; 24],
            proto: 6049,
            slot: -1,
        };
        let gold = Item {
            proto: 9076,
            ..dagger
        };
        // With no inventory art each item occupies one cell.
        m.place(&mut a, 65, 66, 3043, 0x70000000)?;
        let mut full = vec![dagger; 960];
        full[0] = gold;
        m.replace_inventory(&mut a, 65, 66, &full)?;
        let before = m.instance(&mut a, 65, 66)?.bytes()?;
        m.place(&mut a, 65, 66, 3044, 0x70000040)?;
        m.replace_inventory(&mut a, 65, 66, &[gold])?;
        let coin = m.inventory(&mut a, 65, 66)?[0];
        let chest = m.instance(&mut a, 65, 66)?;
        m.damage_object(&mut a, chest)?;
        let loose = m.instance(&mut a, 65, 66)?;
        assert_eq!(loose.object_id(), coin.id);
        assert_eq!(loose.get(94), -1);
        m.place(&mut a, 65, 66, 3044, 0x70000040)?;
        m.replace_inventory(&mut a, 65, 66, &[dagger, dagger])?;
        let added = m.inventory(&mut a, 65, 66)?;
        let chest = m.instance(&mut a, 65, 66)?;
        m.damage_object(&mut a, chest)?;
        let objects = m.objects(&mut a, 1, 1);
        assert_eq!(objects.len(), 2);
        // Same tile and identical sprites, different inventories.
        assert_eq!(objects[0], objects[1]);
        assert_eq!(m.instance_at(&mut a, 1, 1, 0)?.bytes()?, before);
        let pile = m.instance_at(&mut a, 1, 1, 1)?;
        let children = m.contents(&mut a, &pile)?;
        assert!(children
            .iter()
            .map(|(i, _)| i.id)
            .eq([coin.id, added[1].id, added[0].id]));
        Ok(())
    }

    #[test]
    fn object_links_store_name_for_notifications_and_guid_for_inventory() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let root = temp.path();
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        fs::create_dir_all(root.join("data/proto"))?;
        for (kind, id, art) in [
            (1, 2021, 0x30030000),
            (2, 3044, 0x70000040),
            (16, 17087, 0x20002000),
        ] {
            fs::write(
                root.join(format!("data/proto/{id:06} - object.pro")),
                prototype_bytes(kind, id, art)?,
            )?;
        }
        let mut a = Assets::open(root, "demo")?;
        let mut portal = Instance::prototype(&mut a, 2021)?;
        let mut npc = Instance::prototype(&mut a, 17087)?;
        let proto = Instance::prototype(&mut a, 3044)?;
        let mut chest =
            Instance::from_bytes(crate::map::mobile::record(proto.obj, [1; 16])?, &mut a)?;
        let mut links = crate::schema::ObjectLinks::default();
        assert!(links.notify(&mut chest).is_err());
        assert!(links.substitute(&mut npc).is_err());
        npc.set(22, 12656)?;
        links.remember_npc(&npc);
        links.notify(&mut chest)?;
        links.notify(&mut portal)?;
        assert_eq!((chest.get(62), portal.get(49)), (12656, 12656));
        links.remember_container(&chest);
        links.substitute(&mut npc)?;
        assert_eq!(npc.reference(294), Some(chest.object_id()));
        Ok(())
    }

    #[test]
    fn object_menu_uses_original_identifier_format() -> Result<()> {
        let bytes = prototype_bytes(2, 3044, 0x70000040)?;
        let mut obj = Instance {
            obj: crate::map::prototype(&bytes)?,
            sector_aptitude: 0,
            source: Target::Detached,
            current: Record::parse(&bytes)?,
            original: bytes,
            defaults: None,
            check_palette: false,
        };
        assert_eq!(obj.id_label().as_deref(), Some("A_00000BE4"));
        obj.current.header[28] = 2;
        obj.current.header[36..52].copy_from_slice(&[
            0xe9, 0x20, 6, 0xa9, 0xd4, 0x3b, 0x52, 0x46, 0xb0, 0xc6, 0x43, 0xc6, 0x77, 0x5e, 0xea,
            0x88,
        ]);
        assert_eq!(
            obj.id_label().as_deref(),
            Some("G_A90620E9_3BD4_4652_B0C6_43C6775EEA88")
        );
        obj.current.header[28] = 3;
        assert_eq!(
            obj.id_label().as_deref(),
            Some("P_A90620E9_46523BD4_C643C6B0_88EA5E77")
        );
        Ok(())
    }

    #[test]
    fn emptying_chest_preserves_allocated_list_and_ground_references() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let root = temp.path();
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        fs::create_dir_all(root.join("data/proto"))?;
        for (kind, id, art) in [(2, 3044, 0x70000000), (5, 6049, 0x60000000)] {
            fs::write(
                root.join(format!("data/proto/{id:06} - object.pro")),
                prototype_bytes(kind, id, art)?,
            )?;
        }
        let dir = root.join("modules/demo");
        let mut a = Assets::open(root, "demo")?;
        let info = MapInfo {
            id: 1,
            name: "drop".into(),
            x: 65,
            y: 66,
        };
        let mut map = Map::new(info.clone(), 128, 128, 0)?;
        map.place(&mut a, 65, 66, 3044, 0x70000000)?;
        let item = Item {
            id: [0; 24],
            proto: 6049,
            slot: -1,
        };
        map.replace_inventory(&mut a, 65, 66, &[item; 3])?;
        let id = map.instance(&mut a, 65, 66)?.object_id();
        map.save_registered(&mut a, &dir, None)?;
        map.drop_inventory(&mut a, 65, 66)?;
        for _ in 0..2 {
            map.save_registered(&mut a, &dir, None)?;
            map = Map::open(&mut a, info.clone())?;
            assert_eq!(map.objects(&mut a, 1, 1).len(), 4);
            for index in 0..4 {
                let obj = map.instance_at(&mut a, 1, 1, index)?;
                if obj.obj.kind == 2 {
                    assert_eq!(obj.object_id(), id);
                    assert_eq!(obj.get(59), 0);
                    let list = obj.value(60).context("missing inventory list")?;
                    assert_eq!(list.len(), 25);
                    assert_eq!(&list[..9], &[1, 24, 0, 0, 0, 0, 0, 0, 0]);
                    assert_eq!(&list[13..], &[2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
                } else {
                    assert_eq!(obj.reference(88), Some(id));
                    assert_eq!(obj.get(19) & 0x1000, 0);
                }
            }
        }
        Ok(())
    }

    #[test]
    fn damage_container_releases_existing_items_without_changing_ids() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-spill-{}", std::process::id()));
        fs::create_dir(&root)?;
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        fs::create_dir_all(root.join("data/proto"))?;
        for (kind, id, art) in [(2, 3001, 0x70000000), (5, 5050, 0x60000000)] {
            fs::write(
                root.join(format!("data/proto/{id:06} - object.pro")),
                prototype_bytes(kind, id, art)?,
            )?;
        }
        let module = root.join("modules/demo");
        let mut a = Assets::open(&root, "")?;
        let info = MapInfo {
            id: 0,
            name: "spill".into(),
            x: 65,
            y: 66,
        };
        let mut map = Map::new(info.clone(), 128, 128, 0)?;
        map.place(&mut a, 65, 66, 3001, 0x70000000)?;
        let item = Item {
            id: [0; 24],
            proto: 5050,
            slot: -1,
        };
        map.replace_inventory(&mut a, 65, 66, &[item, item])?;
        let items = map.inventory(&mut a, 65, 66)?;
        let chest = map.instance(&mut a, 65, 66)?;
        let former = chest.object_id();
        let mut invalid = chest.clone();
        invalid.set(59, 3)?;
        let before = map.new_mobiles.clone();
        assert!(map.damage_object(&mut a, invalid).is_err());
        assert_eq!(map.new_mobiles, before);
        map.damage_object(&mut a, chest)?;
        assert_eq!(map.hit(&mut a, 65, 66).unwrap().kind, 5);
        map.save(&module)?;
        a.index_map(&module, "spill")?;
        let mut map = Map::open(&mut a, info)?;
        let mut ids = HashSet::new();
        // No junk pile prototype in this module. Both items stay loose.
        assert_eq!(map.objects(&mut a, 1, 1).len(), 2);
        for index in 0..2 {
            let edit = map.instance_at(&mut a, 1, 1, index)?;
            assert_eq!((edit.obj.x, edit.obj.y), (65, 66));
            assert_eq!(edit.obj.kind, 5);
            assert_eq!(edit.obj.flags & 0x1000, 0);
            assert_eq!(edit.reference(88), Some(former));
            ids.insert(edit.object_id());
        }
        assert_eq!(ids, items.into_iter().map(|item| item.id).collect());
        // After reopening, a second save resolves the deleted owner's
        // dangling reference. It must preserve concurrent edits to the item.
        let mut first = map.instance_at(&mut a, 1, 1, 0)?;
        first.set(3, 14)?;
        map.update_instance(&mut a, first)?;
        map.resolve_ground_parents(&mut a)?;
        map.save(&module)?;
        a.index_map(&module, "spill")?;
        for i in 0..2 {
            let item = map.instance_at(&mut a, 1, 1, i)?;
            assert_eq!(item.reference(88), None);
            assert_eq!(item.get(3), if i == 0 { 14 } else { 0 });
            assert!(ids.contains(&item.object_id()));
        }
        fs::remove_dir_all(&root)?;
        Ok(())
    }

    #[test]
    fn object_edits_and_inventory_survive_reload() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-instance-{}", std::process::id()));
        fs::create_dir(&root)?;
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        fs::create_dir_all(root.join("data/proto"))?;
        for (kind, id, art) in [
            (0, 1020, 0x10000000),
            (16, 17001, 0x20000000),
            (5, 5050, 0x60000000),
            (2, 3001, 0x70000000),
        ] {
            fs::write(
                root.join(format!("data/proto/{id:06} - object.pro")),
                prototype_bytes(kind, id, art)?,
            )?;
        }
        let module = root.join("modules/demo");
        let mut assets = Assets::open(&root, "")?;
        let info = MapInfo {
            id: 0,
            name: "sample".to_string(),
            x: 65,
            y: 66,
        };
        let mut map = Map::new(info.clone(), 128, 128, 0)?;
        for x in [65, 66] {
            map.place(&mut assets, x, 66, 1020, 0x10000000)?;
        }
        let second = map.instance(&mut assets, 66, 66)?.bytes()?;
        let mut wall = map.instance(&mut assets, 65, 66)?;
        let mut stale = wall.clone();
        wall.set(3, -21)?;
        wall.rotate()?;
        wall.damage()?;
        assert_eq!(wall.obj.art, 0x10000c80);
        map.update_instance(&mut assets, wall)?;
        stale.set(4, 42)?;
        assert!(map.update_instance(&mut assets, stale).is_err());
        assert_eq!(map.instance(&mut assets, 66, 66)?.bytes()?, second);
        map.place(&mut assets, 67, 66, 17001, 0x20000000)?;
        let mut npc = map.instance(&mut assets, 67, 66)?;
        let id = npc.object_id();
        npc.stand(true, 85, 81)?;
        npc.set_waypoints(true, &[(84, 79), (78, 78)])?;
        let stats = [
            (0, 15i32.to_le_bytes().to_vec()),
            (70, 13i32.to_le_bytes().to_vec()),
        ];
        npc.set_array(220, &stats)?;
        assert!(npc.set_array(220, &[(9, vec![0])]).is_err());
        npc.set_ref(294, id)?;
        map.update_instance(&mut assets, npc)?;
        let carried = Item {
            id: [0; 24],
            proto: 5050,
            slot: -1,
        };
        let equipped = Item {
            slot: 1004,
            ..carried
        };
        assert!(map
            .replace_inventory(
                &mut assets,
                67,
                66,
                &[Item {
                    slot: 1000,
                    ..carried
                }]
            )
            .is_err());
        map.replace_inventory(&mut assets, 67, 66, &[carried, equipped])?;
        let items = map.inventory(&mut assets, 67, 66)?;
        assert_eq!(items.len(), 2);
        assert_eq!(items[1].slot, 1004);
        assert_ne!(items[0].id, items[1].id);
        assert!(map
            .replace_inventory(&mut assets, 67, 66, &[items[0], items[0]])
            .is_err());
        assert_eq!(map.inventory(&mut assets, 67, 66)?, items);
        map.place(&mut assets, 68, 66, 3001, 0x70000000)?;
        map.replace_inventory(&mut assets, 68, 66, &[carried])?;
        map.delete_instance(&mut assets, 68, 66)?;
        assert_eq!(map.new_mobiles.len(), 3);
        map.save(&module)?;
        assets.index_map(&module, "sample")?;
        let mut map = Map::open(&mut assets, info.clone())?;
        assert_eq!(map.instance(&mut assets, 65, 66)?.get(3), -21);
        assert_eq!(map.instance(&mut assets, 66, 66)?.bytes()?, second);
        assert_eq!(map.inventory(&mut assets, 67, 66)?, items);
        let npc = map.instance(&mut assets, 67, 66)?;
        assert_eq!(npc.object_id(), id);
        assert_eq!(npc.reference(294), Some(id));
        assert_eq!(npc.array(220)?, stats);
        assert_eq!(npc.waypoints(true)?, [(84, 79), (78, 78)]);
        assert_eq!(npc.get(280) & 6, 4);
        map.delete_instance(&mut assets, 67, 66)?;
        assert_eq!(
            map.new_mobiles
                .keys()
                .filter(|n| n.ends_with(".del"))
                .count(),
            3
        );
        map.save(&module)?;
        assets.index_map(&module, "sample")?;
        assert!(Map::open(&mut assets, info)?
            .hit(&mut assets, 67, 66)
            .is_none());
        let mut proto = Instance::prototype(&mut assets, 17001)?;
        assert_eq!(proto.get(27), 75);
        proto.set(27, 90)?;
        proto.save_prototype(&mut assets, &module)?;
        assert_eq!(Instance::prototype(&mut assets, 17001)?.get(27), 90);
        assert_eq!(
            fs::read(root.join("data/proto/017001 - object.pro"))?,
            prototype_bytes(16, 17001, 0x20000000)?
        );
        fs::remove_dir_all(root)?;
        Ok(())
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_records_roundtrip() -> Result<()> {
        let root = PathBuf::from(std::env::var("WORLDED_GAME")?);
        let module = std::env::var("WORLDED_MODULE")?;
        let mut assets = Assets::open(&root, &module)?;
        for path in assets
            .list("proto/")
            .into_iter()
            .filter(|p| p.ends_with(".pro"))
        {
            let bytes = assets.read(&path)?;
            let id = u32::from_le_bytes(bytes[36..40].try_into()?);
            ensure!(
                Instance::prototype(&mut assets, id)?.bytes()? == bytes,
                "{path}"
            );
        }
        for path in assets
            .list("maps/")
            .into_iter()
            .filter(|p| p.ends_with(".mob"))
        {
            let bytes = assets.read(&path)?;
            ensure!(
                Instance::from_bytes(bytes.clone(), &mut assets)?.bytes()? == bytes,
                "{path}"
            );
        }
        Ok(())
    }
}
