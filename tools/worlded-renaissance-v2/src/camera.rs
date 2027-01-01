//! Camera coordinates are in renderer pixels. The viewport converts from
//! logical UI points once, including the operating system's DPI scale.
use super::*;
use egui::{Key, Rect, Vec2};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq)]
pub(super) struct Pose {
    x: i32,
    y: i32,
    shift: Tile,
    top: bool,
    zoom: f32,
}
impl Pose {
    fn read(d: &Document, zoom: f32) -> Self {
        let v = &d.view;
        Self {
            x: v.x,
            y: v.y,
            shift: v.shift,
            top: v.top_down,
            zoom,
        }
    }
    fn restore(self, d: &mut Document) {
        d.center(self.x, self.y);
        d.view.shift = (self.shift.0.clamp(-80, 80), self.shift.1.clamp(-80, 80));
        d.view.top_down = self.top;
        d.view.hover = None;
    }
}
#[derive(Default, Serialize, Deserialize)]
#[serde(default)]
pub(super) struct Places {
    last: Option<Pose>,
    names: BTreeMap<u8, (String, Pose)>,
}
#[derive(Default)]
pub(super) struct Camera {
    pub zoom: f32,
    pub jump: Option<Tile>,
    key: String,
    back: Vec<Pose>,
    forward: Vec<Pose>,
    residual: Vec2,
    moving: bool,
    last_zoom: f64,
    pressed: Option<(u8, f64)>,
}
const DIGITS: [Key; 10] = [
    Key::Num0,
    Key::Num1,
    Key::Num2,
    Key::Num3,
    Key::Num4,
    Key::Num5,
    Key::Num6,
    Key::Num7,
    Key::Num8,
    Key::Num9,
];

impl Camera {
    pub fn remember(&mut self, d: &Document) {
        let now = Pose::read(d, self.zoom);
        if self.back.last() != Some(&now) {
            if self.back.len() >= 100 {
                self.back.remove(0);
            }
            self.back.push(now);
            self.forward.clear();
        }
    }
    fn travel(&mut self, d: &mut Document, next: bool) {
        let now = Pose::read(d, self.zoom);
        let (from, to) = if next {
            (&mut self.forward, &mut self.back)
        } else {
            (&mut self.back, &mut self.forward)
        };
        if let Some(p) = from.pop() {
            to.push(now);
            self.zoom = p.zoom.clamp(0.25, 4.);
            p.restore(d);
        }
    }
    pub fn sync(&mut self, d: &mut Document, places: &mut BTreeMap<String, Places>) {
        let Some(m) = &d.map else { return };
        let key = format!("{} / {}", d.module, m.info.name);
        let entry = places.entry(key.clone()).or_default();
        if key != self.key {
            *self = Self {
                key,
                zoom: 1.,
                ..Default::default()
            };
            if let Some(p) = entry.last {
                self.zoom = p.zoom.clamp(0.25, 4.);
                p.restore(d);
            } else if !d.untitled {
                let (x, y) = (m.info.x, m.info.y);
                if m.inside(x, y) {
                    d.center(x, y);
                }
            }
        }
        entry.last = Some(Pose::read(d, self.zoom));
    }
    pub fn scale(&self, size: Vec2, ctx: &Ctx) -> f32 {
        let max = ctx.input(|i| i.max_texture_side) as f32;
        (self.zoom / ctx.pixels_per_point())
            .max(size.x.max(size.y) / max)
            .max((size.x * size.y / 20_000_000.).sqrt())
    }
    fn slide(&mut self, delta: Vec2) -> Tile {
        self.residual += delta;
        let step = self.residual.round();
        self.residual -= step;
        (step.x as i32, step.y as i32)
    }
}

fn anchor(d: &mut Document, old: Vec2, new: Vec2, cursor: Vec2) {
    let delta = (cursor - Vec2::splat(0.5)) * (new - old);
    if let Some(m) = &d.map {
        document::pan(
            &mut d.view,
            m.width,
            m.height,
            (delta.x.round() as i32, delta.y.round() as i32),
        );
    }
}
impl Editor {
    pub(super) fn camera_input(&mut self, ui: &Ui, area: Rect, over: bool) -> f32 {
        let ctx = ui.ctx();
        let size = area.size();
        let (pos, wheel, time, mods, dt, space) = ui.input(|i| {
            (
                i.pointer.hover_pos(),
                i.raw_scroll_delta.y,
                i.time,
                i.modifiers,
                i.stable_dt.min(0.05),
                i.key_down(Key::Space),
            )
        });
        let cam = &mut self.studio.cam;
        let old = cam.scale(size, ctx);
        if over && wheel != 0. && self.stroke.start.is_none() {
            if mods.command {
                let width = &mut self.studio.prefs.brush;
                *width = (*width as i32 + wheel.signum() as i32).clamp(1, 64) as u8;
            } else {
                if cam.last_zoom == 0. || time - cam.last_zoom > 0.4 {
                    cam.remember(&self.d)
                }
                cam.last_zoom = time;
                cam.zoom = (cam.zoom * 2f32.powf((wheel / 240.).clamp(-0.5, 0.5))).clamp(0.25, 4.);
                let scale = cam.scale(size, ctx);
                let cursor = (pos.unwrap_or(area.center()) - area.min) / size;
                anchor(&mut self.d, size / old, size / scale, cursor);
            }
            self.dirty = true;
        }
        let scale = cam.scale(size, ctx);
        if over && space {
            ctx.set_cursor_icon(egui::CursorIcon::Grab);
        }
        if over && self.studio.prefs.edge > 0. && !space && !ctx.wants_keyboard_input() {
            let p = pos.unwrap_or(area.center());
            let axis = |l: f32, r: f32| ((r.min(16.) - l.min(16.)) / 16.).clamp(-1., 1.);
            let v = vec2(
                axis(p.x - area.left(), area.right() - p.x),
                axis(p.y - area.top(), area.bottom() - p.y),
            );
            if v != Vec2::ZERO {
                let step = cam.slide(v * (dt * self.studio.prefs.edge / scale));
                if step != (0, 0) {
                    self.pan(step);
                }
                ctx.request_repaint();
            }
        }
        scale
    }

    pub(super) fn camera_keys(&mut self, ctx: &Ctx) {
        use Key::*;
        let (mods, now, dt, focused) =
            ctx.input(|i| (i.modifiers, i.time, i.stable_dt.min(0.05), i.focused));
        if !focused {
            return;
        }
        let cam = &mut self.studio.cam;
        let prefs = &mut self.studio.prefs;
        let down = |k| ctx.input(|i| i.key_down(k));
        let press = |k| ctx.input(|i| i.key_pressed(k));
        if mods.command {
            if press(G) {
                cam.jump = Some((self.d.view.x, self.d.view.y));
            }
            if press(Num0) {
                cam.remember(&self.d);
                cam.zoom = 1.;
                self.dirty = true;
            }
            for (n, &key) in DIGITS.iter().enumerate().skip(1) {
                if press(key) {
                    let slots = &mut prefs.places.entry(cam.key.clone()).or_default().names;
                    let p = Pose::read(&self.d, cam.zoom);
                    let name = slots
                        .get(&(n as u8))
                        .map(|(s, _)| s.clone())
                        .unwrap_or_else(|| format!("Bookmark {n}"));
                    slots.insert(n as u8, (name, p));
                    self.status = format!("Bookmark {n} saved");
                }
            }
            return;
        }
        if mods.alt && (press(ArrowLeft) || press(ArrowRight)) {
            cam.travel(&mut self.d, press(ArrowRight));
            self.dirty = true;
            return;
        }
        if press(Home) {
            cam.remember(&self.d);
            self.d.center(64, 64);
            self.location = (self.d.view.x, self.d.view.y);
            self.dirty = true;
            return;
        }
        if press(F) {
            if let Some(m) = &self.d.map {
                let target = m.selected.map(|o| (o.x, o.y)).unwrap_or(self.location);
                cam.remember(&self.d);
                self.d.center(target.0, target.1);
                self.dirty = true;
            }
        }
        let mut v = Vec2::ZERO;
        let (up, left) = if prefs.azerty { (Z, Q) } else { (W, A) };
        for (k, x, y) in [(up, 0., 1.), (left, 1., 0.), (S, 0., -1.), (D, -1., 0.)] {
            if down(k) || press(k) {
                v += vec2(x, y);
            }
        }
        // egui merges the digit row and numpad. Tapping a bound digit
        // recalls the view. Holding it still scrolls in the keypad direction.
        for (n, &k) in DIGITS.iter().enumerate().skip(1) {
            let slot = n as u8;
            if let Some((_, p)) = prefs.places.get(&cam.key).and_then(|m| m.names.get(&slot)) {
                if press(k) && cam.pressed.is_none() {
                    cam.pressed = Some((slot, now));
                }
                if let Some((key, t)) = cam.pressed.filter(|(j, _)| *j == slot) {
                    if !down(k) {
                        if now - t < 0.18 {
                            cam.remember(&self.d);
                            p.restore(&mut self.d);
                            cam.zoom = p.zoom.clamp(0.25, 4.);
                            self.dirty = true;
                        }
                        cam.pressed = None;
                        continue;
                    }
                    if key == slot && now - t < 0.18 {
                        ctx.request_repaint();
                        continue;
                    }
                }
            }
            if down(k) || press(k) {
                if let Some((x, y)) = document::keypad(96 + n as u16, 3) {
                    v += vec2(x as f32, y as f32 * 2.) / 56.;
                }
            }
        }
        if v != Vec2::ZERO {
            if !cam.moving {
                cam.remember(&self.d);
            }
            cam.moving = true;
            let rate = if mods.shift {
                2.8
            } else if mods.alt {
                0.20
            } else {
                1.
            };
            let delta = cam.slide(
                v.normalized() * prefs.speed * dt * rate * ctx.pixels_per_point() / cam.zoom,
            );
            if delta != (0, 0) {
                self.pan(delta);
            }
            ctx.request_repaint();
        } else {
            cam.moving = false;
        }
    }

    pub(super) fn bookmarks(&mut self, ui: &mut Ui) {
        let cam = &mut self.studio.cam;
        let names = &mut self
            .studio
            .prefs
            .places
            .entry(cam.key.clone())
            .or_default()
            .names;
        for i in 1..=9 {
            ui.horizontal(|ui| {
                if let Some((name, p)) = names.get_mut(&i) {
                    if ui
                        .button(i.to_string())
                        .on_hover_text(format!("{}, {}", p.x, p.y))
                        .clicked()
                    {
                        cam.remember(&self.d);
                        p.restore(&mut self.d);
                        cam.zoom = p.zoom.clamp(0.25, 4.);
                        self.dirty = true;
                        ui.close_menu();
                    }
                    ui.add(egui::TextEdit::singleline(name).desired_width(142.));
                    if ui.small_button("Remove").clicked() {
                        names.remove(&i);
                    }
                } else if ui
                    .button(format!("Set bookmark {i}     Ctrl+{i}"))
                    .clicked()
                {
                    names.insert(i, (format!("Bookmark {i}"), Pose::read(&self.d, cam.zoom)));
                }
            });
        }
    }

    pub(super) fn jump_dialog(&mut self, ctx: &Ctx) {
        let cam = &mut self.studio.cam;
        let Some((mut x, mut y)) = cam.jump else {
            return;
        };
        let Some(m) = &self.d.map else { return };
        let mut open = true;
        let mut go = false;
        egui::Window::new("Go to tile")
            .open(&mut open)
            .collapsible(false)
            .resizable(false)
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    ui.label("X");
                    ui.add(egui::DragValue::new(&mut x).range(0..=m.width - 1));
                    ui.label("Y");
                    ui.add(egui::DragValue::new(&mut y).range(0..=m.height - 1));
                    go = ui.button("Go").clicked() || ctx.input(|i| i.key_pressed(Key::Enter));
                });
            });
        if go {
            cam.remember(&self.d);
            self.d.center(x, y);
            self.location = (x, y);
            self.dirty = true;
        }
        cam.jump = (open && !go && !ctx.input(|i| i.key_pressed(Key::Escape))).then_some((x, y));
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn cursor_anchor_is_stable_in_both_projections() -> Result<()> {
        let tmp = tempfile::tempdir()?;
        let mut d = Document::open(tmp.path(), "")?;
        d.blank()?;
        for top in [true, false] {
            for p in [vec2(0.16, 0.25), vec2(0.83, 0.77), vec2(0.50, 0.50)] {
                d.view.top_down = top;
                d.center(200, 200);
                let old = vec2(800., 600.);
                let new = old * 2.;
                d.view.width = 800;
                d.view.height = 600;
                let tile = d.view.pick((p.x * old.x) as i32, (p.y * old.y) as i32);
                let before = d.view.origin(tile.0, tile.1);
                anchor(&mut d, old, new, p);
                d.view.width = 1600;
                d.view.height = 1200;
                let after = d.view.origin(tile.0, tile.1);
                assert!(((after.0 - before.0) as f32 - p.x * 800.).abs() < 1.1);
                assert!(((after.1 - before.1) as f32 - p.y * 600.).abs() < 1.1);
            }
        }
        Ok(())
    }
}
