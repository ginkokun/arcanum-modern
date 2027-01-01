//! WorldEd tile brush. A tile describes four corners shared with its eight
//! neighbours. The sector terrain editor uses a separate, coarser grid.
use super::*;
use crate::{
    assets::{tile_indices, tile_path},
    palette,
};
type Point = (i32, i32);
const NAMES: &str = "art/tile/tilename.mes";
// 0041E6E0 in direction order, and the eight words at 0057BCC0.
pub(super) const AROUND: [(i32, i32, u32); 8] = [
    (-1, -1, 1),
    (-1, 0, 3),
    (-1, 1, 2),
    (0, 1, 6),
    (1, 1, 4),
    (1, 0, 12),
    (1, -1, 8),
    (0, -1, 9),
];
// 0051C500 / 0051C540. A mirrored sprite can represent a different mask
// even though it uses the same file. Decode before merging any corners.
const RAW: [u32; 16] = [0, 1, 8, 3, 4, 5, 6, 7, 8, 3, 10, 11, 6, 7, 14, 15];
const MIRROR: [u32; 16] = [0, 1, 2, 9, 4, 5, 12, 13, 2, 9, 10, 11, 12, 13, 14, 15];
pub(super) fn corners(id: u32) -> u32 {
    let raw = id >> 12 & 15;
    if id & 1 == 0 {
        raw
    } else {
        MIRROR[raw as usize]
    }
}

// Keys are the numbers from tilename.mes, not the three-letter labels.
// 00458240 sorts flippable materials first, then by their six-bit number.
fn compose(mut first: i32, mut second: i32, mut mask: u32, palette: u32) -> u32 {
    if first == second || mask == 15 {
        second = first;
        mask = 0;
    } else if mask == 0 {
        first = second;
    } else if first > second {
        std::mem::swap(&mut first, &mut second);
        mask = 15 - mask;
    }
    let a = first as u32;
    let b = second as u32;
    let fa = a % 200 < 100;
    let fb = b % 200 < 100;
    let raw = if fa && fb { RAW[mask as usize] } else { mask };
    (a % 100) << 22
        | (b % 100) << 16
        | raw << 12
        | u32::from(a < 200) << 8
        | u32::from(fa) << 7
        | u32::from(fb) << 6
        | (palette & 0x30)
        | u32::from(raw != mask)
}

// The three other tiles at each vertex must agree. Leave conflicts,
// intentional hard edges, unknown art and missing neighbours alone.
pub(crate) fn repair(m: &mut Map, a: &mut Assets, (x, y): Point) -> Option<(u32, u32)> {
    if !m.inside(x, y) {
        return None;
    }
    let old = m.tile(a, x, y)?;
    let (left, right) = tile_indices(old);
    if left == right || old >> 28 != 0 || old & 0x100 == 0 {
        return None;
    }
    let mut mask = corners(old);
    for (bit, dx, dy, horizontal, vertical, diagonal) in [
        (1, 1, 1, 8, 2, 4),
        (2, 1, -1, 4, 1, 8),
        (4, -1, -1, 2, 8, 1),
        (8, -1, 1, 1, 4, 2),
    ] {
        let mut sample = |x, y, b: u32| {
            if !m.inside(x, y) {
                return None;
            }
            let art = m.tile(a, x, y)?;
            if art >> 28 != 0 || art & 0x100 == 0 {
                return None;
            }
            let (l, r) = tile_indices(art);
            Some(if corners(art) & b != 0 { l } else { r })
        };
        let Some(material) = sample(x + dx, y, horizontal) else {
            continue;
        };
        if sample(x, y + dy, vertical) != Some(material)
            || sample(x + dx, y + dy, diagonal) != Some(material)
        {
            continue;
        }
        if material == left {
            mask |= bit;
        } else if material == right {
            mask &= !bit;
        }
    }
    if mask == corners(old) {
        return None;
    }
    let base = compose(left, right, mask, old);
    let names = a.table(NAMES).ok()?;
    let choices = std::iter::once(old >> 9 & 7)
        .chain(0..8)
        .filter_map(|n| {
            let art = base | n << 9;
            Some((art, tile_path(names, art).ok()?))
        })
        .collect::<Vec<_>>();
    choices
        .into_iter()
        .find(|(_, path)| a.contains(path))
        .map(|(art, _)| (old, art))
}

#[derive(Debug, Default, Clone)]
pub(crate) struct Plan {
    pub tiles: HashMap<Point, u32>,
    seed: u32,
}
impl Plan {
    pub fn apply(self, m: &mut Map, a: &mut Assets, g: &mut Ground) -> Result<usize> {
        let count = self.tiles.len();
        for ((x, y), art) in self.tiles {
            m.set_tile(a, x, y, art)?;
        }
        g.seed = self.seed;
        Ok(count)
    }
}
impl crate::document::Document {
    pub(crate) fn repair_ground(&mut self, p: Point, expected: (u32, u32)) -> Result<()> {
        self.edit_map("Repair terrain transition", |m, a, _| {
            ensure!(
                repair(m, a, p) == Some(expected),
                "Terrain changed. Check this edge again."
            );
            m.set_tile(a, p.0, p.1, expected.1)
        })
    }
}

pub struct Ground {
    pub choices: Vec<(u32, String)>,
    pub selected: usize,
    // The first step on the original depth-first route from one material
    // to another. Example: deep water -> shallow water -> ... -> dirt.
    next: HashMap<(i32, i32), i32>,
    variants: HashMap<u32, Vec<u32>>,
    seed: u32,
}

impl Ground {
    pub fn load(a: &mut Assets) -> Self {
        let mut choices = Vec::new();
        let mut names = HashMap::new();
        let mut links = BTreeMap::<i32, Vec<i32>>::new();
        for (index, label) in palette::tile_types(a) {
            let id = compose(index as i32, index as i32, 0, 0);
            if index < 200 {
                links.entry(index as i32).or_default();
                names.insert(label.to_ascii_lowercase(), index as i32);
            }
            if a.contains(&format!("art/tile/{label}bse0a.art")) {
                choices.push((id, label));
            }
        }
        if let Ok(table) = a.table(NAMES) {
            for value in table
                .range(400..)
                .map(|(_, v)| v.trim().to_ascii_lowercase())
            {
                if !value.is_ascii() || value.len() != 6 {
                    continue;
                }
                let (Some(&x), Some(&y)) = (names.get(&value[..3]), names.get(&value[3..])) else {
                    continue;
                };
                links.get_mut(&x).unwrap().push(y);
                links.get_mut(&y).unwrap().push(x);
            }
        }
        for ns in links.values_mut() {
            ns.sort_unstable();
            ns.dedup();
        }
        let mut next = HashMap::new();
        for &src in links.keys() {
            let mut visit = vec![(src, src)];
            let mut seen = HashSet::new();
            while let Some((at, first)) = visit.pop() {
                if !seen.insert(at) {
                    continue;
                }
                next.insert((src, at), first);
                for &n in links[&at].iter().rev() {
                    visit.push((n, if at == src { n } else { first }));
                }
            }
        }
        let mut seed = [0; 4];
        let _ = getrandom::getrandom(&mut seed);
        Self {
            choices,
            next,
            selected: 0,
            variants: HashMap::new(),
            seed: u32::from_le_bytes(seed),
        }
    }
    // 004875E0 / 00487630. A fixed choice consumes no random value.
    pub(super) fn choose(&mut self, count: usize) -> usize {
        Self::roll(&mut self.seed, count)
    }

    fn roll(seed: &mut u32, count: usize) -> usize {
        if count <= 1 {
            return 0;
        }
        *seed = seed.wrapping_mul(0x19660d).wrapping_add(0x3c6ef35f);
        ((*seed >> 8) & 0x7fff) as usize % count
    }
    pub(super) fn facade_floor(&mut self, a: &mut Assets, art: u32) -> Result<u32> {
        let kind = ((art >> 11) & 63) as i32
            + if art & (1 << 25) == 0 { 200 } else { 0 }
            + if art & (1 << 26) == 0 { 100 } else { 0 };
        self.varied(a, compose(kind, kind, 15, 0))
    }
    fn varied(&mut self, a: &mut Assets, base: u32) -> Result<u32> {
        // Rebuild the editor's variant cache from the active module. Some
        // installations override individual ART files without updating DAT.
        let key = base & !0x31;
        let variants = match self.variants.entry(key) {
            std::collections::hash_map::Entry::Occupied(e) => e.into_mut(),
            std::collections::hash_map::Entry::Vacant(e) => {
                let mut available = Vec::new();
                for n in 0..8 {
                    let path = tile_path(a.table(NAMES)?, key | n << 9)?;
                    if a.contains(&path) {
                        available.push(n)
                    }
                }
                ensure!(
                    !available.is_empty(),
                    "Missing ground art {}",
                    tile_path(a.table(NAMES)?, key)?
                );
                e.insert(available)
            }
        };
        let mut art = base | variants[Self::roll(&mut self.seed, variants.len())] << 9;
        if base & 0xc0 == 0xc0 && (base >> 22 & 63) != (base >> 16 & 63) {
            let mask = corners(base) as usize;
            if Self::roll(&mut self.seed, 2) != 0 && RAW[mask] == MIRROR[mask] {
                art |= 1;
            }
        }
        Ok(art)
    }

    pub fn fill(
        &mut self,
        m: &mut Map,
        a: &mut Assets,
        x: i32,
        y: i32,
        index: usize,
    ) -> Result<()> {
        let base = self.choices.get(index).context("Unknown ground")?.0;
        m.fill_sector(a, x, y, |a| self.varied(a, base))
    }

    pub fn paint(
        &mut self,
        m: &mut Map,
        a: &mut Assets,
        point: Point,
        single: bool,
    ) -> Result<usize> {
        let id = self.choices.get(self.selected).context("Unknown ground")?.0;
        self.paint_id(m, a, point, id, single)
    }
    pub(crate) fn paint_id(
        &mut self,
        m: &mut Map,
        a: &mut Assets,
        point: Point,
        id: u32,
        single: bool,
    ) -> Result<usize> {
        self.plan(m, a, [(point, id)], single)?.apply(m, a, self)
    }
    pub(crate) fn plan(
        &mut self,
        m: &mut Map,
        a: &mut Assets,
        brush: impl IntoIterator<Item = (Point, u32)>,
        single: bool,
    ) -> Result<Plan> {
        let mut tiles = HashMap::new();
        let initial = self.seed;
        let result = brush
            .into_iter()
            .try_for_each(|(point, id)| self.extend(m, a, point, id, single, &mut tiles));
        let seed = std::mem::replace(&mut self.seed, initial);
        result?;
        Ok(Plan { tiles, seed })
    }
    fn extend(
        &mut self,
        m: &mut Map,
        a: &mut Assets,
        point: Point,
        id: u32,
        single: bool,
        changes: &mut HashMap<Point, u32>,
    ) -> Result<()> {
        ensure!(m.inside(point.0, point.1), "outside map");
        // 00458700 (Ctrl) writes only the central tile. Floors never grow
        // a transition border, and neighbouring facades remain intact.
        let mut jobs = vec![(point, id, false)];
        let mut operations = 0;
        // Use an explicit stack instead of the recursive calls of 00457FA0.
        // Perform the complete pass in memory before changing any sector.
        while let Some(((x, y), brush, resolve)) = jobs.pop() {
            operations += 1;
            ensure!(
                operations <= 131072,
                "Non-converging ground transition at {x},{y}"
            );
            let mut first = tile_indices(brush).0;
            let mut palette = brush & 0x30;
            if resolve {
                let target = tile_indices(
                    changes
                        .get(&(x, y))
                        .copied()
                        .or_else(|| m.tile(a, x, y))
                        .context("missing ground")?,
                )
                .0;
                let Some(&via) = self.next.get(&(first, target)) else {
                    continue;
                };
                first = via;
                palette = 0;
            }
            let center = compose(first, first, 15, palette);
            changes.insert((x, y), self.varied(a, center)?);
            if single || first >= 200 {
                continue;
            }
            let mut deferred = Vec::new();
            for (dx, dy, bits) in AROUND {
                let p = (x + dx, y + dy);
                if !m.inside(p.0, p.1) {
                    continue;
                }
                let old = changes
                    .get(&p)
                    .copied()
                    .or_else(|| m.tile(a, p.0, p.1))
                    .context("unreadable adjacent sector")?;
                if old >> 28 != 0 || old & 0x100 == 0 {
                    continue;
                }
                let (left, right) = tile_indices(old);
                let (other, mask) = if first == left {
                    (right, corners(old) | bits)
                } else if first == right {
                    (left, (15 - corners(old)) | bits)
                } else if left == right && self.next.get(&(left, first)) == Some(&first) {
                    (left, bits)
                } else {
                    // A tile has room for only two materials. Replace the
                    // conflicting neighbour with the next connecting material,
                    // build its edges, then revisit the original centre.
                    if self.next.contains_key(&(first, left)) {
                        deferred.push(p);
                    }
                    continue;
                };
                let edge = compose(first, other, mask, palette);
                changes.insert(p, self.varied(a, edge)?);
            }
            if !deferred.is_empty() {
                jobs.push(((x, y), center, false));
                jobs.extend(deferred.into_iter().rev().map(|p| (p, center, true)));
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn shoreline_matches_worlded_across_four_sectors() -> Result<()> {
        use sha2::{Digest, Sha256};
        // Synthetic material table with the grass-to-deep-water route.
        let root = tempfile::tempdir()?;
        let tiles = root.path().join("data/art/tile");
        fs::create_dir_all(&tiles)?;
        fs::create_dir_all(root.path().join("data/terrain"))?;
        fs::write(root.path().join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        let mut table = String::new();
        for n in 0..=12 {
            table.push_str(&format!("{{{n}}}{{t{n:02}}}\n"));
            fs::write(tiles.join(format!("t{n:02}bse0a.art")), [])?;
        }
        for (i, (x, y)) in [(0, 1), (0, 8), (8, 9), (9, 10), (10, 11), (11, 12)]
            .into_iter()
            .enumerate()
        {
            table.push_str(&format!("{{{}}}{{t{x:02}t{y:02}}}\n", 400 + i));
            for shape in "123456789abcde".chars() {
                fs::write(tiles.join(format!("t{x:02}t{y:02}{shape}a.art")), [])?;
            }
        }
        fs::write(tiles.join("tilename.mes"), table)?;
        let mut a = Assets::open(root.path(), "demo")?;
        let mut g = Ground::load(&mut a);
        let mut m = Map::new(
            MapInfo {
                id: 1,
                name: "paint".into(),
                x: 64,
                y: 64,
            },
            128,
            128,
            0,
        )?;
        for (x, y) in [(0, 0), (0, 64), (64, 0), (64, 64)] {
            g.fill(&mut m, &mut a, x, y, 1)?;
        }
        // A bad SE corner is visible only across sector borders. The
        // repair must be deterministic and must not consume a brush roll.
        let original = m.tile(&mut a, 63, 63).unwrap();
        let wrong = compose(0, 1, 1, 0);
        let seed = g.seed;
        m.set_tile(&mut a, 63, 63, wrong)?;
        let report = m.validate(&mut a, &[], true, false)?;
        let seams: Vec<_> = report
            .issues
            .iter()
            .filter(|i| i.code == "ground_transition")
            .collect();
        assert_eq!(seams.len(), 1);
        assert!(seams[0].message.starts_with("2 "));
        assert_eq!(seams[0].tile, Some((63, 63)));
        assert_eq!(seams[0].repair, Some((wrong, original)));
        assert_eq!(m.tile(&mut a, 63, 63), Some(wrong));
        assert_eq!(seed, g.seed);
        // Conflicting corners cannot be resolved by a majority vote.
        let diagonal = m.tile(&mut a, 64, 64).unwrap();
        m.set_tile(&mut a, 64, 64, compose(0, 0, 0, 0))?;
        assert_eq!(repair(&mut m, &mut a, (63, 63)), None);
        m.set_tile(&mut a, 64, 64, diagonal)?;
        for mask in 1..15 {
            let id = compose(0, 1, mask, 0x20);
            m.set_tile(&mut a, 63, 63, id)?;
            assert_eq!(
                repair(&mut m, &mut a, (63, 63)),
                Some((id, original | 0x20))
            );
        }
        m.set_tile(&mut a, 63, 63, original)?;
        assert_eq!(repair(&mut m, &mut a, (63, 63)), None);
        // WorldEd 1.0.7.4, top-down. Each digest covers 19x19 triples
        // (first material, second material, decoded corner mask), row first.
        for (brush, stroke, expected) in [
            (
                12,
                &[(64, 64)][..],
                "a5ca030583e02a9585a4ae8a40614d6d17325acdf14ddd3be1ab53ef10856886",
            ),
            (
                12,
                &[(64, 65), (65, 65)][..],
                "0cac90db737fb4f5b2dab072478056dd553d1010ae0be2674f415ef01624065a",
            ),
            (
                1,
                &[(64, 64)][..],
                "001f64788927fd656061f319be7eb9e0a2c71ba758d5e81dd5d1e223a24854fe",
            ),
            (
                12,
                &[(64, 63), (63, 64)][..],
                "99b8eba45ec08dd8aa980e0b9ff2182ead9d5e25794c0ad522889353437b0cff",
            ),
        ] {
            g.selected = brush;
            for &point in stroke {
                let seed = g.seed;
                let id = g.choices[brush].0;
                let old = m.tile(&mut a, point.0, point.1);
                let preview = g.plan(&mut m, &mut a, [(point, id)], false)?;
                assert_eq!(seed, g.seed);
                assert_eq!(old, m.tile(&mut a, point.0, point.1));
                g.paint(&mut m, &mut a, point, false)?;
                for ((x, y), art) in preview.tiles {
                    assert_eq!(Some(art), m.tile(&mut a, x, y));
                }
            }
            let mut digest = Sha256::new();
            for y in 55..=73 {
                for x in 55..=73 {
                    let art = m.tile(&mut a, x, y).unwrap();
                    let (l, r) = tile_indices(art);
                    digest.update([l as u8, r as u8, corners(art) as u8]);
                }
            }
            assert_eq!(format!("{:x}", digest.finalize()), expected, "{stroke:?}");
        }
        Ok(())
    }

    #[test]
    fn random_variants_follow_worlded_sequence() {
        let mut seed = 17;
        assert_eq!(
            [3, 3, 1, 7, 3, 8].map(|n| Ground::roll(&mut seed, n)),
            [0, 1, 0, 0, 1, 3]
        );
        assert_eq!(seed, 3066622768);
    }

    #[test]
    fn edges_round_trip_in_both_directions() {
        for (x, y) in [(0, 1), (3, 105), (100, 101)] {
            for bits in 1..15 {
                let id = compose(x, y, bits, 0x20);
                assert_eq!(id, compose(y, x, 15 - bits, 0x20));
                assert_eq!(tile_indices(id), (x, y));
                assert_eq!(corners(id), bits);
                assert_eq!(id & 0x30, 0x20);
            }
            assert_eq!(compose(x, y, 15, 0), compose(x, x, 0, 0));
            assert_eq!(compose(x, y, 0, 0), compose(y, y, 0, 0));
        }
        assert_eq!(corners(0x16fc1), 12);
    }

    #[test]
    fn missing_edge_keeps_the_stroke_atomic_and_ctrl_bypasses_it() -> Result<()> {
        let root = std::env::temp_dir().join(format!("worlded-brush-{}", std::process::id()));
        fs::create_dir(&root)?;
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        let tiles = root.join("data/art/tile");
        fs::create_dir_all(&tiles)?;
        fs::write(
            tiles.join("tilename.mes"),
            b"{0}{aaa}\n{1}{bbb}\n{400}{aaabbb}\n",
        )?;
        for name in ["aaabse0a", "bbbbse0a", "aaabbb6a"] {
            fs::write(tiles.join(format!("{name}.art")), [])?;
        }
        let mut a = Assets::open(&root, "demo")?;
        let mut g = Ground::load(&mut a);
        assert_eq!(g.choices.len(), 2);
        let info = MapInfo {
            id: 1,
            name: "paint".into(),
            x: 32,
            y: 32,
        };
        let mut m = Map::new(info, 64, 64, 0)?;
        g.fill(&mut m, &mut a, 0, 0, 1)?;
        let before = m.tile(&mut a, 32, 32);
        assert!(g.paint(&mut m, &mut a, (32, 32), false).is_err());
        assert_eq!(m.tile(&mut a, 32, 32), before);
        for (dx, dy, _) in AROUND {
            assert_eq!(m.tile(&mut a, 32 + dx, 32 + dy), before);
        }
        for x in 32..36 {
            assert_eq!(g.paint(&mut m, &mut a, (x, 32), true)?, 1);
            assert_eq!(m.tile(&mut a, x, 32), Some(g.choices[0].0));
            assert_eq!(m.tile(&mut a, x, 31), before);
        }
        fs::remove_dir_all(root)?;
        Ok(())
    }

    #[test]
    #[ignore = "requires installed game"]
    fn installed_ground() -> Result<()> {
        use std::env;
        let path = PathBuf::from(env::var_os("WORLDED_GAME").unwrap());
        let module = env::var("WORLDED_MODULE").unwrap_or_else(|_| "Arcanum".into());
        let mut a = Assets::open(&path, &module)?;
        let mut g = Ground::load(&mut a);
        g.seed = 17;
        assert_eq!(g.choices.len(), 52);
        assert_eq!(g.choices[0].0, 0x1c0);
        for (art, _) in &g.choices {
            a.tile(*art)?;
        }
        let direct: Vec<_> = g
            .next
            .iter()
            .filter_map(|(&(x, y), &n)| (x < y && n == y).then_some((x, y)))
            .collect();
        assert_eq!(direct.len(), 36);
        for (x, y) in direct {
            for bits in 1..15 {
                let base = compose(x, y, bits, 0);
                let art = g.varied(&mut a, base)?;
                assert_eq!(corners(art), bits);
                a.tile(art)?;
            }
        }
        let info = MapInfo {
            id: 1,
            name: "paint".into(),
            x: 64,
            y: 64,
        };
        let mut m = Map::new(info.clone(), 128, 128, 0)?;
        for (x, y) in [(0, 0), (0, 64), (64, 0), (64, 64)] {
            g.fill(&mut m, &mut a, x, y, 1)?;
        }
        assert!(
            (0..64)
                .map(|x| m.tile(&mut a, x, 0))
                .collect::<HashSet<_>>()
                .len()
                > 1
        );
        assert_eq!(g.paint(&mut m, &mut a, (64, 64), false)?, 9);
        for (dx, dy, bits) in AROUND {
            let art = m.tile(&mut a, 64 + dx, 64 + dy).unwrap();
            assert_eq!(tile_indices(art), (0, 1));
            assert_eq!(corners(art), bits);
            a.tile(art)?;
        }
        g.selected = 12;
        g.paint(&mut m, &mut a, (64, 64), false)?;
        assert_eq!(tile_indices(m.tile(&mut a, 64, 64).unwrap()), (12, 12));
        for (dx, dy, _) in AROUND {
            for (i, pair) in [(11, 12), (10, 11), (9, 10), (8, 9), (0, 8), (0, 1)]
                .into_iter()
                .enumerate()
            {
                let dist = i as i32 + 1;
                let art = m.tile(&mut a, 64 + dx * dist, 64 + dy * dist).unwrap();
                assert_eq!(tile_indices(art), pair, "at {dx},{dy} distance {dist}");
                a.tile(art)?;
            }
        }
        for x in 65..75 {
            g.paint(&mut m, &mut a, (x, 64), false)?;
        }
        let before = m.tile(&mut a, 2, 1);
        assert_eq!(g.paint(&mut m, &mut a, (1, 1), true)?, 1);
        assert_eq!(before, m.tile(&mut a, 2, 1));
        g.paint(&mut m, &mut a, (0, 0), false)?;
        g.selected = 51;
        assert_eq!(g.paint(&mut m, &mut a, (10, 10), false)?, 1);
        let floor = m.tile(&mut a, 10, 10);
        g.selected = 0;
        g.paint(&mut m, &mut a, (10, 11), false)?;
        assert_eq!(m.tile(&mut a, 10, 10), floor);
        // Switch materials repeatedly on a live border. The existing mixed
        // tiles include mirrored corners and often neither material matches.
        for index in 0..g.choices.len() {
            g.selected = index;
            let (art, label) = g.choices[index].clone();
            let x = 40 + (index as i32 % 5);
            g.paint(&mut m, &mut a, (x, 40), false)
                .with_context(|| label.clone())?;
            let painted = m.tile(&mut a, x, 40).unwrap();
            assert_eq!(tile_indices(painted), tile_indices(art), "{label}");
            a.tile(painted)?;
        }
        let root = env::temp_dir().join(format!("worlded-ground-{}", std::process::id()));
        fs::create_dir(&root)?;
        fs::create_dir_all(root.join("data/terrain"))?;
        fs::write(root.join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        m.save(&root.join("modules/demo"))?;
        let mut tmp = Assets::open(&root, "demo")?;
        let mut reopened = Map::open(&mut tmp, info)?;
        for x in 0..128 {
            for y in 0..128 {
                assert_eq!(m.tile(&mut a, x, y), reopened.tile(&mut tmp, x, y));
            }
        }
        fs::remove_dir_all(root)?;
        Ok(())
    }
}
