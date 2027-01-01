//! Ordered brush footprints shared by previews and committed strokes.
use super::*;
use std::collections::{BTreeSet, VecDeque};

const MAX_CELLS: usize = 65536;

#[derive(Default, Clone, Copy, Debug, Deserialize, JsonSchema, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Shape {
    #[default]
    Brush,
    Line,
    Rectangle,
    Circle,
    Polygon,
    Fill,
}

pub(crate) fn cells(
    m: &mut Map,
    a: &mut Assets,
    start: Tile,
    shape: Shape,
    end: Option<Tile>,
    points: Vec<Tile>,
    radius: u32,
) -> Result<Vec<Tile>> {
    check(m, start)?;
    ensure!(radius <= 64, "Radius exceeds 64 tiles");
    let r = radius as i32;
    let (x, y) = start;
    let (u, v) = end.unwrap_or(start);
    check(m, (u, v))?;
    let mut cells = Vec::new();
    let mut seen = BTreeSet::new();
    let mut add = |p: Tile| -> Result<()> {
        if seen.insert(p) {
            ensure!(
                seen.len() <= MAX_CELLS,
                "Paint area exceeds {MAX_CELLS} tiles"
            );
            cells.push(p);
        }
        Ok(())
    };
    match shape {
        Shape::Brush | Shape::Circle | Shape::Line => {
            if shape == Shape::Line {
                ensure!(end.is_some(), "Line needs an endpoint");
            }
            let steps = if shape == Shape::Line {
                (x - u).abs().max((y - v).abs())
            } else {
                0
            };
            ensure!(steps < MAX_CELLS as i32, "Line too long");
            let interpolate = |s: i32, e: i32, i: i32| -> i32 {
                s + (f64::from(e - s) * f64::from(i) / f64::from(steps.max(1))).round() as i32
            };
            let mut last = None;
            for step in 0..=steps {
                let (cx, cy) = (interpolate(x, u, step), interpolate(y, v, step));
                for dy in -r..=r {
                    let dx = f64::from(r * r - dy * dy).sqrt() as i32;
                    let row = cy + dy;
                    if !(0..m.height).contains(&row) {
                        continue;
                    }
                    for col in (cx - dx).max(0)..=(cx + dx).min(m.width - 1) {
                        if let Some((lx, ly)) = last {
                            let (ox, oy): (i32, i32) = (col - lx, row - ly);
                            if ox * ox + oy * oy <= r * r {
                                continue;
                            }
                        }
                        add((col, row))?;
                    }
                }
                last = Some((cx, cy));
            }
        }
        Shape::Rectangle => {
            ensure!(end.is_some(), "Rectangle needs an opposite corner");
            for row in y.min(v)..=y.max(v) {
                for col in x.min(u)..=x.max(u) {
                    add((col, row))?;
                }
            }
        }
        Shape::Polygon => {
            ensure!(
                (2..=255).contains(&points.len()),
                "Provide 2..255 additional vertices"
            );
            let mut vertices = vec![start];
            for p in points {
                check(m, p)?;
                vertices.push(p);
            }
            let (mut l, mut t, mut right, mut bottom) = (x, y, x, y);
            for &(u, v) in &vertices {
                l = l.min(u);
                t = t.min(v);
                right = right.max(u);
                bottom = bottom.max(v);
            }
            ensure!(
                i64::from(right - l + 1) * i64::from(bottom - t + 1) <= MAX_CELLS as i64,
                "Polygon bounds too large"
            );
            for row in t..=bottom {
                for col in l..=right {
                    let mut inside = false;
                    for (&(x, y), &(u, v)) in vertices.iter().zip(vertices.iter().cycle().skip(1)) {
                        let cross = i64::from(u - x) * i64::from(row - y)
                            - i64::from(v - y) * i64::from(col - x);
                        if cross == 0
                            && (x.min(u)..=x.max(u)).contains(&col)
                            && (y.min(v)..=y.max(v)).contains(&row)
                        {
                            inside = true;
                            break;
                        }
                        if (y > row) != (v > row) && (cross > 0) == (v > y) {
                            inside = !inside;
                        }
                    }
                    if inside {
                        add((col, row))?;
                    }
                }
            }
        }
        Shape::Fill => {
            let material = |art: u32| crate::assets::tile_indices(art);
            let initial = material(m.tile(a, x, y).context("Unreadable origin")?);
            let mut todo = VecDeque::from([start]);
            while let Some((u, v)) = todo.pop_front() {
                if !m.inside(u, v) || !seen.insert((u, v)) {
                    continue;
                }
                let art = m
                    .tile(a, u, v)
                    .with_context(|| format!("Unreadable tile at {u},{v}"))?;
                if material(art) != initial {
                    continue;
                }
                ensure!(cells.len() < MAX_CELLS, "Fill exceeds {MAX_CELLS} tiles");
                cells.push((u, v));
                todo.extend([(u - 1, v), (u + 1, v), (u, v - 1), (u, v + 1)]);
            }
        }
    }
    Ok(cells)
}

/// Even brush widths straddle the lower-right corner of the cursor tile.
pub(crate) fn widen(m: &Map, centers: Vec<Tile>, diameter: u8) -> Result<Vec<Tile>> {
    ensure!((1..=64).contains(&diameter), "Diameter must be 1..64");
    if diameter == 1 {
        return Ok(centers);
    }
    let n = i32::from(diameter);
    let mut out = vec![];
    let mut seen = BTreeSet::new();
    ensure!(
        centers.len() * (n * n) as usize <= 32_000_000,
        "Brush area too large"
    );
    for (x, y) in centers {
        for j in 0..n {
            for i in 0..n {
                let (dx, dy) = (2 * i - n + 1, 2 * j - n + 1);
                if dx * dx + dy * dy > n * n {
                    continue;
                }
                let p = (x + i - (n - 1) / 2, y + j - (n - 1) / 2);
                if m.inside(p.0, p.1) && seen.insert(p) {
                    ensure!(out.len() < MAX_CELLS, "Too many tiles");
                    out.push(p);
                }
            }
        }
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn exact_even_and_odd_widths_and_clipped_edges() -> Result<()> {
        let m = Map::new(
            map::MapInfo {
                id: 1,
                name: "paint".into(),
                x: 64,
                y: 64,
            },
            128,
            128,
            0,
        )?;
        for width in 1..=64 {
            let area = widen(&m, vec![(64, 64)], width)?;
            let xs: BTreeSet<_> = area.iter().map(|p| p.0).collect();
            assert_eq!(xs.len(), width as usize);
        }
        let edge = widen(&m, vec![(127, 127)], 2)?;
        assert_eq!(edge, [(127, 127)]);
        Ok(())
    }
}
