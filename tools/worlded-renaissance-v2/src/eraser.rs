//! FacWalk placement preview and inverse lookup (00490F50, 00491110).
use super::*;

#[derive(Clone, Debug)]
pub struct Facade {
    width: i32,
    height: i32,
    cells: Vec<u32>,
}
impl Facade {
    pub fn load(a: &mut Assets, art: u32) -> Result<Self> {
        let (width, height, cells) = building::facade_grid(a, art)?;
        Ok(Self {
            width,
            height,
            cells,
        })
    }
    pub fn tile(&self, center: (i32, i32), x: i32, y: i32) -> Option<u32> {
        let u = x - center.0 + self.width / 2;
        let v = y - center.1 + self.height / 2;
        if !(0..self.width).contains(&u) || !(0..self.height).contains(&v) {
            return None;
        }
        let art = self.cells[(v * self.width + u) as usize];
        (art != u32::MAX).then_some(art)
    }
}

impl Map {
    pub fn erase_facade(
        &mut self,
        a: &mut Assets,
        ground: &mut ground::Ground,
        x: i32,
        y: i32,
    ) -> Result<bool> {
        let Some(tile) = self.tile(a, x, y).filter(|t| t >> 28 == 11) else {
            return Ok(false);
        };
        let f = Facade::load(a, tile)?;
        let frame = f
            .cells
            .iter()
            .position(|&id| id == tile)
            .context("unknown facade frame")? as i32;
        let left = x - frame % f.width;
        let top = y - frame / f.width;
        let mut edits = Vec::new();
        for (index, id) in f.cells.into_iter().enumerate() {
            if id == u32::MAX {
                continue;
            }
            let (u, v) = (left + index as i32 % f.width, top + index as i32 / f.width);
            if self.inside(u, v) {
                self.sector(a, u >> 6, v >> 6)?;
                edits.push((u, v, ground.facade_floor(a, tile)?));
            }
        }
        for (u, v, id) in edits {
            self.set_tile(a, u, v, id)?;
        }
        Ok(true)
    }

    pub fn erase_structure(&mut self, a: &mut Assets, object: Object, ctrl: bool) -> Result<()> {
        building::erase_wall(self, a, object, ctrl)
    }
    pub fn erase_roof(&mut self, a: &mut Assets, x: i32, y: i32) -> Result<()> {
        let s = self.sector(a, x >> 6, y >> 6)?;
        building::set_roof(s, x, y, u32::MAX);
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_facade_eraser() -> Result<()> {
        let root = PathBuf::from(std::env::var("WORLDED_GAME")?);
        let module = std::env::var("WORLDED_MODULE").unwrap_or_else(|_| "Arcanum".into());
        let mut a = Assets::open(&root, &module)?;
        let mut map = Map::new(
            MapInfo {
                id: 0,
                name: "facade".into(),
                x: 64,
                y: 64,
            },
            128,
            128,
            0,
        )?;
        let mut g = ground::Ground::load(&mut a);
        let arts = crate::palette::art_choices(&mut a, 12);
        let mut count = 0;
        for (art, _) in arts.into_iter().take(12) {
            let f = Facade::load(&mut a, art)?;
            building::apply(&mut map, &mut a, 12, art, (64, 64), (64, 64), false)?;
            let mut cells = Vec::new();
            for y in 0..128 {
                for x in 0..128 {
                    if let Some(frame) = f.tile((64, 64), x, y) {
                        assert_eq!(map.tile(&mut a, x, y), Some(frame));
                        cells.push((x, y));
                    }
                }
            }
            let &(x, y) = cells.last().context("missing preview")?;
            assert!(map.erase_facade(&mut a, &mut g, x, y)?);
            for (x, y) in cells {
                let tile = map.tile(&mut a, x, y).unwrap();
                assert_eq!(tile >> 28, 0);
                a.tile(tile)?;
            }
            count += 1;
        }
        assert_eq!(count, 12);
        Ok(())
    }
}
