//! Secondary sheets bound to dialog units and field masks.
use super::*;
use crate::{map::levels, schema::Property::*};
pub(super) fn offset(page: i32, kind: u32) -> Option<usize> {
    Some(match page {
        1079 => 0x1b48c0,
        1081 if kind == 3 => 0x1b90a8,
        1081 => 0x1b9018,
        1082 => 0x1b4718,
        1185 => 0x1b7430,
        1183 => 0x1b5dd8,
        1200 => 0x1b6048,
        1254 => 0x1b72f0,
        1266 => 0x1b75f0,
        1267 => 0x1b8fb0,
        1269 => 0x1b8638,
        1270 => 0x1b8ad8,
        _ => return None,
    })
}
pub(super) struct Popup {
    pub(super) edit: Instance,
    layout: Template,
    id: i32,
    attachment: schema::Attachment,
    generator: Option<schema::Generator>,
    blend: schema::Blend,
    spells: [i32; 16],
    level: i32,
    training: Vec<String>,
    pub(super) error: String,
}
impl Popup {
    pub(super) fn new(data: &[u8], at: usize, s: &Sheet, last_generator: &mut i32) -> Result<Self> {
        let layout = Template::parse(data, at)?;
        let training = [0x1a2638, 0x1a2644, 0x1a2650, 0x1a2658]
            .into_iter()
            .map(|n| {
                let raw = data[n..].split(|&c| c == 0).next().unwrap();
                String::from_utf8_lossy(raw).to_string()
            })
            .collect();
        let level = if s.subpage == 1254 {
            Element(220, 17).read(&s.edit)?
        } else {
            0
        };
        Ok(Self {
            layout,
            id: s.subpage,
            generator: (s.subpage == 1269)
                .then(|| schema::Generator::load(&s.edit, last_generator)),
            blend: schema::Blend::load(&s.edit),
            spells: if s.subpage == 1266 {
                levels::spell_ranks(&s.edit)?
            } else {
                [0; 16]
            },
            edit: s.edit.clone(),
            attachment: if s.subpage == 1079 {
                schema::Attachment::load(&s.edit, 0)?
            } else {
                schema::Attachment::default()
            },
            level,
            training,
            error: String::new(),
        })
    }
    pub(super) fn script_draw(&mut self, ctx: &Ctx, editor: &mut Editor) -> Option<bool> {
        let mut open = true;
        let mut answer = None;
        egui::Window::new("Object scripts")
            .open(&mut open)
            .collapsible(false)
            .default_width(510.)
            .show(ctx, |ui| {
                let mut selected = self.attachment.event;
                match self.edit.array(32) {
                    Ok(rows) => script_field::events(ui, &mut selected, &rows),
                    Err(e) => self.error = format!("{e:#}"),
                }
                if selected != self.attachment.event {
                    match schema::Attachment::load(&self.edit, selected) {
                        Ok(row) => self.attachment = row,
                        Err(e) => self.error = format!("{e:#}"),
                    }
                }
                let mut data = self.attachment.data;
                editor.links.field.draw(ui, &mut editor.d, &mut data);
                if data != self.attachment.data {
                    match data.save_attachment(&mut self.edit, self.attachment.event) {
                        Ok(()) => self.attachment.data = data,
                        Err(e) => self.error = format!("{e:#}"),
                    }
                }
                if !self.error.is_empty() {
                    ui.colored_label(ui.visuals().error_fg_color, &self.error);
                }
                ui.separator();
                ui.horizontal(|ui| {
                    if ui.button("Apply").clicked() {
                        answer = Some(true)
                    }
                    if ui.button("Cancel").clicked() {
                        answer = Some(false)
                    }
                });
            });
        if !open || ctx.input(|i| i.key_pressed(egui::Key::Escape)) {
            return Some(false);
        }
        answer
    }
    pub(super) fn draw(
        &mut self,
        ctx: &Ctx,
        d: &mut Document,
        flags: &[(String, Property)],
    ) -> Option<bool> {
        let mut open = true;
        let requires_ok = matches!(self.id, 1082 | 1183 | 1185 | 1200);
        let mut result = None;
        let size = vec2(self.layout.w as f32, self.layout.h as f32)
            .min(ctx.screen_rect().size() - vec2(36., 88.));
        egui::Window::new(self.layout.title.clone())
            .default_size(size + vec2(0., 30.))
            .collapsible(false)
            .title_bar(false)
            .frame(widgets::dialog_frame(ctx))
            .resizable(false)
            .default_pos(ctx.screen_rect().center() - size * 0.5 - vec2(0., 15.))
            .show(ctx, |ui| {
                widgets::dialog_caption(
                    ui,
                    &self.layout.title,
                    (self.layout.w as f32).min(ctx.screen_rect().width() - 36.),
                    (!requires_ok).then_some(&mut open),
                );
                ui.set_min_size(size);
                ui.spacing_mut().interact_size = vec2(12., 12.);
                ui.spacing_mut().icon_width = 11.;
                ui.spacing_mut().icon_spacing = 2.;
                ui.style_mut().override_font_id = Some(egui::FontId::proportional(11.));
                match egui::ScrollArea::both()
                    .max_width((ctx.screen_rect().width() - 36.).max(160.))
                    .max_height((ctx.screen_rect().height() - 88.).max(120.))
                    .show(ui, |ui| self.fields(ui, d, flags))
                    .inner
                {
                    Ok(r) => result = r,
                    Err(e) => self.error = format!("{e:#}"),
                }
                if result == Some(true) && self.id == 1254 {
                    let mut next = self.edit.clone();
                    match levels::set_level_on_map(
                        d.map.as_ref(),
                        &mut next,
                        &mut d.assets,
                        self.level,
                    ) {
                        Ok(()) => self.edit = next,
                        Err(e) => {
                            self.error = format!("{e:#}");
                            result = None;
                        }
                    }
                }
                if !self.error.is_empty() {
                    ui.colored_label(Color32::DARK_RED, &self.error);
                }
            });
        if !requires_ok && (!open || ctx.input(|i| i.key_pressed(egui::Key::Escape))) {
            Some(false)
        } else {
            result
        }
    }
    fn fields(
        &mut self,
        ui: &mut Ui,
        d: &mut Document,
        flags: &[(String, Property)],
    ) -> Result<Option<bool>> {
        let o = ui.cursor().min;
        let area = |x, y, w, h| rect(o, unit_x(x), unit_y(y), unit_x(w), unit_y(h));
        let caption =
            |ui: &Ui, r: Rect, s: &str| text(ui, r, s, Align2::LEFT_CENTER, Color32::BLACK);
        let mut done = None;
        let e = &mut self.edit;
        let hp = if self.id == 1185 {
            levels::effective_hp(e, &mut d.assets)
        } else {
            (0, 0, 0, 0)
        };
        for c in &self.layout.controls {
            let r = area(c.x, c.y, c.w, c.h);
            let id = c.id;
            if id == 1080 {
                flag_column(ui, r.min, self.layout.h - unit_y(c.y), flags, e)?;
            }
            if c.style & 0x10000000 == 0 {
                continue;
            }
            if matches!(id, 1 | 2) {
                if button(ui, r, &c.name, true, false).clicked() {
                    done = Some(id == 1);
                }
                continue;
            }
            if let Some(g) = &mut self.generator {
                if id == 1270 {
                    toggle(ui, r, &mut g.enabled);
                } else {
                    ui.add_enabled_ui(
                        g.enabled || !matches!(id, 1267..=1269 | 1271..=1291),
                        |ui| {
                            generator_control(ui, c, r, g);
                        },
                    );
                }
                continue;
            }
            if self.id == 1270 {
                if id == 1292 {
                    toggle(ui, r, &mut self.blend.enabled);
                } else {
                    let mut area = r;
                    if id != 1293 {
                        area.max.x += 8.;
                    }
                    caption(ui, area, &c.name);
                    if id == 1293 {
                        ui.add_enabled_ui(self.blend.enabled, |ui| {
                            map_forms::numeric_spinner(
                                ui,
                                rect(r.right_top(), 0, -2, 47, 21),
                                &mut self.blend.alpha,
                                0..=255,
                            );
                        });
                    }
                }
                continue;
            }
            if c.class != 128 {
                if self.id == 1185 && id == 1093 && !matches!(e.obj.kind, 15 | 16) {
                    text(ui, r, &c.name, Align2::LEFT_CENTER, Color32::GRAY);
                    continue;
                }
                if c.h > 12 {
                    widgets::wrapped_text(ui, r, &c.name);
                } else {
                    caption(ui, r, &c.name);
                }
                match (self.id, id) {
                    (1185, 1005..=1007) => {
                        let prop = Number((id - 978) as usize);
                        let mut n = prop.read(e)?;
                        map_forms::numeric_spinner(
                            ui,
                            rect(r.right_top(), 0, -2, 63, 21),
                            &mut n,
                            -32768..=32767,
                        );
                        prop.write(e, n)?;
                    }
                    (1185, 1092..=1095) => stat_label(
                        ui,
                        rect(r.right_top(), 0, -2, 31, 16),
                        [hp.1, hp.0, hp.3, hp.2][(id - 1092) as usize],
                        false,
                    ),
                    (1254, 1255) => map_forms::numeric_spinner(
                        ui,
                        rect(r.right_top(), 0, -2, 39, 21),
                        &mut self.level,
                        0..=51,
                    ),
                    _ => {}
                }
            } else if c.style & 15 == 7 {
                ui.painter()
                    .rect_stroke(r, 0., (1., Color32::GRAY), egui::StrokeKind::Inside);
                caption(ui, area(c.x + 3, c.y - 4, c.w - 6, 9), &c.name);
            } else {
                match (self.id, id) {
                    (1266, 1261..=1340) => {
                        let rank = &mut self.spells[(id - 1261) as usize / 5];
                        let n = (id - 1261) % 5;
                        let mut value = *rank > n;
                        if ui
                            .scope_builder(
                                egui::UiBuilder::new()
                                    .max_rect(r)
                                    .layout(egui::Layout::left_to_right(egui::Align::Center)),
                                |ui| ui.checkbox(&mut value, &c.name),
                            )
                            .inner
                            .changed()
                        {
                            *rank = n + i32::from(value);
                        }
                    }
                    (1081, 1296..=1299) => {
                        let p = Bits(69, 6, 7);
                        let value = [1, 2, 0, 4][(id - 1296) as usize];
                        if ui
                            .put(r, egui::RadioButton::new(p.read(e)? == value, &c.name))
                            .clicked()
                        {
                            p.write(e, value)?;
                        }
                    }
                    (1081, 1300..=1302) => {
                        let value = [0, 16, 64][(id - 1300) as usize];
                        if ui
                            .put(r, egui::RadioButton::new(e.get(9) & 80 == value, &c.name))
                            .clicked()
                        {
                            e.set(9, (e.get(9) & !80) | value)?;
                        }
                    }
                    _ => {}
                }
            }
        }
        if done == Some(true) {
            if let Some(g) = self.generator {
                g.save(e, &mut d.last_generator)?;
            } else if self.id == 1270 {
                self.blend.save(e)?;
            } else if self.id == 1266 {
                levels::set_spells(e, &mut d.assets, self.spells)?;
            }
        }
        match self.id {
            1082 => {
                for (p, _, x, y) in schema::damage_positions() {
                    let mut n = p.read(e)?;
                    map_forms::numeric_spinner(
                        ui,
                        rect(o, unit_x(x), unit_y(y) - unit_y(2), 51, 21),
                        &mut n,
                        0..=1000,
                    );
                    p.write(e, n)?;
                }
            }
            1183 | 1200 => {
                let basic = self.id == 1183;
                let rows = levels::stat_rows(e, &mut d.assets);
                for (i, _, x, y) in schema::stat_positions(basic) {
                    let (base, effective) = rows[i];
                    let px = unit_x(x);
                    let py = unit_y(y) - unit_y(2);
                    if basic {
                        let mut n = base;
                        map_forms::numeric_spinner(ui, rect(o, px, py, 55, 21), &mut n, 0..=1000);
                        if n != base {
                            Element(220, i).write(e, n)?;
                        }
                    } else {
                        stat_label(ui, rect(o, px, py, 31, 16), base, false);
                    }
                    stat_label(
                        ui,
                        rect(o, px, unit_y(y + 15) - unit_y(2), 31, 16),
                        effective,
                        base != effective,
                    );
                }
            }
            1267 => {
                let rows = levels::skill_rows(e, &mut d.assets)?;
                let names = d.assets.table("mes/skill.mes")?;
                let mut action = None;
                for (idx, row) in rows.iter().enumerate() {
                    let i = idx as i32;
                    let x = 15 + i / 12 * (self.layout.w / 2);
                    let y = 16 + i % 12 * ((self.layout.h - 32) / 12);
                    let name = names.get(&i).map_or("", String::as_str);
                    let bounds = rect(o, x, y, 79, 16);
                    caption(ui, bounds, name);
                    ui.interact(bounds, ui.id().with(("skill", i)), egui::Sense::hover())
                        .on_hover_text(name);
                    let value = row.score.to_string();
                    for (left, width, height, control, label) in [
                        (81, 21, 21, levels::SkillControl::Points, value.as_str()),
                        (
                            129,
                            56,
                            17,
                            levels::SkillControl::Training,
                            self.training[row.training].as_str(),
                        ),
                    ] {
                        let numeric = matches!(control, levels::SkillControl::Points);
                        let field = rect(o, x + left, y - 2, width, height);
                        let response = ui.allocate_rect(field, egui::Sense::click());
                        if response.clicked() {
                            response.request_focus();
                        }
                        if !numeric {
                            ui.painter().rect_filled(field, 0., Color32::WHITE);
                        }
                        widgets::bevel(ui, field, true);
                        text(
                            ui,
                            field.shrink2(vec2(2., 0.)),
                            label,
                            if numeric {
                                Align2::RIGHT_CENTER
                            } else {
                                Align2::LEFT_CENTER
                            },
                            Color32::BLACK,
                        );
                        let arrows = rect(
                            o,
                            x + left + width,
                            y - 2,
                            if numeric { 18 } else { 16 },
                            height,
                        );
                        let step = widgets::spin_buttons(ui, arrows).or_else(|| {
                            if !response.has_focus() {
                                return None;
                            }
                            ui.input(|k| {
                                if k.key_pressed(egui::Key::ArrowUp) {
                                    Some(true)
                                } else if k.key_pressed(egui::Key::ArrowDown) {
                                    Some(false)
                                } else {
                                    None
                                }
                            })
                        });
                        if let Some(up) = step {
                            action = Some((idx, control, up));
                        }
                    }
                }
                if let Some((i, control, up)) = action {
                    levels::step_skill(e, &mut d.assets, i, control, up)?;
                }
            }
            _ => {}
        }
        ui.advance_cursor_after_rect(rect(o, 0, 0, self.layout.w, self.layout.h));
        Ok(done)
    }
}
fn toggle(ui: &mut Ui, r: Rect, on: &mut bool) {
    if button(ui, r, if *on { "Yes" } else { "No" }, true, *on).clicked() {
        *on = !*on;
    }
}

fn generator_control(ui: &mut Ui, c: &Control, r: Rect, g: &mut schema::Generator) {
    let id = c.id;
    match id {
        1271..=1273 | 1274 | 1276 | 1279..=1286 => {
            let selected = match id {
                1271..=1273 => g.time == id - 1270,
                1274 | 1276 => g.all == (id == 1276),
                _ => g.rate == id - 1279,
            };
            if ui
                .put(r, egui::RadioButton::new(selected, &c.name))
                .clicked()
            {
                match id {
                    1271..=1273 => g.time = id - 1270,
                    1274 | 1276 => g.all = id == 1276,
                    _ => g.rate = id - 1279,
                }
            }
        }
        1275 | 1291 => {
            let value = if id == 1275 {
                &mut g.unlimited
            } else {
                &mut g.inactive
            };
            ui.put(r, egui::Checkbox::new(value, &c.name));
        }
        1287..=1290 => {
            let mut border = r;
            border.min.y += 6.;
            ui.painter()
                .rect_stroke(border, 0., (1., Color32::GRAY), egui::StrokeKind::Inside);
            let title = rect(r.min, 4, 0, r.width() as i32 - 8, 13);
            ui.painter()
                .rect_filled(title, 0., ui.visuals().window_fill());
            text(ui, title, &c.name, Align2::CENTER_CENTER, Color32::BLACK);
        }
        _ => {
            text(
                ui,
                r,
                &c.name,
                if c.style & 3 == 2 {
                    Align2::RIGHT_CENTER
                } else {
                    Align2::LEFT_CENTER
                },
                Color32::BLACK,
            );
            let (value, range) = match id {
                1267 => (&mut g.id, 0..=255),
                1268 => (&mut g.concurrent, 1..=31),
                1269 => (&mut g.total, 1..=127),
                _ => return,
            };
            map_forms::numeric_spinner(ui, rect(r.right_top(), 0, -2, 63, 21), value, range);
        }
    }
}

fn stat_label(ui: &Ui, r: Rect, n: i32, changed: bool) {
    widgets::bevel(ui, r, true);
    text(
        ui,
        r.shrink2(vec2(2., 0.)),
        &n.to_string(),
        Align2::RIGHT_CENTER,
        if changed {
            Color32::RED
        } else {
            Color32::BLACK
        },
    );
}
