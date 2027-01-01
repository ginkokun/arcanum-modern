//! Scenery strokes are planned in tile space so the preview, redo and
//! headless sessions agree independently of input sampling rate.
use super::*;
use map::{instances::Instance, Placement};
use std::collections::{BTreeMap, HashSet};

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, Deserialize, JsonSchema)]
#[serde(default, deny_unknown_fields)]
pub struct Scatter {
    /// Brush radius, in tiles (0..16).
    pub radius: u8,
    /// Probability percentage per tile before applying spacing (1..100).
    pub density: u8,
    /// Minimum Euclidean separation from other scenery, measured in tiles (1..16).
    pub spacing: u8,
    pub rotate: bool,
    pub seed: u32,
}
impl Default for Scatter {
    fn default() -> Self {
        Self {
            radius: 3,
            density: 30,
            spacing: 2,
            rotate: false,
            seed: 1,
        }
    }
}
fn sample((x, y): Tile, seed: u32) -> u64 {
    // SplitMix64 finalizer. A tile has one stable value throughout a stroke.
    let mut v = ((x as u64) << 32 | y as u64)
        .wrapping_add((u64::from(seed) + 1).wrapping_mul(0x9e3779b97f4a7c15));
    v = (v ^ (v >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
    v = (v ^ (v >> 27)).wrapping_mul(0x94d049bb133111eb);
    v ^ (v >> 31)
}
type Occupied = HashSet<Tile>;
impl Scatter {
    fn footprint(&self, m: &mut Map, a: &mut Assets, path: &[Tile]) -> Result<Vec<Tile>> {
        ensure!(
            (1..=512).contains(&path.len()),
            "Provide 1 to 512 stroke points"
        );
        ensure!(
            self.radius <= 16
                && (1..=100).contains(&self.density)
                && (1..=16).contains(&self.spacing),
            "Invalid brush size, density or spacing"
        );
        let mut tiles = Occupied::new();
        let mut prev = path[0];
        let mut length = 0;
        for &at in path {
            check(m, at)?;
            length += (at.0 - prev.0).abs().max((at.1 - prev.1).abs());
            ensure!(length <= 2048, "Stroke exceeds 2048 tiles");
            tiles.extend(paint::cells(
                m,
                a,
                prev,
                Shape::Line,
                Some(at),
                vec![],
                self.radius.into(),
            )?);
            ensure!(tiles.len() <= 16384, "Stroke exceeds 16384 tiles");
            prev = at;
        }
        let mut cells: Vec<_> = tiles
            .into_iter()
            .filter(|&t| sample(t, self.seed) % 100 < u64::from(self.density))
            .collect();
        cells.sort_unstable_by_key(|&t| (sample(t, self.seed), t));
        Ok(cells)
    }
    pub(crate) fn plan(
        &self,
        m: &mut Map,
        a: &mut Assets,
        path: &[Tile],
        ids: &[u32],
        protos: &[Proto],
    ) -> Result<Vec<Object>> {
        ensure!(
            !ids.is_empty() && ids.len() <= 256,
            "Select 1 to 256 scenery prototypes"
        );
        let mut brushes = BTreeMap::new();
        for &id in ids {
            let p = protos
                .iter()
                .find(|p| p.id == id && p.kind == 3)
                .context("Expected a scenery prototype")?;
            let Placement::Object(obj, _) = m.prototype_brush(a, p, None, 1)? else {
                bail!("Invalid scenery")
            };
            brushes.insert(id, obj);
        }
        let brushes: Vec<_> = brushes.into_values().collect();
        let cells = self.footprint(m, a, path)?;
        let mut seen = Occupied::new();
        let mut blocked = Occupied::new();
        let mut scenery = Occupied::new();
        let mut result = vec![];
        let r = i32::from(self.spacing);
        for at @ (x, y) in cells {
            for sy in ((y - r).max(0) >> 6)..=((y + r).min(m.height - 1) >> 6) {
                for sx in ((x - r).max(0) >> 6)..=((x + r).min(m.width - 1) >> 6) {
                    if seen.insert((sx, sy)) {
                        for o in m.checked_objects(a, sx, sy)? {
                            blocked.insert((o.x, o.y));
                            if o.kind == 3 {
                                scenery.insert((o.x, o.y));
                            }
                        }
                    }
                }
            }
            if blocked.contains(&at)
                || m.blocked(a, x, y)
                || m.has_jump(x, y)
                || m.has_script(a, x, y)
            {
                continue;
            }
            if (-r + 1..r).any(|dy| {
                (-r + 1..r)
                    .any(|dx| dx * dx + dy * dy < r * r && scenery.contains(&(x + dx, y + dy)))
            }) {
                continue;
            }
            let n = sample(at, self.seed);
            let mut item = brushes[((n >> 16) % brushes.len() as u64) as usize];
            item.x = x;
            item.y = y;
            item.offset_x = 0;
            item.offset_y = 0;
            if self.rotate {
                for _ in 0..(n >> 8) & 7 {
                    item.art = Instance::rotated_art(item);
                }
            }
            scenery.insert(at);
            ensure!(
                result.len() < 2048,
                "More than 2048 scenery objects in this stroke"
            );
            result.push(item);
        }
        Ok(result)
    }
    pub(crate) fn apply(m: &mut Map, a: &mut Assets, items: Vec<Object>) -> Result<()> {
        for obj in items {
            m.commit_brush(a, Placement::Object(obj, None))?;
        }
        Ok(())
    }
}
