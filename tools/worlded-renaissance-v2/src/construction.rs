//! Keep the exact generated wall, floor and roof records until the user
//! accepts the preview. The active document stays available to Save and Undo.
use super::*;
use map::building;

#[derive(Default)]
pub(in super::super) struct Construction {
    start: Option<Tile>,
    rect: Option<(i32, i32, i32, i32)>,
    pub(in super::super) draft: Option<map::Map>,
    revision: u64,
    style: u32,
    hit: Option<map::Object>,
    opening: Option<(usize, Tile)>,
    placed: Option<Tile>,
    single_wall: bool,
    clear: bool,
    error: String,
    hidden_roofs: Option<bool>,
}
impl Construction {
    pub(in super::super) fn reset(&mut self, view: &mut render::View) {
        if let Some(roof) = self.hidden_roofs.take() {
            view.roofs = roof;
        }
        *self = Self::default();
    }
    pub(in super::super) fn leave(&mut self, view: &mut render::View, down: bool) -> bool {
        if self.opening.is_some() || self.placed.is_some() {
            self.reset(view);
            return true;
        }
        if self.start.is_some() && !down {
            self.start = None;
            self.rect = None;
            self.draft = None;
            self.error.clear();
            return true;
        }
        false
    }
    fn preview(&mut self, d: &mut Document, art: u32, rect: (i32, i32, i32, i32)) -> Result<()> {
        self.rect = Some(rect);
        self.draft = None;
        self.error.clear();
        self.revision = d.history.revision();
        self.style = art;
        let (x0, y0, x1, y1) = rect;
        let mut next = d.map.as_ref().context("Open a map")?.checkpoint();
        ensure!(x0 != x1 || y0 != y1, "Drag to define a wall or room");
        ensure!(
            x1 >= x0 && y1 >= y0 && next.inside(x0, y0) && next.inside(x1, y1),
            "Outside map"
        );
        ensure!(
            i64::from(x1 - x0 + 1) * i64::from(y1 - y0 + 1) <= 65536,
            "Room too large"
        );
        building::plan_room(&mut next, &mut d.assets, art, rect, !self.clear)?;
        self.draft = Some(next);
        Ok(())
    }
}
impl Editor {
    fn plan_room(&mut self, rect: (i32, i32, i32, i32)) {
        let r = &mut self.studio.room;
        if let Err(e) = r.preview(&mut self.d, self.palette.art(), rect) {
            r.error = format!("{e:#}");
        }
        self.dirty = true;
    }
    pub(super) fn commit_room(&mut self) -> Result<()> {
        let r = &mut self.studio.room;
        ensure!(
            r.revision == self.d.history.revision() && r.style == self.palette.art(),
            "The map or style changed. Preview the room again."
        );
        let next = r.draft.take().context("Drag a room or wall first")?;
        let (x, y, u, v) = r.rect.context("Missing room bounds")?;
        self.dirty = true;
        self.d
            .edit_map(format!("Build {} × {}", u - x, v - y), move |m, _, _| {
                *m = next;
                Ok(())
            })?;
        r.rect = None;
        self.status = "Structure built. Drag another room to extend it.".into();
        Ok(())
    }
    pub(in super::super) fn opening_input(&mut self, p: Tile, pressed: bool) -> Result<()> {
        let tool = self.palette.tool();
        let d = &mut self.d;
        let r = &mut self.studio.room;
        if r.placed == Some(p) && !pressed {
            return Ok(());
        }
        r.placed = None;
        let m = d.map.as_mut().context("Open a map")?;
        let hit = if d.view.top_down {
            None
        } else {
            d.renderer.hit(&d.view, p.0, p.1)
        };
        let anchor = d.view.pick(p.0, p.1);
        let target = if d.view.walls {
            building::opening_target(m, &mut d.assets, anchor, hit)
        } else {
            None
        };
        let key = target.map(|o| (tool, (o.x, o.y)));
        if r.opening != key || r.revision != d.history.revision() {
            r.opening = key;
            r.draft = None;
            r.revision = d.history.revision();
            r.error.clear();
            self.dirty = true;
            if let Some(wall) = target {
                let mut next = m.checkpoint();
                building::click(&mut next, &mut d.assets, tool, Some(wall), false)?;
                if next.changes_since(m, &mut d.assets)?.is_empty() {
                    r.error = "This wall segment cannot take that opening.".into();
                } else {
                    r.draft = Some(next);
                }
            }
        }
        if pressed {
            let Some(next) = r.draft.take() else {
                self.status = if r.error.is_empty() {
                    "Point at a visible wall.".into()
                } else {
                    r.error.clone()
                };
                return Ok(());
            };
            r.opening = None;
            r.placed = Some(p);
            self.dirty = true;
            let name = match tool {
                5 => "door",
                11 => "window",
                _ => "arch",
            };
            d.edit_map(format!("Place {name}"), move |m, _, _| {
                *m = next;
                Ok(())
            })?;
            self.status = format!("Placed {name}. Click again to cycle variants.");
        }
        Ok(())
    }

    pub(super) fn opening_controls(&self, ui: &mut Ui) {
        let r = &self.studio.room;
        ui.label("Point at a wall or an adjacent tile. Click to apply the preview. Click again to change the opening.");
        if let Some((_, (x, y))) = r.opening {
            ui.strong(format!("Wall at {x}, {y}"));
        }
        if !r.error.is_empty() {
            ui.colored_label(ui.visuals().error_fg_color, &r.error);
        }
    }
    pub(in super::super) fn room_input(
        &mut self,
        p: Tile,
        mouse: &egui::PointerState,
        mods: egui::Modifiers,
    ) -> Result<()> {
        let d = &mut self.d;
        let pos = d.view.pick(p.0, p.1);
        let r = &mut self.studio.room;
        if mouse.primary_pressed() {
            r.start = Some(pos);
            r.hit = d.renderer.hit(&d.view, p.0, p.1);
            r.draft = None;
            r.rect = None;
            r.error.clear();
            self.dirty = true;
        }
        let Some(from) = r.start else { return Ok(()) };
        let release = mouse.primary_released();
        if release {
            r.start = None;
        }
        if from == pos && r.rect.is_none() {
            if release {
                if let Some(hit) = r.hit.take().filter(|o| o.kind == 0) {
                    d.edit_map("Change wall", |m, a, _| {
                        building::click(m, a, 4, Some(hit), mods.ctrl)
                    })?;
                    self.dirty = true;
                }
            }
            return Ok(());
        }
        let mut rect = building::bounds(from, pos);
        if r.single_wall || mods.shift {
            if pos.0.abs_diff(from.0) > pos.1.abs_diff(from.1) {
                rect.1 = from.1.div_euclid(4) * 4 + 2;
                rect.3 = rect.1;
            } else {
                rect.0 = from.0.div_euclid(4) * 4 + 2;
                rect.2 = rect.0;
            }
        }
        if r.rect != Some(rect) {
            self.plan_room(rect);
        }
        Ok(())
    }

    pub(super) fn room_controls(&mut self, ui: &mut Ui) {
        let r = &mut self.studio.room;
        let mut refresh = false;
        ui.label("Drag a room on the map. Hold Shift for one wall.");
        ui.checkbox(&mut r.single_wall, "Single wall");
        refresh |= ui
            .checkbox(&mut r.clear, "Clear contents")
            .on_hover_text("Remove furniture, scenery and characters within the room.")
            .changed();
        let mut hide = r.hidden_roofs.is_some();
        if ui.checkbox(&mut hide, "Hide roofs temporarily").changed() {
            self.d.view.roofs = if hide {
                r.hidden_roofs = Some(self.d.view.roofs);
                false
            } else {
                r.hidden_roofs.take().unwrap_or(true)
            };
            self.dirty = true;
        }
        let mut commit = false;
        if let Some((mut x, mut y, u, v)) = r.rect {
            let (mut width, mut height) = (u - x, v - y);
            ui.strong(format!("{} × {} tiles", width, height));
            for (name, value) in [
                ("Width", &mut width),
                ("Depth", &mut height),
                ("X", &mut x),
                ("Y", &mut y),
            ] {
                ui.horizontal(|ui| {
                    ui.label(name);
                    if ui.small_button("−").clicked() {
                        *value -= 4;
                        refresh = true;
                    }
                    ui.monospace(value.to_string());
                    if ui.small_button("+").clicked() {
                        *value += 4;
                        refresh = true;
                    }
                });
            }
            width = width.max(0);
            height = height.max(0);
            let mut cancel = false;
            ui.horizontal_wrapped(|ui| {
                commit = ui
                    .add_enabled(r.draft.is_some(), egui::Button::new("Build   Enter"))
                    .clicked();
                cancel = ui.button("Cancel").clicked();
            });
            if cancel {
                r.reset(&mut self.d.view);
                self.dirty = true;
                return;
            }
            if !r.error.is_empty() {
                ui.colored_label(ui.visuals().error_fg_color, &r.error);
            }
            if refresh || r.style != self.palette.art() {
                self.plan_room((x, y, x + width, y + height));
            }
        }
        if commit {
            if let Err(e) = self.commit_room() {
                self.status = e.to_string();
            }
        }
    }
    pub(super) fn check_room(&mut self, ctx: &Ctx, busy: bool) {
        let r = &mut self.studio.room;
        let t = self.palette.tool();
        if (r.rect.is_some() || r.start.is_some() || r.hidden_roofs.is_some()) && t != 4
            || r.opening.is_some_and(|(o, _)| o != t)
            || (r.rect.is_some() || r.opening.is_some())
                && (r.revision != self.d.history.revision() || self.studio.review.original())
        {
            r.reset(&mut self.d.view);
            self.dirty = true;
            return;
        }
        if !busy
            && t == 4
            && r.draft.is_some()
            && r.start.is_none()
            && ctx.input(|i| i.key_pressed(egui::Key::Enter))
        {
            if let Err(e) = self.commit_room() {
                self.status = e.to_string();
            }
        }
    }
}
