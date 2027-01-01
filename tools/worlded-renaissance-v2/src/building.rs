//! Construction commands in the original Build tab. Coordinates are map
//! tiles, including the two endpoints. Roof cells each cover four by four
//! tiles and share the grid origin with the snapped wall corners.
use super::*;

type Point = (i32, i32);
type Rect = (i32, i32, i32, i32);

/// WorldEd 0047afe0. Snap outwards, including when dragging backwards.
pub fn bounds((ax, ay): Point, (bx, by): Point) -> Rect {
    let low = |v: i32| v.saturating_sub((v.rem_euclid(4) + 2) % 4);
    let high = |v: i32| v.saturating_add((6 - v.rem_euclid(4)) % 4);
    (
        low(ax.min(bx)),
        low(ay.min(by)),
        high(ax.max(bx)),
        high(ay.max(by)),
    )
}

pub fn apply(
    map: &mut Map,
    assets: &mut Assets,
    tool: usize,
    art: u32,
    start: Point,
    end: Point,
    top_down: bool,
) -> Result<()> {
    ensure!(map.inside(end.0, end.1), "outside map");
    match tool {
        4 if top_down => build(map, assets, art, bounds(start, end)),
        12 => facade(map, assets, art, end),
        _ => bail!("invalid building drag"),
    }
}

pub fn targets_sprite(tool: usize, top_down: bool) -> bool {
    !top_down && matches!(tool, 4 | 5 | 7 | 11 | 14)
}

// 0040E720 dispatches on the visible object at button-down, even when the
// ground under the cursor is several tiles away from the object's anchor.
pub fn click(
    map: &mut Map,
    a: &mut Assets,
    tool: usize,
    hit: Option<Object>,
    ctrl: bool,
) -> Result<bool> {
    let Some(o) = hit else { return Ok(false) };
    let point = (o.x, o.y);
    match (tool, o.kind) {
        (4, 0) => return cycle(map, a, o, ctrl),
        (5 | 11 | 14, 0) => opening(map, a, tool, o)?,
        (5 | 11, 1) => {
            let Some((_, wall)) = object(map, a, point, 0) else {
                return Ok(false);
            };
            opening(map, a, tool, wall)?;
        }
        (7, 0 | 1 | 16) => damage(map, a, o)?,
        _ => return Ok(false),
    }
    Ok(true)
}

// Read every sector before mutating any of them. In particular a roof
// footprint can straddle sector boundaries in both directions.
fn prepare(map: &mut Map, a: &mut Assets, (x0, y0, x1, y1): Rect) -> Result<()> {
    ensure!(map.inside(x0, y0) && map.inside(x1, y1), "outside map");
    let cols = (x1 / 64 - x0 / 64 + 1) as usize;
    let rows = (y1 / 64 - y0 / 64 + 1) as usize;
    ensure!(cols * rows <= CACHE_SIZE, "structure too large");
    for sy in y0 / 64..=y1 / 64 {
        for sx in x0 / 64..=x1 / 64 {
            map.sector(a, sx, sy)?;
        }
    }
    Ok(())
}
// 00459860 / 00459b90. Only frames listed in the walk file cover tiles.
// Each frame also carries the passability bit in the tile AID.
pub(super) fn facade_grid(a: &mut Assets, art: u32) -> Result<(i32, i32, Vec<u32>)> {
    ensure!(art >> 28 == 11, "select a facade");
    let idx = crate::assets::facade_index(art);
    let bytes = a.read(&format!("art/facade/facwalk.{idx:02x}"))?;
    parse_grid(art, &bytes)
}

fn parse_grid(art: u32, mut input: &[u8]) -> Result<(i32, i32, Vec<u32>)> {
    ensure!(
        take(&mut input, 14)? == b"FacWalk V101  ",
        "unknown facade version"
    );
    let tile = word(&mut input)?;
    let outside = word(&mut input)?;
    let flipped = word(&mut input)?;
    let width = word(&mut input)? as i32;
    let height = word(&mut input)? as i32;
    let count = word(&mut input)?;
    ensure!(
        tile < 64
            && outside < 2
            && flipped < 2
            && (1..=1024).contains(&count)
            && (1..=1024).contains(&width)
            && (1..=1024).contains(&height),
        "invalid facade"
    );
    let base = (art & 0xf9fe0000) | tile << 11 | outside << 25 | flipped << 26;
    let mut cells = vec![u32::MAX; (width * height) as usize];
    for frame in 0..count {
        let dx = word(&mut input)? as i32;
        let dy = word(&mut input)? as i32;
        let walk = word(&mut input)?;
        ensure!(
            (0..width).contains(&dx) && (0..height).contains(&dy) && walk < 2,
            "invalid facade frame"
        );
        cells[(dy * width + dx) as usize] = base | frame << 1 | walk;
    }
    Ok((width, height, cells))
}

// 00490d80 / 00490fe0. Empty cells and unavailable locations at the
// edge of the map do not prevent the remaining frames from being drawn.
fn facade(map: &mut Map, a: &mut Assets, art: u32, (x, y): Point) -> Result<()> {
    let (width, height, cells) = facade_grid(a, art)?;
    let (left, top) = (x - width / 2, y - height / 2);
    let mut frames = Vec::new();
    for (i, id) in cells.into_iter().enumerate() {
        let (x, y) = (left + i as i32 % width, top + i as i32 / width);
        if id != u32::MAX && map.inside(x, y) {
            map.sector(a, x >> 6, y >> 6)?;
            frames.push((x, y, id));
        }
    }
    for (x, y, id) in frames {
        map.set_tile(a, x, y, id)?;
    }
    Ok(())
}

pub(super) fn set_roof(s: &mut Sector, x: i32, y: i32, art: u32) {
    let at = match s.roofs {
        Some(offset) => offset,
        None if art == u32::MAX => return,
        None => {
            let flag = s.tiles + 4 * TILES;
            let at = flag + 4;
            s.put(flag, 0);
            s.bytes.splice(at..at, [0xff; 1024]);
            s.roofs = Some(at);
            for offset in s
                .blocks
                .iter_mut()
                .chain(s.script_at.iter_mut())
                .chain(s.scripts.values_mut())
            {
                *offset += 1024;
            }
            at
        }
    };
    let pos = at + 4 * ((x as usize & 63) / 4 + 16 * ((y as usize & 63) / 4));
    let old = s.value(pos);
    let joined = if old >> 28 == 10 && art >> 28 == 10 {
        let piece = |id: u32| ((id >> 14) & 31) + 9 * (id & 1);
        let shape = join_roof(piece(old), piece(art));
        (art & 0xfff80000)
            | if shape >= 9 {
                ((shape - 9) << 14) | 0x11
            } else {
                shape << 14
            }
    } else {
        art
    };
    s.put(pos, joined);
}

// 0047F950. The four corners and four edges contribute quadrants. A shared
// roof tile becomes an interior piece when all quadrants are covered.
fn join_roof(old: u32, new: u32) -> u32 {
    match (new, old) {
        (0, 4) | (1, 0 | 4) | (4, 0) => 1,
        (0, 7) | (2, 0 | 7) | (7, 0) => 2,
        (1 | 4, 2 | 7) | (2 | 7, 1 | 4) => 3,
        (0 | 1, 9 | 10) | (9, 1) | (10, 0 | 1) => 5,
        (0, 11) | (2, 9 | 11) | (9 | 11, 0 | 2) => 6,
        (8, 0..=12)
        | (0, 12)
        | (1, 6 | 11 | 12)
        | (2, 5 | 10 | 12)
        | (4, 6)
        | (7, 5)
        | (9, 3)
        | (10, 2 | 3 | 6)
        | (11, 1 | 3 | 5) => 8,
        (4, 9) | (9, 4) | (10, 4 | 9) => 10,
        (7, 9) | (9, 7) | (11, 7 | 9) => 11,
        (4, 11) | (7, 10) | (10, 7 | 11) | (11, 4 | 10) => 12,
        _ => old,
    }
}

// 00409730 / 0051d680. Pieces 9-11 are flipped versions of 0-2.
fn roof_art(roof: u32, (x0, y0, x1, y1): Rect, x: i32, y: i32) -> u32 {
    let col = if x == x0 {
        0
    } else if x == x1 {
        2
    } else {
        1
    };
    let row = if y == y0 {
        0
    } else if y == y1 {
        2
    } else {
        1
    };
    let piece = [[7, 2, 0], [11, 8, 1], [9, 10, 4]][row][col];
    0xa0000000
        | roof << 19
        | if piece >= 9 {
            (piece - 9) << 14 | 0x11
        } else {
            piece << 14
        }
}

fn structure(a: &mut Assets, art: u32) -> Result<String> {
    ensure!(art >> 28 == 1, "select a structure");
    a.table("art/wall/structure.mes")?
        .get(&((art >> 20 & 255) as i32))
        .map(|s| s.to_ascii_lowercase())
        .context("missing wall structure")
}

fn surface(spec: &str, exterior: bool) -> Result<(&str, u32)> {
    let code = spec
        .split_whitespace()
        .nth(exterior as usize)
        .context("missing wall type")?;
    let prefix = code.get(..3).context("invalid wall prefix")?;
    let variant = code
        .get(3..4)
        .and_then(|n| n.parse::<u32>().ok())
        .filter(|&n| n < 4)
        .context("invalid wall variant")?;
    Ok((prefix, variant))
}

fn wall_prototype(a: &mut Assets, spec: &str) -> Result<u32> {
    let (prefix, _) = surface(spec, true)?;
    let key = a
        .table("art/wall/wallname.mes")?
        .values()
        .find(|s| s.get(..3).is_some_and(|s| s.eq_ignore_ascii_case(prefix)))
        .and_then(|s| s.get(3..4))
        .and_then(|s| s.parse::<i32>().ok())
        .context("unknown wall material")?;
    Ok(a.table("art/wall/wallproto.mes")?
        .get(&key)
        .context("missing wall prototype")?
        .trim()
        .parse()?)
}

fn wall_art(base: u32, piece: u32, rotation: u32, variant: u32) -> u32 {
    (base & 0xfff00000)
        | piece << 14
        | rotation << 11
        | variant << 8
        | if rotation & 2 != 0 { 0x11 } else { 0 }
}

// Directions in 0041e6e0, starting at the top corner of the isometric tile.
const DIRECTIONS: [Point; 8] = [
    (-1, -1),
    (-1, 0),
    (-1, 1),
    (0, 1),
    (1, 1),
    (1, 0),
    (1, -1),
    (0, -1),
];
fn adjacent((x, y): Point, d: usize) -> Point {
    let (dx, dy) = DIRECTIONS[d];
    (x + dx, y + dy)
}

fn outside(map: &mut Map, a: &mut Assets, (x, y): Point) -> Result<bool> {
    if !map.inside(x, y) {
        return Ok(true);
    }
    let id = map.tile(a, x, y).context("missing building tile")?;
    Ok(id == FALLBACK
        || match id >> 28 {
            0 => id & 0x100 != 0,
            11 => id & 0x02000000 != 0,
            _ => false,
        })
}

const INSIDE: u8 = 16;
const OUTSIDE: u8 = 17;

// 0040b670. Bits correspond to directions where the floor ends. Concave
// corners have a single outdoor neighbour and add eight to its direction.
fn post_type(outdoor: bool, border: u8) -> Option<u8> {
    if outdoor {
        return (border == 255).then_some(OUTSIDE);
    }
    Some(match border {
        0 => INSIDE,
        0xc7 => 0,
        0x07 => 1,
        0x1f => 2,
        0x1c => 3,
        0x7c => 4,
        0x70 => 5,
        0xf1 => 6,
        0xc1 => 7,
        1 => 8,
        4 => 10,
        16 => 12,
        64 => 14,
        _ => return None,
    })
}

#[derive(Debug, PartialEq, Eq)]
enum Join {
    Post(u32, u32),       // rotation, piece
    Neighbor(usize, u32), // direction, piece (keep rotation)
}

// 0040ae20. The four bits in arms indicate neighbouring walls in
// directions 1,3,5,7. Several corners use the NEIGHBOURING tile for
// one or both halves. Crossings straighten all four neighbours first.
fn junction(arms: u8, floor: u8) -> &'static [Join] {
    use Join::{Neighbor as N, Post as P};
    match (arms, floor) {
        (1, INSIDE) => &[P(7, 7)],
        (1, OUTSIDE) => &[P(3, 7)],
        (2, INSIDE) => &[P(1, 8)],
        (2, OUTSIDE) => &[P(5, 8)],
        (4, INSIDE) => &[P(7, 8)],
        (4, OUTSIDE) => &[P(3, 8)],
        (8, INSIDE) => &[P(1, 7)],
        (8, OUTSIDE) => &[P(5, 7)],
        (3, INSIDE) => &[N(1, 2), P(1, 1)],
        (3, OUTSIDE) => &[N(3, 1), P(3, 2)],
        (3, 6) => &[P(7, 2), P(5, 1)],
        (3, 10) => &[N(1, 2), N(3, 1)],
        (5, INSIDE | 7) => &[P(7, 0)],
        (5, OUTSIDE | 3) => &[P(3, 0)],
        (6, INSIDE | 0) => &[P(1, 6), P(7, 5)],
        (6, OUTSIDE | 12) => &[N(3, 6), N(5, 5)],
        (9, INSIDE | 8) => &[N(1, 4), N(7, 3)],
        (9, OUTSIDE | 4) => &[P(3, 4), P(5, 3)],
        (10, INSIDE | 1) => &[P(1, 0)],
        (10, OUTSIDE | 5) => &[P(5, 0)],
        (12, INSIDE) => &[N(7, 2), P(7, 1)],
        (12, OUTSIDE) => &[N(5, 1), P(5, 2)],
        (12, 2) => &[P(1, 2), P(3, 1)],
        (12, 14) => &[N(7, 2), N(5, 1)],
        (7, INSIDE) => &[N(1, 0), P(1, 0), P(7, 0)],
        (7, OUTSIDE) => &[N(3, 0), N(5, 0), P(3, 0)],
        (7, 0 | 7 | 10) | (15, INSIDE | 0 | 1 | 7 | 8 | 10 | 14) => &[P(1, 0), P(7, 0)],
        (7, 3) => &[P(3, 0)],
        (7, 6) | (11, 5 | 6) => &[P(5, 0), P(7, 0)],
        (11, INSIDE) => &[N(1, 0), N(7, 0), P(1, 0)],
        (11, OUTSIDE) => &[N(3, 0), P(3, 0), P(5, 0)],
        (11, 1 | 8 | 10) => &[P(1, 0)],
        (11 | 13, 4) | (15, OUTSIDE | 4) => &[P(3, 0), P(5, 0)],
        (13, INSIDE) => &[N(1, 0), N(7, 0), P(7, 0)],
        (13, OUTSIDE) => &[N(5, 0), P(3, 0), P(5, 0)],
        (13 | 15, 2 | 3) | (14, 2) => &[P(1, 0), P(3, 0)],
        (13, 7 | 8 | 14) => &[P(7, 0)],
        (14, INSIDE) => &[N(7, 0), P(7, 0), P(1, 0)],
        (14, OUTSIDE) => &[N(5, 0), N(3, 0), P(5, 0)],
        (14, 0 | 1 | 14) => &[P(7, 0), P(1, 0)],
        (14, 5) => &[P(5, 0)],
        (15, 5 | 6) => &[P(7, 0), P(5, 0)],
        _ => &[],
    }
}

struct Builder<'a> {
    map: &'a mut Map,
    a: &'a mut Assets,
    proto: u32,
    art: u32,
    interior: u32,
    exterior: u32,
    ground: ground::Ground,
}

const WINDOWS: [(u32, u32); 3] = [(9, 3), (12, 4), (16, 5)];
const DOORS: [(u32, u32); 3] = [(21, 3), (24, 4), (28, 6)];

impl Builder<'_> {
    // 0040c090. Only straight pieces use a random variant.
    fn wall(&mut self, rotation: u32, piece: u32) -> u32 {
        let variant = if piece == 0 {
            self.ground.choose(3) as u32
        } else if (2..=5).contains(&rotation) {
            self.exterior
        } else {
            self.interior
        };
        wall_art(self.art, piece, rotation, variant)
    }

    fn place(&mut self, point: Point, rotation: u32, piece: u32) -> Result<()> {
        let id = self.wall(rotation, piece);
        self.map.place(self.a, point.0, point.1, self.proto, id)
    }

    // 0040bd00, 0040bea0. None clears the post. A replacement keeps
    // the first wall's record, rotation and script, and removes extras.
    fn replace(&mut self, point: Point, piece: Option<u32>) -> Result<()> {
        let (x, y) = point;
        let s = self.map.sector(self.a, x >> 6, y >> 6)?;
        let mut wall = None;
        let mut portal = false;
        let mut del = Vec::new();
        for (i, o) in s.objects[..s.records.len()].iter().enumerate() {
            if (o.x, o.y) != point || o.kind > 1 || o.flags & 1 != 0 {
                continue;
            }
            if o.kind == 0 && (wall.is_none() || piece.is_none()) {
                wall = Some((i, o.art));
                if piece.is_some() {
                    continue;
                }
            }
            portal |= o.kind == 1;
            del.push(*o);
        }
        if let (Some((index, old)), Some(p)) = (wall, piece) {
            self.change(point, index, old, p)?;
        }
        // 0045C5F0 dispatches portal removal through 0045C7F0 with
        // bit 0 set. This also takes out the supporting wall, even if
        // 0040BEA0 just converted it to a straight section.
        if portal {
            if let Some((_, door)) = object(self.map, self.a, point, 1) {
                erase_wall(self.map, self.a, door, true)?;
            }
        } else {
            // 0040BD00 / 0040BEA0 also dispatch wall deletion through
            // 0047D290. Even without a portal the wall can be an opening
            // panel. Its removal can resize the span and insert portals
            // across sectors, so retained record indices would be stale.
            for o in del {
                erase_wall(self.map, self.a, o, true)?;
            }
        }
        if let (true, Some((_, old))) = (portal, wall) {
            self.close_opening(point, old)?;
        }
        Ok(())
    }

    fn change(&mut self, point: Point, index: usize, old: u32, piece: u32) -> Result<()> {
        let mut edit = self
            .map
            .instance_at(self.a, point.0 >> 6, point.1 >> 6, index)?;
        edit.set(1, self.wall(old >> 11 & 7, piece) as i32)?;
        edit.set(19, edit.get(19) & !0x430)?;
        self.map.update_instance(self.a, edit)
    }

    // 0040c100, 0040c2a0. Replacing a portal also restores the other
    // panels and both jambs, even when they lie beyond the rectangle.
    fn close_opening(&mut self, point: Point, old: u32) -> Result<()> {
        let piece = old >> 14 & 63;
        let Some((first, n)) = WINDOWS
            .into_iter()
            .chain(DOORS)
            .find(|&(first, n)| (first..first + n).contains(&piece))
        else {
            return Ok(());
        };
        for i in (first..piece).rev().chain(piece + 1..first + n) {
            let (x, y) = along(point, old >> 11 & 7, i as i32 - piece as i32);
            if !self.map.inside(x, y) {
                continue;
            }
            let s = self.map.sector(self.a, x >> 6, y >> 6)?;
            let records = s.objects[..s.records.len()]
                .iter()
                .enumerate()
                .filter(|(_, o)| (o.x, o.y) == (x, y) && o.kind <= 1 && o.flags & 1 == 0)
                .map(|(j, o)| (j, *o))
                .collect::<Vec<_>>();
            for (j, o) in records {
                if o.kind == 0 {
                    self.change((x, y), j, o.art, 0)?;
                } else {
                    erase_wall(self.map, self.a, o, true)?;
                    break;
                }
            }
        }
        Ok(())
    }

    fn post(&mut self, point: Point) -> Result<()> {
        let mut border = 0;
        for d in 0..8 {
            if outside(self.map, self.a, adjacent(point, d))? {
                border |= 1 << d;
            }
        }
        let Some(floor) = post_type(outside(self.map, self.a, point)?, border) else {
            return Ok(());
        };
        let mut arms = 0;
        for d in [1, 3, 5, 7] {
            let (x, y) = adjacent(point, d);
            if self.map.inside(x, y) && object(self.map, self.a, (x, y), 0).is_some() {
                arms |= 1 << (d / 2);
            }
        }
        self.replace(point, None)?;
        if arms == 15 {
            for d in [1, 3, 5, 7] {
                self.replace(adjacent(point, d), Some(0))?;
            }
        }
        for op in junction(arms, floor) {
            match *op {
                Join::Post(r, p) => self.place(point, r, p)?,
                Join::Neighbor(d, p) => self.replace(adjacent(point, d), Some(p))?,
            }
        }
        Ok(())
    }
}

// 00409100. Leave boundary walls/portals for the next pass. The object
// picker must target this record even when a different object was clicked.
fn clear_room(
    map: &mut Map,
    a: &mut Assets,
    (left, top, right, bottom): Rect,
    keep: bool,
) -> Result<()> {
    for sy in top >> 6..=bottom >> 6 {
        for sx in left >> 6..=right >> 6 {
            let removed = map
                .sector(a, sx, sy)?
                .objects
                .iter()
                .copied()
                .rev()
                .filter(|o| {
                    o.flags & 1 == 0
                        && (left..=right).contains(&o.x)
                        && (top..=bottom).contains(&o.y)
                        && (!keep || o.kind <= 1)
                        && (o.kind > 1
                            || (o.x != left && o.x != right && o.y != top && o.y != bottom))
                })
                .collect::<Vec<_>>();
            for o in removed {
                if o.kind <= 1 {
                    if let Some((_, target)) = object(map, a, (o.x, o.y), o.kind) {
                        erase_wall(map, a, target, o.kind == 0)?;
                    }
                    continue;
                }
                let previous = map.selected.replace(o);
                let result = map.delete_instance(a, o.x, o.y);
                map.selected = previous;
                result?;
            }
        }
    }
    Ok(())
}

// 00409570 first blends dirt into the surrounding outdoor ground, then
// covers the footprint with floor. Existing indoor tiles remain in place.
fn lay_floor(
    ground: &mut ground::Ground,
    map: &mut Map,
    a: &mut Assets,
    (left, top, right, bottom): Rect,
    code: &str,
) -> Result<()> {
    for material in ["drt", code] {
        if material == "nul" {
            continue;
        }
        let (kind, _) = crate::palette::tile_types(a)
            .into_iter()
            .find(|(_, name)| name.eq_ignore_ascii_case(material))
            .with_context(|| format!("missing floor {material}"))?;
        // Indoor materials do not blend. A module may supply variants
        // without the first ART file required by the outdoor brush.
        let floor = if kind >= 200 {
            let tiles = crate::palette::tiles(a, kind);
            ensure!(!tiles.is_empty(), "missing floor {material}");
            Some(tiles)
        } else {
            ground.selected = ground
                .choices
                .iter()
                .position(|(_, name)| name.eq_ignore_ascii_case(material))
                .with_context(|| format!("missing ground {material}"))?;
            None
        };
        for y in top..=bottom {
            for x in left..=right {
                if outside(map, a, (x, y))? {
                    if let Some(tiles) = &floor {
                        let tile = tiles[ground.choose(tiles.len())];
                        map.set_tile(a, x, y, tile & !0xf001)?;
                    } else {
                        ground.paint(map, a, (x, y), false)?;
                    }
                }
            }
        }
    }
    Ok(())
}

fn build(map: &mut Map, a: &mut Assets, art: u32, rect: Rect) -> Result<()> {
    plan_room(map, a, art, rect, false)
}
pub(crate) fn plan_room(
    map: &mut Map,
    a: &mut Assets,
    art: u32,
    rect: Rect,
    keep: bool,
) -> Result<()> {
    let (left, top, right, bottom) = rect;
    if left == right && top == bottom {
        return Ok(());
    }
    let spec = structure(a, art)?;
    if spec.split_whitespace().any(|token| token == "/fence") {
        return Ok(());
    }
    let proto = wall_prototype(a, &spec)?;
    let obj = map.protos.load(a, proto);
    ensure!(
        obj.proto == proto && obj.art >> 28 == 1 && obj.kind == 0 && obj.is_static(),
        "invalid wall prototype"
    );
    let interior = surface(&spec, false)?.1;
    let exterior = surface(&spec, true)?.1;
    prepare(map, a, rect)?;
    // A ground transition can cascade past the preloaded sectors. On failure
    // restore unsaved edits and let clean sectors reload from their source.
    let dirty = map
        .sectors
        .iter()
        .filter(|(_, s)| s.as_ref().is_ok_and(Sector::needs_write))
        .map(|(&id, s)| (id, s.clone()))
        .collect();
    let mobile = map.mobile.clone();
    let pending = map.new_mobiles.clone();
    let mut builder = Builder {
        ground: ground::Ground::load(a),
        map,
        a,
        proto,
        art,
        interior,
        exterior,
    };
    if let Err(e) = builder.draw(rect, &spec, keep) {
        map.sectors = dirty;
        map.cached.clear();
        map.mobile = mobile;
        map.new_mobiles = pending;
        return Err(e);
    }
    Ok(())
}

impl Builder<'_> {
    // 004099d0. A shared side changes the existing wall in place. If
    // the side cuts through a prior room there may be no wall at all.
    fn segment(&mut self, point: Point, rotation: u32, room: bool) -> Result<()> {
        let outdoor = outside(self.map, self.a, point)?;
        if room && !outdoor {
            self.replace(point, Some(0))
        } else {
            self.place(
                point,
                if !room && outdoor {
                    rotation ^ 4
                } else {
                    rotation
                },
                0,
            )
        }
    }

    // 00408d50, 00409a40. Draw both straight runs before resolving posts;
    // a line is its own command and does not change roofs or floors.
    fn draw(&mut self, rect: Rect, spec: &str, keep: bool) -> Result<()> {
        let (left, top, right, bottom) = rect;
        let room = left < right && top < bottom;
        if room {
            clear_room(self.map, self.a, rect, keep)?;
        }
        if left < right {
            for x in left..=right {
                self.segment((x, top), 7, room)?;
                if room {
                    self.segment((x, bottom), 3, room)?;
                }
            }
        }
        if top < bottom {
            for y in top..=bottom {
                self.segment((left, y), 1, room)?;
                if room {
                    self.segment((right, y), 5, room)?;
                }
            }
        }
        if room {
            let floor = spec
                .split_whitespace()
                .nth(2)
                .context("missing floor type")?;
            lay_floor(&mut self.ground, self.map, self.a, rect, floor)?;
        }
        if left < right {
            for x in (left..=right).step_by(4) {
                self.post((x, top))?;
                if room {
                    self.post((x, bottom))?;
                }
            }
        }
        if top < bottom {
            for y in (top..=bottom).step_by(4) {
                if room && (y == top || y == bottom) {
                    continue;
                }
                self.post((left, y))?;
                if room {
                    self.post((right, y))?;
                }
            }
        }
        if room {
            let name = spec
                .split_whitespace()
                .nth(3)
                .context("missing roof type")?;
            let roof = if name == "nul" {
                None
            } else {
                Some(
                    self.a
                        .table("art/roof/roofname.mes")?
                        .range(0..512)
                        .find(|(_, s)| s.eq_ignore_ascii_case(name))
                        .map(|(&n, _)| n as u32)
                        .with_context(|| format!("missing roof {name}"))?,
                )
            };
            for y in (top..=bottom).step_by(4) {
                for x in (left..=right).step_by(4) {
                    let art = roof.map_or(u32::MAX, |r| roof_art(r, rect, x, y));
                    set_roof(self.map.sector(self.a, x >> 6, y >> 6)?, x, y, art);
                }
            }
        }
        Ok(())
    }
}

fn object(map: &mut Map, a: &mut Assets, (x, y): Point, kind: u32) -> Option<(usize, Object)> {
    let s = map.sector(a, x >> 6, y >> 6).ok()?;
    s.objects[..s.records.len()]
        .iter()
        .copied()
        .enumerate()
        .find(|(_, o)| o.x == x && o.y == y && o.kind == kind && o.is_static())
}

/// Prefer the clicked wall or portal. Ground clicks may snap one tile
/// perpendicular to a wall, but never choose between two parallel walls.
pub(crate) fn opening_target(
    map: &mut Map,
    a: &mut Assets,
    point: Point,
    hit: Option<Object>,
) -> Option<Object> {
    let wall = |m: &mut Map, a: &mut Assets, p: Point| {
        if !m.inside(p.0, p.1) {
            return None;
        }
        object(m, a, p, 0).map(|(_, o)| o)
    };
    if let Some(o) = hit.filter(|o| o.kind <= 1) {
        return wall(map, a, (o.x, o.y));
    }
    if let Some(o) = wall(map, a, point) {
        return Some(o);
    }
    let (x, y) = point;
    let mut candidates = [(x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)]
        .into_iter()
        .filter_map(|p| wall(map, a, p));
    let first = candidates.next()?;
    candidates.next().is_none().then_some(first)
}

fn exists(a: &mut Assets, art: u32) -> bool {
    a.sprite_path(art).is_ok_and(|path| a.contains(&path))
}

// 0047D310 visits each candidate and retains the last existing variant.
// Ctrl limits the operation to the one wall at the cursor.
fn cycle(map: &mut Map, a: &mut Assets, wall: Object, ctrl: bool) -> Result<bool> {
    let (x, y) = (wall.x, wall.y);
    let s = map.sector(a, x >> 6, y >> 6)?;
    let positions = s.objects[..s.records.len()]
        .iter()
        .enumerate()
        .filter(|(_, o)| {
            o.kind == 0 && o.x == x && o.y == y && (o.art >> 14 & 63) < 7 && (!ctrl || **o == wall)
        })
        .map(|(i, _)| i)
        .collect::<Vec<_>>();
    let mut changed = false;
    for i in positions {
        let mut edit = map.instance_at(a, x >> 6, y >> 6, i)?;
        let mut last = None;
        for _ in 0..3 {
            edit.variant()?;
            if exists(a, edit.obj.art) {
                last = Some(edit.obj.art);
            }
        }
        if let Some(id) = last {
            edit.set(1, id as i32)?;
            map.update_instance(a, edit)?;
            changed = true;
        }
    }
    Ok(changed)
}

fn along((x, y): Point, rotation: u32, offset: i32) -> Point {
    if rotation & 2 == 0 {
        (x, y + offset)
    } else {
        (x + offset, y)
    }
}

const ARCHES: [(u32, u32); 3] = [(34, 3), (37, 4), (41, 5)];

// 0047d290 / 0047ea00. Erasing a portal applies the same operation to
// its walls, then removes any portal left on the tile. Ctrl also removes
// the selected wall, including straight segments and unpaired corners.
pub(super) fn erase_wall(map: &mut Map, a: &mut Assets, wall: Object, ctrl: bool) -> Result<()> {
    let point = (wall.x, wall.y);
    ensure!(wall.kind <= 1, "select a wall or portal");
    if wall.kind == 1 {
        let walls = map
            .objects(a, wall.x >> 6, wall.y >> 6)
            .iter()
            .filter(|o| o.kind == 0 && (o.x, o.y) == point && o.flags & 1 == 0)
            .copied()
            .collect::<Vec<_>>();
        for o in walls {
            erase_wall(map, a, o, ctrl)?;
        }
        erase_portals(map, a, point)?;
        return Ok(());
    }

    let piece = wall.art >> 14 & 63;
    let (tool, sets) = match piece {
        9..=20 => (11, WINDOWS),
        21..=33 => (5, DOORS),
        34..=45 => (14, ARCHES),
        _ => {
            if ctrl {
                let s = map.sector(a, wall.x >> 6, wall.y >> 6)?;
                if let Some(i) = s.objects[..s.records.len()]
                    .iter()
                    .rposition(|o| *o == wall)
                {
                    s.remove_object(i)?;
                }
            }
            return Ok(());
        }
    };
    // 0047da40 / 0047df50 / 0047e5f0. A jamb shrinks the opening by
    // one size, leaving two straight ends on a six-panel double door.
    // The central panels close the entire opening.
    let set = sets
        .iter()
        .position(|&(first, width)| (first..first + width).contains(&piece))
        .context("unknown opening")?;
    let (first, width) = sets[set];
    let panel = piece - first;
    let shrink = set > 0 && (panel == 0 || panel + 1 == width);
    let (base, n) = if shrink { sets[set - 1] } else { (0, 0) };
    let start = if panel == 0 { 1 } else { width - n - 1 };
    let spec = if shrink && tool != 14 {
        structure(a, wall.art)?
    } else {
        String::new()
    };
    let mut edits = Vec::new();
    let mut remove = None;
    let mut portals = Vec::new();
    for i in 0..width {
        let (x, y) = along(point, wall.art >> 11 & 7, i as i32 - panel as i32);
        if !map.inside(x, y) {
            continue;
        }
        let active = (start..start + n).contains(&i);
        let shape = if active { base + i - start } else { 0 };
        let variant = if shrink && (active || tool != 5) {
            wall.art & 0x300
        } else {
            0
        };
        let s = map.sector(a, x >> 6, y >> 6)?;
        for (index, o) in s.objects[..s.records.len()].iter().enumerate().rev() {
            if o.kind != 0 || (o.x, o.y) != (x, y) || (i == panel && *o != wall) {
                continue;
            }
            let id = (o.art & !0xfc300) | (shape << 14) | variant;
            if ctrl && i == panel {
                remove = Some(index);
            } else {
                edits.push((x, y, index, id));
            }
            if i == panel {
                break;
            }
        }
        if tool != 14 {
            // 0047E25C uses the erased jamb's AID, even if the remaining
            // center panel faces the opposite way or is missing.
            let replacement = if active {
                portal(a, &spec, wall.art, tool, n, i - start)?
            } else {
                None
            };
            let brush = if let Some((proto, id)) = replacement {
                let mut brush = map.object_brush(a, proto, id, None)?;
                brush.position((x, y), (0, 0));
                Some(brush)
            } else {
                None
            };
            portals.push(((x, y), brush));
        }
    }
    // Indices belong to the initial sector lists. Finish all in-place
    // edits before inserting or deleting any record, including portals.
    for (x, y, index, id) in edits {
        let mut edit = map.instance_at(a, x >> 6, y >> 6, index)?;
        edit.set(1, id as i32)?;
        map.update_instance(a, edit)?;
    }
    if let Some(index) = remove {
        map.sector(a, wall.x >> 6, wall.y >> 6)?
            .remove_object(index)?;
    }
    for (point, replacement) in portals {
        erase_portals(map, a, point)?;
        if let Some(brush) = replacement {
            map.commit_brush(a, brush)?;
        }
    }
    Ok(())
}

fn erase_portals(map: &mut Map, a: &mut Assets, (x, y): Point) -> Result<()> {
    let s = map.sector(a, x >> 6, y >> 6)?;
    for index in (0..s.records.len()).rev() {
        let o = s.objects[index];
        if o.kind == 1 && (o.x, o.y) == (x, y) {
            s.remove_object(index)?;
        }
    }
    Ok(())
}

// 004a24d0. Window and door numbers have independent origins in portal.mes.
// An opening without a corresponding portal (such as an arch) stays empty.
fn portal(
    a: &mut Assets,
    spec: &str,
    wall: u32,
    tool: usize,
    width: u32,
    offset: u32,
) -> Result<Option<(u32, u32)>> {
    if tool == 14
        || offset == 0
        || offset + 1 == width
        || (tool == 5 && spec.contains("/nodoors"))
        || (tool == 11 && spec.contains("/nowindows"))
    {
        return Ok(None);
    }
    let rotation = wall >> 11 & 7;
    let (prefix, _) = surface(spec, matches!(rotation, 2..=5))?;
    let letter = if tool == 5 { 'e' } else { 'f' };
    let panel = (b'a' + offset as u8 - 1) as char;
    let variant = wall >> 8 & 3;
    let file = format!("{prefix}{letter}{width}{panel}u{variant}.art");
    let base = if tool == 5 { 0 } else { 1001 };
    let Some((&key, line)) = a
        .table("art/portal/portal.mes")?
        .range(base..base + 512)
        .find(|(_, s)| {
            s.split_whitespace()
                .next()
                .is_some_and(|s| s.eq_ignore_ascii_case(&file))
        })
    else {
        return Ok(None);
    };
    let proto = line
        .split_whitespace()
        .nth(1)
        .context("missing portal prototype")?
        .parse()?;
    let art = 0x30000000
        | ((key - base) as u32) << 19
        | (wall & 0x3831)
        | if tool == 5 { 1024 } else { 0 };
    ensure!(a.contains(&format!("art/portal/{file}")), "missing {file}");
    Ok(Some((proto, art)))
}

// 0047bbe0, 0047b0e0, 0047c700. Clicking an edge grows the opening on
// that side. Clicking an interior panel changes the whole set's variant.
fn opening(map: &mut Map, a: &mut Assets, tool: usize, wall: Object) -> Result<()> {
    let point = (wall.x, wall.y);
    let spec = structure(a, wall.art)?;
    let r = wall.art >> 11 & 7;
    let piece = wall.art >> 14 & 63;
    let sets = match tool {
        5 => DOORS,
        11 => WINDOWS,
        _ => ARCHES,
    };
    let mut previous = None;
    let (mut set, mut panel, mut cycle) = (0, 1, false);
    if piece != 0 {
        // WorldEd consumes the click on a corner, another kind of
        // opening or an exhausted jamb without displaying a dialog.
        let Some(current) = sets
            .iter()
            .position(|&(first, n)| (first..first + n).contains(&piece))
        else {
            return Ok(());
        };
        set = current;
        let (first, n) = sets[set];
        panel = piece - first;
        previous = Some((n, panel));
        if panel == 0 || panel == n - 1 {
            set += 1;
            if set == sets.len() {
                return Ok(());
            }
            panel = if panel == 0 { 1 } else { sets[set].1 - 2 };
        } else {
            cycle = true;
        }
    }
    let (first, width) = sets[set];
    // 0047B0E0 / 0047BBE0 / 0047C700 test only the clicked panel's ART
    // path. Rotation through the other variants is exclusive to a center
    // click. If a jamb cannot grow in its current variant, nothing changes.
    let variant = if previous.is_some() {
        wall.art >> 8 & 3
    } else {
        0
    };
    let candidates = if cycle { 1..=3 } else { 0..=0 };
    let Some(next) = candidates.map(|step| (variant + step) & 3).find(|&v| {
        exists(
            a,
            (wall.art & !0xfc300) | ((first + panel) << 14) | (v << 8),
        )
    }) else {
        return Ok(());
    };
    // 0047C21D / 0047C2C6 check only the newly occupied ends for
    // a straight wall. A jamb may have a different material or face the
    // opposite way. Existing openings can also have missing panels.
    let mut edits = Vec::new();
    let mut portals = Vec::new();
    for offset in 0..width {
        let delta = offset as i32 - panel as i32;
        let (x, y) = along(point, r, delta);
        let extension = previous.is_none_or(|(n, p)| !(0..n as i32).contains(&(p as i32 + delta)));
        if !map.inside(x, y) {
            if extension {
                return Ok(());
            }
            continue;
        }
        let s = map.sector(a, x >> 6, y >> 6)?;
        let mut walls = Vec::new();
        let mut portal_count = 0;
        for (index, o) in s.objects[..s.records.len()].iter().enumerate() {
            if (o.x, o.y) != (x, y) || o.flags & 1 != 0 {
                continue;
            }
            match o.kind {
                0 if cycle || delta != 0 || *o == wall => walls.push((index, o.art)),
                1 => portal_count += 1,
                _ => {}
            }
        }
        if (delta == 0 && walls.is_empty())
            || (delta != 0 && extension && !walls.iter().any(|(_, id)| id >> 14 & 63 == 0))
        {
            return Ok(());
        }
        let new_panel = !cycle && delta == 0 && tool != 14;
        for (index, art) in walls {
            // A variant click preserves each existing shape, including
            // unrelated straight segments in a partially closed opening.
            let id = if cycle {
                (art & !0x300) | (next << 8)
            } else {
                (art & !0xfc300) | ((first + offset) << 14) | (next << 8)
            };
            let mut edit = map.instance_at(a, x >> 6, y >> 6, index)?;
            edit.set(1, id as i32)?;
            // 0047B84D / 0047C375. A six-panel double door keeps the
            // opposite jamb's flags when it becomes an interior panel.
            if new_panel {
                edit.set(19, edit.get(19) | 0x430)?;
            }
            edits.push(edit);
            if delta == 0 && !cycle {
                break;
            }
        }
        if tool == 14 || (!new_panel && portal_count == 0) {
            continue;
        }
        // 004A24D0 receives the clicked wall's style and rotation for
        // every portal. Preserve empty frames on all other panels.
        let id = (wall.art & !0xfc300) | ((first + offset) << 14) | (next << 8);
        let replacement = portal(a, &spec, id, tool, width, offset)?;
        if let Some((proto, _)) = replacement {
            let obj = map.protos.load(a, proto);
            ensure!(
                obj.proto == proto && obj.art >> 28 == 3 && obj.kind == 1 && obj.is_static(),
                "invalid portal prototype {proto}"
            );
        }
        // 0047B36B processes each portal on an existing panel. A
        // junction can have several records occupying the same tile.
        if portal_count > 0 || replacement.is_some() {
            portals.push((x, y, portal_count, replacement));
        }
    }
    for edit in edits {
        map.update_instance(a, edit)?;
    }
    // Updating or inserting a record changes record indices in its sector.
    for (x, y, replacing, new) in portals {
        if replacing > 0 {
            erase_portals(map, a, (x, y))?;
        }
        if let Some((proto, id)) = new {
            for _ in 0..replacing.max(1) {
                map.place(a, x, y, proto, id)?;
            }
        }
    }
    Ok(())
}

// The damaged ends are local to the art and swap when flipped (004593b0).
fn damaged(art: u32, mask: u32) -> Option<u32> {
    let id = art | mask;
    let piece = id >> 14 & 63;
    let (mut left, mut right) = (id & 0x400 != 0, id & 0x80 != 0);
    if id & 0x1000 != 0 {
        std::mem::swap(&mut left, &mut right);
    }
    let gone = match piece {
        0 => left && right,
        1..=6 | 46..=63 => false,
        7 | 9 | 12 | 16 | 21 | 24 | 28 | 34 | 37 | 41 => right,
        8 | 11 | 15 | 20 | 23 | 27 | 33 | 36 | 40 | 45 => left,
        _ => left || right,
    };
    (!gone).then_some(if piece == 0 && id != art {
        id & !0x300
    } else {
        id
    })
}

fn last_frame(a: &mut Assets, art: u32) -> u32 {
    match a.frame_count(art) {
        Ok(n @ 1..=32) => (art & !0x7c000) | ((n - 1) << 14),
        _ => art,
    }
}

// 00491FA0 and 004C62F0 use the final frame instead of running the
// death animation in the editor. The blood is a separate scenery record.
fn kill(map: &mut Map, a: &mut Assets, mut edit: instances::Instance) -> Result<()> {
    let o = edit.obj;
    // 004D8FC0 skips combat for invulnerable or already dead actors.
    // 00491FA0 still sets the pose, HP damage and collision flags.
    let notify = o.flags & 0x400001 == 0
        && edit.get(219) & 0x200 == 0
        && levels::effective_hp(&edit, a).3 > 0;
    if notify {
        // 004A42E0 stores only the game second, at eight times real time.
        let second = (map.opened.elapsed().as_millis() / 125 % 60) as i32;
        let constitution = levels::effective(&edit, a, 2);
        edit.record_death(second, constitution)?;
    }
    let art = if matches!(o.art >> 28, 2 | 12 | 13) {
        let mask = if notify { 0x7cf } else { 0x7c0 };
        (o.art & !mask) | (7 << 6)
    } else {
        o.art
    };
    edit.set_explicit(29, 32000)?;
    edit.set_explicit(1, last_frame(a, art) as i32)?;
    edit.set_explicit(19, edit.get(19) | 0x404)?;
    let blood = if edit.get(218) & 0x20000004 == 0
        && edit.get(219) & 0x400 == 0
        && edit.get(20) & 0x10000 == 0
    {
        const POOL: u32 = 0xfbc + 20;
        let mut pool = map.protos.load(a, POOL);
        if pool.proto == POOL && pool.is_static() {
            pool.art = last_frame(a, pool.art);
            (pool.x, pool.y) = (o.x, o.y);
            (pool.offset_x, pool.offset_y) = (o.offset_x, o.offset_y);
            // 0045E440 writes both offsets even when they are zero.
            let mut record = instances::Record::parse(&pool.static_record())?;
            record.set(3, pool.offset_x.to_le_bytes().to_vec())?;
            record.set(4, pool.offset_y.to_le_bytes().to_vec())?;
            record.set(19, pool.flags.to_le_bytes().to_vec())?;
            Some((pool, record.encode()))
        } else {
            None
        }
    } else {
        None
    };
    map.update_instance(a, edit)?;
    if let Some((pool, record)) = blood {
        map.sector(a, o.x >> 6, o.y >> 6)?
            .insert_record(pool, &record);
    }
    Ok(())
}

fn damage_directions(art: u32) -> [(usize, u32); 2] {
    let axis = (art >> 11 & 7) | 1;
    let first = if matches!(axis, 1 | 5) { 7 } else { 5 };
    [(first, 0x80), (first - 4, 0x400)]
}

// 0047CE30. Trace both sides from the adjacent tiles. A removed panel
// propagates the break, a surviving end cap terminates it. At a junction
// only the matching axis is affected.
pub(super) fn damage(map: &mut Map, a: &mut Assets, hit: Object) -> Result<()> {
    let (x, y) = (hit.x, hit.y);
    let s = map.sector(a, x >> 6, y >> 6)?;
    let target = s
        .objects
        .iter()
        .rposition(|o| *o == hit)
        .context("missing target")?;
    if hit.kind == 16 {
        let edit = map.instance_at(a, x >> 6, y >> 6, target)?;
        return kill(map, a, edit);
    }
    ensure!(target < s.records.len(), "expected static wall or portal");
    if hit.kind == 1 {
        if hit.art & 0x400 != 0 {
            // 0047E950 deletes the door through 0045C5F0. In editor
            // mode this removes its supporting wall and resets both jambs.
            return erase_wall(map, a, hit, true);
        }
        let mut edit = map.instance_at(a, x >> 6, y >> 6, target)?;
        edit.damage()?;
        return map.update_instance(a, edit);
    }
    ensure!(hit.kind == 0, "select a wall");
    if !exists(a, wall_art(hit.art, 0, 0, 0) | 0x80) {
        return Ok(());
    }

    // 0045C5F0 can rebuild an opening as it removes a panel. Look up
    // the next panel only after that change, including across sectors.
    let dirty = map
        .sectors
        .iter()
        .filter(|(_, s)| s.as_ref().is_ok_and(Sector::needs_write))
        .map(|(&id, s)| (id, s.clone()))
        .collect();
    let result = break_wall(map, a, hit, target);
    if result.is_err() {
        map.sectors = dirty;
        map.cached.clear();
    }
    result
}

fn break_wall(map: &mut Map, a: &mut Assets, hit: Object, target: usize) -> Result<()> {
    let origin = (hit.x, hit.y);
    damage_panel(map, a, target, hit, 0x480)?;
    for (direction, mask) in damage_directions(hit.art) {
        let mut pos = adjacent(origin, direction);
        while map.inside(pos.0, pos.1) {
            let s = map.sector(a, pos.0 >> 6, pos.1 >> 6)?;
            let Some((index, &wall)) =
                s.objects[..s.records.len()]
                    .iter()
                    .enumerate()
                    .find(|(_, o)| {
                        (o.x, o.y) == pos && o.kind == 0 && ((o.art ^ hit.art) & 0x3000) == 0
                    })
            else {
                // 0047CE30 walks the portal list even when the only wall
                // on this tile is perpendicular to the damaged run.
                damage_portals(map, a, pos, false)?;
                break;
            };
            if !damage_panel(map, a, index, wall, mask)? {
                break;
            }
            pos = adjacent(pos, direction);
        }
    }
    Ok(())
}

fn damage_panel(
    map: &mut Map,
    a: &mut Assets,
    index: usize,
    wall: Object,
    mask: u32,
) -> Result<bool> {
    let point = (wall.x, wall.y);
    let next = damaged(wall.art, mask);
    if let Some(id) = next {
        if id != wall.art {
            let mut edit = map.instance_at(a, wall.x >> 6, wall.y >> 6, index)?;
            edit.set(1, id as i32)?;
            map.update_instance(a, edit)?;
        }
    } else {
        erase_wall(map, a, wall, true)?;
    }
    damage_portals(map, a, point, mask == 0x480 || next.is_none())?;
    Ok(next.is_none())
}

fn damage_portals(map: &mut Map, a: &mut Assets, (x, y): Point, remove: bool) -> Result<()> {
    let sector = map.sector(a, x >> 6, y >> 6)?;
    let portals: Vec<_> = sector.objects[..sector.records.len()]
        .iter()
        .copied()
        .enumerate()
        .filter(|(_, o)| (o.x, o.y) == (x, y) && o.kind == 1 && o.flags & 1 == 0)
        .collect();
    // Removing a door also removes its supporting walls and every portal
    // on that tile. Do not retain indices after rebuilding an opening.
    if let Some((_, door)) = portals.iter().find(|(_, o)| remove || o.art & 0x400 != 0) {
        return erase_wall(map, a, *door, true);
    }
    for (index, _) in portals {
        let mut edit = map.instance_at(a, x >> 6, y >> 6, index)?;
        edit.damage()?;
        map.update_instance(a, edit)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn map() -> Result<Map> {
        Map::new(
            MapInfo {
                id: 1,
                x: 32,
                y: 32,
                name: "build-test".into(),
            },
            128,
            128,
            0,
        )
    }

    #[test]
    fn modern_room_clear_is_opt_in() -> Result<()> {
        let mut m = map()?;
        let mut a = Assets::default();
        m.protos.defaults.insert(
            3044,
            Object {
                proto: 3044,
                kind: 2,
                art: 0x70000040,
                ..Default::default()
            },
        );
        for sy in 0..=1 {
            for sx in 0..=1 {
                let s = Sector::decode(Sector::blank(), sx, sy, &mut a, &mut m.protos)?;
                m.sectors.insert(sector_id(sx, sy), Ok(s));
            }
        }
        m.place(&mut a, 65, 66, 3044, 0x70000040)?;
        let rect = (58, 58, 70, 70);
        clear_room(&mut m, &mut a, rect, true)?;
        assert!(m
            .checked_objects(&mut a, 1, 1)?
            .iter()
            .any(|o| o.proto == 3044));
        clear_room(&mut m, &mut a, rect, false)?;
        assert!(!m
            .checked_objects(&mut a, 1, 1)?
            .iter()
            .any(|o| o.proto == 3044));
        Ok(())
    }

    #[test]
    fn classify_wall_posts_and_recessed_corners() {
        use Join::{Neighbor as N, Post as P};
        assert_eq!(post_type(false, 0), Some(INSIDE));
        assert_eq!(post_type(true, 255), Some(OUTSIDE));
        assert_eq!(post_type(true, 254), None);
        assert_eq!(post_type(false, 0x55), None);
        for i in [0u32, 2, 4, 6] {
            assert_eq!(post_type(false, 0xc7u8.rotate_left(i)), Some(i as u8));
            assert_eq!(post_type(false, 7u8.rotate_left(i)), Some(i as u8 + 1));
            assert_eq!(post_type(false, 1u8.rotate_left(i)), Some(i as u8 + 8));
        }
        assert_eq!(junction(9, 8), &[N(1, 4), N(7, 3)]);
        assert_eq!(junction(12, 2), &[P(1, 2), P(3, 1)]);
        assert_eq!(junction(6, OUTSIDE), &[N(3, 6), N(5, 5)]);
        assert_eq!(junction(11, INSIDE), &[N(1, 0), N(7, 0), P(1, 0)]);
        assert_eq!(junction(15, OUTSIDE), &[P(3, 0), P(5, 0)]);
    }

    #[test]
    fn sparse_facade_retains_last_frame_and_ninth_index_bit() -> Result<()> {
        let mut bytes = b"FacWalk V101  ".to_vec();
        for n in [2u32, 1, 0, 3, 2, 3, 2, 0, 1, 0, 1, 0, 2, 0, 0] {
            bytes.extend(n.to_le_bytes());
        }
        let (width, height, grid) = parse_grid(0xb8020000, &bytes)?;
        assert_eq!((width, height), (3, 2));
        assert_eq!(
            grid,
            [
                u32::MAX,
                u32::MAX,
                0xba021004,
                0xba021002,
                u32::MAX,
                u32::MAX
            ]
        );
        bytes.pop();
        assert!(parse_grid(0xb8020000, &bytes).is_err());
        Ok(())
    }

    #[test]
    fn drag_direction_and_corner_pairs() {
        let r = bounds((38, 14), (30, 6));
        assert_eq!(r, (30, 6, 38, 14));
        assert_eq!(r, bounds((32, 7), (37, 12)));
        assert_eq!(junction(6, 0), &[Join::Post(1, 6), Join::Post(7, 5)]);
        assert_eq!(wall_art(0x10000000, 5, 7, 0), 0x10017811);
        assert_eq!(roof_art(10, r, 30, 6), 0xa051c000);
        assert_eq!(roof_art(10, r, 30, 10), 0xa0508011);
        assert_eq!(roof_art(10, r, 34, 14), 0xa0504011);
        assert_eq!(bounds((10, 6), (10, 14)), (10, 6, 10, 14));
    }

    #[test]
    fn roof_quadrants_join_at_corners_and_edges() {
        for (left, right, merged) in [
            (0, 7, 2),
            (4, 9, 10),
            (1, 11, 8),
            (10, 2, 8),
            (9, 7, 11),
            (11, 4, 12),
        ] {
            assert_eq!(join_roof(left, right), merged);
            assert_eq!(join_roof(right, left), merged);
        }
        assert_eq!(join_roof(0, 9), 6);
        assert_eq!(join_roof(9, 0), 5);
        assert_eq!(join_roof(join_roof(0, 4), join_roof(9, 7)), 8);
    }

    #[test]
    fn insert_roof_preserves_scripts_and_block_mask() -> Result<()> {
        let mut a = Assets::default();
        let mut m = map()?;
        let mut s = Sector::decode(Sector::blank(), 0, 0, &mut a, &mut m.protos)?;
        s.change_script(index(4, 5), Some(1234))?;
        let before = s.bytes.clone();
        set_roof(&mut s, 62, 62, u32::MAX);
        assert_eq!(s.bytes, before);
        let flag = s.tiles + 4 * TILES;
        set_roof(&mut s, 62, 62, 0xa0504011);
        set_roof(&mut s, 58, 62, 0xa0500011);
        assert_eq!(&s.bytes[flag + 1028..], &before[flag + 4..]);
        m.sectors.insert(0, Ok(s));
        assert_eq!(m.roof(&mut a, 63, 63), Some(0xa0504011));
        assert_eq!(m.roof(&mut a, 58, 60), Some(0xa0500011));
        assert_eq!(m.roof(&mut a, 0, 0), None);
        assert_eq!(m.script(&mut a, 4, 5), Some(1234));
        m.set_script(&mut a, 4, 5, Some(5678))?;
        m.set_blocked(&mut a, 7, 3, true)?;
        let bytes = m.sector(&mut a, 0, 0)?.bytes.clone();
        m.sectors
            .insert(0, Ok(Sector::decode(bytes, 0, 0, &mut a, &mut m.protos)?));
        assert_eq!(m.script(&mut a, 4, 5), Some(5678));
        assert!(m.blocked(&mut a, 7, 3));
        Ok(())
    }

    #[test]
    fn corner_records_keep_creation_order_after_art_change_and_reload() -> Result<()> {
        let mut a = Assets::default();
        let mut m = map()?;
        let mut sector = Sector::decode(Sector::blank(), 0, 0, &mut a, &mut m.protos)?;
        sector.dirty = true;
        m.sectors.insert(0, Ok(sector));
        m.protos.defaults.insert(
            1024,
            Object {
                kind: 0,
                proto: 1024,
                art: 0x10003011,
                flags: 0x4000,
                ..Object::blank()
            },
        );
        // Village wall, SE and NW corners. The second post precedes
        // the first only on the side facing the camera.
        for (x, arts) in [
            (14, [0x10011811, 0x1000e800]),
            (6, [0x10018800, 0x10017811]),
        ] {
            for art in arts {
                m.place(&mut a, x, x, 1024, art)?;
            }
        }
        let s = m.sector(&mut a, 0, 0)?;
        let expected = [0x10018800, 0x10017811, 0x1000e800, 0x10011811];
        let arts = |s: &Sector| s.objects.iter().map(|o| o.art).collect::<Vec<_>>();
        assert_eq!(arts(s), expected);
        assert_eq!(s.ordinals, [None; 4]);
        let mut restored = Sector::decode(s.bytes.clone(), 0, 0, &mut a, &mut m.protos)?;
        assert_eq!(arts(&restored), expected);
        restored.remove_object(1)?;
        assert_eq!(restored.ordinals, [Some(0), Some(2), Some(3)]);
        let restored = Sector::decode(restored.bytes, 0, 0, &mut a, &mut m.protos)?;
        assert_eq!(arts(&restored), [expected[0], expected[2], expected[3]]);
        Ok(())
    }

    #[test]
    fn opening_clicks_use_the_selected_panel_and_retain_empty_frames() -> Result<()> {
        // ART presence, not successful image decoding, controls the tool.
        let tmp = tempfile::tempdir()?;
        let data = tmp.path().join("data");
        for folder in ["art/wall", "art/portal", "proto"] {
            std::fs::create_dir_all(data.join(folder))?;
        }
        std::fs::write(
            data.join("art/wall/structure.mes"),
            b"{0}{abc0 abc0 dir NUL}\n{1}{xyz0 xyz0 dir NUL}",
        )?;
        std::fs::write(
            data.join("art/portal/portal.mes"),
            b"{1001}{abcf4au1.art 2036}\n{1002}{abcf4bu1.art 2036}",
        )?;
        for file in [
            "wall/abcd4au0.art",
            "wall/abcd4bu0.art",
            "wall/abcd3au0.art",
            "wall/abcd3au1.art",
            "wall/xyzd4au0.art",
            "wall/abcw4au1.art",
            "portal/abcf4au1.art",
            "portal/abcf4bu1.art",
        ] {
            std::fs::write(data.join("art").join(file), [])?;
        }
        for (kind, proto, art) in [(0, 1024, 0x10003011), (1, 2036, 0x34781811)] {
            std::fs::write(
                data.join(format!("proto/{proto:06} - fixture.pro")),
                instances::tests::prototype_bytes(kind, proto, art)?,
            )?;
        }
        let mut a = Assets::open(tmp.path(), "")?;
        let mut m = map()?;
        for sx in 0..=1 {
            let mut s = Sector::decode(Sector::blank(), sx, 0, &mut a, &mut m.protos)?;
            s.dirty = true;
            m.sectors.insert(sector_id(sx, 0), Ok(s));
        }
        for (x, piece) in (61..=65).zip([0, 21, 22, 23, 0]) {
            m.place(&mut a, x, 15, 1024, wall_art(0x10000000, piece, 3, 3))?;
        }
        let snapshot = |m: &mut Map, a: &mut Assets| -> Result<_> {
            Ok([
                m.sector(a, 0, 0)?.bytes.clone(),
                m.sector(a, 1, 0)?.bytes.clone(),
            ])
        };
        let before = snapshot(&mut m, &mut a)?;
        for x in [62, 64] {
            let jamb = object(&mut m, &mut a, (x, 15), 0).unwrap().1;
            opening(&mut m, &mut a, 5, jamb)?;
            assert_eq!(snapshot(&mut m, &mut a)?, before);
        }
        // A center click wraps to the next existing variant. It does not
        // change FLAGS on a panel that had no portal.
        let center = object(&mut m, &mut a, (63, 15), 0).unwrap().1;
        opening(&mut m, &mut a, 5, center)?;
        let changed = object(&mut m, &mut a, (63, 15), 0).unwrap().1;
        assert_eq!(changed.art, wall_art(0x10000000, 22, 3, 0));
        assert_eq!(changed.flags, center.flags);
        for (x, piece) in (62..=65).zip(12..=15) {
            m.place(&mut a, x, 16, 1024, wall_art(0x10000000, piece, 3, 0))?;
        }
        let center = object(&mut m, &mut a, (63, 16), 0).unwrap().1;
        opening(&mut m, &mut a, 11, center)?;
        for (x, piece) in (62..=65).zip(12..=15) {
            let point = (x, 16);
            assert_eq!(
                object(&mut m, &mut a, point, 0).unwrap().1.art,
                wall_art(0x10000000, piece, 3, 1)
            );
            assert!(object(&mut m, &mut a, point, 1).is_none());
        }

        // The left jamb is brick and the right one faces away.
        let row = [
            (61, 0x10000000, 3),
            (62, 0x10100000, 3),
            (63, 0x10000000, 3),
            (64, 0x10000000, 7),
        ];
        for (x, base, rot) in row {
            m.place(&mut a, x, 17, 1024, wall_art(base, 0, rot, 0))?;
        }
        for x in [63, 62] {
            let w = object(&mut m, &mut a, (x, 17), 0).unwrap().1;
            opening(&mut m, &mut a, 5, w)?;
        }
        for ((x, base, rot), piece) in row.into_iter().zip(24..=27) {
            assert_eq!(
                object(&mut m, &mut a, (x, 17), 0).unwrap().1.art,
                wall_art(base, piece, rot, 0)
            );
            assert!(object(&mut m, &mut a, (x, 17), 1).is_none());
        }

        // Cycling a broken opening leaves straight segments and gaps intact.
        for (x, piece) in [(62, 0), (63, 22)] {
            m.place(&mut a, x, 18, 1024, wall_art(0x10000000, piece, 3, 0))?;
        }
        let w = object(&mut m, &mut a, (63, 18), 0).unwrap().1;
        opening(&mut m, &mut a, 5, w)?;
        for (x, piece) in [(62, 0), (63, 22)] {
            assert_eq!(
                object(&mut m, &mut a, (x, 18), 0).unwrap().1.art,
                wall_art(0x10000000, piece, 3, 1)
            );
        }
        assert!(object(&mut m, &mut a, (64, 18), 0).is_none());

        // The break crosses a sector boundary. There is only a perpendicular
        // wall and two overlapping windows on the far side of the break.
        m.place(&mut a, 63, 24, 1024, wall_art(0x10000000, 0, 3, 0))?;
        let transverse = wall_art(0x10100000, 0, 1, 0);
        m.place(&mut a, 64, 24, 1024, transverse)?;
        for art in [0x34781811, 0x34780800] {
            m.place(&mut a, 64, 24, 2036, art)?;
        }
        let (index, hit) = object(&mut m, &mut a, (63, 24), 0).unwrap();
        break_wall(&mut m, &mut a, hit, index)?;
        let bytes = m.sector(&mut a, 1, 0)?.bytes.clone();
        let reloaded = Sector::decode(bytes, 1, 0, &mut a, &mut m.protos)?;
        let broken: Vec<_> = reloaded
            .objects
            .iter()
            .filter(|o| o.y == 24 && o.kind == 1)
            .collect();
        assert_eq!(broken.len(), 2);
        assert!(broken.iter().all(|o| o.art & 0x200 != 0));
        assert_eq!(
            object(&mut m, &mut a, (64, 24), 0).unwrap().1.art,
            transverse
        );
        Ok(())
    }

    #[test]
    fn removing_an_empty_opening_at_a_junction_closes_the_whole_span() -> Result<()> {
        let mut a = Assets::default();
        for (first, width) in DOORS.into_iter().chain(WINDOWS).chain(ARCHES) {
            let mut m = map()?;
            for sx in 0..=1 {
                let mut sector = Sector::decode(Sector::blank(), sx, 0, &mut a, &mut m.protos)?;
                sector.dirty = true;
                m.sectors.insert(sector_id(sx, 0), Ok(sector));
            }
            m.protos.defaults.insert(
                1024,
                Object {
                    kind: 0,
                    proto: 1024,
                    art: 0x10003011,
                    ..Object::blank()
                },
            );
            for i in 0..width {
                m.place(
                    &mut a,
                    62 + i as i32,
                    18,
                    1024,
                    wall_art(0x10000000, first + i, 3, 1),
                )?;
            }
            // Cross the opening with another wall in the other direction.
            m.place(&mut a, 63, 18, 1024, wall_art(0x10000000, 0, 1, 1))?;
            let ground = ground::Ground::load(&mut a);
            Builder {
                map: &mut m,
                a: &mut a,
                proto: 1024,
                art: 0x10000000,
                interior: 0,
                exterior: 0,
                ground,
            }
            .replace((63, 18), None)?;
            for sx in 0..=1 {
                let bytes = m.sector(&mut a, sx, 0)?.bytes.clone();
                let reloaded = Sector::decode(bytes, sx, 0, &mut a, &mut m.protos)?;
                assert_eq!(
                    reloaded.objects.len(),
                    if sx == 0 { 1 } else { width as usize - 2 }
                );
                for wall in reloaded.objects {
                    assert_ne!(wall.x, 63);
                    assert_eq!(
                        wall.art,
                        wall_art(0x10000000, 0, 3, 0),
                        "opening {first}, x={}",
                        wall.x
                    );
                }
            }
        }
        Ok(())
    }

    #[test]
    fn closing_window_keeps_adjacent_records_and_ordinals() -> Result<()> {
        let mut a = Assets::default();
        let mut m = map()?;
        let mut sector = Sector::decode(Sector::blank(), 0, 0, &mut a, &mut m.protos)?;
        sector.dirty = true;
        m.sectors.insert(0, Ok(sector));
        for (kind, proto, art) in [
            (0, 1024, 0x10003011),
            (1, 2036, 0x34781811),
            (3, 4030, 0x40400140),
        ] {
            m.protos.defaults.insert(
                proto,
                Object {
                    kind,
                    proto,
                    art,
                    ..Object::blank()
                },
            );
        }
        for x in 12..=14 {
            m.place(
                &mut a,
                x,
                14,
                1024,
                wall_art(0x10000000, (x - 3) as u32, 3, 0),
            )?;
        }
        m.place(&mut a, 13, 14, 2036, 0x34781811)?;
        m.place(&mut a, 15, 14, 4030, 0x40400140)?;
        let saved = m.sector(&mut a, 0, 0)?.bytes.clone();
        let mut loaded = Sector::decode(saved, 0, 0, &mut a, &mut m.protos)?;
        loaded.dirty = true;
        m.sectors.insert(0, Ok(loaded));
        let window = object(&mut m, &mut a, (13, 14), 1).unwrap().1;
        m.selected = Some(window);
        m.delete_from_menu(&mut a, 13, 14)?;
        assert!(m.selected.is_none());
        let sector = m.sector(&mut a, 0, 0)?;
        assert_eq!(sector.ordinals, [Some(0), Some(1), Some(3), Some(4)]);
        let reloaded = Sector::decode(sector.bytes.clone(), 0, 0, &mut a, &mut m.protos)?;
        assert_eq!(
            reloaded
                .objects
                .iter()
                .map(|o| (o.x, o.art))
                .collect::<Vec<_>>(),
            [
                (12, 0x10001811),
                (13, 0x10001811),
                (14, 0x10001811),
                (15, 0x40400140)
            ]
        );
        Ok(())
    }

    #[test]
    fn portal_menu_assigns_one_id_without_marking_map_edited() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let mut a = Assets::default();
        let mut m = map()?;
        m.protos.defaults.insert(
            2028,
            Object {
                kind: 1,
                proto: 2028,
                art: 0x31602c00,
                flags: 0x4000,
                ..Object::blank()
            },
        );
        let sector = Sector::decode(Sector::blank(), 0, 0, &mut a, &mut m.protos)?;
        m.sectors.insert(0, Ok(sector));
        m.place(&mut a, 10, 12, 2028, 0x31602c00)?;
        m.save(tmp.path())?;
        let path = tmp.path().join("maps/build-test/0.sec");
        let before = std::fs::read(&path)?;
        assert_eq!(m.menu_instance(&mut a, 10, 12, true)?.id_label(), None);
        assert!(!m.sector(&mut a, 0, 0)?.needs_write());
        let id = m.menu_instance(&mut a, 10, 12, false)?.object_id();
        assert_eq!(id[0], 2);
        assert_eq!(id[15] >> 4, 4);
        assert_eq!(id[16] >> 6, 2);
        m.flush_clean();
        let edit = m.menu_instance(&mut a, 10, 12, false)?;
        assert_eq!(edit.object_id(), id);
        m.update_instance(&mut a, edit)?;
        assert!(!m.dirty());
        assert_eq!(std::fs::read(&path)?, before);
        m.save(tmp.path())?;
        let sector = Sector::decode(std::fs::read(path)?, 0, 0, &mut a, &mut m.protos)?;
        m.sectors.insert(0, Ok(sector));
        assert_eq!(m.instance(&mut a, 10, 12)?.object_id(), id);
        assert!(!m.sector(&mut a, 0, 0)?.needs_write());
        Ok(())
    }

    #[test]
    fn built_walls_and_portals_write_explicit_flags() -> Result<()> {
        let mut a = Assets::default();
        let mut m = map()?;
        let mut sector = Sector::decode(Sector::blank(), 0, 0, &mut a, &mut m.protos)?;
        sector.dirty = true;
        m.sectors.insert(0, Ok(sector));
        for (kind, proto, art, flags) in [
            (0, 1021, 0x10502800, 0x4000),
            (1, 2028, 0x31602c00, 0x4000),
            (1, 2036, 0x33102800, 0x10),
        ] {
            m.protos.defaults.insert(
                proto,
                Object {
                    kind,
                    proto,
                    art,
                    flags,
                    ..Object::blank()
                },
            );
            m.place(&mut a, 10, 12, proto, art)?;
            let s = m.sector(&mut a, 0, 0)?;
            let i = s.objects.iter().position(|o| o.proto == proto).unwrap();
            let start = s.bytes.len() - 4 - s.object_bytes;
            let record = &s.bytes[start + s.records[i].start..start + s.records[i].end];
            assert_eq!(record.len(), 87);
            assert_eq!(&record[56..62], &[3, 0, 3, 0, 4, 0]);
            assert_eq!(&record[83..], &flags.to_le_bytes());
        }
        Ok(())
    }

    #[test]
    fn damage_traces_opposite_neighbors_for_every_rotation() {
        for r in 0..8 {
            let art = wall_art(0x10000000, 0, r, 3);
            let [(first, 0x80), (second, 0x400)] = damage_directions(art) else {
                panic!()
            };
            let expected = if r & 2 == 0 {
                [(63, 63), (63, 65)]
            } else {
                [(64, 64), (62, 64)]
            };
            assert_eq!(
                [adjacent((63, 64), first), adjacent((63, 64), second)],
                expected
            );
            assert_eq!(damaged(art | 0x80, 0x400), None);
        }
        for tool in [4, 5, 7, 11, 14] {
            assert!(targets_sprite(tool, false));
            assert!(!targets_sprite(tool, true));
        }
        assert!(!targets_sprite(12, false));
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_building_damage() -> Result<()> {
        use crate::render::{Renderer, View};
        let mut a = Assets::open(Path::new(&std::env::var("WORLDED_GAME")?), "Arcanum")?;
        let mut m = map()?;
        let style = 0x10500000;
        build(&mut m, &mut a, style, (58, 58, 70, 70))?;
        let v = View {
            x: 70,
            y: 64,
            width: 400,
            height: 300,
            roofs: false,
            ..Default::default()
        };
        let mut renderer = Renderer::default();
        renderer.draw(&mut m, &mut a, &v);
        let hit = (0..300)
            .find_map(|py| {
                (0..400).step_by(2).find_map(|px| {
                    renderer
                        .hit(&v, px, py)
                        .filter(|o| (o.x, o.y, o.kind) == (70, 64, 0) && v.pick(px, py) != (70, 64))
                })
            })
            .context("no raised wall pixel")?;
        assert!(!click(&mut m, &mut a, 7, None, false)?);
        assert!(click(&mut m, &mut a, 5, Some(hit), false)?);
        let door = object(&mut m, &mut a, (70, 64), 1).unwrap().1;
        assert!(!click(&mut m, &mut a, 14, Some(door), false)?);
        let panel = object(&mut m, &mut a, (70, 64), 0).unwrap().1;
        assert!(click(&mut m, &mut a, 7, Some(panel), false)?);
        assert!(object(&mut m, &mut a, (70, 64), 1).is_none());
        assert!(object(&mut m, &mut a, (70, 64), 0).is_none());
        for (y, mask) in [(63, 0x80), (65, 0x400)] {
            let edge = object(&mut m, &mut a, (70, y), 0).unwrap().1;
            assert_eq!(edge.art & 0x780, mask);
        }
        build(&mut m, &mut a, style, (10, 14, 18, 14))?;
        build(&mut m, &mut a, style, (14, 10, 14, 18))?;
        let crossing = m
            .objects(&mut a, 0, 0)
            .iter()
            .copied()
            .filter(|o| o.kind == 0 && (o.x, o.y) == (14, 14))
            .collect::<Vec<_>>();
        assert_eq!(crossing.len(), 2);
        click(&mut m, &mut a, 7, Some(crossing[1]), false)?;
        assert_eq!(object(&mut m, &mut a, (14, 14), 0).unwrap().1, crossing[0]);
        for (sx, sy) in [(0, 0), (1, 0), (1, 1)] {
            let sector = m.sector(&mut a, sx, sy)?.clone();
            let reloaded = Sector::decode(sector.bytes, sx, sy, &mut a, &mut m.protos)?;
            assert_eq!(sector.objects, reloaded.objects);
        }
        Ok(())
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_damage_opening_jambs() -> Result<()> {
        let mut a = Assets::open(Path::new(&std::env::var("WORLDED_GAME")?), "Arcanum")?;
        // Grey Stone - 3. Removing a jamb first rebuilds the opening.
        // The break then reaches the new panel and stops at its edge.
        for wide in [false, true] {
            let mut m = map()?;
            build(&mut m, &mut a, 0x10500000, (58, 58, 66, 66))?;
            let shift = i32::from(wide);
            for offset in 0..=shift {
                for (tool, point) in [(5, (66, 62 - offset)), (11, (63 - offset, 66))] {
                    let wall = object(&mut m, &mut a, point, 0).unwrap().1;
                    opening(&mut m, &mut a, tool, wall)?;
                }
            }
            for point in [(66, 61 - shift), (62 - shift, 66)] {
                let wall = object(&mut m, &mut a, point, 0).unwrap().1;
                damage(&mut m, &mut a, wall)?;
                assert!(object(&mut m, &mut a, point, 0).is_none());
            }
            for (point, expected) in [
                ((66, 60 - shift), 0x10502880),
                ((66, 62 - shift), if wide { 0x10556c00 } else { 0x10502c00 }),
                ((61 - shift, 66), 0x10501c11),
                ((63 - shift, 66), if wide { 0x10525891 } else { 0x10501891 }),
            ] {
                let wall = object(&mut m, &mut a, point, 0).unwrap().1;
                assert_eq!(wall.art, expected);
            }
            for point in [(66, 62), (63, 66)] {
                assert_eq!(object(&mut m, &mut a, point, 1).is_some(), wide);
                assert_eq!(object(&mut m, &mut a, point, 0).unwrap().1.flags, 0x4430);
            }
        }
        Ok(())
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_damage_npc() -> Result<()> {
        let mut a = Assets::open(Path::new(&std::env::var("WORLDED_GAME")?), "Arcanum")?;
        let mut m = map()?;
        let npc = crate::palette::objects(&mut a)
            .iter()
            .filter(|p| p.kind == 16)
            .map(|p| m.protos.load(&mut a, p.id))
            .find(|o| o.flags & 0x3200 == 0 && o.art >> 28 == 2)
            .context("no humanoid")?;
        for (x, flags) in [(22, 0), (23, 4), (24, 0x20000000)] {
            m.place(&mut a, x, 15, npc.proto, npc.art)?;
            let mut actor = m.instance(&mut a, x, 15)?;
            actor.set(218, flags)?;
            actor.set(219, 0)?;
            actor.set(20, 0)?;
            let hit = actor.obj;
            m.update_instance(&mut a, actor)?;
            assert!(click(&mut m, &mut a, 7, Some(hit), false)?);
            let dead = m.instance(&mut a, x, 15)?;
            assert_eq!(dead.get(29), 32000);
            assert_eq!(dead.get(19) & 0x404, 0x404);
            assert_eq!((dead.obj.art >> 6) & 31, 7);
            assert_eq!(dead.obj.art >> 14 & 31, a.frame_count(dead.obj.art)? - 1);
            let pool = m
                .objects(&mut a, 0, 0)
                .iter()
                .find(|o| (o.x, o.y, o.proto) == (x, 15, 4048));
            assert_eq!(pool.is_some(), flags == 0);
            if let Some(pool) = pool {
                assert_eq!(pool.art >> 14 & 31, a.frame_count(pool.art)? - 1);
            }
        }
        Ok(())
    }

    #[test]
    fn npc_death_records_survive_save_and_reload() -> Result<()> {
        let root = tempfile::tempdir()?;
        let data = root.path().join("data");
        let module = root.path().join("modules/sample");
        fs::create_dir_all(data.join("proto"))?;
        fs::create_dir_all(data.join("terrain"))?;
        fs::write(data.join("terrain/terrain.mes"), b"{0}{grass}")?;
        for (kind, proto, art) in [(16, 17087, 0x20002001), (3, 4048, 0x400003c0)] {
            let bytes = instances::tests::prototype_bytes(kind, proto, art)?;
            let mut record = instances::Record::parse(&bytes)?;
            if kind == 16 {
                let mut stats = vec![1];
                for v in [4_u32, 28, 37] {
                    stats.extend(v.to_le_bytes());
                }
                stats.resize(13 + 28 * 4, 0);
                stats[13 + 24 * 4..17 + 24 * 4].copy_from_slice(&170_i32.to_le_bytes());
                for v in [2_u32, 0xfffffff, 0] {
                    stats.extend(v.to_le_bytes());
                }
                record.set(220, stats)?;
                record.set(226, 2_i32.to_le_bytes().to_vec())?;
            } else {
                record.set(19, 0x400c34_i32.to_le_bytes().to_vec())?;
            }
            fs::write(
                data.join(format!("proto/{proto:06} - fixture.pro")),
                record.encode(),
            )?;
        }
        let mut a = Assets::open(root.path(), "sample")?;
        let mut m = map()?;
        let info = m.info.clone();
        for x in 14..=17 {
            m.place(&mut a, x, 15, 17087, 0x20002001)?;
            let mut actor = m.instance(&mut a, x, 15)?;
            match x {
                15 => actor.set(219, 0x200)?,
                16 => actor.set(29, 32000)?,
                17 => actor.set(218, 0x04000004)?,
                _ => (),
            }
            let hit = actor.obj;
            m.update_instance(&mut a, actor)?;
            damage(&mut m, &mut a, hit)?;
        }
        m.save(&module)?;
        let mut a = Assets::open(root.path(), "sample")?;
        let mut m = Map::open(&mut a, info)?;
        for x in 14..=17 {
            let actor = m.instance(&mut a, x, 15)?;
            assert_eq!(actor.get(29), 32000);
            assert_eq!(actor.get(19) & 0x404, 0x404);
            let record = instances::Record::parse(&actor.bytes()?)?;
            let notified = matches!(x, 14 | 17);
            assert_eq!(actor.obj.art & 15, u32::from(!notified));
            assert_eq!(record.values.contains_key(&226), x == 14);
            assert_eq!(actor.get(226), 2);
            for f in [220, 244, 281, 283] {
                assert_eq!(record.values.contains_key(&f), notified);
            }
            if notified {
                assert_eq!(record.values[&281], [0]);
                assert_eq!(record.values[&283], [0]);
                assert!((0..60).contains(&actor.get(244)));
                assert_eq!(actor.array(220)?[24].1, 170_i32.to_le_bytes());
            }
        }
        let sector = m.sector(&mut a, 0, 0)?;
        assert_eq!(sector.records.len(), 3);
        for (i, r) in sector.records.iter().enumerate() {
            assert_eq!(r.len(), 95);
            assert_eq!(sector.objects[i].proto, 4048);
            assert_eq!(sector.objects[i].x, 14 + i as i32);
            assert_eq!(sector.objects[i].flags, 0x400c34);
        }
        Ok(())
    }

    #[test]
    fn damage_respects_mirrored_end_caps() {
        for r in [1, 3, 5, 7] {
            let straight = wall_art(0x10000000, 0, r, 2);
            assert_eq!(damaged(straight, 0x480), None);
            assert_eq!(
                damaged(straight, 0x400),
                Some(wall_art(0x10000000, 0, r, 0) | 0x400)
            );
            let edge = wall_art(straight, 21, r, 0);
            assert_eq!(damaged(edge, 0x80).is_none(), r & 2 == 0);
            assert_eq!(damaged(edge, 0x400).is_none(), r & 2 != 0);
        }
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_double_door_preserves_opposite_jamb_flags() -> Result<()> {
        let mut a = Assets::open(Path::new(&std::env::var("WORLDED_GAME")?), "Arcanum")?;
        for dir in [-1, 1] {
            let mut m = map()?;
            build(&mut m, &mut a, 0x10000000, (58, 58, 66, 66))?;
            let before = m.sector(&mut a, 1, 0)?.bytes.clone();
            for point in [(66, 58), (66, 59)] {
                let wall = object(&mut m, &mut a, point, 0).unwrap().1;
                for tool in [5, 11, 14] {
                    assert!(click(&mut m, &mut a, tool, Some(wall), false)?);
                }
            }
            assert_eq!(m.sector(&mut a, 1, 0)?.bytes, before);
            for step in 0..3 {
                let wall = object(&mut m, &mut a, (66, 62 + dir * step), 0).unwrap().1;
                opening(&mut m, &mut a, 5, wall)?;
            }
            let start = if dir == -1 { 59 } else { 60 };
            for i in 0..6 {
                let y = start + i;
                let wall = object(&mut m, &mut a, (66, y), 0).unwrap().1;
                assert_eq!(wall.art >> 14 & 63, (28 + i) as u32);
                assert_eq!(
                    wall.flags & 0x430,
                    if (0..3).contains(&((y - 62) * dir)) {
                        0x430
                    } else {
                        0
                    }
                );
            }
        }
        Ok(())
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_shrinking_mixed_openings_uses_the_erased_jamb_for_portals() -> Result<()> {
        let mut a = Assets::open(Path::new(&std::env::var("WORLDED_GAME")?), "Arcanum")?;
        for (rotation, first, expected) in [(5, 24, 0x32482c00), (3, 12, 0x34781811)] {
            let mut m = map()?;
            let at = |p| if rotation == 5 { (66, p) } else { (p, 66) };
            for (i, (material, r)) in [
                (0, rotation),
                (1, rotation),
                (0, rotation ^ 4),
                (0, rotation),
            ]
            .into_iter()
            .enumerate()
            {
                let (x, y) = at(61 + i as i32);
                m.place(
                    &mut a,
                    x,
                    y,
                    1024,
                    wall_art(0x10000000 | material << 20, first + i as u32, r, 0),
                )?;
            }
            let jamb = object(&mut m, &mut a, at(61), 0).unwrap().1;
            erase_wall(&mut m, &mut a, jamb, false)?;
            let center = object(&mut m, &mut a, at(63), 0).unwrap().1;
            assert_eq!(center.art >> 11 & 7, rotation ^ 4);
            assert_eq!(object(&mut m, &mut a, at(63), 1).unwrap().1.art, expected);
        }
        Ok(())
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_shrink_openings_from_either_jamb() -> Result<()> {
        let mut a = Assets::open(Path::new(&std::env::var("WORLDED_GAME")?), "Arcanum")?;
        for low in [true, false] {
            let mut m = map()?;
            build(&mut m, &mut a, 0x10000000, (58, 58, 66, 66))?;
            for i in 0..3 {
                for (tool, point) in [(5, (66, 62 - i)), (11, (63 - i, 66))] {
                    let wall = object(&mut m, &mut a, point, 0).unwrap().1;
                    opening(&mut m, &mut a, tool, wall)?;
                }
            }
            for i in 0..3 {
                for (door, edge, width, base) in [
                    (true, 59, [4, 3, 0][i], [24, 21, 0][i]),
                    (false, 60, [4, 3, 0][i], [12, 9, 0][i]),
                ] {
                    let rotation = if door { 5 } else { 3 };
                    let click_at = if low { edge + i as i32 } else { 64 - i as i32 };
                    let at = |p| if door { (66, p) } else { (p, 66) };
                    let jamb = object(&mut m, &mut a, at(click_at), 0).unwrap().1;
                    erase_wall(&mut m, &mut a, jamb, false)?;
                    let first = if low { click_at + 1 } else { 60 };
                    for p in edge..=64 {
                        let j = p - first;
                        let piece = if (0..width).contains(&j) {
                            (base + j) as u32
                        } else {
                            0
                        };
                        let wall = object(&mut m, &mut a, at(p), 0).unwrap().1;
                        assert_eq!(wall.art, wall_art(0x10000000, piece, rotation, 0));
                        assert_eq!(
                            object(&mut m, &mut a, at(p), 1).is_some(),
                            j > 0 && j < width - 1
                        );
                    }
                }
            }
        }
        Ok(())
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_roof_and_portal_pixel_targets() -> Result<()> {
        use crate::render::{Renderer, View};
        let mut a = Assets::open(Path::new(&std::env::var("WORLDED_GAME")?), "Arcanum")?;
        let mut m = map()?;
        build(&mut m, &mut a, 0x10000000, (58, 58, 66, 66))?;
        let mut renderer = Renderer::default();
        let mut view = View {
            x: 64,
            y: 64,
            width: 960,
            height: 680,
            ..Default::default()
        };
        // Same cursor coordinates relative to the map center as the
        // original's click sequence on the Village room in Atelier.
        for (tool, dx, dy, expected) in [
            (5, -160, -20, (66, 62, 0)),
            (11, 160, -20, (63, 66, 0)),
            (14, 183, -173, (58, 62, 0)),
            (7, -177, 7, (66, 62, 1)),
            (7, 156, -20, (63, 66, 1)),
            (7, 156, -20, (63, 66, 1)),
        ] {
            renderer.draw(&mut m, &mut a, &view);
            let (px, py) = (480 + dx, 340 + dy);
            assert_eq!(renderer.roof_at(&view, &mut m, &mut a, px, py), None);
            let hit = renderer
                .hit(&view, px, py)
                .context("missed construction target")?;
            assert_eq!((hit.x, hit.y, hit.kind), expected);
            assert!(click(&mut m, &mut a, tool, Some(hit), false)?);
        }
        assert!(object(&mut m, &mut a, (66, 62), 0).is_none());
        assert!(object(&mut m, &mut a, (66, 62), 1).is_none());
        for y in [61, 63] {
            assert_eq!(
                object(&mut m, &mut a, (66, y), 0).unwrap().1.art,
                0x10002800
            );
        }
        let (index, window) = object(&mut m, &mut a, (63, 66), 1).unwrap();
        assert_eq!(window.art, 0x34781a11);
        assert_eq!(m.instance_at(&mut a, 0, 1, index)?.get(46), 0x82);
        let point = (58, 62);
        assert_eq!(object(&mut m, &mut a, point, 0).unwrap().1.art, 0x1008c800);
        for (roofs, art) in [(false, 0x1008c900), (true, 0x1008c800)] {
            view.roofs = roofs;
            renderer.draw(&mut m, &mut a, &view);
            let hit = renderer.hit(&view, 663, 167);
            assert!(click(&mut m, &mut a, 14, hit, false)?);
            assert_eq!(object(&mut m, &mut a, point, 0).unwrap().1.art, art);
        }
        Ok(())
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_shared_walls_through_openings() -> Result<()> {
        let mut a = Assets::open(Path::new(&std::env::var("WORLDED_GAME")?), "Arcanum")?;
        let style = 0x10000000;
        // The same layout as the four-sector WorldEd fixture, shifted by
        // seven sectors in each direction. Keep the serialized object order.
        for center in [62, 63] {
            let mut m = map()?;
            build(&mut m, &mut a, style, (58, 58, 66, 66))?;
            for (tool, point) in [(5, (66, center - 1)), (11, (center, 66))] {
                let wall = object(&mut m, &mut a, point, 0).unwrap().1;
                opening(&mut m, &mut a, tool, wall)?;
                assert!(object(&mut m, &mut a, point, 1).is_some());
            }
            build(&mut m, &mut a, style, (66, 62, 70, 66))?;
            build(&mut m, &mut a, style, (62, 66, 70, 70))?;
            let saved = m.sector(&mut a, 0, 1)?.bytes.clone();
            let sector = Sector::decode(saved, 0, 1, &mut a, &mut m.protos)?;
            let walls = |x, y| {
                sector
                    .objects
                    .iter()
                    .filter(|o| o.kind == 0 && (o.x, o.y) == (x, y))
                    .map(|o| (o.art >> 11 & 7, o.art >> 14 & 63))
                    .collect::<Vec<_>>()
            };
            assert!(object(&mut m, &mut a, (center, 66), 1).is_none());
            if center == 63 {
                assert!(walls(62, 66).is_empty());
                assert!(walls(63, 66).is_empty());
                assert_eq!(walls(61, 66), [(3, 2)]);
                assert_eq!(walls(62, 67), [(1, 1)]);
            } else {
                assert_eq!(walls(62, 66), [(1, 0), (7, 0)]);
                assert_eq!(walls(63, 66), [(3, 0)]);
            }
            build(&mut m, &mut a, style, (62, 58, 62, 70))?;
            build(&mut m, &mut a, style, (58, 62, 70, 62))?;
            assert!(object(&mut m, &mut a, (66, center - 1), 1).is_none());
            let saved = m.sector(&mut a, 1, 1)?.bytes.clone();
            let sector = Sector::decode(saved, 1, 1, &mut a, &mut m.protos)?;
            assert_eq!(
                sector
                    .objects
                    .iter()
                    .filter(|o| o.kind == 0 && (o.x, o.y) == (70, 70))
                    .map(|o| o.art)
                    .collect::<Vec<_>>(),
                [0x1000e800, 0x10011811]
            );
        }
        Ok(())
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_junctions_and_eraser() -> Result<()> {
        let mut a = Assets::open(Path::new(&std::env::var("WORLDED_GAME")?), "Arcanum")?;
        let mut m = map()?;
        let style = 0x10000000;
        build(&mut m, &mut a, style, (10, 14, 18, 14))?;
        build(&mut m, &mut a, style, (14, 10, 14, 18))?;
        let walls = |m: &mut Map, a: &mut Assets, p: Point| {
            let mut pieces = m
                .objects(a, p.0 >> 6, p.1 >> 6)
                .iter()
                .filter(|o| o.kind == 0 && (o.x, o.y) == p)
                .map(|o| (o.art >> 11 & 7, o.art >> 14 & 63))
                .collect::<Vec<_>>();
            pieces.sort_unstable();
            pieces
        };
        assert_eq!(walls(&mut m, &mut a, (14, 14)), [(3, 0), (5, 0)]);
        assert_eq!(walls(&mut m, &mut a, (10, 14)), [(3, 8)]);
        assert_eq!(walls(&mut m, &mut a, (14, 18)), [(5, 7)]);
        assert_eq!(m.roof(&mut a, 14, 14), None);
        build(&mut m, &mut a, style, (6, 6, 22, 22))?;
        assert!(walls(&mut m, &mut a, (14, 14)).is_empty());
        assert_eq!(walls(&mut m, &mut a, (6, 6)), [(1, 6), (7, 5)]);
        for y in [14, 13] {
            let wall = object(&mut m, &mut a, (22, y), 0).unwrap().1;
            opening(&mut m, &mut a, 5, wall)?;
        }
        let jamb = object(&mut m, &mut a, (22, 12), 0).unwrap().1;
        erase_wall(&mut m, &mut a, jamb, false)?;
        assert_eq!(walls(&mut m, &mut a, (22, 12)), [(5, 0)]);
        assert_eq!(walls(&mut m, &mut a, (22, 13)), [(5, 21)]);
        let door = object(&mut m, &mut a, (22, 14), 1).unwrap().1;
        erase_wall(&mut m, &mut a, door, true)?;
        assert!(walls(&mut m, &mut a, (22, 14)).is_empty());
        assert!(object(&mut m, &mut a, (22, 14), 1).is_none());
        assert_eq!(walls(&mut m, &mut a, (22, 13)), [(5, 0)]);
        build(&mut m, &mut a, style, (22, 6, 34, 22))?;
        assert_eq!(walls(&mut m, &mut a, (22, 6)), [(1, 0), (7, 0)]);
        assert_eq!(walls(&mut m, &mut a, (22, 10)), [(1, 0)]);
        assert_eq!(m.roof(&mut a, 22, 10), Some(0xa0520000));
        build(&mut m, &mut a, 0x10800000, (6, 6, 22, 22))?;
        assert_eq!(m.roof(&mut a, 10, 10), None);
        for (art, _) in crate::palette::art_choices(&mut a, 12) {
            let (w, h, cells) = facade_grid(&mut a, art)?;
            assert_eq!(cells.len(), (w * h) as usize);
            assert!(cells.iter().any(|&cell| cell != u32::MAX));
        }
        facade(&mut m, &mut a, 0xb0000000, (0, 0))?;
        assert_eq!(m.tile(&mut a, 4, 4), Some(0xb6000801));
        Ok(())
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_building_mixed_styles_and_damage_across_sectors() -> Result<()> {
        let mut a = Assets::open(Path::new(&std::env::var("WORLDED_GAME")?), "Arcanum")?;
        let mut tested = 0;
        for (art, label) in crate::palette::art_choices(&mut a, 4) {
            if structure(&mut a, art)?
                .split_whitespace()
                .any(|token| token == "/fence")
            {
                continue;
            }
            let mut m = map()?;
            build(&mut m, &mut a, 0x10500000, (54, 54, 70, 70))?;
            for (tool, point) in [
                (5, (70, 59)),
                (5, (70, 60)),
                (11, (70, 65)),
                (11, (70, 64)),
                (14, (64, 70)),
            ] {
                let w = object(&mut m, &mut a, point, 0).unwrap().1;
                opening(&mut m, &mut a, tool, w)?;
            }
            let keep = object(&mut m, &mut a, (70, 59), 1).context("door")?.1;
            build(&mut m, &mut a, art, (70, 64, 78, 70)).with_context(|| label.clone())?;
            assert_eq!(object(&mut m, &mut a, (70, 59), 1).unwrap().1, keep);
            let hit = object(&mut m, &mut a, (70, 60), 0).unwrap().1;
            damage(&mut m, &mut a, hit)?;
            assert!(object(&mut m, &mut a, (70, 60), 1).is_none());
            for sy in 0..=1 {
                let bytes = m.sector(&mut a, 1, sy)?.bytes.clone();
                let sector = Sector::decode(bytes, 1, sy, &mut a, &mut m.protos)?;
                for portal in sector.objects.iter().filter(|o| o.kind == 1) {
                    assert!(
                        sector
                            .objects
                            .iter()
                            .any(|w| w.kind == 0 && (w.x, w.y) == (portal.x, portal.y)),
                        "{label} {:?}",
                        portal
                    );
                }
            }
            tested += 1;
        }
        ensure!(tested > 1, "No structure choices");
        eprintln!("{tested} building styles");
        Ok(())
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_building_preview() -> Result<()> {
        let mut a = Assets::open(Path::new(&std::env::var("WORLDED_GAME")?), "Arcanum")?;
        let mut m = map()?;
        let proto = m.protos.load(&mut a, 3044);
        m.place(&mut a, 65, 66, 3044, proto.art)?;
        let mut draft = m.checkpoint();
        plan_room(&mut draft, &mut a, 0x10000000, (58, 58, 70, 70), true)?;
        assert!(draft
            .checked_objects(&mut a, 1, 1)?
            .iter()
            .any(|o| o.proto == 3044));
        assert!(opening_target(&mut m, &mut a, (70, 64), None).is_none());
        for (tool, point, anchor) in [
            (5, (69, 64), (70, 64)),
            (11, (57, 64), (58, 64)),
            (14, (64, 59), (64, 58)),
        ] {
            let w = opening_target(&mut draft, &mut a, point, None).unwrap();
            assert_eq!((w.x, w.y), anchor);
            assert!(click(&mut draft, &mut a, tool, Some(w), false)?);
        }
        assert_eq!(
            object(&mut draft, &mut a, (70, 64), 1).unwrap().1.proto,
            2028
        );
        assert_eq!(
            object(&mut draft, &mut a, (58, 64), 1).unwrap().1.proto,
            2036
        );
        assert_eq!(
            object(&mut draft, &mut a, (64, 58), 0).unwrap().1.art,
            0x1008f811
        );
        Ok(())
    }
    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_building() -> Result<()> {
        let mut a = Assets::open(Path::new(&std::env::var("WORLDED_GAME")?), "Arcanum")?;
        let mut m = map()?;
        let style = 0x10000000;
        apply(&mut m, &mut a, 4, style, (58, 58), (70, 70), true)?;
        assert_eq!(m.roof(&mut a, 58, 58), Some(0xa051c000));
        assert_eq!(m.roof(&mut a, 70, 70), Some(0xa0510000));
        assert_eq!(m.tile(&mut a, 64, 64).unwrap() & 0xffff0000, 0x01860000);
        for (tool, p) in [(5, (70, 64)), (11, (58, 64)), (14, (64, 58)), (4, (64, 70))] {
            let wall = object(&mut m, &mut a, p, 0).unwrap().1;
            click(&mut m, &mut a, tool, Some(wall), false)?;
        }
        let door = object(&mut m, &mut a, (70, 64), 1).unwrap().1;
        // The first wall style has no damaged interior art.
        let panel = object(&mut m, &mut a, (70, 64), 0).unwrap().1;
        click(&mut m, &mut a, 7, Some(panel), false)?;
        assert_eq!(object(&mut m, &mut a, (70, 64), 0).unwrap().1, panel);
        assert_eq!(object(&mut m, &mut a, (70, 64), 1).unwrap().1, door);
        assert_eq!((door.proto, door.art), (2028, 0x32482c00));
        let window = object(&mut m, &mut a, (58, 64), 1).unwrap().1;
        assert_eq!((window.proto, window.art), (2036, 0x33c80800));
        let passage = object(&mut m, &mut a, (64, 58), 0).unwrap().1;
        assert_eq!(passage.art, 0x1008f811);
        for (tool, p) in [
            (5, (70, 63)),
            (11, (58, 65)),
            (11, (58, 66)),
            (14, (65, 58)),
            (14, (66, 58)),
        ] {
            let wall = object(&mut m, &mut a, p, 0).unwrap().1;
            click(&mut m, &mut a, tool, Some(wall), false)?;
        }
        assert_eq!(
            object(&mut m, &mut a, (58, 65), 0).unwrap().1.art >> 14 & 63,
            18
        );
        assert!(object(&mut m, &mut a, (70, 63), 1).is_some());
        let door = object(&mut m, &mut a, (70, 63), 1).unwrap().1;
        click(&mut m, &mut a, 7, Some(door), false)?;
        assert!(object(&mut m, &mut a, (70, 63), 1).is_none());
        assert!(object(&mut m, &mut a, (70, 63), 0).is_none());
        assert!(object(&mut m, &mut a, (70, 64), 1).is_none());
        for y in [62, 64, 65] {
            assert_eq!(
                object(&mut m, &mut a, (70, y), 0).unwrap().1.art,
                0x10002800
            );
        }
        apply(&mut m, &mut a, 4, style, (70, 58), (82, 70), true)?;
        assert_eq!(m.roof(&mut a, 70, 62), Some(0xa0520000));
        assert_eq!(
            m.objects(&mut a, 1, 1)
                .iter()
                .filter(|o| o.x == 70 && o.y == 66 && o.kind == 0)
                .count(),
            1
        );
        let facade = 0xb0000000;
        apply(&mut m, &mut a, 12, facade, (22, 22), (22, 22), false)?;
        let frame = m.tile(&mut a, 26, 26).unwrap();
        assert_eq!(frame, 0xb6000801);
        a.tile(frame)?;
        for sy in 0..2 {
            for sx in 0..2 {
                let s = m.sector(&mut a, sx, sy)?;
                let saved = s.bytes.clone();
                let expected = s
                    .objects
                    .iter()
                    .map(|o| (o.x, o.y, o.proto, o.art, o.flags))
                    .collect::<Vec<_>>();
                let parsed = Sector::decode(saved, sx, sy, &mut a, &mut m.protos)?;
                assert_eq!(
                    parsed
                        .objects
                        .iter()
                        .map(|o| (o.x, o.y, o.proto, o.art, o.flags))
                        .collect::<Vec<_>>(),
                    expected
                );
            }
        }
        Ok(())
    }
}
