//! Offline map checks shared by the editor and stdio tools.
use super::*;
use crate::{
    assets::{tile_indices, tile_path},
    document::ScriptData,
    native, scripts,
};
use serde::Serialize;

type Tile = (i32, i32);
const AROUND: [Tile; 4] = [(-1, 0), (0, 1), (1, 0), (0, -1)];

#[derive(Debug, Clone, Serialize)]
pub struct Issue {
    pub code: &'static str,
    pub message: String,
    pub error: bool,
    pub tile: Option<Tile>,
    pub script: Option<i32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub repair: Option<(u32, u32)>,
}
#[derive(Default, Serialize)]
pub struct Report {
    pub sectors: usize,
    pub objects: usize,
    pub errors: usize,
    pub warnings: usize,
    pub issues: Vec<Issue>,
    pub omitted: usize,
}
impl Report {
    fn push(
        &mut self,
        code: &'static str,
        message: String,
        error: bool,
        tile: Option<Tile>,
        script: Option<i32>,
    ) {
        if error {
            self.errors += 1;
        } else {
            self.warnings += 1;
        }
        if self.issues.len() < 2048 {
            self.issues.push(Issue {
                code,
                message,
                error,
                tile,
                script,
                repair: None,
            });
        } else {
            self.omitted += 1;
        }
    }
}

fn script_problem(
    a: &mut Assets,
    id: i32,
    paths: &HashMap<i32, String>,
    dialogs: &HashSet<i32>,
) -> Result<()> {
    let path = paths.get(&id).context("Missing SCR")?;
    let scr = native::Script::parse(&a.read(path)?)?;
    if !dialogs.contains(&id) {
        for line in 0..scr.rows.len() {
            for part in 1..=2 {
                let op = scr.operation(line, part)?;
                ensure!(
                    scripts::operation_name(part, op.opcode) != "SAT_DIALOG",
                    "Starts a dialogue but the DLG is missing"
                );
            }
        }
    }
    Ok(())
}

fn art_exists(a: &mut Assets, id: u32) -> bool {
    let path = match id >> 28 {
        0 => a
            .table("art/tile/tilename.mes")
            .and_then(|t| tile_path(t, id)),
        11 => return a.tile(id).is_ok(),
        _ => a.sprite_path(id),
    };
    path.is_ok_and(|s| a.contains(&s))
}

fn edge(id: u32, bits: [u32; 2]) -> [i32; 2] {
    let (a, b) = tile_indices(id);
    let mask = ground::corners(id);
    bits.map(|bit| if mask & bit != 0 { a } else { b })
}

pub(crate) fn mismatched(id: u32, next: u32, east: bool) -> bool {
    // Only diagnose competing versions of a two-material transition.
    // Interior floors, facades and deliberate hard edges are not repaired.
    if id >> 28 != 0 || next >> 28 != 0 || id & next & 0x100 == 0 {
        return false;
    }
    let (a, b) = tile_indices(id);
    let (c, d) = tile_indices(next);
    if (a == b && c == d)
        || ![c, d].iter().all(|n| *n == a || *n == b) && ![a, b].iter().all(|n| *n == c || *n == d)
    {
        return false;
    }
    if east {
        edge(id, [1, 2]) != edge(next, [8, 4])
    } else {
        edge(id, [1, 8]) != edge(next, [2, 4])
    }
}

impl Map {
    pub fn validate(
        &mut self,
        a: &mut Assets,
        maps: &[MapInfo],
        edited: bool,
        campaign: bool,
    ) -> Result<Report> {
        let mut report = Report::default();
        let mut defaults = instances::ScanDefaults::default();
        let mut ids = HashMap::new();
        let mut paths = HashMap::new();
        let mut ambiguous = HashSet::new();
        for r in scripts::catalog(a) {
            if r.active {
                paths.insert(r.id, r.path);
            } else {
                ambiguous.insert(r.id);
            }
        }
        let dialogs: HashSet<_> = a
            .list("dlg/")
            .iter()
            .filter(|s| s.ends_with(".dlg"))
            .filter_map(|s| scripts::number(Path::new(s)))
            .collect();
        let mut script_cache = HashMap::new();
        let mut arts = HashMap::new();
        let mut sizes = HashMap::new();
        for j in &self.jumps {
            let dest = j.dest;
            let size = if dest.map == -1 || dest.map == self.info.id {
                Some((self.width, self.height))
            } else {
                *sizes.entry(dest.map).or_insert_with(|| {
                    let target = maps.iter().find(|i| i.id == dest.map && i.id > 0)?;
                    let bytes = a.read(&format!("maps/{}/map.prp", target.name)).ok()?;
                    let mut data = bytes.get(8..)?;
                    Some((dimension(&mut data).ok()?, dimension(&mut data).ok()?))
                })
            };
            if !self.inside(j.source.0, j.source.1)
                || !size.is_some_and(|(w, h)| (0..w).contains(&dest.x) && (0..h).contains(&dest.y))
            {
                report.push(
                    "invalid_jump",
                    format!(
                        "Unknown map or out-of-bounds destination {} ({}, {})",
                        dest.map, dest.x, dest.y
                    ),
                    true,
                    Some(j.source),
                    None,
                );
            }
        }
        let pending: HashSet<_> = self
            .mobile
            .iter()
            .filter(|(_, ms)| ms.iter().any(|m| self.new_mobiles.contains_key(&m.name)))
            .map(|(&id, _)| id)
            .collect();
        let sectors = self.populated_sectors();
        let populated: HashSet<_> = sectors.iter().copied().collect();
        let mut scanned = HashSet::new();
        for (sx, sy) in sectors {
            let id = sector_id(sx, sy);
            if edited
                && !pending.contains(&id)
                && !self
                    .sectors
                    .get(&id)
                    .is_some_and(|s| s.as_ref().is_ok_and(Sector::needs_write))
            {
                continue;
            }
            scanned.insert((sx, sy));
            report.sectors += 1;
            let origin = (sx * 64, sy * 64);
            let mut attached = vec![];
            let sector = match self.sector(a, sx, sy) {
                Ok(s) => s,
                Err(e) => {
                    report.push("unreadable_sector", e.to_string(), true, Some(origin), None);
                    continue;
                }
            };
            let props = sector.properties(false);
            attached.push((props.script, origin));
            let pos = |i: usize| (origin.0 + (i % 64) as i32, origin.1 + (i / 64) as i32);
            for (&i, &at) in &sector.scripts {
                attached.push((sector.value(at + 16) as i32, pos(i)));
            }
            let tile = |i| sector.value(sector.tiles + 4 * i);
            let mut missing = HashSet::new();
            for i in 0..TILES {
                let art = tile(i);
                if !*arts.entry(art).or_insert_with(|| art_exists(a, art)) && missing.insert(art) {
                    report.push(
                        "missing_ground",
                        format!("Unavailable tile {art:#010x}"),
                        true,
                        Some(pos(i)),
                        None,
                    );
                }
            }
            let objects = sector.objects.clone();
            let occupied: HashSet<_> = objects
                .iter()
                .filter(|o| o.blocking && !matches!(o.kind, 1 | 15 | 16))
                .map(|o| (o.x, o.y))
                .collect();
            let walls: HashSet<_> = objects
                .iter()
                .filter(|o| o.kind == 0)
                .map(|o| (o.x, o.y))
                .collect();
            let mut seams = Vec::new();
            for i in 0..TILES {
                for (offset, east) in [(1, true), (64, false)] {
                    if (east && i % 64 == 63) || (!east && i >= 4032) {
                        continue;
                    }
                    if mismatched(tile(i), tile(i + offset), east) {
                        seams.push((pos(i), pos(i + offset)));
                    }
                }
            }
            // Scan shared borders once, including west/north if only the
            // current side was edited. Never expand a sparse world map.
            let borders: [[u32; 64]; 4] = std::array::from_fn(|side| {
                std::array::from_fn(|n| tile([n * 64, 4032 + n, n * 64 + 63, n][side]))
            });
            for ((dx, dy), border) in AROUND.into_iter().zip(borders) {
                let other = (sx + dx, sy + dy);
                if !populated.contains(&other) || scanned.contains(&other) {
                    continue;
                }
                let Ok(neighbor) = self.sector(a, other.0, other.1) else {
                    continue;
                };
                for (n, art) in border.into_iter().enumerate() {
                    let k = n as i32;
                    let p = (
                        origin.0 + if dx == 0 { k } else { dx.max(0) * 63 },
                        origin.1 + if dy == 0 { k } else { dy.max(0) * 63 },
                    );
                    let q = (p.0 + dx, p.1 + dy);
                    let next = neighbor.value(neighbor.tiles + 4 * index(q.0, q.1));
                    let (l, r) = if dx + dy < 0 {
                        (next, art)
                    } else {
                        (art, next)
                    };
                    if mismatched(l, r, dx != 0) {
                        seams.push((p, q));
                    }
                }
            }
            if let Some(&(first, _)) = seams.first() {
                let mut seen = HashSet::new();
                let fix = seams
                    .iter()
                    .flat_map(|&(p, q)| [p, q])
                    .filter(|p| seen.insert(*p))
                    .find_map(|p| ground::repair(self, a, p).map(|pair| (p, pair)));
                let count = report.issues.len();
                report.push(
                    "ground_transition",
                    format!(
                        "{} possible mismatched terrain edges near sector {sx}, {sy}",
                        seams.len()
                    ),
                    false,
                    Some(fix.map_or(first, |f| f.0)),
                    None,
                );
                if let Some(issue) = report.issues.get_mut(count) {
                    issue.repair = fix.map(|f| f.1);
                }
            }
            for (i, o) in objects.into_iter().enumerate() {
                report.objects += 1;
                let p = (o.x, o.y);
                if o.art != u32::MAX
                    && !*arts.entry(o.art).or_insert_with(|| art_exists(a, o.art))
                    && missing.insert(o.art)
                {
                    report.push(
                        "missing_art",
                        format!(
                            "Prototype #{} uses unavailable art {:#010x}",
                            o.proto, o.art
                        ),
                        true,
                        Some(p),
                        None,
                    );
                }
                if o.kind == 1 && !walls.contains(&p) {
                    report.push(
                        "unsupported_portal",
                        format!("Portal #{} has no wall on its tile", o.proto),
                        false,
                        Some(p),
                        None,
                    );
                }
                if matches!(o.kind, 2 | 16)
                    && ground::AROUND.iter().all(|&(dx, dy, _)| {
                        let (x, y) = (o.x + dx, o.y + dy);
                        !self.inside(x, y)
                            || occupied.contains(&(x, y))
                            || ((x >> 6, y >> 6) != (sx, sy)
                                && self
                                    .checked_objects(a, x >> 6, y >> 6)
                                    .is_ok_and(|objects| {
                                        objects.iter().any(|o| {
                                            (o.x, o.y) == (x, y)
                                                && o.blocking
                                                && !matches!(o.kind, 1 | 15 | 16)
                                        })
                                    }))
                            || self.blocked(a, x, y)
                            || self.tile(a, x, y).is_some_and(|id| a.tile_blocks(id))
                    })
                {
                    report.push(
                        "enclosed",
                        format!("No clear adjacent tile for #{}", o.proto),
                        false,
                        Some(p),
                        None,
                    );
                }
                let obj = match self.scan_instance(a, sx, sy, i, Some(&mut defaults)) {
                    Ok(o) => o,
                    Err(e) => {
                        report.push(
                            "invalid_instance",
                            format!("Prototype #{} · {e:#}", o.proto),
                            true,
                            Some(p),
                            None,
                        );
                        continue;
                    }
                };
                let guid = obj.object_id();
                if guid[0..2] == [2, 0] && guid[8..] != [0; 16] {
                    if let Some((x, y)) = ids.insert(guid, p) {
                        report.push(
                            "duplicate_guid",
                            format!("Same object ID as ({x}, {y})"),
                            true,
                            Some(p),
                            None,
                        );
                    }
                }
                if o.kind == 16
                    && !obj
                        .waypoints(false)
                        .is_ok_and(|route| batch::valid_route(&route))
                {
                    report.push(
                        "invalid_route",
                        format!("Invalid patrol for NPC #{}", o.proto),
                        true,
                        Some(p),
                        None,
                    );
                }
                match obj.array(32) {
                    Ok(rows) => {
                        for (event, _) in &rows {
                            attached.push((ScriptData::attachment(&rows, *event).id, p));
                        }
                    }
                    Err(e) => {
                        report.push("invalid_attachments", e.to_string(), true, Some(p), None)
                    }
                }
            }
            for (script, point) in attached {
                if script <= 0 {
                    continue;
                }
                if ambiguous.remove(&script) {
                    report.push(
                        "duplicate_script",
                        format!("Multiple SCR files for #{script}"),
                        false,
                        Some(point),
                        Some(script),
                    );
                }
                if let Some(reason) = script_cache.entry(script).or_insert_with(|| {
                    script_problem(a, script, &paths, &dialogs)
                        .err()
                        .map(|e| format!("{e:#}"))
                }) {
                    report.push(
                        "script_resource",
                        format!("Script #{script} · {reason}"),
                        true,
                        Some(point),
                        Some(script),
                    );
                }
            }
        }
        if campaign && self.has_edits() {
            if let Err(e) = self
                .campaign_update(a, "validation")
                .and_then(|u| u.manifest())
            {
                report.push(
                    "campaign_compatibility",
                    format!("World update · {e:#}"),
                    true,
                    None,
                    None,
                );
            }
        }
        report.issues.sort_by_key(|i| !i.error);
        Ok(report)
    }
}

// Cardinal reachability within a bounded rectangle. Uses the same wall
// rotations and opening pieces as object.c. Dynamic scripts, keys,
// followers and combat effects are deliberately outside this static check.
#[derive(Serialize, Debug)]
pub struct Access {
    pub reachable: bool,
    pub visited: usize,
    pub path: Vec<Tile>,
    pub bounds: [Tile; 2],
    pub doors_open: bool,
}
impl Map {
    pub fn accessibility(
        &mut self,
        a: &mut Assets,
        from: Tile,
        to: Tile,
        padding: i32,
        doors_open: bool,
    ) -> Result<Access> {
        ensure!(
            self.inside(from.0, from.1) && self.inside(to.0, to.1),
            "Outside map"
        );
        ensure!((0..=128).contains(&padding), "Padding must be 0..128");
        let (x0, y0) = (
            (from.0.min(to.0) - padding).max(0),
            (from.1.min(to.1) - padding).max(0),
        );
        let (x1, y1) = (
            (from.0.max(to.0) + padding).min(self.width - 1),
            (from.1.max(to.1) + padding).min(self.height - 1),
        );
        let w = (x1 - x0 + 1) as usize;
        let h = (y1 - y0 + 1) as usize;
        ensure!(w * h <= 262144, "Accessibility check exceeds 262144 tiles");
        let inside = |(x, y): Tile| (x0..=x1).contains(&x) && (y0..=y1).contains(&y);
        let at = |(x, y): Tile| (y - y0) as usize * w + (x - x0) as usize;
        let mut walls = vec![0u8; w * h];
        let mut obstacles = vec![false; w * h];
        for sy in y0 >> 6..=y1 >> 6 {
            for sx in x0 >> 6..=x1 >> 6 {
                for o in self.checked_objects(a, sx, sy)? {
                    let p = (o.x, o.y);
                    if !inside(p) || o.flags & 0x203 != 0 {
                        continue;
                    }
                    match o.kind {
                        0 | 1 => {
                            let wall = o.kind == 0
                                && !matches!(o.art >> 14 & 63, 22 | 25 | 26 | 29 | 30 | 31 | 32);
                            let closed = o.kind == 1
                                && o.art & 0x200 == 0
                                && (!doors_open || o.art & 0x400 == 0);
                            if wall || closed {
                                walls[at(p)] |= 1 << (o.art >> 12 & 3);
                            }
                        }
                        15 | 16 => {}
                        _ if o.blocking => obstacles[at(p)] = true,
                        _ => {}
                    }
                }
            }
        }
        let mut previous = vec![None; w * h];
        let mut queue = VecDeque::from([from]);
        previous[at(from)] = Some(from);
        let mut blocked = HashMap::new();
        let mut visited = 0;
        let mut path = vec![];
        while let Some(p) = queue.pop_front() {
            visited += 1;
            if p == to {
                let mut q = p;
                path.push(q);
                while q != from {
                    q = previous[at(q)].unwrap();
                    path.push(q);
                }
                path.reverse();
                break;
            }
            for (i, &(dx, dy)) in AROUND.iter().enumerate() {
                let q = (p.0 + dx, p.1 + dy);
                if !inside(q)
                    || previous[at(q)].is_some()
                    || obstacles[at(q)]
                    || walls[at(p)] & (1 << i) != 0
                    || walls[at(q)] & (1 << ((i + 2) % 4)) != 0
                {
                    continue;
                }
                let tile = self.tile(a, q.0, q.1).context("Unreadable ground")?;
                if self.blocked(a, q.0, q.1)
                    || *blocked.entry(tile).or_insert_with(|| a.tile_blocks(tile))
                {
                    obstacles[at(q)] = true;
                    continue;
                }
                previous[at(q)] = Some(p);
                queue.push_back(q);
            }
        }
        Ok(Access {
            reachable: !path.is_empty(),
            visited,
            path,
            bounds: [(x0, y0), (x1, y1)],
            doors_open,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn fixture() -> Result<(tempfile::TempDir, Map, Assets)> {
        let root = tempfile::tempdir()?;
        fs::create_dir_all(root.path().join("data/terrain"))?;
        fs::write(root.path().join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        let a = Assets::open(root.path(), "test")?;
        let m = Map::new(
            MapInfo {
                id: 1,
                name: "check".into(),
                x: 63,
                y: 63,
            },
            128,
            128,
            0,
        )?;
        Ok((root, m, a))
    }
    #[test]
    fn checks_locate_bad_jump_and_missing_script_without_modifying_records() -> Result<()> {
        let (_dir, mut m, mut a) = fixture()?;
        m.set_script(&mut a, 70, 73, Some(421))?;
        m.set_jump(
            7,
            8,
            Some(Jump {
                map: 12,
                x: 1,
                y: 2,
                flags: 0,
            }),
        )?;
        let before = m.draft()?;
        let report = m.validate(&mut a, &[], true, false)?;
        assert!(report
            .issues
            .iter()
            .any(|i| i.code == "invalid_jump" && i.tile == Some((7, 8))));
        assert!(report.issues.iter().any(|i| i.code == "script_resource"
            && i.tile == Some((70, 73))
            && i.script == Some(421)));
        assert_eq!(before, m.draft()?);
        Ok(())
    }
    #[test]
    fn accessibility_checks_across_sector_boundary_respect_obstacles_and_bounds() -> Result<()> {
        let (_dir, mut m, mut a) = fixture()?;
        let from = (63, 65);
        let to = (65, 65);
        m.set_blocked(&mut a, 64, 65, true)?;
        assert!(!m.accessibility(&mut a, from, to, 0, true)?.reachable);
        let path = m.accessibility(&mut a, from, to, 1, true)?.path;
        assert_eq!(path.len(), 5);
        assert!(!path.contains(&(64, 65)));
        assert!(m.accessibility(&mut a, from, to, 129, true).is_err());
        assert!(m.accessibility(&mut a, from, (128, 0), 0, true).is_err());
        Ok(())
    }
}
