//! Browse the campaign's world map without changing the map being edited.
use super::*;
use crate::landmarks::{self, Landmark, MAIN_MAP, SIZE};
use egui::{Pos2, Rect, Vec2};
use std::thread::JoinHandle;

#[derive(Default)]
pub(super) struct Navigator {
    pub open: bool,
    focus: bool,
    places: Vec<Landmark>,
    selected: Option<i32>,
    query: String,
    zoom: f32,
    centre: Vec2,
    texture: Option<TextureHandle>,
    loading: Option<JoinHandle<Result<egui::ColorImage>>>,
    error: String,
    scroll: bool,
}
fn world(p: Tile) -> Vec2 {
    vec2((SIZE - p.0 / 64) as f32 + 0.5, (p.1 / 64) as f32 + 0.5) / SIZE as f32
}
fn sector(v: Vec2) -> Tile {
    let cell = |f: f32| (f * SIZE as f32).floor() as i32;
    (
        (SIZE - cell(v.x)).clamp(0, SIZE - 1),
        cell(v.y).clamp(0, SIZE - 1),
    )
}
impl Editor {
    pub(super) fn open_atlas(&mut self) {
        if !self.d.campaign() || self.d.untitled || self.d.history.in_transaction() {
            return;
        }
        let atlas = &mut self.studio.atlas;
        atlas.open = true;
        atlas.focus = true;
        atlas.query.clear();
        atlas.error.clear();
        atlas.reset();
        atlas.scroll = true;
        match landmarks::list(&mut self.d.assets) {
            Ok(places) => atlas.places = places,
            Err(e) => {
                atlas.places.clear();
                atlas.error = format!("{e:#}");
            }
        }
        let here = (self.d.view.x, self.d.view.y);
        if self
            .d
            .map
            .as_ref()
            .is_some_and(|m| m.info.name.eq_ignore_ascii_case(MAIN_MAP))
        {
            atlas.selected = atlas
                .places
                .iter()
                .min_by_key(|p| i64::from(p.x - here.0).pow(2) + i64::from(p.y - here.1).pow(2))
                .map(|p| p.id);
        }
        if atlas.texture.is_none() && atlas.loading.is_none() {
            let root = self.d.root.clone();
            let module = self.d.module.clone();
            atlas.loading = Some(std::thread::spawn(move || {
                let mut a = crate::assets::Assets::open(&root, &module)?;
                let img = landmarks::atlas(&mut a)?;
                Ok(egui::ColorImage::from_rgb([SIZE as usize; 2], img.as_raw()))
            }));
        }
    }
    pub(super) fn visit_world(&mut self, x: i32, y: i32, id: Option<i32>) -> Result<()> {
        ensure!(
            self.d.campaign() && !self.d.untitled && !self.d.history.in_transaction(),
            "Finish your edit before navigating"
        );
        let name = self
            .d
            .maps
            .iter()
            .find(|m| m.name.eq_ignore_ascii_case(MAIN_MAP))
            .context("Campaign exterior unavailable")?
            .name
            .clone();
        self.switch_map(&name)?;
        self.studio.review.working();
        self.studio.cam.remember(&self.d);
        self.tool(0);
        self.d.center(x, y);
        self.studio.tile = Some((x, y));
        self.location = (x, y);
        self.studio.atlas.selected = id;
        let label = self
            .studio
            .atlas
            .places
            .iter()
            .find(|p| Some(p.id) == id)
            .map(Landmark::label)
            .unwrap_or_else(|| format!("{} W  {} S", x / 64, y / 64));
        self.status = format!("{label} · {x}, {y}");
        self.dirty = true;
        Ok(())
    }

    pub(super) fn atlas_dialog(&mut self, ctx: &Ctx) {
        let s = &mut self.studio.atlas;
        if !s.open {
            return;
        }
        if s.loading
            .as_ref()
            .is_some_and(|job| self.shot.is_some() || job.is_finished())
        {
            match s.loading.take().unwrap().join() {
                Ok(Ok(img)) => {
                    s.texture = Some(ctx.load_texture(
                        "Campaign world map",
                        img,
                        egui::TextureOptions::LINEAR,
                    ))
                }
                Ok(Err(e)) => s.error = format!("Map image unavailable. {e:#}"),
                Err(_) => s.error = "Map image unavailable".to_owned(),
            }
        }
        if s.loading.is_some() {
            ctx.request_repaint_after(std::time::Duration::from_millis(80));
        }
        let here = self
            .d
            .map
            .as_ref()
            .filter(|m| m.info.name.eq_ignore_ascii_case(MAIN_MAP))
            .map(|_| (self.d.view.x, self.d.view.y));
        let win = ctx.screen_rect();
        let width = (win.width() - 64.).clamp(250., 1060.);
        let height = (win.height() - 146.).clamp(140., 720.);
        let side = (width - 8.).min(height).min((width - 255.).max(0.));
        let mut go = None;
        let help = "Click a place to visit   ·   Wheel to zoom   ·   Drag to pan   ·   Double-click for sector centre   ·   Blue marks the current view";
        let modal = egui::Modal::new(egui::Id::new("world-atlas")).show(ctx, |ui| {
            ui.set_width(width);
            ui.horizontal_wrapped(|ui| {
                ui.heading("World map");
                if side >= 200. {
                    if ui.button("−").on_hover_text("Zoom out").clicked() {
                        s.zoom_at(0.7, Vec2::ZERO);
                    }
                    ui.label(format!("{:.0}%", s.zoom * 100.));
                    if ui.button("+").on_hover_text("Zoom in").clicked() {
                        s.zoom_at(1.5, Vec2::ZERO);
                    }
                    if ui.button("Fit").clicked() {
                        s.reset();
                    }
                    if let Some(h) = here {
                        if ui.button("Current view").clicked() {
                            s.centre = world(h);
                            s.zoom = 4.;
                            s.clamp();
                        }
                    }
                    if s.loading.is_some() {
                        ui.spinner();
                    }
                }
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if ui.button("Close   Esc").clicked() {
                        s.open = false;
                    }
                });
            });
            if !s.error.is_empty() {
                ui.colored_label(ui.visuals().error_fg_color, &s.error);
            }
            ui.separator();
            let list_width = if side >= 200. {
                width - side - ui.spacing().item_spacing.x
            } else {
                width
            };
            let mut hovered = None;
            ui.horizontal_top(|ui| {
                ui.allocate_ui_with_layout(
                    vec2(list_width, height),
                    egui::Layout::top_down(egui::Align::Min),
                    |ui| {
                        ui.set_width(list_width);
                        let search = ui.add(
                            egui::TextEdit::singleline(&mut s.query)
                                .hint_text("Name, place ID or W, S")
                                .desired_width(f32::INFINITY),
                        );
                        if s.focus {
                            search.request_focus();
                            s.focus = false;
                        }
                        let mut results: Vec<_> =
                            s.places.iter().filter(|p| p.matches(&s.query)).collect();
                        if !s.query.is_empty() {
                            let q = landmarks::fold(s.query.trim());
                            results.sort_by_key(|p| !landmarks::fold(&p.name).contains(&q));
                        }
                        let n = results.len();
                        let movement = ctx.input(|i| {
                            i.key_pressed(Key::ArrowDown) as isize
                                - i.key_pressed(Key::ArrowUp) as isize
                        });
                        let index = results.iter().position(|p| Some(p.id) == s.selected);
                        if !results.is_empty()
                            && (index.is_none() || movement != 0 || search.changed())
                        {
                            let next = if search.changed() {
                                0
                            } else {
                                (index.unwrap_or_default() as isize + movement)
                                    .rem_euclid(n as isize) as usize
                            };
                            s.selected = Some(results[next].id);
                            s.scroll = true;
                        }
                        ui.weak(format!("{n} / {} landmarks", s.places.len()));
                        if n == 0 {
                            ui.label("No matching places");
                        }
                        egui::ScrollArea::vertical()
                            .id_salt("landmark-list")
                            .auto_shrink([false, false])
                            .max_height((height - 51.).max(64.))
                            .show(ui, |ui| {
                                ui.set_width((list_width - 15.).max(100.));
                                for p in &results {
                                    let selected = Some(p.id) == s.selected;
                                    let row = ui.selectable_label(selected, p.label());
                                    if selected && s.scroll {
                                        row.scroll_to_me(Some(egui::Align::Center));
                                    }
                                    if row.hovered() {
                                        hovered = Some(p.id);
                                    }
                                    if row.clicked()
                                        || (selected && ctx.input(|i| i.key_pressed(Key::Enter)))
                                    {
                                        go = Some((p.x, p.y, Some(p.id)));
                                    }
                                    row.on_hover_text(detail(p));
                                }
                            });
                        s.scroll = false;
                        drop(results);
                    },
                );
                if side >= 200. {
                    if let Some(pick) = s.draw(ui, side, here, hovered) {
                        go = Some(pick);
                    }
                }
            });
            ui.separator();
            if side >= 200. {
                ui.weak(help);
            } else {
                ui.weak("Choose a landmark or press Enter");
            }
        });
        if modal.should_close() {
            s.open = false;
        }
        if let Some((x, y, id)) = go {
            s.open = false;
            if let Err(e) = self.visit_world(x, y, id) {
                self.status = format!("{e:#}");
            }
        }
    }
}

fn detail(p: &Landmark) -> String {
    let source = if p.source == "area" {
        "Arrival tile"
    } else {
        "Sector centre"
    };
    format!(
        "{} · #{}\n{source}  {}, {}\n{}",
        p.label(),
        p.id,
        p.x,
        p.y,
        p.description
    )
    .trim()
    .to_owned()
}

impl Navigator {
    fn reset(&mut self) {
        self.zoom = 1.;
        self.centre = Vec2::splat(0.5);
    }
    fn clamp(&mut self) {
        let half = 0.5 / self.zoom;
        self.centre = self.centre.clamp(Vec2::splat(half), Vec2::splat(1. - half));
    }
    fn zoom_at(&mut self, factor: f32, offset: Vec2) {
        let zoom = (self.zoom * factor).clamp(1., 16.);
        self.centre += offset * (1. / self.zoom - 1. / zoom);
        self.zoom = zoom;
        self.clamp();
    }
    fn draw(
        &mut self,
        ui: &mut Ui,
        side: f32,
        here: Option<Tile>,
        hovered: Option<i32>,
    ) -> Option<(i32, i32, Option<i32>)> {
        let (r, response) =
            ui.allocate_exact_size(Vec2::splat(side), egui::Sense::click_and_drag());
        let pointer = response.hover_pos();
        if let Some(mouse) = pointer {
            let dy = ui.input(|i| i.smooth_scroll_delta.y);
            self.zoom_at((dy * 0.006).exp(), (mouse - r.center()) / side);
        }
        if response.dragged() {
            self.centre -= response.drag_delta() / (side * self.zoom);
            self.clamp();
        }
        let painter = ui.painter_at(r);
        let half = Vec2::splat(0.5 / self.zoom);
        let uv = Rect::from_min_max(
            (self.centre - half).to_pos2(),
            (self.centre + half).to_pos2(),
        );
        painter.rect_filled(r, 0., Color32::from_rgb(44, 55, 54));
        if let Some(tex) = &self.texture {
            painter.image(tex.id(), r, uv, Color32::WHITE);
        }
        let screen = |tile| r.center() + (world(tile) - self.centre) * (side * self.zoom);
        let mut nearest = None;
        let mut distance = 10.0;
        let mut label = None;
        let selected = hovered.or(self.selected);
        for p in &self.places {
            if !p.matches(&self.query) {
                continue;
            }
            let point = screen((p.x, p.y));
            if !r.contains(point) {
                continue;
            }
            if let Some(mouse) = pointer {
                let d = mouse.distance(point);
                if d < distance {
                    distance = d;
                    nearest = Some((point, p));
                }
            }
            if Some(p.id) == selected {
                label = Some((point, p));
            }
            painter.circle(
                point,
                4.,
                if p.source == "area" {
                    Color32::from_rgb(133, 40, 25)
                } else {
                    Color32::from_rgb(13, 91, 71)
                },
                (1.3, Color32::from_rgb(255, 244, 198)),
            );
        }
        if let Some(loc) = here {
            let focus = screen(loc);
            painter.circle_stroke(focus, 9., (4., Color32::BLACK));
            painter.circle_stroke(focus, 9., (2., Color32::from_rgb(65, 205, 255)));
        }
        if let Some((point, p)) = nearest.or(label) {
            painter.circle(point, 5., Color32::GOLD, (1.5, Color32::BLACK));
            let text = painter.layout(
                p.label(),
                egui::FontId::proportional(14.),
                Color32::WHITE,
                side - 24.,
            );
            let size = text.size() + vec2(12., 8.);
            let start = Pos2::new(
                (point.x - size.x * 0.5).clamp(r.left(), (r.right() - size.x).max(r.left())),
                if point.y - r.top() > size.y + 12. {
                    point.y - size.y - 10.
                } else {
                    point.y + 10.
                },
            );
            painter.rect_filled(
                Rect::from_min_size(start, size),
                4.,
                Color32::from_black_alpha(225),
            );
            painter.galley(start + vec2(6., 4.), text, Color32::WHITE);
        }
        if let Some((_, p)) = nearest {
            if response.clicked() {
                return Some((p.x, p.y, Some(p.id)));
            }
            response.on_hover_cursor(egui::CursorIcon::PointingHand);
        } else if let Some(mouse) = pointer {
            let (x, y) = sector(self.centre + (mouse - r.center()) / (side * self.zoom));
            if response.double_clicked() {
                return Some((x * 64 + 32, y * 64 + 32, None));
            }
            let rect = Rect::from_min_size(r.left_bottom() + vec2(5., -25.), vec2(120., 20.));
            painter.rect_filled(rect, 3., Color32::from_black_alpha(180));
            painter.text(
                rect.center(),
                egui::Align2::CENTER_CENTER,
                format!("{x} W  {y} S"),
                egui::FontId::monospace(12.),
                Color32::WHITE,
            );
            response.on_hover_cursor(egui::CursorIcon::Grab);
        }
        None
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn west_is_mirrored_and_map_zoom_preserves_cursor() {
        for n in 0..SIZE {
            assert_eq!(sector(world((64 * n + 63, 64 * n))), (n, n));
        }
        let mut s = Navigator::default();
        s.reset();
        let delta = vec2(0.18, -0.28);
        let at = s.centre + delta;
        s.zoom_at(2., delta);
        assert!((s.centre + delta / s.zoom - at).length() < 0.00001);
    }
}
