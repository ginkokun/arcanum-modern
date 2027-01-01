//! Map files are sparse. A missing sector inherits a terrain template. Materialize
//! it only when edited, retaining every byte outside the edited records.
use crate::assets::{mes, Assets};
use anyhow::{bail, ensure, Context, Result};
use flate2::{read::ZlibDecoder, write::ZlibEncoder, Compression};
use std::{
    collections::{BTreeMap, HashMap, HashSet, VecDeque},
    fs,
    hash::{BuildHasher, RandomState},
    io::{Read, Write},
    path::{Path, PathBuf},
};

#[path = "batch.rs"]
pub mod batch;
#[path = "building.rs"]
pub mod building;
#[path = "diagnostics.rs"]
pub mod diagnostics;
#[path = "drag.rs"]
pub mod drag;
#[path = "eraser.rs"]
pub mod eraser;
#[path = "ground.rs"]
pub mod ground;
#[path = "instances.rs"]
pub mod instances;
#[path = "layers.rs"]
pub mod layers;
#[path = "levels.rs"]
pub mod levels;
#[path = "lighting.rs"]
pub mod lighting;
#[path = "mobile.rs"]
mod mobile;
#[path = "patrol.rs"]
mod patrol;
#[path = "prefab.rs"]
pub mod prefab;
#[path = "recovery.rs"]
pub(crate) mod recovery;
#[path = "registry.rs"]
pub mod registry;
#[path = "townmaps.rs"]
pub mod townmaps;
#[path = "updates.rs"]
pub mod updates;
use mobile::Mobile;

const SIDE: i32 = 64;
const TILES: usize = 4096;
const MAX_SECTORS: usize = 16 * 1024 * 1024;
const CACHE_SIZE: usize = 256;
const VERSION: u32 = 0xaa0004;
const FALLBACK: u32 = (7 << 22) | (7 << 16) | (15 << 12);

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
pub struct MapInfo {
    pub id: i32,
    pub name: String,
    pub x: i32,
    pub y: i32,
}

pub fn valid_name(name: &str) -> bool {
    !name.is_empty()
        && name.len() < 256
        && !name.ends_with(['.', ' '])
        && !name.contains(['/', '\\', ':', '<', '>', '"', '|', '?', '*'])
        && !name.contains(char::is_control)
}

fn start_location(data: &[u8]) -> Option<(i32, i32)> {
    let mut fields = std::str::from_utf8(data).ok()?.split_ascii_whitespace();
    Some((fields.next()?.parse().ok()?, fields.next()?.parse().ok()?))
}

pub fn maps(assets: &mut Assets) -> Result<Vec<MapInfo>> {
    let mut found = Vec::new();
    let mut remaining: HashSet<_> = assets
        .list("maps/")
        .into_iter()
        .filter_map(|path| {
            Some(
                path.strip_prefix("maps/")?
                    .strip_suffix("/map.prp")?
                    .to_owned(),
            )
        })
        .filter(|name| valid_name(name))
        .collect();
    if assets.contains("rules/maplist.mes") {
        for (key, entry) in mes(&assets.read("rules/maplist.mes")?).range(5000..5200) {
            let mut fields = entry.split(',').map(str::trim);
            let name = fields.next().unwrap_or_default();
            if !remaining.remove(&name.to_lowercase()) {
                continue;
            }
            let mut coord = || fields.next().and_then(|v| v.parse().ok()).unwrap_or(-1);
            found.push(MapInfo {
                id: key - 4999,
                name: name.to_owned(),
                x: coord(),
                y: coord(),
            });
        }
    }
    // New or unregistered maps are still editable. Zero is not a game map ID.
    let mut other: Vec<_> = remaining.into_iter().collect();
    other.sort();
    for name in other {
        let path = format!("maps/{name}/startloc.txt");
        let (x, y) = if assets.contains(&path) {
            start_location(&assets.read(&path)?).unwrap_or((-1, -1))
        } else {
            (-1, -1)
        };
        found.push(MapInfo { id: 0, name, x, y });
    }
    Ok(found)
}

fn take<'a>(input: &mut &'a [u8], n: usize) -> Result<&'a [u8]> {
    let (data, rest) = input.split_at_checked(n).context("truncated map record")?;
    *input = rest;
    Ok(data)
}

fn word(input: &mut &[u8]) -> Result<u32> {
    Ok(u32::from_le_bytes(take(input, 4)?.try_into()?))
}

fn dimension(input: &mut &[u8]) -> Result<i32> {
    Ok(i64::from_le_bytes(take(input, 8)?.try_into()?).try_into()?)
}

fn sector_id(sx: i32, sy: i32) -> u64 {
    sx as u64 | (sy as u64) << 26
}

fn index(x: i32, y: i32) -> usize {
    ((y & 63) * SIDE + (x & 63)) as usize
}

#[derive(Clone)]
struct Terrain {
    base: u32,
    cells: Vec<u16>,
    names: BTreeMap<i32, String>,
}

// The lazily read template names do not belong to terrain.tdf.
impl PartialEq for Terrain {
    fn eq(&self, other: &Self) -> bool {
        self.base == other.base && self.cells == other.cells
    }
}
impl Terrain {
    fn decode(&mut self, mut data: &[u8], width: i32, height: i32) -> Result<()> {
        ensure!(
            word(&mut data)? == 1.2f32.to_bits(),
            "unsupported terrain format"
        );
        let compressed = word(&mut data)? & 1 != 0;
        ensure!(
            dimension(&mut data)? == width && dimension(&mut data)? == height,
            "inconsistent terrain dimensions"
        );
        take(&mut data, 8)?;
        let stride = 2 * width as usize;
        let mut row = vec![0; stride];
        for fields in self.cells.chunks_exact_mut(width as usize) {
            let bytes = if compressed {
                let len = word(&mut data)? as usize;
                let mut decoder = ZlibDecoder::new(take(&mut data, len)?);
                decoder.read_exact(&mut row)?;
                ensure!(decoder.read(&mut [0])? == 0, "oversize terrain row");
                row.as_slice()
            } else {
                take(&mut data, stride)?
            };
            for (dst, src) in fields.iter_mut().zip(bytes.chunks_exact(2)) {
                *dst = u16::from_le_bytes([src[0], src[1]]);
            }
        }
        Ok(())
    }

    fn encode(&self, width: i32, height: i32) -> Result<Vec<u8>> {
        let mut data = Vec::new();
        data.extend(1.2f32.to_le_bytes());
        data.extend(1u32.to_le_bytes());
        data.extend(i64::from(width).to_le_bytes());
        data.extend(i64::from(height).to_le_bytes());
        data.extend(u64::from(self.base).to_le_bytes());
        for row in self.cells.chunks_exact(width as usize) {
            let mut z = ZlibEncoder::new(Vec::new(), Compression::best());
            let bytes: Vec<_> = row.iter().flat_map(|v| v.to_le_bytes()).collect();
            z.write_all(&bytes)?;
            let packed = z.finish()?;
            data.extend((packed.len() as u32).to_le_bytes());
            data.extend(packed);
        }
        Ok(data)
    }

    fn template(&mut self, assets: &mut Assets, cell: usize) -> Result<Option<String>> {
        if self.names.is_empty() {
            self.names = mes(&assets.read("terrain/terrain.mes")?);
        }
        let tid = i32::from(self.cells[cell]);
        let name = |id| self.names.get(&id).map(|s| s.trim_end_matches("/b").trim());
        let (Some(a), Some(b)) = (name(tid >> 11), name((tid >> 6) & 31)) else {
            return Ok(None);
        };
        let mask = ((tid >> 2) & 15) as usize;
        let (dir, sx, sy) = if a == b || mask == 0 {
            (a.to_string(), tid & 1, (tid >> 1) & 1)
        } else {
            // Corners of a transition select one quadrant in the paired map.
            const COORDS: [(i32, i32); 16] = [
                (-1, -1),
                (1, 0),
                (1, 2),
                (1, 1),
                (3, 2),
                (0, 0),
                (2, 2),
                (-1, -1),
                (3, 0),
                (2, 0),
                (-1, -1),
                (-1, -1),
                (3, 1),
                (-1, -1),
                (-1, -1),
                (-1, -1),
            ];
            let (sx, sy) = COORDS[mask];
            if sx >= 0 {
                (format!("{a} to {b}"), sx, sy)
            } else {
                let (sx, sy) = COORDS[15 - mask];
                if sx < 0 {
                    return Ok(None);
                }
                (format!("{b} to {a}"), sx, sy)
            }
        };
        Ok(Some(format!("terrain/{dir}/{}.sec", sector_id(sx, sy))))
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, serde::Serialize)]
pub struct Object {
    pub kind: u32,
    pub proto: u32,
    pub x: i32,
    pub y: i32,
    pub offset_x: i32,
    pub offset_y: i32,
    pub art: u32,
    pub scale: i32,
    pub name: i32,
    pub category: i32,
    pub description: i32,
    pub flags: u32,
    /// OBJ_F_WALL_FLAGS or OBJ_F_SCENERY_FLAGS for drawing and picking.
    pub type_flags: u32,
    pub blit_flags: u32,
    pub blit_alpha: u32,
    pub light_flags: u32,
    pub light_art: u32,
    pub light_color: u32,
    pub flat: bool,
    pub blocking: bool,
}

/// Temporary instance while the mouse is captured (00401360, 00411670).
#[derive(Clone, Copy, Debug)]
pub enum Placement {
    Object(Object, Option<(usize, u32)>),
    Light(lighting::Light),
}

impl Placement {
    // 00411DF0 keeps critters and traps centered.
    pub fn position(&mut self, (x, y): (i32, i32), offset: (i32, i32)) {
        match self {
            Self::Object(o, _) => {
                (o.x, o.y) = (x, y);
                (o.offset_x, o.offset_y) = if matches!(o.kind, 15..=17) {
                    (0, 0)
                } else {
                    offset
                };
            }
            Self::Light(l) => {
                (l.x, l.y) = (x, y);
                (l.offset_x, l.offset_y) = offset;
            }
        }
    }
}

#[derive(Default)]
struct Prototypes {
    files: HashMap<u32, String>,
    defaults: HashMap<u32, Object>,
}

impl Object {
    fn blank() -> Self {
        Self {
            scale: 100,
            art: u32::MAX,
            light_art: u32::MAX,
            ..Default::default()
        }
    }

    pub fn is_static(&self) -> bool {
        matches!(self.kind, 0 | 1 | 3 | 17) && self.flags & 0x3200 == 0
    }

    // 004A1C80 / 0041EAE0. Depth is measured at the foot of the sprite.
    // Walls and portals use a fixed offset for each side of the tile.
    fn depth(&self) -> (i64, i64) {
        let (dx, dy) = if self.kind <= 1 {
            let rotation = (self.art >> 11) & 7;
            (0, if (2..=5).contains(&rotation) { 19 } else { -20 })
        } else {
            (i64::from(self.offset_x), i64::from(self.offset_y))
        };
        let x = (dx - 40) / 2;
        let y = (dy / 2) * 2;
        (y + x, y - x)
    }

    // 004A1AF0. A portal follows its wall immediately, even when other
    // objects have the same depth. This cannot be represented by a sort key.
    pub(crate) fn insertion_slot(&self, tile: &[Object]) -> usize {
        let depth = self.depth();
        for (i, other) in tile.iter().enumerate() {
            if self.flat {
                if !other.flat || (self.kind == 3 && self.type_flags & 0x200 != 0) {
                    return i;
                }
            } else {
                match (self.kind, other.kind) {
                    (0, 1) => return i,
                    (1, 0) => return i + 1,
                    _ => {}
                }
            }
            if !other.flat && depth < other.depth() {
                return i;
            }
        }
        tile.len()
    }

    fn update_flags(&mut self) {
        self.blocking = self.kind > 1 && self.flags & 0x400 == 0;
        self.flat = self.flags & 4 != 0;
    }

    // OID_TYPE_A for the prototype, OID_TYPE_NULL for an editor static
    // instance. Only CURRENT_AID and LOCATION override the prototype.
    fn static_record(&self) -> [u8; 83] {
        let mut bytes = [0u8; 83];
        bytes[..4].copy_from_slice(&119u32.to_le_bytes());
        bytes[4] = 1;
        bytes[12..16].copy_from_slice(&self.proto.to_le_bytes());
        bytes[52..56].copy_from_slice(&self.kind.to_le_bytes());
        bytes[56] = 2;
        bytes[58] = 3;
        bytes[70..74].copy_from_slice(&self.art.to_le_bytes());
        bytes[74] = 1;
        bytes[75..79].copy_from_slice(&self.x.to_le_bytes());
        bytes[79..83].copy_from_slice(&self.y.to_le_bytes());
        bytes
    }
}

// Each inheritance level starts a fresh bitmap word. Common properties use
// two words, followed by item/critter properties and finally the concrete type.
fn bitmap_words(kind: u32) -> Result<usize> {
    match kind {
        0..=4 | 17 => Ok(3),
        5..=14 => Ok(4),
        15 | 16 => Ok(5),
        _ => bail!("unknown object kind {kind}"),
    }
}

fn skip_array(data: &mut &[u8]) -> Result<()> {
    if take(data, 1)?[0] != 0 {
        let size = word(data)? as usize;
        let count = word(data)? as usize;
        take(data, 4)?;
        take(
            data,
            size.checked_mul(count).context("array size overflow")?,
        )?;
        let words = word(data)? as usize;
        take(data, words.checked_mul(4).context("bitset size overflow")?)?;
    }
    Ok(())
}

fn read_common(data: &mut &[u8], field: usize, obj: &mut Object) -> Result<()> {
    match field {
        1 => {
            if take(data, 1)?[0] != 0 {
                obj.x = word(data)? as i32;
                obj.y = word(data)? as i32;
            }
        }
        5..=7 | 15..=17 | 30 | 31 | 34 | 35 => skip_array(data)?,
        _ => {
            let value = word(data)?;
            match field {
                0 => obj.art = value,
                2 => obj.offset_x = value as i32,
                3 => obj.offset_y = value as i32,
                8 => obj.blit_flags = value,
                10 => obj.blit_alpha = value,
                11 => obj.scale = value as i32,
                12 => obj.light_flags = value,
                13 => obj.light_art = value,
                14 => obj.light_color = value,
                18 => obj.flags = value,
                21 => obj.name = value as i32,
                22 => obj.description = value as i32,
                23 if obj.art == u32::MAX => obj.art = value,
                33 => obj.category = value as i32,
                _ => {}
            }
        }
    }
    Ok(())
}

fn read_prototype(data: &mut &[u8]) -> Result<(Object, u32)> {
    ensure!(word(data)? == 119, "unsupported prototype");
    take(data, 32)?;
    let proto = word(data)?;
    take(data, 12)?;
    let kind = word(data)?;
    take(data, 4 * bitmap_words(kind)?)?;
    let mut style = Object::blank();
    style.kind = kind;
    style.proto = proto;
    let mut base_art = u32::MAX;
    for field in 0..=33 {
        if field == 23 {
            base_art = word(&mut &data[..])?;
        }
        read_common(data, field, &mut style)?;
    }
    if matches!(kind, 0 | 3) {
        skip_array(data)?;
        skip_array(data)?;
        style.type_flags = word(data)?;
    }
    style.update_flags();
    Ok((style, base_art))
}

pub(crate) fn prototype(mut data: &[u8]) -> Result<Object> {
    Ok(read_prototype(&mut data)?.0)
}

pub(crate) fn palette_prototype(mut data: &[u8]) -> Result<(Object, u32, u32)> {
    let source = data;
    let (mut obj, base_art) = read_prototype(&mut data)?;
    // 004614B0 requests the name with no observer. NPCs use their
    // unknown description and keys have a separate message table.
    if matches!(obj.kind, 11 | 16) {
        let field = if obj.kind == 11 { 186 } else { 240 };
        if let Ok(record) = instances::Record::parse(source) {
            if let Some(value) = record.values.get(&field) {
                obj.description = i32::from_le_bytes(value.as_slice().try_into()?);
            }
        }
    }
    if !(5..=14).contains(&obj.kind) {
        return Ok((obj, obj.art, base_art));
    }
    // Two common padding arrays precede the item section. WorldEd's item
    // picker reads obj_f_item_inv_aid (0x5d), leaving the map art untouched.
    skip_array(&mut data)?;
    skip_array(&mut data)?;
    for field in 0..6 {
        skip_specific(&mut data, obj.kind, field)?;
    }
    Ok((obj, word(&mut data)?, base_art))
}

// Variable-sized fields must be consumed even if the renderer ignores them.
// The remaining fields in each class are plain little-endian 32-bit values.
fn skip_specific(data: &mut &[u8], kind: u32, field: usize) -> Result<()> {
    match (kind, field) {
        (3, 1) | (4, 3) | (5..=14, 1) | (15 | 16, 12 | 14..=18) | (16, 65 | 67 | 68 | 78) => {
            if take(data, 1)?[0] != 0 {
                take(data, 24)?;
            }
        }
        (15 | 16, 24) | (16, 73 | 74) => {
            if take(data, 1)?[0] != 0 {
                take(data, 8)?;
            }
        }
        (15, 81) => {
            if take(data, 1)?[0] != 0 {
                let bytes = word(data)? as usize;
                take(data, bytes + 1)?;
            }
        }
        (0 | 17, 3 | 4)
        | (1 | 4, 6 | 7)
        | (2, 4 | 9 | 10)
        | (3, 4 | 5)
        | (5..=14, 21 | 22)
        | (5, 36..=38 | 57 | 58)
        | (6, 37 | 38)
        | (7, 36 | 37 | 42 | 43)
        | (8, 36 | 37)
        | (9..=11 | 14, 35 | 36)
        | (12, 33 | 36 | 37)
        | (13, 38 | 39)
        | (15 | 16, 2..=5 | 10 | 11 | 20 | 23 | 31 | 32)
        | (15, 66 | 67 | 70..=74 | 76..=79 | 83 | 84 | 87 | 88)
        | (16, 71 | 81..=83 | 87 | 88) => skip_array(data)?,
        _ => {
            take(data, 4)?;
        }
    }
    Ok(())
}

impl Prototypes {
    fn load(&mut self, assets: &mut Assets, id: u32) -> Object {
        if let Some(style) = self.defaults.get(&id) {
            return *style;
        }
        if self.files.is_empty() {
            for path in assets.list("proto/") {
                if path.ends_with(".pro") {
                    if let Some(id) = path.get(6..12).and_then(|s| s.parse().ok()) {
                        self.files.insert(id, path);
                    }
                }
            }
        }
        let style = self
            .files
            .get(&id)
            .and_then(|path| assets.read(path).ok())
            .and_then(|bytes| prototype(&bytes).ok())
            .unwrap_or_else(Object::blank);
        self.defaults.insert(id, style);
        style
    }

    fn instance(&mut self, assets: &mut Assets, data: &mut &[u8]) -> Result<Option<Object>> {
        self.read_instance(assets, data).map(|(object, _)| object)
    }

    // Retain the offset even if rendering filters out the object.
    fn read_instance(
        &mut self,
        assets: &mut Assets,
        data: &mut &[u8],
    ) -> Result<(Option<Object>, Option<usize>)> {
        let start = data.len();
        let mut location = None;
        ensure!(word(data)? == 119, "unsupported object record");
        take(data, 8)?;
        let id = word(data)?;
        take(data, 36)?;
        let kind = word(data)?;
        let count = u16::from_le_bytes(take(data, 2)?.try_into()?);
        let bitmap = take(data, 4 * bitmap_words(kind)?)?;
        ensure!(
            bitmap.iter().map(|b| b.count_ones()).sum::<u32>() == u32::from(count),
            "invalid object field count"
        );
        let mut style = self.load(assets, id);
        for (i, &byte) in bitmap.iter().enumerate() {
            let mut bits = byte;
            while bits != 0 {
                let field = i * 8 + bits.trailing_zeros() as usize;
                bits &= bits - 1;
                if field < 64 {
                    if field == 1 && data.first().is_some_and(|&present| present != 0) {
                        location = Some(start - data.len() + 1);
                    }
                    read_common(data, field, &mut style)?;
                } else if field == 64 && matches!(kind, 0 | 3) {
                    style.type_flags = word(data)?;
                } else {
                    skip_specific(data, kind, field - 64)?;
                }
            }
        }
        let mut obj = style;
        if obj.flags & 0x1200 != 0 || obj.art == u32::MAX {
            return Ok((None, location));
        }
        obj.kind = kind;
        obj.proto = id;
        obj.update_flags();
        Ok((Some(obj), location))
    }
}

#[derive(
    Clone,
    Copy,
    Debug,
    Default,
    PartialEq,
    Eq,
    serde::Serialize,
    serde::Deserialize,
    schemars::JsonSchema,
)]
#[serde(deny_unknown_fields)]
pub struct SectorProperties {
    pub script: i32,
    pub flags: u32,
    pub counters: [u8; 4],
    pub townmap: i32,
    pub aptitude: i32,
    pub light: i32,
    pub music: i32,
    pub ambient: i32,
    pub blocked_on_world_map: bool,
}

#[derive(Clone)]
struct Sector {
    // The engine addresses original SEC records by their on-disk ordinal,
    // including records without a loadable prototype. New instances have none.
    ordinals: Vec<Option<u32>>,
    base_digest: [u8; 32],
    bytes: Vec<u8>,
    tiles: usize,
    roofs: Option<usize>,
    blocks: Option<usize>,
    script_at: Option<usize>,
    scripts: BTreeMap<usize, usize>,
    // Ranges relative to the object section survive script list resizing.
    // Only visible static records have ranges. Mobile objects follow them.
    records: Vec<std::ops::Range<usize>>,
    object_bytes: usize,
    objects: Vec<Object>,
    dirty: bool,
    // A context menu can assign a persistent ID without marking the map
    // edited. Keep the sector resident and include it on explicit save.
    assigned_ids: bool,
}

impl Sector {
    fn needs_write(&self) -> bool {
        self.dirty || self.assigned_ids
    }

    fn blank() -> Vec<u8> {
        let mut bytes = vec![0; 4];
        for _ in 0..TILES {
            bytes.extend(FALLBACK.to_le_bytes());
        }
        bytes.extend(1u32.to_le_bytes()); // no roofs
        bytes.extend(VERSION.to_le_bytes());
        bytes.resize(bytes.len() + 4 + 12 + 24 + 512 + 4, 0);
        bytes
    }

    fn decode(
        bytes: Vec<u8>,
        sx: i32,
        sy: i32,
        assets: &mut Assets,
        protos: &mut Prototypes,
    ) -> Result<Self> {
        Self::decode_source(bytes, sx, sy, assets, protos, false)
    }

    fn decode_source(
        mut bytes: Vec<u8>,
        sx: i32,
        sy: i32,
        assets: &mut Assets,
        protos: &mut Prototypes,
        inherited: bool,
    ) -> Result<Self> {
        // Campaign updates identify the source file by its unmodified digest.
        let base_digest = updates::digest(&bytes);
        let mut data = bytes.as_slice();
        let lights = word(&mut data)? as usize;
        take(&mut data, lights * 48)?;
        let tiles = bytes.len() - data.len();
        take(&mut data, TILES * 4)?;
        let roofs = if word(&mut data)? == 0 {
            let at = bytes.len() - data.len();
            take(&mut data, 256 * 4)?;
            Some(at)
        } else {
            None
        };
        let version = word(&mut data)?;
        ensure!(
            (0xaa0000..=VERSION).contains(&version),
            "unsupported sector version {version:#x}"
        );
        let mut scripts = BTreeMap::new();
        let script_at = if version >= 0xaa0001 {
            let at = bytes.len() - data.len();
            let count = word(&mut data)?;
            for _ in 0..count {
                let offset = bytes.len() - data.len();
                take(&mut data, 4)?;
                scripts.insert(word(&mut data)? as usize, offset);
                take(&mut data, 16)?;
            }
            Some(at)
        } else {
            None
        };
        if version >= 0xaa0002 {
            take(&mut data, 12)?;
        }
        if version >= 0xaa0003 {
            take(&mut data, 24)?;
        }
        let blocks = if version == VERSION {
            let at = bytes.len() - data.len();
            take(&mut data, 512)?;
            Some(at)
        } else {
            None
        };
        let end = data
            .len()
            .checked_sub(4)
            .context("missing sector trailer")?;
        let count = u32::from_le_bytes(data[end..].try_into()?);
        data = &data[..end];
        let mut objects = Vec::new();
        let mut records = Vec::new();
        let mut ordinals = Vec::new();
        let object_base = bytes.len() - 4 - end;
        let mut locations = Vec::new();
        for ordinal in 0..count {
            let start = end - data.len();
            let (object, location) = protos.read_instance(assets, &mut data)?;
            if inherited {
                if let Some(offset) = location {
                    locations.push(object_base + start + offset);
                }
            }
            if let Some(mut obj) = object {
                obj.x = sx * SIDE + (obj.x & 63);
                obj.y = sy * SIDE + (obj.y & 63);
                objects.push(obj);
                records.push(start..end - data.len());
                ordinals.push(Some(ordinal));
            }
        }
        ensure!(data.is_empty(), "unparsed sector bytes");
        // A terrain template uses the coordinates of its own 64x64 sector.
        // Materialized SEC records store absolute map tiles. Offsets and all
        // other fields (including opaque and hidden records) stay untouched.
        if inherited {
            for at in locations
                .into_iter()
                .chain((0..lights).map(|i| 4 + 48 * i + 8))
            {
                for (offset, sector) in [(at, sx), (at + 4, sy)] {
                    let tile = i32::from(bytes[offset] & 63);
                    bytes[offset..offset + 4]
                        .copy_from_slice(&(sector * SIDE + tile).to_le_bytes());
                }
            }
        }
        Ok(Self {
            base_digest,
            ordinals,
            bytes,
            tiles,
            roofs,
            blocks,
            script_at,
            scripts,
            records,
            object_bytes: end,
            objects,
            dirty: false,
            assigned_ids: false,
        })
    }

    // At load time WorldEd inserts the records into per-tile lists with
    // their saved appearance (004A1A70 / 004A1AF0). A newly built wall
    // was inserted with its prototype's orientation, so a reload can
    // move it past scenery even if both objects are otherwise unchanged.
    fn order_loaded_statics(&mut self) {
        let n = self.records.len();
        debug_assert_eq!(self.objects.len(), n);
        if n < 2 {
            return;
        }
        let tile = |i: usize| index(self.objects[i].x, self.objects[i].y);
        let mut order: Vec<_> = (0..n).collect();
        order.sort_by_key(|&i| tile(i));
        let mut placed = Vec::new();
        for group in order.chunk_by_mut(|&i, &j| tile(i) == tile(j)) {
            if group.len() < 2 {
                continue;
            }
            placed.clear();
            for i in 0..group.len() {
                let obj = self.objects[group[i]];
                let at = obj.insertion_slot(&placed);
                placed.insert(at, obj);
                group[at..=i].rotate_right(1);
            }
        }
        if order.iter().copied().eq(0..n) {
            return;
        }

        // Permute whole records, retaining opaque records between them.
        // Patches still reference the input ordinal and the original digest.
        let base = self.bytes.len() - 4 - self.object_bytes;
        let old = &self.bytes[base..base + self.object_bytes];
        let mut data = Vec::with_capacity(old.len());
        let mut records = Vec::with_capacity(n);
        let mut previous = 0;
        for (i, &j) in order.iter().enumerate() {
            data.extend_from_slice(&old[previous..self.records[i].start]);
            let begin = data.len();
            data.extend_from_slice(&old[self.records[j].clone()]);
            records.push(begin..data.len());
            previous = self.records[i].end;
        }
        data.extend_from_slice(&old[previous..]);
        self.bytes[base..base + self.object_bytes].copy_from_slice(&data);
        self.objects = order.iter().map(|&i| self.objects[i]).collect();
        self.ordinals = order.iter().map(|&i| self.ordinals[i]).collect();
        self.records = records;
    }

    fn value(&self, offset: usize) -> u32 {
        u32::from_le_bytes(self.bytes[offset..offset + 4].try_into().unwrap())
    }

    fn put(&mut self, offset: usize, value: u32) {
        self.bytes[offset..offset + 4].copy_from_slice(&value.to_le_bytes());
        self.dirty = true;
    }

    // AA0002 adds a script header. AA0003 adds the town map, aptitude,
    // lighting and audio data. Their offset moves when a tile script changes.
    fn property_offsets(&self) -> (Option<usize>, Option<usize>) {
        let Some(at) = self.script_at else {
            return (None, None);
        };
        let version = self.value(at - 4);
        let start = at + 4 + self.value(at) as usize * 24;
        (
            (version >= 0xaa0002).then_some(start),
            (version >= 0xaa0003).then_some(start + 12),
        )
    }

    fn properties(&self, blocked_on_world_map: bool) -> SectorProperties {
        let (script, settings) = self.property_offsets();
        let mut props = SectorProperties {
            blocked_on_world_map,
            ..Default::default()
        };
        if let Some(at) = script {
            props.flags = self.value(at);
            props.counters = self.value(at + 4).to_le_bytes();
            props.script = self.value(at + 8) as i32;
        }
        if let Some(at) = settings {
            props.townmap = self.value(at) as i32;
            props.aptitude = self.value(at + 4) as i32;
            props.light = self.value(at + 8) as i32;
            // at+12 is the original sound flags word.
            props.music = self.value(at + 16) as i32;
            props.ambient = self.value(at + 20) as i32;
        }
        props
    }

    fn set_properties(&mut self, props: SectorProperties) -> Result<()> {
        let (script, settings) = self.property_offsets();
        let header = [
            props.flags,
            u32::from_le_bytes(props.counters),
            props.script as u32,
        ];
        let data = [
            props.townmap,
            props.aptitude,
            props.light,
            props.music,
            props.ambient,
        ];
        ensure!(
            script.is_some() || header == [0; 3],
            "sector format lacks scripts"
        );
        ensure!(
            settings.is_some() || data == [0; 5],
            "sector format lacks properties"
        );
        if let Some(at) = script {
            for (off, value) in [0, 4, 8].into_iter().zip(header) {
                if self.value(at + off) != value {
                    self.put(at + off, value);
                }
            }
        }
        if let Some(at) = settings {
            for (off, value) in [0, 4, 8, 16, 20].into_iter().zip(data) {
                if self.value(at + off) != value as u32 {
                    self.put(at + off, value as u32);
                }
            }
        }
        Ok(())
    }

    fn insert_object(&mut self, obj: Object) {
        self.insert_record(obj, &obj.static_record());
    }
    fn insert_record(&mut self, obj: Object, record: &[u8]) {
        self.insert_ordered(obj, record, &obj);
    }
    fn insert_ordered(&mut self, obj: Object, record: &[u8], initial: &Object) -> usize {
        let tile = index(obj.x, obj.y);
        let objects = &self.objects[..self.records.len()];
        let start = objects
            .iter()
            .position(|o| index(o.x, o.y) >= tile)
            .unwrap_or(objects.len());
        let count = objects[start..]
            .iter()
            .take_while(|o| index(o.x, o.y) == tile)
            .count();
        let pos = start + initial.insertion_slot(&objects[start..start + count]);
        let relative = self.records.get(pos).map_or(self.object_bytes, |r| r.start);
        let offset = self.bytes.len() - 4 - self.object_bytes + relative;
        self.bytes.splice(offset..offset, record.iter().copied());
        for r in &mut self.records[pos..] {
            r.start += record.len();
            r.end += record.len();
        }
        self.object_bytes += record.len();
        self.ordinals.insert(pos, None);
        self.records.insert(pos, relative..relative + record.len());
        self.objects.insert(pos, obj);
        let trailer = self.bytes.len() - 4;
        self.put(trailer, self.value(trailer) + 1);
        pos
    }

    fn remove_object(&mut self, pos: usize) -> Result<()> {
        ensure!(pos < self.records.len(), "missing static record");
        self.ordinals.remove(pos);
        let record = self.records.remove(pos);
        let base = self.bytes.len() - 4 - self.object_bytes;
        self.bytes.drain(base + record.start..base + record.end);
        for r in &mut self.records[pos..] {
            r.start -= record.len();
            r.end -= record.len();
        }
        self.object_bytes -= record.len();
        self.objects.remove(pos);
        let trailer = self.bytes.len() - 4;
        self.put(trailer, self.value(trailer) - 1);
        Ok(())
    }

    fn change_script(&mut self, tile: usize, id: Option<i32>) -> Result<()> {
        let at = self.script_at.context("sector format lacks tile scripts")?;
        let count = self.value(at) as usize;
        ensure!(count == self.scripts.len(), "ambiguous tile scripts");
        match (self.scripts.get(&tile).copied(), id) {
            (Some(offset), Some(num)) => {
                if self.value(offset + 16) != num as u32 {
                    self.put(offset + 16, num as u32);
                }
                return Ok(());
            }
            (Some(offset), None) => {
                self.bytes.drain(offset..offset + 24);
                self.scripts.remove(&tile);
                for pos in self.scripts.values_mut().filter(|pos| **pos > offset) {
                    *pos -= 24;
                }
                if let Some(pos) = &mut self.blocks {
                    *pos -= 24;
                }
            }
            (None, Some(num)) => {
                let offset = self
                    .scripts
                    .range(tile..)
                    .next()
                    .map_or(at + 4 + count * 24, |(_, pos)| *pos);
                let mut record = [0; 24];
                record[4..8].copy_from_slice(&(tile as u32).to_le_bytes());
                record[16..20].copy_from_slice(&num.to_le_bytes());
                self.bytes.splice(offset..offset, record);
                for pos in self.scripts.values_mut().filter(|pos| **pos >= offset) {
                    *pos += 24;
                }
                self.scripts.insert(tile, offset);
                if let Some(pos) = &mut self.blocks {
                    *pos += 24;
                }
            }
            (None, None) => return Ok(()),
        }
        self.put(at, self.scripts.len() as u32);
        Ok(())
    }
}

#[derive(
    Clone, Copy, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize, schemars::JsonSchema,
)]
#[serde(deny_unknown_fields)]
pub struct Jump {
    pub map: i32,
    pub x: i32,
    pub y: i32,
    pub flags: u32,
}

// Keep entry order and both padding words, including when a destination changes.
#[derive(Clone, PartialEq, serde::Serialize, serde::Deserialize)]
struct JumpEntry {
    source: (i32, i32),
    dest: Jump,
    padding: [u32; 2],
}

impl JumpEntry {
    fn read(data: &mut &[u8]) -> Result<Self> {
        let flags = word(data)?;
        let pad1 = word(data)?;
        let source = (word(data)? as i32, word(data)? as i32);
        let map = word(data)? as i32;
        let pad2 = word(data)?;
        let x = word(data)? as i32;
        let y = word(data)? as i32;
        Ok(Self {
            source,
            dest: Jump { map, x, y, flags },
            padding: [pad1, pad2],
        })
    }

    fn append(&self, out: &mut Vec<u8>) {
        for field in [
            self.dest.flags,
            self.padding[0],
            self.source.0 as u32,
            self.source.1 as u32,
            self.dest.map as u32,
            self.padding[1],
            self.dest.x as u32,
            self.dest.y as u32,
        ] {
            out.extend(field.to_le_bytes());
        }
    }
}

// Campaign maps can contain tens of thousands of mobiles. Keep snapshots
// cheap when painting ground or changing a static record.
#[derive(Clone, Default)]
struct Shared<T>(std::sync::Arc<T>);
impl<T> std::ops::Deref for Shared<T> {
    type Target = T;
    fn deref(&self) -> &T {
        &self.0
    }
}
impl<T: Clone> std::ops::DerefMut for Shared<T> {
    fn deref_mut(&mut self) -> &mut T {
        std::sync::Arc::make_mut(&mut self.0)
    }
}

pub struct Map {
    pub(crate) opened: std::time::Instant,
    pub info: MapInfo,
    pub width: i32,
    pub height: i32,
    terrain: Terrain,
    protos: Prototypes,
    // Optional pixel match for this mouse event. Programmatic edits fall
    // back to the last record on the tile.
    pub selected: Option<Object>,
    pub(crate) selected_slot: Option<usize>,
    pub(crate) patrols: patrol::Patrols,
    mobile: Shared<HashMap<u64, Vec<Mobile>>>,
    new_mobiles: HashMap<String, Vec<u8>>,
    mobile_digests: Shared<HashMap<String, [u8; 32]>>,
    jumps: Vec<JumpEntry>,
    jumps_changed: bool,
    world_blocks: Vec<u64>,
    world_blocks_changed: bool,
    explicit: HashSet<u64>,
    reset_sectors: HashSet<u64>,
    cached: VecDeque<u64>,
    disk: Option<[u8; 32]>,
    saved_files: HashMap<u64, PathBuf>,
    sectors: HashMap<u64, Result<Sector, String>>,
    terrain_dirty: bool,
    fresh: bool,
    moved: bool,
    set_as_start: bool,
}

impl Map {
    // Only keep mutable map state. Unmodified sectors, prototypes and
    // renderer caches can be reconstructed from the document's assets.
    pub(crate) fn checkpoint(&self) -> Self {
        Self {
            opened: self.opened,
            info: self.info.clone(),
            width: self.width,
            height: self.height,
            terrain: self.terrain.clone(),
            protos: Default::default(),
            selected: None,
            selected_slot: None,
            patrols: self.patrols.clone(),
            mobile: self.mobile.clone(),
            new_mobiles: self.new_mobiles.clone(),
            mobile_digests: self.mobile_digests.clone(),
            jumps: self.jumps.clone(),
            jumps_changed: self.jumps_changed,
            world_blocks: self.world_blocks.clone(),
            world_blocks_changed: self.world_blocks_changed,
            explicit: self.explicit.clone(),
            reset_sectors: self.reset_sectors.clone(),
            cached: Default::default(),
            disk: self.disk,
            saved_files: self.saved_files.clone(),
            sectors: self
                .sectors
                .iter()
                .filter(|(_, s)| s.as_ref().is_ok_and(Sector::needs_write))
                .map(|(&id, s)| (id, s.clone()))
                .collect(),
            terrain_dirty: self.terrain_dirty,
            fresh: self.fresh,
            moved: self.moved,
            set_as_start: self.set_as_start,
        }
    }

    pub(crate) fn pending_files(&self) -> Vec<String> {
        let mut files = std::collections::BTreeSet::new();
        for (id, s) in &self.sectors {
            if s.as_ref().is_ok_and(Sector::needs_write) {
                files.insert(format!("{id}.sec"));
            }
        }
        for id in &self.reset_sectors {
            files.insert(format!("{id}.sec.del"));
        }
        files.extend(self.new_mobiles.keys().cloned());
        if self.terrain_dirty || self.fresh {
            files.insert("terrain.tdf".into());
        }
        if self.fresh {
            files.insert("map.prp".into());
        }
        if self.moved {
            files.insert("startloc.txt".into());
        }
        if self.jumps_changed {
            files.insert("map.jmp".into());
        }
        if self.world_blocks_changed {
            files.insert("map.sbf".into());
        }
        files.into_iter().collect()
    }

    pub fn new(info: MapInfo, width: i32, height: i32, base: u32) -> Result<Self> {
        let mut map = Self::allocate(info, width, height, base)?;
        // Stock terrain stores a zero transition mask for uniform ground.
        // The two low bits choose one of four terrain template sectors.
        let variants = RandomState::new();
        for (index, cell) in map.terrain.cells.iter_mut().enumerate() {
            *cell |= variants.hash_one(index) as u16 & 3;
        }
        Ok(map)
    }

    fn allocate(info: MapInfo, width: i32, height: i32, base: u32) -> Result<Self> {
        ensure!(valid_name(&info.name), "invalid map name");
        ensure!(base < 32, "invalid terrain");
        ensure!(
            width > 0 && height > 0 && width % SIDE == 0 && height % SIDE == 0,
            "invalid tile dimensions"
        );
        let count = ((width / SIDE) as usize)
            .checked_mul((height / SIDE) as usize)
            .context("map too large")?;
        ensure!(count <= MAX_SECTORS, "map too large");
        let initial = ((base << 11) | (base << 6)) as u16;
        let terrain = Terrain {
            base,
            cells: vec![initial; count],
            names: BTreeMap::new(),
        };
        let mut map = Self {
            opened: std::time::Instant::now(),
            info,
            width,
            height,
            terrain,
            protos: Prototypes::default(),
            selected: None,
            selected_slot: None,
            patrols: patrol::Patrols::default(),
            mobile: Shared::default(),
            new_mobiles: HashMap::new(),
            mobile_digests: Shared::default(),
            jumps: Vec::new(),
            jumps_changed: false,
            world_blocks: Vec::new(),
            world_blocks_changed: false,
            explicit: HashSet::new(),
            reset_sectors: HashSet::new(),
            cached: VecDeque::new(),
            disk: None,
            saved_files: HashMap::new(),
            sectors: HashMap::new(),
            terrain_dirty: false,
            fresh: true,
            moved: true,
            set_as_start: false,
        };
        if !map.inside(map.info.x, map.info.y) {
            (map.info.x, map.info.y) = (width / 2, height / 2);
        }
        Ok(map)
    }

    pub fn open(assets: &mut Assets, info: MapInfo) -> Result<Self> {
        ensure!(valid_name(&info.name), "invalid map name");
        let prefix = format!("maps/{}/", info.name);
        let prp = assets.read(&format!("{prefix}map.prp"))?;
        let mut data = prp.as_slice();
        let base = word(&mut data)?;
        take(&mut data, 4)?;
        let width = dimension(&mut data)?;
        let height = dimension(&mut data)?;
        let mut map = Self::allocate(info, width, height, base)?;
        let terrain = format!("{prefix}terrain.tdf");
        if assets.contains(&terrain) {
            map.terrain
                .decode(&assets.read(&terrain)?, width / SIDE, height / SIDE)?;
        }
        let start = format!("{prefix}startloc.txt");
        // Archived startloc files may describe a template shared by many maps.
        // A map-local override takes precedence over a registered spawn.
        if assets.contains(&start) && (map.info.id == 0 || assets.is_loose(&start)) {
            if let Some((x, y)) = start_location(&assets.read(&start)?) {
                if map.inside(x, y) {
                    (map.info.x, map.info.y) = (x, y);
                }
            }
        }
        let blocks = format!("{prefix}map.sbf");
        if assets.contains(&blocks) {
            let bytes = assets.read(&blocks)?;
            let mut input = bytes.as_slice();
            for _ in 0..word(&mut input)? {
                map.world_blocks
                    .push(u64::from_le_bytes(take(&mut input, 8)?.try_into()?));
            }
            ensure!(input.is_empty(), "unexpected map.sbf data");
        }
        let jumps = format!("{prefix}map.jmp");
        if assets.contains(&jumps) {
            let bytes = assets.read(&jumps)?;
            let mut input = bytes.as_slice();
            for _ in 0..word(&mut input)? {
                map.jumps.push(JumpEntry::read(&mut input)?);
            }
            ensure!(input.is_empty(), "unexpected jump point data");
        }
        // Equal-depth mobiles enter each tile in descending file order.
        // Object searches (00460110) take the first, whereas a sprite hit
        // (0045D340) picks the last opaque candidate in the tile.
        for path in assets.list(&prefix).into_iter().rev() {
            if let Some(id) = path
                .rsplit('/')
                .next()
                .and_then(|s| s.strip_suffix(".sec"))
                .and_then(|s| s.parse::<u64>().ok())
            {
                map.explicit.insert(id);
            }
            if !path.ends_with(".mob")
                || assets.contains(&format!("{}.del", path.trim_end_matches(".mob")))
            {
                continue;
            }
            let bytes = assets.read(&path)?;
            map.mobile_digests
                .insert(path.to_lowercase(), updates::digest(&bytes));
            if let Some(obj) = map
                .protos
                .instance(assets, &mut bytes.as_slice())
                .with_context(|| path.clone())?
            {
                if map.inside(obj.x, obj.y) {
                    map.mobile
                        .entry(sector_id(obj.x / SIDE, obj.y / SIDE))
                        .or_default()
                        .push(Mobile {
                            name: path.rsplit('/').next().unwrap().to_owned(),
                            obj,
                            pending: None,
                        });
                }
            }
        }
        map.fresh = false;
        map.moved = false;
        if let Some(dir) = &assets.module_dir {
            map.refresh_disk(dir)?;
        }
        Ok(map)
    }

    pub(crate) fn inside(&self, x: i32, y: i32) -> bool {
        (0..self.width).contains(&x) && (0..self.height).contains(&y)
    }

    pub fn terrain(&self, sx: i32, sy: i32) -> Option<u16> {
        if !(0..self.width / SIDE).contains(&sx) || !(0..self.height / SIDE).contains(&sy) {
            return None;
        }
        self.terrain
            .cells
            .get((sy * (self.width / SIDE) + sx) as usize)
            .copied()
    }

    // Painting the terrain layer must never discard an explicit sector or
    // pending object edits. Template sectors are regenerated on the next read.
    // Each surrounding cell gets the corner mask used by 004550f0. Only
    // introduce transitions for which the installed terrain pair exists.
    pub fn paint_terrain(&mut self, assets: &mut Assets, sx: i32, sy: i32, kind: u32) {
        const EDGES: [(i32, i32, u16); 8] = [
            (-1, -1, 1),
            (-1, 0, 3),
            (-1, 1, 2),
            (0, 1, 6),
            (1, 1, 4),
            (1, 0, 12),
            (1, -1, 8),
            (0, -1, 9),
        ];
        if self.has_sector(sx, sy) || self.set_terrain(sx, sy, kind).is_err() {
            return;
        }
        let kind = kind as u16;
        for (dx, dy, edge) in EDGES {
            let (x, y) = (sx + dx, sy + dy);
            let Some(old) = self.terrain(x, y) else {
                continue;
            };
            if self.has_sector(x, y) {
                continue;
            }
            let (a, b, mask) = (old >> 11, (old >> 6) & 31, (old >> 2) & 15);
            let (other, mask) = if a == kind {
                (b, mask | edge)
            } else if b == kind {
                (a, (15 - mask) | edge)
            } else if a == b {
                (a, edge)
            } else {
                continue;
            };
            if other == kind {
                continue;
            }
            let cell = (y * (self.width / SIDE) + x) as usize;
            let next = if mask == 15 {
                (kind << 11) | (kind << 6) | (old & 3)
            } else {
                (kind << 11) | (other << 6) | (mask << 2)
            };
            self.terrain.cells[cell] = next;
            let supported = self
                .terrain
                .template(assets, cell)
                .ok()
                .flatten()
                .is_some_and(|p| assets.contains(&p));
            self.terrain.cells[cell] = old;
            if supported {
                self.change_terrain(x, y, old, next);
            }
        }
    }

    fn set_terrain(&mut self, sx: i32, sy: i32, kind: u32) -> Result<()> {
        ensure!(kind < 32, "invalid terrain");
        let old = self.terrain(sx, sy).context("outside map")?;
        if self.has_sector(sx, sy) {
            return Ok(());
        }
        let value = (((kind << 11) | (kind << 6)) as u16) | (old & 3);
        self.change_terrain(sx, sy, old, value);
        Ok(())
    }

    fn change_terrain(&mut self, sx: i32, sy: i32, old: u16, value: u16) {
        if value != old {
            self.terrain.cells[(sy * (self.width / SIDE) + sx) as usize] = value;
            self.terrain_dirty = true;
            let key = sector_id(sx, sy);
            self.cached.retain(|&id| id != key);
            self.sectors.remove(&key);
        }
    }

    pub fn has_sector(&self, sx: i32, sy: i32) -> bool {
        if self.terrain(sx, sy).is_none() {
            return false;
        }
        let id = sector_id(sx, sy);
        self.explicit.contains(&id)
            || self
                .sectors
                .get(&id)
                .is_some_and(|s| s.as_ref().is_ok_and(Sector::needs_write))
    }

    pub fn has_jump(&self, x: i32, y: i32) -> bool {
        self.jump(x, y).is_some()
    }

    pub fn jump(&self, x: i32, y: i32) -> Option<Jump> {
        self.jumps
            .iter()
            .find(|j| j.source == (x, y))
            .map(|j| j.dest)
    }

    pub fn set_jump(&mut self, x: i32, y: i32, value: Option<Jump>) -> Result<()> {
        ensure!(self.inside(x, y), "outside map");
        if let Some(dest) = value {
            ensure!(dest.map == -1 || dest.map > 0, "invalid destination map");
            ensure!(dest.x >= 0 && dest.y >= 0, "invalid destination");
            // 004064E0 accepts destination tiles independently of the size
            // of the map currently being edited, including <this map>.
        }
        let source = (x, y);
        match (self.jumps.iter().position(|j| j.source == source), value) {
            (Some(i), Some(dest)) if self.jumps[i].dest != dest => self.jumps[i].dest = dest,
            (Some(i), None) => {
                self.jumps.remove(i);
            }
            (None, Some(dest)) => self.jumps.push(JumpEntry {
                source,
                dest,
                padding: [0; 2],
            }),
            _ => return Ok(()),
        }
        self.jumps_changed = true;
        Ok(())
    }

    fn load(&mut self, assets: &mut Assets, sx: i32, sy: i32) -> Result<Sector> {
        let id = sector_id(sx, sy);
        let path = format!("maps/{}/{id}.sec", self.info.name);
        let mut inherited = false;
        let bytes = if let Some(file) = self.saved_files.get(&id) {
            fs::read(file)?
        } else if self.explicit.contains(&id) && assets.contains(&path) {
            assets.read(&path)?
        } else {
            inherited = true;
            let cell = (sy * (self.width / SIDE) + sx) as usize;
            match self.terrain.template(assets, cell)? {
                Some(path) if assets.contains(&path) => assets.read(&path)?,
                _ => Sector::blank(),
            }
        };
        let mut sector = Sector::decode_source(bytes, sx, sy, assets, &mut self.protos, inherited)
            .context(path)?;
        sector.order_loaded_statics();
        if let Some(objects) = self.mobile.get(&id) {
            sector.objects.extend(objects.iter().map(|m| m.obj));
        }
        Ok(sector)
    }

    fn sector(&mut self, assets: &mut Assets, sx: i32, sy: i32) -> Result<&mut Sector> {
        ensure!(
            (0..self.width / SIDE).contains(&sx) && (0..self.height / SIDE).contains(&sy),
            "outside map"
        );
        let id = sector_id(sx, sy);
        if !self.sectors.contains_key(&id) {
            // Dirty sectors stay resident until a successful save.
            if self.cached.len() >= CACHE_SIZE {
                if let Some(old) = self.cached.pop_front() {
                    if !self
                        .sectors
                        .get(&old)
                        .is_some_and(|s| s.as_ref().is_ok_and(Sector::needs_write))
                    {
                        self.sectors.remove(&old);
                    }
                }
            }
            let sector = self.load(assets, sx, sy).map_err(|e| format!("{e:#}"));
            self.sectors.insert(id, sector);
            self.cached.push_back(id);
        }
        self.sectors
            .get_mut(&id)
            .unwrap()
            .as_mut()
            .map_err(|e| anyhow::anyhow!("{e}"))
    }

    pub(crate) fn populated_sectors(&self) -> Vec<(i32, i32)> {
        let mut ids: Vec<_> = self
            .explicit
            .iter()
            .chain(self.mobile.keys())
            .chain(
                self.sectors
                    .iter()
                    .filter(|(_, s)| s.as_ref().is_ok_and(Sector::needs_write))
                    .map(|(id, _)| id),
            )
            .map(|id| ((id & 0x3ffffff) as i32, (id >> 26) as i32))
            .collect();
        ids.sort_unstable();
        ids.dedup();
        ids
    }
    pub(crate) fn checked_objects(
        &mut self,
        a: &mut Assets,
        sx: i32,
        sy: i32,
    ) -> Result<&[Object]> {
        Ok(&self.sector(a, sx, sy)?.objects)
    }
    pub fn objects(&mut self, assets: &mut Assets, sx: i32, sy: i32) -> &[Object] {
        self.sector(assets, sx, sy)
            .map(|s| s.objects.as_slice())
            .unwrap_or_default()
    }

    pub fn place(
        &mut self,
        assets: &mut Assets,
        x: i32,
        y: i32,
        proto: u32,
        art: u32,
    ) -> Result<()> {
        let mut brush = self.object_brush(assets, proto, art, None)?;
        brush.position((x, y), (0, 0));
        self.commit_brush(assets, brush)
    }

    pub fn prototype_brush(
        &mut self,
        assets: &mut Assets,
        p: &crate::palette::Proto,
        appearance: Option<u32>,
        gold: i32,
    ) -> Result<Placement> {
        // 0040E720: only the placed instance owns a changed picture.
        let field = match p.kind {
            8 => Some((165, gold.max(1) as u32)),
            5..=14 => appearance.filter(|&id| id != p.preview).map(|id| (93, id)),
            2 | 3 | 16 => appearance.filter(|&id| id != p.base_art).map(|id| (24, id)),
            _ => None,
        };
        let art = if matches!(p.kind, 2 | 3 | 16) {
            appearance.unwrap_or(p.art)
        } else {
            p.art
        };
        self.object_brush(assets, p.id, art, field)
    }
    fn object_brush(
        &mut self,
        assets: &mut Assets,
        proto: u32,
        art: u32,
        field: Option<(usize, u32)>,
    ) -> Result<Placement> {
        let mut obj = self.protos.load(assets, proto);
        ensure!(
            obj.proto == proto && obj.art != u32::MAX,
            "missing prototype"
        );
        ensure!(
            art >> 28 == obj.art >> 28
                || obj.kind == 16 && matches!(obj.art >> 28, 12 | 13) && art >> 28 == 2,
            "incompatible art type"
        );
        let changed = art != obj.art;
        if !obj.is_static() {
            ensure!(
                !changed || field.is_some(),
                "mobile art must match the prototype"
            );
        }
        obj.art = art;
        // WorldEd writes FLAGS explicitly even for intact wall segments,
        // doors and windows whose value still matches their prototype.
        let field = match obj.kind {
            0 | 1 => Some((19, obj.flags)),
            _ => field,
        };
        Ok(Placement::Object(obj, field))
    }

    pub fn commit_brush(&mut self, assets: &mut Assets, brush: Placement) -> Result<()> {
        let (obj, field) = match brush {
            Placement::Light(l) => return self.add_light(assets, l),
            Placement::Object(obj, field) => (obj, field),
        };
        let (x, y) = (obj.x, obj.y);
        ensure!(self.inside(x, y), "outside map");
        if !obj.is_static() {
            return self.place_mobile(assets, obj, field);
        }
        // 0040BE00 creates the wall from its prototype before setting its
        // final art. The insert order survives that appearance change.
        let initial = if obj.kind <= 1 {
            self.protos.load(assets, obj.proto)
        } else {
            obj
        };
        let sector = self.sector(assets, x >> 6, y >> 6)?;
        if field.is_some() || (obj.offset_x, obj.offset_y) != (0, 0) {
            let mut r = instances::Record::parse(&obj.static_record())?;
            if let Some((id, value)) = field {
                r.set(id, value.to_le_bytes().to_vec())?;
            }
            if (obj.offset_x, obj.offset_y) != (0, 0) {
                r.set(3, obj.offset_x.to_le_bytes().to_vec())?;
                r.set(4, obj.offset_y.to_le_bytes().to_vec())?;
            }
            sector.insert_ordered(obj, &r.encode(), &initial);
        } else {
            sector.insert_object(obj);
        }
        Ok(())
    }

    pub fn reset_sector(&mut self, assets: &mut Assets, x: i32, y: i32) -> Result<()> {
        ensure!(self.inside(x, y), "outside map");
        let (sx, sy) = (x >> 6, y >> 6);
        let id = sector_id(sx, sy);
        let cell = (sy * (self.width / SIDE) + sx) as usize;
        let bytes = match self.terrain.template(assets, cell)? {
            Some(path) if assets.contains(&path) => assets.read(&path)?,
            _ => Sector::blank(),
        };
        let mut clean = Sector::decode_source(bytes, sx, sy, assets, &mut self.protos, true)?;
        clean.order_loaded_statics();
        let old = self.sector(assets, sx, sy)?.clone();
        if let Some(list) = self.mobile.get(&id).cloned() {
            let pending = self.new_mobiles.clone();
            let patrols = self.patrols.clone();
            for entry in list.iter().rev() {
                if let Err(e) = self.delete_instance(assets, entry.obj.x, entry.obj.y) {
                    self.mobile.insert(id, list);
                    self.patrols = patrols;
                    self.new_mobiles = pending;
                    self.sectors.insert(id, Ok(old));
                    return Err(e);
                }
            }
        }
        // 00414740 removes the SEC. The base terrain must remain editable
        // even after eviction, saving and re-opening an archived module.
        self.saved_files.remove(&id);
        self.explicit.remove(&id);
        self.reset_sectors.insert(id);
        self.sectors.insert(id, Ok(clean));
        Ok(())
    }

    // The properties window and the nested inventory form share one OK
    // button. Roll back the owner as well as its children on validation errors.
    pub fn edit_with_inventory(
        &mut self,
        assets: &mut Assets,
        edit: instances::Instance,
        items: &[instances::inventory::Item],
    ) -> Result<()> {
        let obj = edit.obj;
        let (sx, sy) = (obj.x >> 6, obj.y >> 6);
        let id = sector_id(sx, sy);
        let before = self.sector(assets, sx, sy)?.objects.clone();
        let mobiles = self
            .mobile
            .get(&id)
            .cloned()
            .context("missing inventory owner")?;
        let pending = self.new_mobiles.clone();
        let selected = self.selected;
        self.update_instance(assets, edit)?;
        self.selected = Some(obj);
        let result = self.replace_inventory(assets, obj.x, obj.y, items);
        if result.is_err() {
            self.mobile.insert(id, mobiles);
            self.new_mobiles = pending;
            self.sector(assets, sx, sy)?.objects = before;
            self.selected = selected;
        }
        result
    }

    pub fn invalidate_prototype(&mut self, assets: &mut Assets, id: u32) -> Result<()> {
        self.protos.defaults.remove(&id);
        self.protos.files.clear();
        // Re-read every placed override against the new defaults, including
        // unsaved records. Hidden inventory items do not enter the render list.
        let mut updates = Vec::new();
        for (&key, items) in self.mobile.iter() {
            for (i, item) in items.iter().enumerate().filter(|(_, m)| m.obj.proto == id) {
                let bytes = if let Some(b) = self.new_mobiles.get(&item.name) {
                    b.clone()
                } else {
                    assets.read(&format!("maps/{}/{}", self.info.name, item.name))?
                };
                if let Some(obj) = self.protos.instance(assets, &mut bytes.as_slice())? {
                    updates.push((key, i, obj));
                }
            }
        }
        let mut sectors = Vec::new();
        for (&key, s) in &self.sectors {
            if let Ok(s) = s {
                if s.needs_write() {
                    let mut refreshed = Sector::decode(
                        s.bytes.clone(),
                        (key & 0x3ffffff) as i32,
                        (key >> 26) as i32,
                        assets,
                        &mut self.protos,
                    )?;
                    refreshed.base_digest = s.base_digest;
                    refreshed.dirty = s.dirty;
                    refreshed.assigned_ids = s.assigned_ids;
                    sectors.push((key, refreshed));
                }
            }
        }
        for (key, i, obj) in updates {
            self.mobile.get_mut(&key).unwrap()[i].obj = obj;
        }
        self.flush_clean();
        for (key, mut sector) in sectors {
            if let Some(mobiles) = self.mobile.get(&key) {
                sector.objects.extend(mobiles.iter().map(|m| m.obj));
            }
            self.sectors.insert(key, Ok(sector));
        }
        Ok(())
    }

    // Menu 137, command 40091 passes zero at 0041075C. A portal
    // closes its opening and a jamb shrinks it, as with the plain eraser.
    pub(crate) fn delete_from_menu(&mut self, assets: &mut Assets, x: i32, y: i32) -> Result<()> {
        let (_, object) = self.picked(assets, x, y)?;
        if object.kind <= 1 && object.is_static() {
            building::erase_wall(self, assets, object, false)?;
            self.selected = None;
            Ok(())
        } else {
            self.delete_object(assets, x, y)
        }
    }

    pub fn delete_object(&mut self, assets: &mut Assets, x: i32, y: i32) -> Result<()> {
        ensure!(self.inside(x, y), "outside map");
        self.delete_with_drop(assets, x, y)
    }

    pub fn tile(&mut self, assets: &mut Assets, x: i32, y: i32) -> Option<u32> {
        let s = self.sector(assets, x >> 6, y >> 6).ok()?;
        Some(s.value(s.tiles + 4 * index(x, y)))
    }

    fn fill_sector(
        &mut self,
        assets: &mut Assets,
        x: i32,
        y: i32,
        mut tile: impl FnMut(&mut Assets) -> Result<u32>,
    ) -> Result<()> {
        let sector = self.sector(assets, x >> 6, y >> 6)?;
        for i in 0..TILES {
            let art = tile(assets)?;
            let offset = sector.tiles + i * 4;
            if sector.value(offset) != art {
                sector.put(offset, art);
            }
        }
        Ok(())
    }

    pub fn blocked_on_world_map(&self, x: i32, y: i32) -> bool {
        self.world_blocks.contains(&sector_id(x >> 6, y >> 6))
    }

    pub fn sector_properties(
        &mut self,
        assets: &mut Assets,
        x: i32,
        y: i32,
    ) -> Result<SectorProperties> {
        let blocked = self.blocked_on_world_map(x, y);
        Ok(self.sector(assets, x >> 6, y >> 6)?.properties(blocked))
    }

    pub fn set_sector_properties(
        &mut self,
        assets: &mut Assets,
        x: i32,
        y: i32,
        props: SectorProperties,
    ) -> Result<()> {
        self.sector(assets, x >> 6, y >> 6)?.set_properties(props)?;
        let id = sector_id(x >> 6, y >> 6);
        if self.world_blocks.contains(&id) != props.blocked_on_world_map {
            if props.blocked_on_world_map {
                self.world_blocks.push(id);
            } else {
                self.world_blocks.retain(|&s| s != id);
            }
            self.world_blocks_changed = true;
        }
        Ok(())
    }

    pub fn roof(&mut self, assets: &mut Assets, x: i32, y: i32) -> Option<u32> {
        let s = self.sector(assets, x >> 6, y >> 6).ok()?;
        let id = s.value(s.roofs? + 4 * ((x as usize & 63) / 4 + 16 * ((y as usize & 63) / 4)));
        (id != u32::MAX).then_some(id)
    }

    pub fn has_script(&mut self, assets: &mut Assets, x: i32, y: i32) -> bool {
        self.script(assets, x, y).is_some()
    }

    pub(crate) fn tile_scripts(
        &mut self,
        a: &mut Assets,
        sx: i32,
        sy: i32,
    ) -> Result<Vec<(i32, i32, i32)>> {
        let s = self.sector(a, sx, sy)?;
        Ok(s.scripts
            .iter()
            .map(|(&i, &at)| {
                (
                    sx * 64 + (i % 64) as i32,
                    sy * 64 + (i / 64) as i32,
                    s.value(at + 16) as i32,
                )
            })
            .collect())
    }

    pub fn script(&mut self, assets: &mut Assets, x: i32, y: i32) -> Option<i32> {
        let s = self.sector(assets, x >> 6, y >> 6).ok()?;
        let offset = *s.scripts.get(&index(x, y))?;
        Some(s.value(offset + 16) as i32)
    }

    pub fn set_script(
        &mut self,
        assets: &mut Assets,
        x: i32,
        y: i32,
        id: Option<i32>,
    ) -> Result<()> {
        ensure!(id.is_none_or(|id| id > 0), "invalid script number");
        self.sector(assets, x >> 6, y >> 6)?
            .change_script(index(x, y), id)
    }

    pub fn script_data(&mut self, assets: &mut Assets, x: i32, y: i32) -> Option<(u32, [u8; 4])> {
        let s = self.sector(assets, x >> 6, y >> 6).ok()?;
        let offset = *s.scripts.get(&index(x, y))?;
        Some((s.value(offset + 8), s.value(offset + 12).to_le_bytes()))
    }

    pub fn set_script_data(
        &mut self,
        assets: &mut Assets,
        x: i32,
        y: i32,
        flags: u32,
        counters: [u8; 4],
    ) -> Result<()> {
        let s = self.sector(assets, x >> 6, y >> 6)?;
        let offset = *s.scripts.get(&index(x, y)).context("missing tile script")?;
        if s.value(offset + 8) != flags || s.value(offset + 12) != u32::from_le_bytes(counters) {
            s.put(offset + 8, flags);
            s.put(offset + 12, u32::from_le_bytes(counters));
        }
        Ok(())
    }

    pub fn set_tile(&mut self, assets: &mut Assets, x: i32, y: i32, tile: u32) -> Result<()> {
        let s = self.sector(assets, x >> 6, y >> 6)?;
        let offset = s.tiles + 4 * index(x, y);
        if s.value(offset) != tile {
            s.put(offset, tile);
        }
        Ok(())
    }

    pub fn blocked(&mut self, assets: &mut Assets, x: i32, y: i32) -> bool {
        let i = index(x, y);
        self.sector(assets, x >> 6, y >> 6).is_ok_and(|s| {
            s.blocks
                .is_some_and(|at| s.bytes[at + i / 8] & (1 << (i % 8)) != 0)
        })
    }

    pub fn set_blocked(
        &mut self,
        assets: &mut Assets,
        x: i32,
        y: i32,
        blocked: bool,
    ) -> Result<()> {
        let s = self.sector(assets, x >> 6, y >> 6)?;
        let i = index(x, y);
        let pos = s.blocks.context("sector has no block mask")? + i / 8;
        let mask = 1 << (i % 8);
        if (s.bytes[pos] & mask != 0) != blocked {
            s.bytes[pos] ^= mask;
            s.dirty = true;
        }
        Ok(())
    }

    pub fn set_start(&mut self, x: i32, y: i32) -> Result<()> {
        ensure!(self.inside(x, y), "outside map");
        (self.info.x, self.info.y) = (x, y);
        self.set_as_start = true;
        self.moved = true;
        Ok(())
    }

    pub fn is_fresh(&self) -> bool {
        self.fresh
    }
    pub fn dirty(&self) -> bool {
        self.fresh || self.has_edits()
    }
    pub fn has_edits(&self) -> bool {
        !self.new_mobiles.is_empty()
            || !self.reset_sectors.is_empty()
            || self.terrain_dirty
            || (self.moved && (!self.fresh || self.set_as_start))
            || self.jumps_changed
            || self.world_blocks_changed
            || self
                .sectors
                .values()
                .any(|s| s.as_ref().is_ok_and(|s| s.dirty))
    }

    fn destination(module_dir: &Path, name: &str) -> Result<PathBuf> {
        ensure!(valid_name(name), "invalid map name");
        let root = module_dir.join("maps");
        fs::create_dir_all(&root)?;
        ensure!(!root.is_symlink(), "linked maps directory");
        let dir = root.join(name);
        ensure!(!dir.is_symlink(), "linked map directory");
        Ok(dir)
    }

    fn create_directory(
        &self,
        dir: &Path,
        populate: impl FnOnce(&Path) -> Result<()>,
    ) -> Result<()> {
        ensure!(!dir.try_exists()?, "map already exists");
        let temp = dir.with_file_name(format!(".new-{}", std::process::id()));
        ensure!(dir != temp, "reserved map name");
        fs::create_dir(&temp)?;
        let result = populate(&temp)
            .and_then(|_| self.write_files(&temp))
            .and_then(|_| Ok(fs::rename(&temp, dir)?));
        if result.is_err() {
            let _ = fs::remove_dir_all(&temp);
        }
        result
    }

    pub fn save_as(&mut self, assets: &mut Assets, module_dir: &Path, name: &str) -> Result<()> {
        let dir = Self::destination(module_dir, name)?;
        ensure!(
            assets.list(&format!("maps/{name}/")).is_empty(),
            "map already exists"
        );
        self.create_directory(&dir, |temp| {
            if self.fresh {
                return Ok(());
            }
            // Re-index overlays that may have been written since opening.
            if Self::destination(module_dir, &self.info.name)?.is_dir() {
                assets.index_map(module_dir, &self.info.name)?;
            }
            let prefix = format!("maps/{}/", self.info.name.to_lowercase());
            for path in assets.list(&prefix) {
                let relative = path.strip_prefix(&prefix).context("invalid map prefix")?;
                ensure!(relative.split('/').all(valid_name), "invalid map path");
                if let Some(base) = path.strip_suffix(".mob") {
                    if assets.contains(&format!("{base}.del"))
                        || self
                            .new_mobiles
                            .contains_key(&format!("{}.del", relative.trim_end_matches(".mob")))
                    {
                        continue;
                    }
                }
                if relative
                    .strip_suffix(".sec")
                    .and_then(|s| s.parse().ok())
                    .is_some_and(|id: u64| self.reset_sectors.contains(&id))
                {
                    continue;
                }
                if path.ends_with(".del") {
                    continue;
                }
                let target = temp.join(relative);
                fs::create_dir_all(target.parent().context("missing parent")?)?;
                fs::write(target, assets.read(&path)?)?;
            }
            ensure!(temp.join("map.prp").is_file(), "missing source map");
            Ok(())
        })?;
        self.info.name = name.to_owned();
        self.info.id = 0;
        self.saved_files.clear();
        self.saved(&dir);
        self.refresh_disk(module_dir)?;
        assets.index_map(module_dir, name)
    }

    pub fn save(&mut self, module_dir: &Path) -> Result<()> {
        let dir = Self::destination(module_dir, &self.info.name)?;
        if self.fresh {
            self.create_directory(&dir, |_| Ok(()))?;
        } else {
            fs::create_dir_all(&dir)?;
            self.write_files(&dir)?;
            // A marker masks a MOB in the base archive until packing.
            // Remove its obsolete loose copy only after writing the drops.
            for name in self.new_mobiles.keys() {
                if let Some(stem) = name.strip_suffix(".del") {
                    ensure!(valid_name(stem), "invalid mobile filename");
                    remove_if_present(dir.join(format!("{stem}.mob")))?;
                } else if let Some(stem) = name.strip_suffix(".mob") {
                    remove_if_present(dir.join(format!("{stem}.del")))?;
                }
            }
            // Only mask sectors on Save, never while editing or on Save As.
            // pack_module consumes .sec.del without including it in the DAT.
            for &id in &self.reset_sectors {
                if self
                    .sectors
                    .get(&id)
                    .is_some_and(|s| s.as_ref().is_ok_and(Sector::needs_write))
                {
                    continue;
                }
                write_file(dir.join(format!("{id}.sec.del")), &[1])?;
                remove_if_present(dir.join(format!("{id}.sec")))?;
            }
        }
        self.saved(&dir);
        self.refresh_disk(module_dir)
    }

    fn saved(&mut self, dir: &Path) {
        self.reset_sectors.clear();
        if !self.new_mobiles.is_empty() {
            for m in self.mobile.values_mut().flatten() {
                m.pending = None;
            }
            self.new_mobiles.clear();
        }
        for (&id, sector) in &mut self.sectors {
            if let Ok(s) = sector {
                if s.needs_write() {
                    self.explicit.insert(id);
                    self.saved_files.insert(id, dir.join(format!("{id}.sec")));
                    s.dirty = false;
                    s.assigned_ids = false;
                }
            }
        }
        if self.sectors.len() > self.cached.len() {
            let keep: HashSet<_> = self.cached.iter().copied().collect();
            self.sectors.retain(|id, _| keep.contains(id));
        }
        self.terrain_dirty = false;
        self.fresh = false;
        self.moved = false;
        self.jumps_changed = false;
        self.world_blocks_changed = false;
    }

    fn write_files(&self, dir: &Path) -> Result<()> {
        for (name, bytes) in &self.new_mobiles {
            write_file(dir.join(name), bytes)?;
        }
        if self.fresh {
            let mut props = Vec::new();
            props.extend(u64::from(self.terrain.base).to_le_bytes());
            props.extend(i64::from(self.width).to_le_bytes());
            props.extend(i64::from(self.height).to_le_bytes());
            write_file(dir.join("map.prp"), &props)?;
        }
        if self.fresh || self.terrain_dirty {
            write_file(
                dir.join("terrain.tdf"),
                &self.terrain.encode(self.width / SIDE, self.height / SIDE)?,
            )?;
        }
        if self.world_blocks_changed {
            // A zero count also masks a nonempty archived table. The original
            // editor's null.sbf is a temporary instruction during module packing.
            let mut out = (self.world_blocks.len() as u32).to_le_bytes().to_vec();
            for id in &self.world_blocks {
                out.extend(id.to_le_bytes());
            }
            write_file(dir.join("map.sbf"), &out)?;
        }
        if self.fresh || self.jumps_changed {
            let mut out = (self.jumps.len() as u32).to_le_bytes().to_vec();
            for entry in &self.jumps {
                entry.append(&mut out);
            }
            write_file(dir.join("map.jmp"), &out)?;
        }
        if self.moved {
            write_file(
                dir.join("startloc.txt"),
                format!("{}\r\n{}\r\n", self.info.x, self.info.y).as_bytes(),
            )?;
        }
        for (id, sector) in &self.sectors {
            if let Ok(s) = sector {
                if s.needs_write() {
                    write_file(dir.join(format!("{id}.sec")), &s.bytes)?;
                    remove_if_present(dir.join(format!("{id}.sec.del")))?;
                }
            }
        }
        Ok(())
    }
}

fn remove_if_present(path: PathBuf) -> Result<()> {
    match fs::remove_file(&path) {
        Ok(()) => Ok(()),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(e) => Err(e).with_context(|| path.display().to_string()),
    }
}

fn write_file(path: PathBuf, bytes: &[u8]) -> Result<()> {
    let tmp = path.with_extension(format!("tmp-{}", std::process::id()));
    let mut file = fs::File::create_new(&tmp)?;
    let result = (|| -> Result<()> {
        file.write_all(bytes)?;
        file.sync_all()?;
        drop(file);
        fs::rename(&tmp, &path)?;
        Ok(())
    })();
    if result.is_err() {
        let _ = fs::remove_file(tmp);
    }
    result.with_context(|| path.display().to_string())
}
#[cfg(test)]
mod tests {
    use super::*;

    fn info(name: &str) -> MapInfo {
        MapInfo {
            id: 0,
            name: name.to_string(),
            x: 65,
            y: 93,
        }
    }

    #[test]
    fn seeded_scenery_respects_spacing_and_is_one_undoable_stroke() -> Result<()> {
        use crate::commands_api::{Command, Scatter, Session};
        use crate::document::{Document, ScriptData};
        let tmp = tempfile::tempdir()?;
        let root = tmp.path().join("data");
        fs::create_dir_all(root.join("proto"))?;
        fs::create_dir_all(root.join("terrain"))?;
        fs::write(root.join("terrain/terrain.mes"), b"{0}{grass}")?;
        for id in [4001, 4002] {
            fs::write(
                root.join(format!("proto/{id:06}tree.pro")),
                instances::tests::prototype_bytes(3, id, 0x40000000)?,
            )?;
        }
        let mut d = Document::open(tmp.path(), "demo")?;
        d.select(Map::new(info("Forest"), 128, 128, 0)?, false);
        let mut session = Session::default();
        let m = d.map.as_mut().unwrap();
        let a = &mut d.assets;
        let library = crate::palette::objects(a);
        let settings = Scatter {
            radius: 4,
            density: 100,
            rotate: true,
            spacing: 3,
            seed: 42,
        };
        let ids = vec![4001, 4002];
        let path = vec![(57, 62), (69, 62)];
        m.place(a, 63, 62, 4001, 0x40000000)?;
        ScriptData {
            id: 5,
            flags: 0,
            counters: [0; 4],
        }
        .apply(m, a, 60, 61)?;
        let plan = settings.plan(m, a, &path, &ids, &library)?;
        let more = settings.plan(
            m,
            a,
            &[(57, 62), (63, 62), (69, 62)],
            &[4002, 4001],
            &library,
        )?;
        assert_eq!(plan, more);
        assert!(plan.iter().any(|o| o.proto == 4001) && plan.iter().any(|o| o.proto == 4002));
        for (i, o) in plan.iter().enumerate() {
            assert_ne!((o.x, o.y), (60, 61));
            let spaced = |x: i32, y: i32| (o.x - x).pow(2) + (o.y - y).pow(2) >= 9;
            assert!(spaced(63, 62) && plan[..i].iter().all(|other| spaced(other.x, other.y)));
        }
        let found = |d: &mut Document| {
            plan.iter()
                .filter(|o| {
                    d.map
                        .as_mut()
                        .unwrap()
                        .objects(&mut d.assets, o.x >> 6, o.y >> 6)
                        .contains(o)
                })
                .count()
        };
        session.execute(
            &mut d,
            Command::ScatterScenery {
                path,
                prototypes: ids,
                brush: Some(settings),
            },
        )?;
        assert_eq!(found(&mut d), plan.len());
        d.undo()?;
        assert_eq!(found(&mut d), 0);
        d.redo()?;
        assert_eq!(found(&mut d), plan.len());
        Ok(())
    }

    #[test]
    fn rejects_invalid_coordinates_dimensions_and_names() {
        for name in ["", "..", "maps/folder", r"..\Save", "map:stream", "a."] {
            assert!(Map::new(info(name), 128, 128, 0).is_err());
        }
        for (x, y) in [
            (0, 64),
            (64, 63),
            (-64, 128),
            (i32::MAX - 63, i32::MAX - 63),
        ] {
            assert!(Map::new(info("test"), x, y, 0).is_err());
        }
        let mut map = Map::new(info("test"), 128, 128, 0).unwrap();
        assert!(map.set_start(128, 0).is_err());
        assert!(map.set_start(0, -1).is_err());
        assert_eq!((map.info.x, map.info.y), (65, 93));
    }

    #[test]
    fn terrain_rows_round_trip_and_reject_truncation() -> Result<()> {
        let mut map = Map::new(info("sample"), 256, 128, 3)?;
        let cells = [0, 12, 16, 24, 51, 60, 65, 1234];
        map.terrain.cells.copy_from_slice(&cells);
        let mut bytes = map.terrain.encode(4, 2)?;
        map.terrain.cells.fill(0);
        map.terrain.decode(&bytes, 4, 2)?;
        assert_eq!(map.terrain.cells, cells);
        bytes.pop();
        assert!(map.terrain.decode(&bytes, 4, 2).is_err());
        Ok(())
    }

    #[test]
    fn inherited_positions_are_absolute_on_disk_even_for_unresolved_prototypes() -> Result<()> {
        let mut bytes = Sector::blank();
        bytes.truncate(bytes.len() - 4);
        let object = Object {
            proto: 4030,
            kind: 3,
            x: 53,
            y: 68,
            offset_x: 18,
            offset_y: -7,
            ..Object::default()
        };
        let missing = mobile::record(object, [0; 16])?;
        let mut visible = missing.clone();
        visible[56] += 1;
        visible[58] |= 1;
        visible.splice(70..70, 0x40140040u32.to_le_bytes());
        let start = bytes.len();
        bytes.extend(&visible);
        bytes.extend(&missing);
        bytes.extend(2u32.to_le_bytes());
        let mut assets = Assets::default();
        let mut protos = Prototypes::default();
        let mut sector =
            Sector::decode_source(bytes.clone(), 8, 9, &mut assets, &mut protos, true)?;
        assert_eq!(sector.base_digest, updates::digest(&bytes));
        assert_eq!(sector.objects.len(), 1);
        assert_eq!((sector.objects[0].x, sector.objects[0].y), (565, 580));
        assert!(!sector.dirty);
        let mut expected = bytes.clone();
        for at in [start + 75, start + visible.len() + 71] {
            expected[at..at + 4].copy_from_slice(&565i32.to_le_bytes());
            expected[at + 4..at + 8].copy_from_slice(&580i32.to_le_bytes());
        }
        assert_eq!(sector.bytes, expected);
        sector.change_script(0, Some(894))?;
        let reloaded = Sector::decode(sector.bytes, 8, 9, &mut assets, &mut protos)?;
        assert_eq!(&reloaded.bytes[start + 24..], &expected[start..]);
        // Existing SEC files are not templates. Keep their source bytes intact.
        assert_eq!(
            Sector::decode(bytes.clone(), 8, 9, &mut assets, &mut protos)?.bytes,
            bytes
        );
        Ok(())
    }

    #[test]
    fn loading_reorders_whole_records_without_losing_patch_identity() -> Result<()> {
        let wall = Object {
            kind: 0,
            proto: 1024,
            art: 0x10002800,
            x: 14,
            y: 14,
            ..Object::default()
        };
        let scenery = Object {
            kind: 3,
            proto: 4030,
            art: 0x40400140,
            ..wall
        };
        let hidden = Object {
            proto: 9999,
            art: u32::MAX,
            ..scenery
        }
        .static_record();
        let mut record = instances::Record::parse(&scenery.static_record())?;
        record.set(3, 5i32.to_le_bytes().to_vec())?;
        let visible = record.encode();
        let mut input = Sector::blank();
        input.truncate(input.len() - 4);
        let start = input.len();
        input.extend(wall.static_record());
        input.extend(hidden);
        input.extend(&visible);
        input.extend(3u32.to_le_bytes());
        let mut protos = Prototypes::default();
        for obj in [wall, scenery] {
            protos.defaults.insert(obj.proto, obj);
        }
        let mut s = Sector::decode(input.clone(), 0, 0, &mut Assets::default(), &mut protos)?;
        s.order_loaded_statics();
        assert_eq!(s.ordinals, [Some(2), Some(0)]);
        assert_eq!([s.objects[0].proto, s.objects[1].proto], [4030, 1024]);
        assert_eq!(s.base_digest, updates::digest(&input));
        assert!(!s.needs_write());
        let data = &s.bytes[start..];
        assert_eq!(&data[s.records[0].clone()], visible);
        assert_eq!(&data[s.records[0].end..s.records[1].start], hidden);
        assert_eq!(&data[s.records[1].clone()], wall.static_record());
        assert_eq!(&data[s.records[1].end..], 3u32.to_le_bytes());
        Ok(())
    }

    #[test]
    fn edit_materializes_only_selected_sector_and_preserves_surrounding_data() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-map-{}", std::process::id()));
        fs::create_dir(&root)?;
        let module = root.join("modules/demo");
        let dir = module.join("maps/sample");
        let templates = root.join("data/terrain/grass");
        fs::create_dir_all(&templates)?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        let mut bytes = Sector::blank();
        bytes.splice(..4, 1u32.to_le_bytes().into_iter().chain([0x42; 48]));
        let roof_at = 4 + 48 + TILES * 4;
        bytes.splice(roof_at..roof_at + 4, [0; 4 + 1024]);
        let roof = 0xb6ab0040u32;
        bytes[roof_at + 4..roof_at + 8].copy_from_slice(&roof.to_le_bytes());
        let script_at = roof_at + 4 + 1024 + 4;
        let mut script = [0; 28];
        script[0] = 1;
        script[8] = 65;
        bytes.splice(script_at..script_at + 4, script);
        for id in [0, 1, 1 << 26, (1 << 26) + 1] {
            fs::write(templates.join(format!("{id}.sec")), &bytes)?;
        }
        let mut assets = Assets::open(&root, "demo")?;
        let mut map = Map::new(info("sample"), 128, 128, 0)?;
        assert_eq!(map.tile(&mut assets, 0, 0), Some(FALLBACK));
        assert_eq!(map.tile(&mut assets, -1, 0), None);
        assert!(map.set_tile(&mut assets, 0, 128, 4).is_err());
        assert!(map.has_script(&mut assets, 65, 65));
        assert_eq!(map.roof(&mut assets, 65, 65), Some(roof));
        map.set_tile(&mut assets, 65, 65, 7)?;
        map.set_blocked(&mut assets, 65, 65, true)?;
        map.set_start(65, 65)?;
        map.save(&module)?;
        assert!(!map.dirty());
        assert!(!dir.join("0.sec").exists());
        assert_eq!(fs::read(templates.join("0.sec"))?, bytes);
        let sector = dir.join("67108865.sec");
        // Template light at local (2,2) becomes absolute in sector (1,1).
        bytes[12..16].copy_from_slice(&66i32.to_le_bytes());
        bytes[16..20].copy_from_slice(&66i32.to_le_bytes());
        let tile = 4 + 48 + 65 * 4;
        bytes[tile..tile + 4].copy_from_slice(&7u32.to_le_bytes());
        let block = bytes.len() - 4 - 512 + 65 / 8;
        bytes[block] |= 2;
        assert_eq!(fs::read(&sector)?, bytes);
        let mut assets = Assets::open(&root, "demo")?;
        let list = maps(&mut assets)?;
        assert_eq!(list.len(), 1);
        let mut map = Map::open(&mut assets, list[0].clone())?;
        assert_eq!((map.info.x, map.info.y), (65, 65));
        assert!(map.blocked(&mut assets, 65, 65));
        assert_eq!(map.tile(&mut assets, 65, 65), Some(7));
        map.set_tile(&mut assets, 65, 65, 7)?;
        assert!(!map.dirty());
        map.set_tile(&mut assets, 65, 65, 8)?;
        let busy = sector.with_extension(format!("tmp-{}", std::process::id()));
        fs::write(&busy, b"reserved")?;
        assert!(map.save(&module).is_err());
        assert!(map.dirty());
        assert_eq!(fs::read(&sector)?, bytes);
        assert_eq!(fs::read(&busy)?, b"reserved");
        fs::remove_file(busy)?;
        map.save(&module)?;
        assert!(!map.dirty());
        bytes[tile] = 8;
        assert_eq!(fs::read(&sector)?, bytes);
        fs::remove_dir_all(root)?;
        Ok(())
    }

    #[test]
    fn save_as_preserves_other_files_and_round_trips_jumps_and_scripts() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-copy-{}", std::process::id()));
        fs::create_dir(&root)?;
        let module = root.join("modules/demo");
        let dir = module.join("maps/sample");
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        let mut assets = Assets::open(&root, "demo")?;
        let mut map = Map::new(info("sample"), 128, 128, 0)?;
        map.set_tile(&mut assets, 65, 66, 100)?;
        map.set_terrain(1, 1, 7)?;
        assert_eq!(map.terrain(1, 1).unwrap() >> 11, 0);
        map.set_terrain(0, 1, 7)?;
        assert_eq!(map.terrain(0, 1).unwrap() >> 11, 7);
        map.set_tile(&mut assets, 0, 0, 200)?;
        map.set_blocked(&mut assets, 65, 66, true)?;
        let jump = Jump {
            map: -1,
            x: 8,
            y: 9,
            flags: 12,
        };
        map.set_jump(5, 6, Some(jump))?;
        map.save(&module)?;
        fs::write(dir.join("notes.txt"), b"unmodified")?;
        map.set_script(&mut assets, 65, 66, Some(300))?;
        map.set_script_data(&mut assets, 65, 66, 42, [1, 2, 3, 4])?;
        map.set_script(&mut assets, 64, 64, Some(301))?;
        map.set_script(&mut assets, 65, 66, Some(302))?;
        map.set_script(&mut assets, 66, 67, Some(303))?;
        map.set_script(&mut assets, 64, 64, None)?;
        map.set_jump(5, 6, Some(Jump { x: 23, ..jump }))?;
        assert!(map.save_as(&mut assets, &module, "sample").is_err());
        assert!(map.save_as(&mut assets, &module, "../save").is_err());
        assert_eq!(map.info.name, "sample");
        assert!(map.dirty());
        map.save_as(&mut assets, &module, "copy")?;
        assert_eq!(map.info.name, "copy");
        assert!(!map.dirty());
        assert_eq!(assets.read("maps/copy/notes.txt")?, b"unmodified");
        let mut original = Map::open(&mut assets, info("sample"))?;
        assert_eq!(original.jump(5, 6), Some(jump));
        assert!(!original.has_script(&mut assets, 65, 66));
        let mut copy = Map::open(&mut assets, info("copy"))?;
        assert_eq!(copy.tile(&mut assets, 0, 0), Some(200));
        assert_eq!(copy.tile(&mut assets, 65, 66), Some(100));
        assert!(copy.has_jump(5, 6));
        assert_eq!(copy.jump(5, 6), Some(Jump { x: 23, ..jump }));
        assert_eq!(copy.script(&mut assets, 65, 66), Some(302));
        assert_eq!(
            copy.script_data(&mut assets, 65, 66),
            Some((42, [1, 2, 3, 4]))
        );
        assert_eq!(copy.script(&mut assets, 66, 67), Some(303));
        assert!(copy.blocked(&mut assets, 65, 66));
        copy.set_script(&mut assets, 65, 66, None)?;
        copy.set_script(&mut assets, 66, 67, None)?;
        copy.set_jump(5, 6, None)?;
        copy.save(&module)?;
        assert_eq!(assets.read("maps/copy/map.jmp")?, [0; 4]);
        assert_eq!(
            assets.read("maps/copy/67108865.sec")?,
            assets.read("maps/sample/67108865.sec")?
        );
        fs::remove_dir_all(root)?;
        Ok(())
    }

    #[test]
    fn sector_fill_and_properties_preserve_masks_sound_flags_and_adjacent_sectors() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-sector-{}", std::process::id()));
        fs::create_dir(&root)?;
        let module = root.join("modules/demo");
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        let mut assets = Assets::open(&root, "demo")?;
        let mut map = Map::new(info("sample"), 128, 128, 0)?;
        map.set_script(&mut assets, 65, 66, Some(1050))?;
        map.set_blocked(&mut assets, 65, 66, true)?;
        let sector = map.sector(&mut assets, 1, 1)?;
        let settings = sector.property_offsets().1.unwrap();
        sector.put(settings + 12, 0x1004);
        let mut expected = sector.bytes.clone();
        let props = SectorProperties {
            script: 1034,
            flags: 3,
            counters: [2, 4, 6, 8],
            townmap: 21,
            aptitude: -25,
            light: 18,
            music: 8,
            ambient: 9,
            blocked_on_world_map: true,
        };
        map.set_sector_properties(&mut assets, 66, 66, props)?;
        map.fill_sector(&mut assets, 127, 64, |_| Ok(123))?;
        assert_eq!(map.tile(&mut assets, 63, 64), Some(FALLBACK));
        assert_eq!(map.tile(&mut assets, 64, 64), Some(123));
        assert_eq!(map.tile(&mut assets, 127, 127), Some(123));
        assert!(map.fill_sector(&mut assets, 128, 64, |_| Ok(456)).is_err());
        for tile in expected[4..4 + 4 * TILES].chunks_exact_mut(4) {
            tile.copy_from_slice(&123u32.to_le_bytes());
        }
        let start = 4 + 4 * TILES + 4 + 4 + 4 + 24;
        for (i, value) in [3i32, 0x08060402, 1034, 21, -25, 18, 0x1004, 8, 9]
            .into_iter()
            .enumerate()
        {
            expected[start + i * 4..start + i * 4 + 4].copy_from_slice(&value.to_le_bytes());
        }
        map.save(&module)?;
        let mut assets = Assets::open(&root, "demo")?;
        assert_eq!(assets.read("maps/sample/67108865.sec")?, expected);
        assert_eq!(
            assets.read("maps/sample/map.sbf")?,
            [1, 0, 0, 0, 1, 0, 0, 4, 0, 0, 0, 0]
        );
        let mut map = Map::open(&mut assets, info("sample"))?;
        assert_eq!(map.sector_properties(&mut assets, 94, 83)?, props);
        assert!(map.blocked(&mut assets, 65, 66));
        assert_eq!(map.script(&mut assets, 65, 66), Some(1050));
        map.set_sector_properties(&mut assets, 94, 83, props)?;
        map.fill_sector(&mut assets, 94, 83, |_| Ok(123))?;
        assert!(!map.dirty());
        map.set_script(&mut assets, 65, 66, None)?;
        assert_eq!(map.sector_properties(&mut assets, 94, 83)?, props);
        map.set_sector_properties(
            &mut assets,
            94,
            83,
            SectorProperties {
                blocked_on_world_map: false,
                ..props
            },
        )?;
        map.save(&module)?;
        assert_eq!(assets.read("maps/sample/map.sbf")?, [0; 4]);
        fs::remove_dir_all(root)?;
        Ok(())
    }

    #[test]
    fn reset_sector_restores_terrain_and_preserves_world_blocks() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let root = temp.path();
        let module = root.join("modules/demo");
        fs::create_dir_all(module.join("rules"))?;
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(
            root.join("data/terrain/terrain.mes"),
            b"{0}{grass}{1}{water}",
        )?;
        fs::write(
            module.join("rules/maplist.mes"),
            b"{5000}{sample, 65, 93, Type: START_MAP}",
        )?;
        let mut a = Assets::open(root, "demo")?;
        let mut map = Map::new(info("sample"), 128, 128, 0)?;
        let file = module.join("maps/sample/0.sec");
        map.set_tile(&mut a, 1, 1, 1234)?;
        map.set_sector_properties(
            &mut a,
            1,
            1,
            SectorProperties {
                blocked_on_world_map: true,
                aptitude: -127,
                ..Default::default()
            },
        )?;
        map.save(&module)?;
        Assets::pack_module(root, "demo", false)?;
        let mut a = Assets::open(root, "demo")?;
        let mut map = Map::open(&mut a, info("sample"))?;
        assert_eq!(map.tile(&mut a, 1, 1), Some(1234));
        map.reset_sector(&mut a, 1, 1)?;
        assert!(file.is_file());
        assert!(map.dirty());
        assert!(!map.has_sector(0, 0));
        map.set_terrain(0, 0, 1)?;
        assert_eq!(map.terrain(0, 0).unwrap() >> 11, 1);
        assert_eq!(map.tile(&mut a, 1, 1), Some(FALLBACK));
        map.save_registered(&mut a, &module, None)?;
        assert!(!file.exists());
        assert!(!map.dirty());
        assert!(!a.contains("maps/sample/0.sec"));
        let mut fresh = Assets::open(root, "demo")?;
        let mut map = Map::open(&mut fresh, info("sample"))?;
        assert!(!map.has_sector(0, 0));
        let p = map.sector_properties(&mut fresh, 1, 1)?;
        assert!(p.blocked_on_world_map);
        assert_eq!(p.aptitude, 0);
        Assets::pack_module(root, "demo", true)?;
        let packed = Assets::open(root, "demo")?;
        assert!(!packed.contains("maps/sample/0.sec"));
        map.set_tile(&mut fresh, 1, 1, 5678)?;
        map.save_registered(&mut fresh, &module, None)?;
        assert!(fresh.contains("maps/sample/0.sec"));
        assert!(!file.with_extension("sec.del").exists());
        let mut map = Map::open(&mut fresh, info("sample"))?;
        assert_eq!(map.tile(&mut fresh, 1, 1), Some(5678));
        map.reset_sector(&mut fresh, 1, 1)?;
        map.save_as(&mut fresh, &module, "copy")?;
        assert!(!fresh.contains("maps/copy/0.sec"));
        assert!(file.is_file());
        Ok(())
    }

    #[test]
    fn terrain_cache_keeps_edits_across_eviction_and_save() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-cache-{}", std::process::id()));
        fs::create_dir(&root)?;
        let module = root.join("modules/demo");
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        let mut assets = Assets::open(&root, "demo")?;
        let mut map = Map::new(info("sample"), SIDE * (CACHE_SIZE as i32 + 1), 64, 0)?;
        assert!(map.terrain.cells.iter().all(|cell| *cell < 4));
        map.set_tile(&mut assets, 0, 0, 1234)?;
        for i in 1..=CACHE_SIZE {
            assert_eq!(map.tile(&mut assets, SIDE * i as i32, 0), Some(FALLBACK));
        }
        assert!(map.has_sector(0, 0));
        assert!(!map.has_sector(1, 0));
        assert_eq!(map.tile(&mut assets, 0, 0), Some(1234));
        map.save(&module)?;
        assert_eq!(map.sectors.len(), CACHE_SIZE);
        assert_eq!(map.tile(&mut assets, 0, 0), Some(1234));
        assert!(map.has_sector(0, 0));
        fs::remove_dir_all(root)?;
        Ok(())
    }

    #[test]
    fn static_objects_and_scripts_share_the_sector_without_overwriting_each_other() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-objects-{}", std::process::id()));
        fs::create_dir(&root)?;
        let module = root.join("modules/demo");
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        let mut assets = Assets::open(&root, "demo")?;
        let mut map = Map::new(info("sample"), 128, 128, 0)?;
        let wall = Object {
            kind: 0,
            proto: 1020,
            art: 0x10000000,
            ..Object::blank()
        };
        map.protos.defaults.insert(1020, wall);
        map.protos.defaults.insert(
            1021,
            Object {
                kind: 16,
                proto: 1021,
                flags: 0x1000,
                ..wall
            },
        );
        assert!(map.place(&mut assets, 65, 66, 1021, wall.art).is_err());
        assert!(map.place(&mut assets, 65, 66, 1020, 0x30000000).is_err());
        map.place(&mut assets, 65, 66, 1020, wall.art)?;
        map.place(&mut assets, 64, 64, 1020, wall.art + 1)?;
        map.set_script(&mut assets, 65, 65, Some(12))?;
        map.place(&mut assets, 65, 66, 1020, wall.art + 2)?;
        let behind = map.hit(&mut assets, 65, 66);
        map.place(&mut assets, 65, 66, 1020, wall.art + 3)?;
        map.selected = behind;
        map.delete_object(&mut assets, 65, 66)?;
        map.selected = None;
        assert_eq!(map.hit(&mut assets, 65, 66).unwrap().art, wall.art + 3);
        map.delete_object(&mut assets, 65, 66)?;
        map.save(&module)?;
        let mut assets = Assets::open(&root, "demo")?;
        let mut reopened = Map::open(&mut assets, info("sample"))?;
        let objects = reopened.objects(&mut assets, 1, 1);
        assert_eq!(objects.len(), 2);
        assert_eq!(
            (objects[0].x, objects[0].y, objects[0].art),
            (64, 64, wall.art + 1)
        );
        assert_eq!(
            (objects[1].x, objects[1].y, objects[1].art),
            (65, 66, wall.art)
        );
        reopened.delete_object(&mut assets, 64, 64)?;
        assert_eq!(reopened.script(&mut assets, 65, 65), Some(12));
        reopened.set_script(&mut assets, 65, 65, None)?;
        reopened.delete_object(&mut assets, 65, 66)?;
        assert!(reopened.delete_object(&mut assets, 65, 66).is_err());
        reopened.save(&module)?;
        assert_eq!(assets.read("maps/sample/67108865.sec")?, Sector::blank());
        fs::remove_dir_all(root)?;
        Ok(())
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_sectors() -> Result<()> {
        let root = std::env::var("WORLDED_GAME")?;
        let module = std::env::var("WORLDED_MODULE").unwrap_or_else(|_| "Arcanum".to_string());
        let mut assets = Assets::open(Path::new(&root), &module)?;
        let list = maps(&mut assets)?;
        let mut seen = 0;
        for info in &list {
            let mut map = Map::open(&mut assets, info.clone())?;
            let (x, y) = (map.info.x, map.info.y);
            map.sector(&mut assets, x >> 6, y >> 6)?;
            for path in assets.list(&format!("maps/{}/", info.name)) {
                if let Some(id) = path
                    .rsplit('/')
                    .next()
                    .and_then(|s| s.strip_suffix(".sec"))
                    .and_then(|s| s.parse::<u64>().ok())
                {
                    map.sector(&mut assets, (id & 0x3ffffff) as i32, (id >> 26) as i32)?;
                    seen += 1;
                }
            }
            assert!(!map.dirty());
        }
        assert!(seen > 0);
        eprintln!("{module}: {} maps, {seen} sectors", list.len());
        Ok(())
    }
}
