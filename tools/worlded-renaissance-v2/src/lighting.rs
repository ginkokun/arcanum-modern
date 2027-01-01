//! Sector lights are 48-byte records before the tile list. Their RGB bytes
//! are stored in R, B, G order (WorldEd 1.0.7.4, 00479B50 and 00479670).
use super::{Map, Sector, SIDE};
use crate::assets::{mes, Assets};
use anyhow::{ensure, Context, Result};
use std::collections::BTreeMap;

const SIZE: usize = 48;

#[derive(Clone, Copy, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct Light {
    pub x: i32,
    pub y: i32,
    pub offset_x: i32,
    pub offset_y: i32,
    pub flags: u32,
    pub art: u32,
    pub color: u32,
}

impl Default for Light {
    fn default() -> Self {
        Self {
            x: 0,
            y: 0,
            offset_x: 0,
            offset_y: 0,
            flags: 0,
            art: 0x90000000,
            color: 0xffffff,
        }
    }
}

impl Light {
    pub fn tint(self, indoor: u32, outdoor: u32) -> u32 {
        if self.flags & 8 != 0 {
            indoor
        } else if self.flags & 16 != 0 {
            outdoor
        } else {
            self.color
        }
    }

    fn read(data: &[u8], sx: i32, sy: i32) -> Self {
        let word = |i: usize| u32::from_le_bytes(data[i..i + 4].try_into().unwrap());
        Self {
            x: sx * SIDE + (word(8) & 63) as i32,
            y: sy * SIDE + (word(12) & 63) as i32,
            offset_x: word(16) as i32,
            offset_y: word(20) as i32,
            flags: word(24),
            art: word(28),
            color: u32::from_be_bytes([0, data[32], data[34], data[33]]),
        }
    }

    fn write(self, data: &mut [u8]) {
        for (i, v) in [
            (8, self.x as u32),
            (12, self.y as u32),
            (16, self.offset_x as u32),
            (20, self.offset_y as u32),
            (24, self.flags),
            (28, self.art),
        ] {
            data[i..i + 4].copy_from_slice(&v.to_le_bytes());
        }
        let [_, r, g, b] = self.color.to_be_bytes();
        data[32..35].copy_from_slice(&[r, b, g]);
        data[36..40].copy_from_slice(&self.color.to_le_bytes());
        // The original clears the transient palette pointer on load.
        data[40..44].fill(0);
    }
}

impl Sector {
    fn light_records(
        &self,
        sx: i32,
        sy: i32,
    ) -> impl DoubleEndedIterator<Item = Light> + ExactSizeIterator + '_ {
        self.bytes[4..self.tiles]
            .chunks_exact(SIZE)
            .map(move |d| Light::read(d, sx, sy))
    }

    fn resize_lights(&mut self, delta: isize) {
        self.tiles = self.tiles.checked_add_signed(delta).unwrap();
        for pos in [&mut self.roofs, &mut self.script_at, &mut self.blocks]
            .into_iter()
            .flatten()
            .chain(self.scripts.values_mut())
        {
            *pos = pos.checked_add_signed(delta).unwrap();
        }
        // Object ranges are relative to the object table.
        self.put(0, ((self.tiles - 4) / SIZE) as u32);
    }

    fn insert_light(&mut self, light: Light) -> Result<()> {
        ensure!(light.art >> 28 == 9, "expected light art");
        let mut bytes = [0; SIZE];
        light.write(&mut bytes);
        self.bytes.splice(self.tiles..self.tiles, bytes);
        self.resize_lights(SIZE as isize);
        Ok(())
    }

    fn edit_light(&mut self, x: i32, y: i32, value: Option<Light>) -> Result<()> {
        self.edit_source(x, y, None, value)
    }
    fn edit_source(
        &mut self,
        x: i32,
        y: i32,
        source: Option<Light>,
        value: Option<Light>,
    ) -> Result<()> {
        let index = self
            .light_records(x / SIDE, y / SIDE)
            .rposition(|l| l.x == x && l.y == y && source.is_none_or(|s| s == l));
        let Some(index) = index else {
            ensure!(source.is_none(), "light changed during edit");
            if let Some(light) = value {
                return self.insert_light(Light { x, y, ..light });
            }
            return Ok(());
        };
        let start = 4 + index * SIZE;
        if let Some(light) = value {
            ensure!(light.art >> 28 == 9, "expected light art");
            let record = &mut self.bytes[start..start + SIZE];
            let updated = Light { x, y, ..light };
            if Light::read(record, x / SIDE, y / SIDE) != updated {
                updated.write(record);
                self.dirty = true;
            }
        } else {
            self.bytes.drain(start..start + SIZE);
            self.resize_lights(-(SIZE as isize));
        }
        Ok(())
    }
}

impl Map {
    pub fn light(&mut self, assets: &mut Assets, x: i32, y: i32) -> Option<Light> {
        if !self.inside(x, y) {
            return None;
        }
        self.sector(assets, x / SIDE, y / SIDE)
            .ok()?
            .light_records(x / SIDE, y / SIDE)
            .rfind(|l| l.x == x && l.y == y)
    }

    pub fn lights(&mut self, assets: &mut Assets, sx: i32, sy: i32) -> Vec<Light> {
        self.sector(assets, sx, sy)
            .map(|s| s.light_records(sx, sy).collect())
            .unwrap_or_default()
    }

    pub fn replace_light(
        &mut self,
        assets: &mut Assets,
        source: Light,
        value: Option<Light>,
    ) -> Result<()> {
        let (x, y) = (source.x, source.y);
        ensure!(self.inside(x, y), "outside map");
        self.sector(assets, x / SIDE, y / SIDE)?
            .edit_source(x, y, Some(source), value)
    }

    pub fn set_light(
        &mut self,
        assets: &mut Assets,
        x: i32,
        y: i32,
        value: Option<Light>,
    ) -> Result<()> {
        ensure!(self.inside(x, y), "outside map");
        self.sector(assets, x / SIDE, y / SIDE)?
            .edit_light(x, y, value)
    }

    pub fn add_light(&mut self, assets: &mut Assets, light: Light) -> Result<()> {
        ensure!(self.inside(light.x, light.y), "outside map");
        self.sector(assets, light.x / SIDE, light.y / SIDE)?
            .insert_light(light)
    }
}

/// 0047A7E0 resolves an index to a file in Rules. 0047AA70 stores the
/// outdoor triplet first in the MES text and uses signed integer steps.
pub fn scheme(assets: &mut Assets, id: i32, hour: i32) -> Result<(u32, u32)> {
    let id = if id == 0 { 1 } else { id };
    let table = assets.table("rules/lighting schemes.mes")?;
    let name = table.get(&id).context("unknown lighting scheme")?.trim();
    let path = format!("rules/{name}.mes");
    hour_colors(&mes(&assets.read(&path)?), hour)
}

/// map_load_extension reads a per-map default from mapinfo.txt. A nonzero
/// sector override takes precedence.
pub fn map_scheme(assets: &mut Assets, name: &str, id: i32, hour: i32) -> Result<(u32, u32)> {
    let id = if id == 0 {
        map_default(assets, name)?
    } else {
        id
    };
    scheme(assets, id, hour)
}

pub fn map_default(assets: &mut Assets, name: &str) -> Result<i32> {
    let path = format!("maps/{name}/mapinfo.txt");
    Ok(if assets.contains(&path) {
        default_scheme(&assets.read(&path)?)
    } else {
        1
    })
}

fn default_scheme(data: &[u8]) -> i32 {
    String::from_utf8_lossy(data)
        .lines()
        .rev()
        .find_map(|line| {
            let (key, value) = line.split_once(':')?;
            if !key.trim().eq_ignore_ascii_case("LightScheme") {
                return None;
            }
            value.trim().parse::<i32>().ok().filter(|n| *n > 0)
        })
        .unwrap_or(1)
}

fn hour_colors(table: &BTreeMap<i32, String>, hour: i32) -> Result<(u32, u32)> {
    ensure!((0..24).contains(&hour), "invalid hour");
    let mut previous = [0; 6];
    let mut from = 0;
    let mut colors = [[0; 6]; 24];
    for (&index, line) in table.range(0..24) {
        if line.trim().is_empty() {
            continue;
        }
        let mut fields = line.split(',');
        let mut current = [0; 6];
        for c in &mut current {
            *c = i32::from(
                fields
                    .next()
                    .context("missing lighting component")?
                    .trim()
                    .parse::<u8>()?,
            );
        }
        colors[index as usize] = current;
        if index > from + 1 {
            let step: [i32; 6] =
                std::array::from_fn(|i| (current[i] - previous[i]) / (index - from));
            for h in from..index {
                colors[h as usize] = previous;
                for i in 0..6 {
                    previous[i] += step[i];
                }
            }
        } else {
            previous = current;
        }
        from = index;
    }
    let [r, g, b, ri, gi, bi] = colors[hour as usize].map(|v| v as u8);
    Ok((
        u32::from_be_bytes([0, ri, gi, bi]),
        u32::from_be_bytes([0, r, g, b]),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::map::{MapInfo, Prototypes, TILES};
    use std::path::Path;

    #[test]
    fn map_default_is_read_independently_of_the_audio_scheme() {
        assert_eq!(
            default_scheme(b"lightscheme: 2\r\nSoundScheme:25,35\r\n"),
            2
        );
        assert_eq!(default_scheme(b"LightScheme:0"), 1);
    }

    #[test]
    fn serialized_light_layout_and_color() {
        let value = Light {
            x: 128,
            y: 93,
            offset_x: -33,
            offset_y: 5,
            art: 0x90700000,
            color: 0xdcba50,
            flags: 2,
        };
        let mut bytes = [0; 48];
        value.write(&mut bytes);
        assert_eq!(&bytes[32..35], &[0xdc, 0x50, 0xba]);
        assert_eq!(&bytes[36..40], &[0x50, 0xba, 0xdc, 0]);
        assert_eq!(Light::read(&bytes, 2, 1), value);
        assert_eq!(
            Light::read(&bytes, 3, 2),
            Light {
                x: 192,
                y: 157,
                ..value
            }
        );
    }

    #[test]
    fn resizing_the_light_list_preserves_sector_offsets() -> Result<()> {
        let mut assets = Assets::open(Path::new("unused-worlded-fixture"), "")?;
        let mut bytes = Sector::blank();
        let roof_at = 4 + TILES * 4;
        bytes.splice(roof_at..roof_at + 4, [0; 1028]);
        let mut sector = Sector::decode(bytes, 1, 1, &mut assets, &mut Prototypes::default())?;
        sector.change_script(65, Some(12))?;
        let initial = sector.bytes.clone();
        let offsets = (
            sector.tiles,
            sector.roofs,
            sector.script_at,
            sector.blocks,
            sector.scripts.clone(),
        );
        let lamp = Light {
            x: 65,
            y: 65,
            ..Light::default()
        };
        sector.insert_light(lamp)?;
        sector.insert_light(Light { flags: 8, ..lamp })?;
        assert_eq!(sector.value(0), 2);
        assert_eq!(sector.scripts[&65], offsets.4[&65] + 96);
        assert_eq!(sector.roofs.unwrap(), offsets.1.unwrap() + 96);
        assert_eq!(sector.blocks.unwrap(), offsets.3.unwrap() + 96);
        let mut sector =
            Sector::decode(sector.bytes, 1, 1, &mut assets, &mut Prototypes::default())?;
        assert!(sector
            .edit_light(65, 65, Some(Light { art: 0, ..lamp }))
            .is_err());
        assert!(!sector.dirty);
        let changed = Light {
            flags: 2,
            offset_x: -6,
            ..lamp
        };
        sector.edit_light(65, 65, Some(changed))?;
        assert_eq!(
            sector.light_records(1, 1).collect::<Vec<_>>(),
            [lamp, changed]
        );
        sector.edit_source(65, 65, Some(lamp), None)?;
        assert_eq!(sector.light_records(1, 1).collect::<Vec<_>>(), [changed]);
        sector.edit_light(65, 65, None)?;
        assert_eq!(sector.bytes, initial);
        assert_eq!(
            (
                sector.tiles,
                sector.roofs,
                sector.script_at,
                sector.blocks,
                sector.scripts
            ),
            offsets
        );
        let mut map = Map::new(
            MapInfo {
                id: 0,
                x: 1,
                y: 1,
                name: "sample".into(),
            },
            64,
            64,
            0,
        )?;
        assert!(map.add_light(&mut assets, lamp).is_err());
        assert!(map.set_light(&mut assets, -1, 0, None).is_err());
        Ok(())
    }

    #[test]
    fn schemes_truncate_each_signed_step_before_advancing() -> Result<()> {
        let table = mes(b"{0}{9,0,20,50,100,255}{1}{}{2}{}{3}{0,11,0,255,90,255}");
        assert_eq!(hour_colors(&table, 1)?, (0x7661ff, 0x06030e));
        assert_eq!(hour_colors(&table, 2)?, (0xba5eff, 0x030608));
        assert_eq!(hour_colors(&table, 3)?, (0xff5aff, 0x000b00));
        assert!(hour_colors(&table, 24).is_err());
        assert!(hour_colors(&mes(b"{0}{255,1,4}"), 0).is_err());
        Ok(())
    }
}
