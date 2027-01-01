//! Shared property sheet controls and workspace dialogs.
use super::*;
use crate::preview;
use egui::{Align2, FontId, Pos2, Rect, Response, Sense};
const FACE: Color32 = Color32::from_gray(240);
const INK: Color32 = Color32::BLACK;
const DIM: Color32 = Color32::from_gray(120);
const SHADOW: Color32 = Color32::from_gray(160);
const DARK_SHADOW: Color32 = Color32::from_gray(105);
const LIGHT: Color32 = Color32::from_gray(227);
const WHITE: Color32 = Color32::WHITE;
pub(super) fn rect(o: Pos2, x: i32, y: i32, w: i32, h: i32) -> Rect {
    Rect::from_min_size(o + vec2(x as f32, y as f32), vec2(w as f32, h as f32))
}
fn fill(ui: &Ui, r: Rect, c: Color32) {
    ui.painter().rect_filled(r, 0., c);
}
fn edge(ui: &Ui, r: Rect, a: Color32, b: Color32) {
    let u = vec2(1., 1.);
    fill(
        ui,
        Rect::from_min_max(r.min, egui::pos2(r.max.x, r.min.y + 1.)),
        a,
    );
    fill(
        ui,
        Rect::from_min_max(r.min, egui::pos2(r.min.x + 1., r.max.y)),
        a,
    );
    fill(
        ui,
        Rect::from_min_max(egui::pos2(r.min.x, r.max.y - u.y), r.max),
        b,
    );
    fill(
        ui,
        Rect::from_min_max(egui::pos2(r.max.x - u.x, r.min.y), r.max),
        b,
    );
}
pub(super) fn bevel(ui: &Ui, r: Rect, down: bool) {
    let (a, b, c, d) = if down {
        (DARK_SHADOW, WHITE, SHADOW, LIGHT)
    } else {
        (WHITE, DARK_SHADOW, LIGHT, SHADOW)
    };
    edge(ui, r, a, b);
    edge(ui, r.shrink(1.), c, d);
}
pub(super) fn text(ui: &Ui, r: Rect, label: &str, align: Align2, color: Color32) {
    let p = if align == Align2::LEFT_CENTER {
        r.left_center()
    } else if align == Align2::RIGHT_CENTER {
        r.right_center()
    } else {
        r.center()
    };
    ui.painter()
        .with_clip_rect(r.intersect(ui.clip_rect()))
        .text(p.round(), align, label, FontId::proportional(11.0), color);
}
pub(super) fn wrapped_text(ui: &Ui, r: Rect, s: &str) {
    let layout = ui.painter().layout(
        s.to_owned(),
        FontId::proportional(11.),
        Color32::BLACK,
        r.width(),
    );
    ui.painter()
        .with_clip_rect(r.intersect(ui.clip_rect()))
        .galley(r.min, layout, Color32::BLACK);
}

// Draw the client chrome ourselves so DLU coordinates and the footer stay
// aligned regardless of the host window manager or system decorations.
// The original dialog resources draw their own black labels, white
// inputs and beveled buttons. Keep their background local to the form.
pub(super) fn dialog_frame(ctx: &Ctx) -> egui::Frame {
    egui::Frame::window(&ctx.style())
        .fill(FACE)
        .inner_margin(0.)
}
pub(super) fn caption_bar(ui: &mut Ui, title: &str, width: f32, open: &mut bool) {
    dialog_caption(ui, title, width, Some(open));
}

pub(super) fn dialog_caption(ui: &mut Ui, title: &str, width: f32, open: Option<&mut bool>) {
    ui.memory_mut(|m| m.set_modal_layer(ui.layer_id()));
    let (bar, _) = ui.allocate_exact_size(vec2(width, 27.), Sense::hover());
    fill(ui, bar, Color32::from_rgb(248, 244, 235));
    let close = Rect::from_min_size(bar.right_top() - vec2(44., 0.), vec2(44., 27.));
    if let Some(open) = open {
        let response = ui.interact(close, ui.id().with("close"), Sense::click());
        if response.hovered() {
            fill(ui, close, Color32::from_rgb(196, 43, 28));
        }
        let ink = if response.hovered() { WHITE } else { INK };
        for y in [-5., 5.] {
            ui.painter().line_segment(
                [close.center() + vec2(-5., y), close.center() + vec2(5., -y)],
                (1., ink),
            );
        }
        if response.clicked() {
            *open = false;
        }
    }
    let label = Rect::from_min_max(bar.min + vec2(8., 0.), close.left_bottom());
    ui.painter()
        .with_clip_rect(ui.clip_rect().intersect(label))
        .text(
            label.left_center(),
            Align2::LEFT_CENTER,
            title,
            FontId::proportional(12.),
            INK,
        );
    let visual = ui.visuals_mut();
    if visual.dark_mode {
        *visual = egui::Visuals::light();
        visual.panel_fill = FACE;
        visual.window_fill = FACE;
        visual.override_text_color = Some(INK);
    }
    for state in [
        &mut visual.widgets.inactive,
        &mut visual.widgets.hovered,
        &mut visual.widgets.active,
        &mut visual.widgets.open,
    ] {
        state.bg_stroke = egui::Stroke::new(1_f32, DIM);
        state.bg_fill = WHITE;
        state.weak_bg_fill = WHITE;
        state.fg_stroke.color = INK;
        state.expansion = 0.;
    }
}
pub(super) fn spin_buttons(ui: &mut Ui, bounds: Rect) -> Option<bool> {
    let mid = bounds.center().y.floor();
    let mut result = None;
    for up in [true, false] {
        let mut r = bounds;
        if up {
            r.max.y = mid;
        } else {
            r.min.y = mid;
        }
        let response = button(ui, r, "", true, false);
        if response.clicked() {
            result = Some(up);
        }
        let p = r.center().round();
        let direction = if up { 1. } else { -1. };
        for row in 0..3 {
            let at = p + vec2(0., (row as f32 - 1.) * direction);
            let half = vec2(row as f32 + 0.5, 0.);
            ui.painter()
                .line_segment([at - half, at + half], (1., Color32::BLACK));
        }
    }
    result
}

pub(super) fn button(ui: &mut Ui, r: Rect, s: &str, on: bool, pressed: bool) -> Response {
    let response = ui.allocate_rect(r, if on { Sense::click() } else { Sense::hover() });
    let pushed = pressed || response.is_pointer_button_down_on();
    fill(ui, r, FACE);
    if pressed {
        // Checked buttons have a one-pixel dither. A mesh keeps each dot
        // opaque and avoids antialiasing hundreds of separate shapes.
        let mut mesh = egui::Mesh::default();
        for y in 2..r.height() as i32 - 2 {
            for x in (3 - y % 2..r.width() as i32 - 2).step_by(2) {
                mesh.add_colored_rect(rect(r.min, x, y, 1, 1), WHITE);
            }
        }
        ui.painter().add(mesh);
    }
    bevel(ui, r, pushed);
    if !on {
        text(
            ui,
            r.translate(vec2(1., 1.)),
            s,
            Align2::CENTER_CENTER,
            WHITE,
        );
    }
    text(
        ui,
        r.translate(if pushed {
            vec2(1., 1.)
        } else {
            egui::Vec2::ZERO
        }),
        s,
        Align2::CENTER_CENTER,
        if on { INK } else { DIM },
    );
    response
}

impl Editor {
    pub(super) fn setup(&mut self, _ctx: &Ctx, reference: Option<&Path>) {
        self.controls.load(reference);
        if self.shot.is_some() {
            if let Ok(screen) = std::env::var("WORLDED_SCREEN") {
                let (tool, show) = match screen.as_str() {
                    "ground" => (1, true),
                    "structure" => (4, false),
                    "facade" => (12, false),
                    "containers" => (9, true),
                    "last" => (9, true),
                    "lights" => (6, true),
                    "inventory" | "npc" | "skills" | "stats" | "spells" => (8, false),
                    "armor" => (13, false),
                    "weapon" => (10, false),
                    _ => (9, false),
                };
                if screen == "house" && self.house {
                    let change = (|| -> Result<()> {
                        let d = &mut self.d;
                        let p = palette::objects(&mut d.assets)
                            .into_iter()
                            .find(|p| p.id == 3044)
                            .context("No chest")?;
                        let m = d.map.as_mut().context("No map")?;
                        let mut brush = m.prototype_brush(&mut d.assets, &p, None, 50)?;
                        brush.position((d.view.x, d.view.y), (0, 0));
                        m.commit_brush(&mut d.assets, brush)?;
                        self.open_listing()
                    })();
                    if let Err(e) = change {
                        self.status = format!("{e:#}");
                    }
                }
                if screen == "script-id" {
                    self.pending = Some(Action::Marker(
                        (0, 0),
                        Marker::tile(document::ScriptData::initial()),
                    ));
                }
                if screen == "flags" {
                    self.pending = Some(Action::Marker(
                        (0, 0),
                        Marker::Script(
                            document::ScriptData {
                                id: 70,
                                flags: 0x10000049,
                                counters: [1, 2, 3, 4],
                            },
                            None,
                        ),
                    ));
                }
                if screen == "jump" {
                    self.pending = Some(Action::Marker(
                        (0, 0),
                        Marker::Jump(
                            document::JumpDialog::new(
                                &mut self.d.assets,
                                Some(Jump {
                                    map: -1,
                                    x: 1916,
                                    y: 134,
                                    flags: 0,
                                }),
                            )
                            .unwrap(),
                        ),
                    ));
                }
                if let Some(id) = match screen.as_str() {
                    "sound" => Some(40161),
                    "sector-delete" => Some(40184),
                    "town" => Some(40159),
                    "scheme" => Some(40160),
                    "aptitude" => Some(40171),
                    _ => None,
                } {
                    self.pending = Marker::sector(&mut self.d.assets, id, Default::default())
                        .ok()
                        .map(|m| Action::Marker((0, 0), m));
                }
                if screen == "module" {
                    self.edit = Some(40179);
                }
                if screen == "gold" {
                    self.controls.pending_gold = self.gold;
                    self.edit = Some(19);
                }
                if screen == "color" {
                    self.controls.color = Color32::from_rgb(82, 149, 27);
                    self.edit = Some(6);
                }
                if screen == "newmap" {
                    self.edit = Some(40003);
                }
                if screen == "editlight" {
                    let art = palette::art_choices(&mut self.d.assets, 6)
                        .get(4)
                        .map_or(0x90000000, |p| p.0);
                    self.context.show_light(
                        Light {
                            art,
                            color: 0xbb8877,
                            ..Default::default()
                        },
                        &mut self.d.assets,
                    );
                }
                if screen == "map" {
                    self.edit = Some(40004);
                }
                self.palette.activate(&mut self.d, tool);
                if matches!(
                    screen.as_str(),
                    "inventory"
                        | "npc"
                        | "skills"
                        | "stats"
                        | "spells"
                        | "script"
                        | "sheet"
                        | "armor"
                        | "weapon"
                ) {
                    if let Err(e) = self.prototype() {
                        self.status = format!("{e:#}");
                    }
                }
                self.context.open_subpage(match screen.as_str() {
                    "inventory" => 1174,
                    "skills" => 1267,
                    "stats" => 1183,
                    "spells" => 1266,
                    "script" => 1079,
                    _ => 0,
                });
                if screen == "terrain" {
                    self.terrain = Terrain::open(&mut self.d).ok();
                }
                if show {
                    let page = if screen == "last" {
                        self.palette.rows.len().saturating_sub(1) / 10 * 10
                    } else {
                        0
                    };
                    self.palette.page = Some(page);
                    self.palette.selected = page;
                }
            }
        }
    }
    pub(super) fn workspace_content(&mut self, ctx: &Ctx) {
        let m = self.d.map.as_ref();
        let changed = m.is_some_and(map::Map::dirty);
        let title = if self.d.module.is_empty() {
            TITLE.to_owned()
        } else {
            format!(
                "{} - [{} : {}{}]",
                TITLE,
                if self.house {
                    "Edwin Harrow"
                } else {
                    &self.d.module
                },
                m.map_or("untitled", |m| &m.info.name),
                if changed { "*" } else { "" }
            )
        };
        if self.previous_title != title {
            ctx.send_viewport_cmd(egui::ViewportCommand::Title(title.clone()));
            self.previous_title = title;
        }
        self.studio_panels(ctx);
        if let Some(t) = &mut self.terrain {
            let mut open = true;
            if let Err(e) = t.draw(ctx, &mut self.d, &mut open, &mut self.dirty) {
                let _ = t.finish(&mut self.d, true);
                self.status = format!("{e:#}");
                open = false;
            }
            if !open {
                self.terrain = None;
            }
        }
        let pick = self.palette.picker(ctx, &mut self.d);
        if self.palette.page.is_none() {
            if let (Some((x, y)), Some(i)) = (self.context.fill.take(), pick) {
                if let Err(e) = self
                    .d
                    .edit_map("Fill ground", |m, a, g| g.fill(m, a, x, y, i))
                {
                    self.status = format!("{e:#}");
                }
                self.dirty = true;
            }
        }
        self.inspect(ctx);
        self.options(ctx);
    }
}
impl Palette {
    pub(super) fn preview(
        &mut self,
        ui: &Ui,
        d: &mut Document,
        r: Rect,
        art: Option<u32>,
        panel: Option<u32>,
    ) -> Option<String> {
        let t = self.tool();
        let (w, h) = (r.width() as usize, r.height() as usize);
        let transparent = d.view.logical && panel.is_none() && self.page.is_none();
        let bg = if transparent {
            u32::MAX
        } else if panel.is_none() {
            0x3c
        } else {
            0
        };
        if art.is_none() && panel.is_none() {
            fill(ui, r, Color32::from_rgb(0, 0, bg as u8));
            return None;
        }
        if self.thumbs.len() > 128 {
            self.thumbs.clear();
        }
        let (tex, error) = self
            .thumbs
            .entry((art, w, h, panel, t, transparent))
            .or_insert_with(|| {
                let mut data = vec![bg; w * h];
                let mut error = None;
                if let Some(art) = art {
                    if t == 1 {
                        preview::ground_thumbnail(&mut d.assets, art, &mut data, w, h);
                    } else if let Some(color) = panel.filter(|_| t == 6) {
                        data = render::light_thumbnail(
                            &mut d.assets,
                            Light {
                                art,
                                color,
                                ..Default::default()
                            },
                            &d.view,
                            w,
                            h,
                            0,
                        );
                    } else if panel.is_some() {
                        preview::panel_thumbnail(&mut d.assets, art, &mut data, w, h, t);
                    } else {
                        error = preview::thumbnail(&mut d.assets, art, &mut data, w, h)
                            .err()
                            .map(|e| e.to_string());
                    }
                }
                if panel.is_some() {
                    preview::panel_frame(&mut data, w, h);
                }
                let mut image = pixels(w, h, &data);
                if transparent {
                    for (raw, pixel) in data.iter().zip(&mut image.pixels) {
                        if *raw == bg {
                            *pixel = Color32::TRANSPARENT;
                        }
                    }
                }
                let texture = ui.ctx().load_texture(
                    format!("art-{art:?}"),
                    image,
                    egui::TextureOptions::NEAREST,
                );
                (texture, error)
            });
        show_texture(ui, tex, r);
        error.clone()
    }
    pub(super) fn picker(&mut self, ctx: &Ctx, d: &mut Document) -> Option<usize> {
        let mut page = self.page?;
        let t = self.tool();
        let art = matches!(t, 1 | 6) || self.alternates.is_some();
        let count = self.alternates.as_ref().unwrap_or(&self.rows).len();
        let mut ok = false;
        let mut cancel = ctx.input(|i| i.key_pressed(egui::Key::Escape));

        let mut open = true;
        let columns = if art { 6 } else { 5 };
        let capacity = if art { 18 } else { 10 };
        let title = if self.alternates.is_some() {
            "Appearance"
        } else {
            NAMES[t]
        };
        egui::Window::new(title)
            .id(egui::Id::new("browse-art"))
            .open(&mut open)
            .resizable(false)
            .collapsible(false)
            .show(ctx, |ui| {
                egui::Grid::new("choices")
                    .num_columns(columns)
                    .show(ui, |ui| {
                        for slot in 0..capacity {
                            let (r, response) =
                                ui.allocate_exact_size(vec2(82., 99.), Sense::click());
                            if let Some(i) = preview::slot_index(page, slot, count) {
                                let (id, name) =
                                    self.alternates.as_ref().unwrap_or(&self.rows)[i].clone();
                                let inner = r.shrink(3.);
                                let thumb =
                                    Rect::from_min_size(inner.min, vec2(inner.width(), 74.));
                                self.preview(ui, d, thumb, Some(id), None);
                                let color = if self.selected == i {
                                    ui.visuals().selection.stroke.color
                                } else {
                                    ui.visuals().text_color()
                                };
                                ui.painter().with_clip_rect(inner).text(
                                    inner.left_bottom(),
                                    Align2::LEFT_BOTTOM,
                                    &name,
                                    FontId::proportional(12.),
                                    color,
                                );
                                if response.clicked() || response.double_clicked() {
                                    self.selected = i;
                                    ok = response.double_clicked();
                                }
                                if self.selected == i || response.hovered() {
                                    ui.painter().rect_stroke(
                                        r,
                                        3.,
                                        (2., color),
                                        egui::StrokeKind::Inside,
                                    );
                                }
                                response.on_hover_text(name);
                            }
                            if (slot + 1) % columns == 0 {
                                ui.end_row();
                            }
                        }
                    });
                ui.separator();
                ui.horizontal(|ui| {
                    if ui
                        .add_enabled(page > 0, egui::Button::new("Back"))
                        .clicked()
                    {
                        page = page.saturating_sub(capacity);
                    }
                    ui.label(format!(
                        "{} / {}",
                        page / capacity + 1,
                        count.div_ceil(capacity).max(1)
                    ));
                    if ui
                        .add_enabled(page + capacity < count, egui::Button::new("Next"))
                        .clicked()
                    {
                        page += capacity;
                    }
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        cancel |= ui.button("Cancel").clicked();
                        ok |= ui
                            .add_enabled(self.selected < count, egui::Button::new("Apply"))
                            .clicked()
                            || (self.selected < count
                                && ctx.input(|i| i.key_pressed(egui::Key::Enter)));
                    });
                });
            });
        if ok && open && !cancel {
            if let Some(choices) = &self.alternates {
                self.appearances[t] = Some(choices[self.selected].0);
            } else {
                self.variants[t] = self.selected;
                self.appearances[t] = None;
                if t == 1 {
                    d.ground.selected = self.selected;
                }
            }
        }
        self.page = (open && !cancel && !ok).then_some(page);
        if self.page.is_none() {
            self.alternates = None;
        }
        (ok && open && !cancel).then_some(self.selected)
    }
}

pub(super) struct Terrain {
    rows: Rows,
    colors: [u32; 32],
    center: Tile,
    kind: usize,
    radius: i32,
    zoom: i32,
    tex: Option<TextureHandle>,
    painting: bool,
    cancelled: bool,
}
impl Terrain {
    pub(super) fn open(d: &mut Document) -> Result<Self> {
        ensure!(!d.campaign(), "Base terrain is only editable in modules");
        let m = d.map.as_ref().context("No map")?;
        let mut rows = palette::terrains(&mut d.assets);
        ensure!(!rows.is_empty(), "No terrain types");
        rows.sort_by_cached_key(|v| v.1.to_lowercase());
        Ok(Self {
            rows,
            colors: render::terrain_colors(&mut d.assets)?,
            center: (m.width / 128, m.height / 128),
            kind: 0,
            radius: 0,
            zoom: [16, 8, 4, 2]
                .into_iter()
                .find(|z| (m.width / 64) * z <= 640 && (m.height / 64) * z <= 480)
                .unwrap_or(2),
            tex: None,
            painting: false,
            cancelled: false,
        })
    }
    fn paint(&mut self, d: &mut Document, (x, y): Tile) -> Result<()> {
        if !self.painting {
            d.begin_transaction("Sector terrain")?;
            self.painting = true;
        }
        let m = d.map.as_mut().context("No map")?;
        for sy in y - self.radius..=y + self.radius {
            for sx in x - self.radius..=x + self.radius {
                if m.terrain(sx, sy).is_some() {
                    m.paint_terrain(&mut d.assets, sx, sy, self.rows[self.kind].0);
                }
            }
        }
        Ok(())
    }
    fn finish(&mut self, d: &mut Document, cancel: bool) -> Result<()> {
        if std::mem::take(&mut self.painting) {
            if cancel {
                d.rollback()?;
            } else {
                d.commit_transaction()?;
            }
            d.renderer = Default::default();
        }
        Ok(())
    }
    fn draw(
        &mut self,
        ctx: &Ctx,
        d: &mut Document,
        open: &mut bool,
        dirty: &mut bool,
    ) -> Result<()> {
        let escape = ctx.input(|i| i.key_pressed(egui::Key::Escape));
        if escape {
            if self.painting {
                self.finish(d, true)?;
                self.cancelled = true;
                *dirty = true;
            } else {
                *open = false;
                return Ok(());
            }
        }
        egui::Modal::new("base-terrain".into())
            .show(ctx, |ui| self.panel(ui, d, open, dirty))
            .inner?;
        if !*open || !ctx.input(|i| i.pointer.primary_down()) {
            self.cancelled = false;
            self.finish(d, false)?;
        }
        Ok(())
    }
    fn panel(
        &mut self,
        ui: &mut Ui,
        d: &mut Document,
        open: &mut bool,
        dirty: &mut bool,
    ) -> Result<()> {
        let ctx = ui.ctx().clone();
        ui.set_width((ctx.screen_rect().width() - 60.).clamp(340., 680.));
        ui.horizontal(|ui| {
            ui.heading("Sector terrain");
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                if ui.button("Done").clicked() {
                    *open = false;
                }
            });
        });
        ui.label("Paint empty sectors. Light sectors are protected.");
        ui.label("Right-click to center the map.");
        let m = d.map.as_ref().context("No map")?;
        ui.horizontal(|ui| {
            egui::ComboBox::from_id_salt("type").width(114.).show_index(
                ui,
                &mut self.kind,
                self.rows.len(),
                |i| &self.rows[i].1,
            );
            egui::ComboBox::from_id_salt("diameter")
                .width(57.)
                .selected_text((2 * self.radius + 1).to_string())
                .show_ui(ui, |ui| {
                    for i in 0..=12 {
                        ui.selectable_value(&mut self.radius, i, (2 * i + 1).to_string());
                    }
                });
            if ui.button("+").clicked() {
                self.zoom = (self.zoom * 2).min(32);
            }
            if ui.button("-").clicked() {
                self.zoom = (self.zoom / 2).max(2);
            }
        });
        let (w, h) = (
            ui.available_width().max(80.) as i32 - 22,
            (ctx.screen_rect().height() - 224.).clamp(120., 520.) as i32,
        );
        let (area, r) = ui.allocate_exact_size(vec2(w as f32, h as f32), Sense::click_and_drag());
        ui.spacing_mut().slider_width = w as f32;
        ui.add(egui::Slider::new(&mut self.center.0, 0..=m.width / 64 - 1).show_value(false));
        ui.spacing_mut().slider_width = h as f32;
        ui.put(
            rect(area.min, w, 0, 18, h),
            egui::Slider::new(&mut self.center.1, 0..=m.height / 64 - 1)
                .vertical()
                .show_value(false),
        );
        if r.hovered() {
            let wheel = ui.input(|i| i.raw_scroll_delta.y);
            if wheel != 0. {
                self.zoom = if wheel > 0. {
                    (self.zoom * 2).min(32)
                } else {
                    (self.zoom / 2).max(2)
                };
            }
        }
        let (cx, cy) = self.center;
        let zoom = self.zoom;
        let locate = |x: i32, y: i32| {
            (
                cx + (w / 2 - x).div_euclid(zoom),
                cy + (y - h / 2).div_euclid(zoom),
            )
        };
        let mut center = None;
        if let Some(p) = r.interact_pointer_pos().filter(|p| area.contains(*p)) {
            let pos = p - area.min;
            let (x, y) = locate(pos.x as i32, pos.y as i32);
            if m.terrain(x, y).is_some() {
                if r.secondary_clicked() {
                    center = Some((x * 64 + 32, y * 64 + 32));
                } else if !self.cancelled
                    && ((r.is_pointer_button_down_on() && ui.input(|i| i.pointer.primary_down()))
                        || (r.clicked() && !self.painting))
                {
                    self.paint(d, (x, y))?;
                    *dirty = true;
                }
            }
        }
        let m = d.map.as_ref().context("No map")?;
        let mut bitmap = Vec::with_capacity((w * h) as usize);
        for y in 0..h {
            for x in 0..w {
                let (sx, sy) = locate(x, y);
                let rgb = m.terrain(sx, sy).map_or(0, |cell| {
                    let c = self.colors[(cell >> 11) as usize];
                    if m.has_sector(sx, sy) {
                        ((c & 0xfefefe) >> 1) + 0x7f7f7f
                    } else {
                        c
                    }
                });
                bitmap.push(rgb);
            }
        }
        update_texture(
            ui,
            &mut self.tex,
            "terrain",
            pixels(w as usize, h as usize, &bitmap),
        );
        show_texture(ui, self.tex.as_ref().unwrap(), area);
        if let Some(p) = r.hover_pos() {
            let pos = p - area.min;
            let (x, y) = locate(pos.x as i32, pos.y as i32);
            if m.terrain(x, y).is_some() {
                let min = area.min
                    + vec2(
                        (w / 2 - (x - cx + self.radius + 1) * zoom + 1) as f32,
                        (h / 2 + (y - cy - self.radius) * zoom) as f32,
                    );
                let side = ((2 * self.radius + 1) * zoom) as f32;
                ui.painter().with_clip_rect(area).rect_stroke(
                    Rect::from_min_size(min, vec2(side, side)),
                    0.,
                    (1., Color32::YELLOW),
                    egui::StrokeKind::Inside,
                );
                r.on_hover_text(format!("Sector {x}, {y}"));
            }
        }
        if let Some((x, y)) = center {
            d.center(x, y);
            *dirty = true;
        }
        Ok(())
    }
}

#[test]
fn property_controls_keep_a_readable_palette_inside_a_dark_workspace() {
    let ctx = Ctx::default();
    ctx.set_visuals(egui::Visuals::dark());
    let _ = ctx.run(Default::default(), |ctx| {
        let frame = dialog_frame(ctx);
        assert_eq!(frame.fill, FACE);
        egui::Window::new("Dialog").frame(frame).show(ctx, |ui| {
            dialog_caption(ui, "Title", 240., None);
            assert!(!ui.visuals().dark_mode);
            assert_eq!(ui.visuals().text_color(), INK);
            assert_eq!(ui.visuals().widgets.inactive.bg_fill, WHITE);
        });
        assert!(ctx.style().visuals.dark_mode);
    });
}

#[test]
fn sector_brush_groups_the_drag_and_supports_cancel() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let mut d = Document::open(temp.path(), "Fixture")?;
    d.blank()?;
    let mut t = Terrain {
        rows: vec![(1, "Grass".into())],
        colors: [0; 32],
        center: (0, 0),
        kind: 0,
        radius: 0,
        zoom: 2,
        tex: None,
        painting: false,
        cancelled: false,
    };
    let cell = |d: &Document, x| d.map.as_ref().unwrap().terrain(x, 1).unwrap();
    let base = cell(&d, 1);
    let next = cell(&d, 2);
    t.rows[0].0 = u32::from((base >> 11) ^ 1);
    t.paint(&mut d, (1, 1))?;
    t.paint(&mut d, (2, 1))?;
    t.finish(&mut d, false)?;
    assert_ne!(cell(&d, 1), base);
    assert_ne!(cell(&d, 2), next);
    d.undo()?;
    assert_eq!((cell(&d, 1), cell(&d, 2)), (base, next));
    t.paint(&mut d, (1, 1))?;
    t.finish(&mut d, true)?;
    assert_eq!(cell(&d, 1), base);
    assert!(!d.history.in_transaction());
    Ok(())
}
