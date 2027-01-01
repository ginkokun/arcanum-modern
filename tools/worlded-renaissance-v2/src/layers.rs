//! Logical layers are independent of ART type. A chest and a wall can
//! show scenery art but belong to different editing layers.
use super::{
    index, sector_id, Assets, BTreeMap, Context, Map, Object, Result, Sector, SIDE, TILES,
};
use std::collections::BTreeSet;

#[derive(
    Clone,
    Copy,
    Debug,
    PartialEq,
    Eq,
    PartialOrd,
    Ord,
    serde::Serialize,
    serde::Deserialize,
    schemars::JsonSchema,
)]
#[serde(rename_all = "snake_case")]
pub enum Layer {
    Terrain,
    Walls,
    Portals,
    Roofs,
    Scenery,
    Objects,
    Critters,
    Lights,
    Scripts,
    Jumps,
    Collision,
    Sectors,
}
use Layer::*;

impl Layer {
    pub const ALL: [Layer; 12] = [
        Terrain, Walls, Portals, Roofs, Scenery, Objects, Critters, Lights, Scripts, Jumps,
        Collision, Sectors,
    ];
    pub fn object(kind: u32) -> Self {
        match kind {
            0 => Walls,
            1 => Portals,
            3 => Scenery,
            15 | 16 => Critters,
            _ => Objects,
        }
    }
    pub fn name(self) -> &'static str {
        match self {
            Terrain => "Terrain",
            Walls => "Walls",
            Portals => "Portals",
            Roofs => "Roofs",
            Scenery => "Scenery",
            Objects => "Objects",
            Critters => "Critters",
            Lights => "Lights",
            Scripts => "Scripts",
            Jumps => "Jumps",
            Collision => "Collision",
            Sectors => "Sectors",
        }
    }
}
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct LayerMask(u16);
impl LayerMask {
    pub fn has(self, l: Layer) -> bool {
        self.0 & (1 << l as u8) != 0
    }
    pub fn set(&mut self, l: Layer, on: bool) {
        if on {
            self.0 |= 1 << l as u8;
        } else {
            self.0 &= !(1 << l as u8);
        }
    }
    pub fn list(self) -> impl Iterator<Item = Layer> {
        Layer::ALL.into_iter().filter(move |&l| self.has(l))
    }
    pub fn any(self) -> bool {
        self.0 != 0
    }
}

#[derive(Clone, Debug, serde::Serialize)]
pub struct Change {
    pub layer: Layer,
    pub x: i32,
    pub y: i32,
    pub count: usize,
    pub file: String,
}
impl Sector {
    fn statics(&self, l: Layer) -> impl Iterator<Item = (&Object, &[u8])> {
        let base = self.bytes.len() - 4 - self.object_bytes;
        self.records
            .iter()
            .zip(&self.objects)
            .filter(move |(_, o)| Layer::object(o.kind) == l)
            .map(move |(r, o)| (o, &self.bytes[base + r.start..base + r.end]))
    }
    fn changed_layers(&self, other: &Self, sx: i32, sy: i32, out: &mut Vec<Change>) {
        if self.bytes == other.bytes {
            return;
        }
        let mut add = |layer, i: usize, count: usize| {
            out.push(Change {
                layer,
                x: sx * SIDE + (i % 64) as i32,
                y: sy * SIDE + (i / 64) as i32,
                count,
                file: format!("{}.sec", sector_id(sx, sy)),
            });
        };
        let mut differences =
            |layer, range: std::ops::Range<usize>, changed: &dyn Fn(usize) -> bool| {
                let mut ids = range.filter(|&i| changed(i));
                if let Some(i) = ids.next() {
                    let at = if layer == Roofs {
                        i / 16 * 256 + i % 16 * 4
                    } else {
                        i
                    };
                    add(layer, at, 1 + ids.count());
                }
            };
        if self.bytes[self.tiles..self.tiles + TILES * 4]
            != other.bytes[other.tiles..other.tiles + TILES * 4]
        {
            differences(Terrain, 0..TILES, &|i| {
                self.value(self.tiles + i * 4) != other.value(other.tiles + i * 4)
            });
        }
        let roof = |s: &Self, i: usize| s.roofs.map(|at| s.value(at + i * 4)).unwrap_or(u32::MAX);
        differences(Roofs, 0..256, &|i| roof(self, i) != roof(other, i));
        let blocked = |s: &Self, i: usize| {
            s.blocks
                .is_some_and(|at| s.bytes[at + i / 8] & (1 << (i % 8)) != 0)
        };
        differences(Collision, 0..TILES, &|i| {
            blocked(self, i) != blocked(other, i)
        });
        if self.bytes[..self.tiles] != other.bytes[..other.tiles] {
            add(Lights, 0, 1);
        }
        let mut p = self.properties(false);
        let q = other.properties(false);
        let scripts = |s: &Self| {
            s.scripts
                .iter()
                .map(|(&i, &at)| (i, [s.value(at + 8), s.value(at + 12), s.value(at + 16)]))
                .collect::<BTreeMap<_, _>>()
        };
        let (old, new) = (scripts(self), scripts(other));
        if old != new || (p.script, p.flags, p.counters) != (q.script, q.flags, q.counters) {
            let i = old
                .keys()
                .chain(new.keys())
                .find(|&i| old.get(i) != new.get(i))
                .copied()
                .unwrap_or(0);
            add(Scripts, i, 1);
        }
        (p.script, p.flags, p.counters) = (q.script, q.flags, q.counters);
        if p != q {
            add(Sectors, 0, 1);
        }
        for l in [Walls, Portals, Scenery, Objects, Critters] {
            let mut a = self.statics(l);
            let mut b = other.statics(l);
            loop {
                let (x, y) = (a.next(), b.next());
                if x.is_none() && y.is_none() {
                    break;
                }
                if x.map(|p| p.1) != y.map(|p| p.1) {
                    let o = y.or(x).unwrap().0;
                    add(l, index(o.x, o.y), 1);
                    break;
                }
            }
        }
    }
}

impl Map {
    pub(crate) fn changes_since(
        &mut self,
        before: &mut Self,
        a: &mut Assets,
    ) -> Result<Vec<Change>> {
        let mut out = vec![];
        let mut add = |layer, x, y, file: &str| {
            out.push(Change {
                layer,
                x,
                y,
                count: 1,
                file: file.into(),
            })
        };
        if self.terrain != before.terrain {
            let i = self
                .terrain
                .cells
                .iter()
                .zip(&before.terrain.cells)
                .position(|(a, b)| a != b)
                .unwrap_or(0) as i32;
            add(
                Terrain,
                i % (self.width / SIDE) * SIDE,
                i / (self.width / SIDE) * SIDE,
                "terrain.tdf",
            );
        }
        if self.jumps != before.jumps {
            let (x, y) = self
                .jumps
                .iter()
                .chain(&before.jumps)
                .find(|j| self.jump(j.source.0, j.source.1) != before.jump(j.source.0, j.source.1))
                .map(|j| j.source)
                .unwrap_or_default();
            add(Jumps, x, y, "map.jmp");
        }
        if (self.info.x, self.info.y) != (before.info.x, before.info.y) {
            add(Sectors, self.info.x, self.info.y, "startloc.txt");
        }
        if self.world_blocks != before.world_blocks {
            add(Sectors, 0, 0, "map.sbf");
        }
        let mobile_names: BTreeSet<_> = self
            .new_mobiles
            .keys()
            .chain(before.new_mobiles.keys())
            .filter(|&key| self.new_mobiles.get(key) != before.new_mobiles.get(key))
            .filter_map(|s| s.rsplit_once('.').map(|(stem, _)| stem))
            .collect();
        for stem in mobile_names {
            let name = format!("{stem}.mob");
            let file = if self.new_mobiles.contains_key(&format!("{stem}.del")) {
                format!("{stem}.del")
            } else {
                name.clone()
            };
            let record = self
                .new_mobiles
                .get(&name)
                .or_else(|| before.new_mobiles.get(&name));
            let original;
            let data = if let Some(b) = record {
                b
            } else {
                original = a.read(&format!("maps/{}/{name}", self.info.name))?;
                &original
            };
            let kind = u32::from_le_bytes(data.get(52..56).context("Invalid mobile")?.try_into()?);
            let obj = self
                .mobile
                .values()
                .chain(before.mobile.values())
                .flatten()
                .find(|m| m.name == name);
            let (x, y) = obj.map(|m| (m.obj.x, m.obj.y)).unwrap_or_default();
            add(Layer::object(kind), x, y, &file);
        }
        let dirty = |m: &Self| {
            m.sectors
                .iter()
                .filter(|(_, r)| r.as_ref().is_ok_and(Sector::needs_write))
                .map(|(&id, _)| id)
                .chain(m.reset_sectors.iter().copied())
                .collect::<BTreeSet<_>>()
        };
        let mut ids = dirty(self);
        ids.extend(dirty(before));
        for id in ids {
            let (sx, sy) = ((id & 0x3ffffff) as i32, (id >> 26) as i32);
            let from = before.sector(a, sx, sy)?;
            let to = self.sector(a, sx, sy)?;
            from.changed_layers(to, sx, sy, &mut out);
        }
        Ok(out)
    }
}
