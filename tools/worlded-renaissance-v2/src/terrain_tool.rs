use super::*;
use crate::{
    assets::tile_indices,
    commands_api::{paint, Shape},
    map::ground::Plan,
};

#[derive(Default, Clone, Copy, PartialEq, Eq)]
enum Mode {
    #[default]
    Brush,
    Line,
    Rectangle,
    Circle,
    Polygon,
    Fill,
    Replace,
    Copy,
    Stamp,
    Repair,
}
#[derive(Default)]
pub(super) struct TerrainTool {
    mode: Mode,
    manual: bool,
    start: Option<Tile>,
    last: Option<Tile>,
    vertices: Vec<Tile>,
    stamp: Vec<(Tile, u32)>,
    cache: Option<(Tile, Tile, u8, u32, bool, u64)>,
    applied: Option<Tile>,
}
impl TerrainTool {
    pub fn cancel_drag(&mut self) {
        if self.mode != Mode::Polygon {
            self.reset();
        }
    }
    pub fn reset(&mut self) {
        self.applied = None;
        self.vertices.clear();
        self.start = None;
        self.last = None;
        self.cache = None;
    }
    pub fn controls(&mut self, ui: &mut Ui) {
        let old = self.mode;
        let modes = [
            (Mode::Brush, "Brush"),
            (Mode::Line, "Line"),
            (Mode::Rectangle, "Rectangle"),
            (Mode::Circle, "Circle"),
            (Mode::Polygon, "Polygon"),
            (Mode::Fill, "Flood fill"),
            (Mode::Replace, "Replace in rectangle"),
            (Mode::Copy, "Capture stamp"),
            (Mode::Stamp, "Place stamp"),
            (Mode::Repair, "Repair edges"),
        ];
        egui::ComboBox::from_id_salt("shape")
            .selected_text(modes.iter().find(|r| r.0 == self.mode).unwrap().1)
            .show_ui(ui, |ui| {
                for (mode, name) in modes {
                    ui.selectable_value(&mut self.mode, mode, name);
                }
            });
        if old != self.mode {
            self.reset();
        }
        ui.checkbox(&mut self.manual, "Manual edges")
            .on_hover_text("Skip neighbouring transitions");
        match self.mode {
            Mode::Polygon => {
                ui.label("Click corners, double-click to finish. Esc cancels.");
            }
            Mode::Copy => {
                ui.label("Drag across the tiles to copy.");
            }
            Mode::Stamp if self.stamp.is_empty() => {
                ui.label("Capture a stamp first.");
            }
            Mode::Repair => {
                ui.label("Drag over the area to rebuild transitions.");
            }
            Mode::Replace => {
                ui.label("Replace the first tile’s material in the area.");
            }
            _ => {}
        }
    }

    fn build(
        &self,
        d: &mut Document,
        from: Tile,
        to: Tile,
        width: u8,
        manual: bool,
    ) -> Result<Plan> {
        let m = d.map.as_mut().context("No active map")?;
        let a = &mut d.assets;
        let g = &mut d.ground;
        if self.mode == Mode::Stamp {
            let mut plan = g.plan(m, a, [], true)?;
            for &((dx, dy), art) in &self.stamp {
                let p = (to.0 + dx, to.1 + dy);
                ensure!(m.inside(p.0, p.1), "Stamp crosses the map boundary");
                plan.tiles.insert(p, art);
            }
            return Ok(plan);
        }
        let material = g.choices.get(g.selected).context("Choose terrain")?.0;
        let (shape, radius) = match self.mode {
            Mode::Brush | Mode::Line => (Shape::Line, 0),
            Mode::Rectangle | Mode::Replace | Mode::Repair | Mode::Copy => (Shape::Rectangle, 0),
            Mode::Circle => (
                Shape::Circle,
                ((to.0 - from.0) as f32)
                    .hypot((to.1 - from.1) as f32)
                    .round()
                    .min(64.) as u32,
            ),
            Mode::Polygon if self.vertices.len() > 1 => (Shape::Polygon, 0),
            Mode::Polygon => (Shape::Line, 0),
            Mode::Fill => (Shape::Fill, 0),
            Mode::Stamp => unreachable!(),
        };
        let mut points = self.vertices.iter().skip(1).copied().collect::<Vec<_>>();
        if points.last() != Some(&to) || points.len() < 2 {
            points.push(to);
        }
        let mut cells = paint::cells(m, a, from, shape, Some(to), points, radius)?;
        if matches!(self.mode, Mode::Line | Mode::Brush) {
            cells = paint::widen(m, cells, width)?;
        }
        if self.mode == Mode::Copy {
            let mut plan = g.plan(m, a, [], true)?;
            for (x, y) in cells {
                plan.tiles
                    .insert((x, y), m.tile(a, x, y).context("Missing tile")?);
            }
            return Ok(plan);
        }
        let mut jobs = Vec::with_capacity(cells.len());
        let target = tile_indices(m.tile(a, from.0, from.1).context("Missing start tile")?);
        for p in cells {
            let art = match self.mode {
                Mode::Replace
                    if tile_indices(m.tile(a, p.0, p.1).context("Unreadable tile")?) != target =>
                {
                    continue
                }
                Mode::Repair => {
                    let art = m.tile(a, p.0, p.1).context("Unreadable tile")?;
                    let (l, r) = tile_indices(art);
                    if l != r || art >> 28 != 0 {
                        continue;
                    }
                    art
                }
                _ => material,
            };
            jobs.push((p, art));
        }
        g.plan(m, a, jobs, manual && self.mode != Mode::Repair)
    }
}
impl Editor {
    pub(super) fn terrain_input(
        &mut self,
        mouse: &egui::PointerState,
        mods: egui::Modifiers,
    ) -> Result<()> {
        let d = &mut self.d;
        let Some(pos) = d
            .view
            .hover
            .filter(|p| d.map.as_ref().is_some_and(|m| m.inside(p.0, p.1)))
        else {
            return Ok(());
        };
        let brush = &mut self.studio.terrain;
        let pressed = mouse.primary_pressed();
        let released = mouse.primary_released();
        let complete = mouse.button_double_clicked(egui::PointerButton::Primary);
        if !pressed && brush.applied == Some(pos) {
            return Ok(());
        }
        brush.applied = None;
        if brush.mode == Mode::Polygon {
            if pressed && brush.vertices.last() != Some(&pos) {
                brush.vertices.push(pos);
                brush.cache = None;
            }
            brush.start = brush.vertices.first().copied();
        } else if pressed {
            brush.start = Some(pos);
        }
        if brush.mode == Mode::Fill && brush.start.is_none() {
            return Ok(());
        }
        let from = if brush.mode == Mode::Brush {
            brush.last.unwrap_or(pos)
        } else {
            brush.start.unwrap_or(pos)
        };
        let width = self.studio.prefs.brush;
        let manual = mods.ctrl || brush.manual;
        let cache = Some((
            from,
            pos,
            width,
            self.palette.art(),
            manual,
            d.history.revision(),
        ));
        if brush.mode == Mode::Brush && brush.last == Some(pos) {
            if released {
                brush.reset();
                brush.applied = Some(pos);
                self.end_stroke(false);
            }
            return Ok(());
        }
        if brush.cache != cache || d.view.terrain_preview.is_none() {
            d.view.terrain_preview = None;
            self.dirty = true;
            d.view.terrain_preview = Some(brush.build(d, from, pos, width, manual)?);
            brush.cache = cache;
        }
        let Some(start) = brush.start else {
            return Ok(());
        };
        let finish = if brush.mode == Mode::Polygon {
            complete && brush.vertices.len() >= 3
        } else {
            released
        };
        if !finish && brush.mode != Mode::Brush {
            return Ok(());
        }
        let plan = d
            .view
            .terrain_preview
            .take()
            .context("No terrain preview")?;
        if brush.mode == Mode::Copy {
            brush.stamp = plan
                .tiles
                .into_iter()
                .map(|((x, y), art)| ((x - start.0, y - start.1), art))
                .collect();
            brush.mode = Mode::Stamp;
        } else if !plan.tiles.is_empty() {
            if !self.studio.gesture {
                d.begin_transaction("Paint terrain")?;
                self.studio.gesture = true;
            }
            plan.apply(d.map.as_mut().unwrap(), &mut d.assets, &mut d.ground)?;
        }
        brush.last = Some(pos);
        self.dirty = true;
        if finish {
            brush.reset();
            brush.applied = Some(pos);
            self.end_stroke(false);
        }
        Ok(())
    }
}
