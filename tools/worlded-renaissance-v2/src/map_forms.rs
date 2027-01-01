//! Map and sector property sheets.
use super::widgets::{bevel, button, caption_bar, rect, text};
use super::*;
use crate::{assets::Assets, map::SectorProperties};
use egui::{Align2, Key, Pos2, Rect};

use document::ScriptData;
impl Marker {
    pub(super) fn tile(data: ScriptData) -> Self {
        Self::Script(data, None)
    }
    pub(super) fn sector(a: &mut Assets, id: u32, p: SectorProperties) -> Result<Self> {
        if id == 40155 {
            let data = ScriptData {
                id: p.script,
                flags: p.flags,
                counters: p.counters,
            };
            return Ok(Self::Script(data, Some(p)));
        }
        Ok(Self::Sector(
            id,
            p,
            document::sector_choices(a, id, p, "Default".into())?,
        ))
    }
}
fn divider(ui: &Ui, o: Pos2, x: i32, y: i32, width: i32) {
    for (dy, color) in [(0, Color32::from_gray(160)), (1, Color32::WHITE)] {
        ui.painter()
            .rect_filled(rect(o, x, y + dy, width, 1), 0., color);
    }
}
fn label(ui: &Ui, r: Rect, s: &str) {
    text(ui, r, s, Align2::LEFT_CENTER, Color32::BLACK);
}
pub(super) fn group(ui: &Ui, r: Rect, s: &str) {
    ui.painter().rect_stroke(
        r,
        0.,
        (1., Color32::from_gray(155)),
        egui::StrokeKind::Inside,
    );
    let title = rect(r.min, 7, -7, 7 + s.len() as i32 * 6, 14);
    ui.painter()
        .rect_filled(title, 0., ui.visuals().window_fill);
    label(ui, title, s);
}
fn pick(ui: &mut Ui, r: Rect, n: &mut i32, rows: &[(u32, String)]) {
    let title = rows
        .iter()
        .find(|p| p.0 as i32 == *n)
        .map(|p| p.1.clone())
        .unwrap_or_else(|| n.to_string());
    let id = ui.next_auto_id();
    ui.scope_builder(egui::UiBuilder::new().max_rect(r), |ui| {
        egui::ComboBox::from_id_salt(id)
            .width(r.width())
            .selected_text(title)
            .truncate()
            .show_ui(ui, |ui| {
                for (id, name) in rows {
                    ui.selectable_value(n, *id as i32, name);
                }
            });
    });
}
pub(super) fn numeric_spinner(
    ui: &mut Ui,
    mut bounds: Rect,
    value: &mut i32,
    range: std::ops::RangeInclusive<i32>,
) {
    bounds.max.x -= 18.;
    let mut field = egui::DragValue::new(value)
        .range(range.clone())
        .clamp_existing_to_range(false)
        .update_while_editing(false);
    if range == (-32768..=32767) || range == (0..=1000) || range == (0..=51) {
        field = field.custom_parser(|s| Some(f64::from(crate::schema::spinner_value(s))));
    }
    let mut layout = egui::Layout::centered_and_justified(egui::Direction::TopDown);
    layout.cross_align = egui::Align::Max;
    ui.allocate_new_ui(
        egui::UiBuilder::new().max_rect(bounds).layout(layout),
        |ui| {
            ui.spacing_mut().button_padding.x = 3.;
            ui.set_clip_rect(bounds.intersect(ui.clip_rect()));
            ui.add(field)
        },
    );
    if let Some(up) = widgets::spin_buttons(ui, rect(bounds.right_top(), 0, 0, 18, 21)) {
        *value = value
            .saturating_add(if up { 1 } else { -1 })
            .clamp(*range.start(), *range.end());
    }
}
impl Editor {
    pub(super) fn map_form(&mut self, ctx: &Ctx, marker: &mut Marker) -> Option<bool> {
        if let Marker::Script(script, sector) = marker {
            return self.script_dialog(ctx, script, sector.is_some());
        }
        let (title, w, h, x, y, cancel_x) = match marker {
            Marker::Jump(_) => ("Edit Jump Point", 294, 205, 126, 172, 207),
            Marker::Script(..) => unreachable!(),
            Marker::Sector(id @ (40158 | 40160), ..) => {
                (document::lighting_title(*id), 221, 164, 135, 130, 60)
            }
            Marker::Sector(40159, ..) => ("Select Townmap", 273, 81, 188, 49, 113),
            Marker::Sector(40161, ..) => ("Select Sound Scheme", 260, 109, 89, 75, 174),
            Marker::Sector(40171, ..) => ("Magic/Tech Apptitude", 333, 146, 173, 114, 248),
            _ => ("Delete sector?", 392, 110, 220, 75, 305),
        };
        let mut open = true;
        let mut ok = false;
        let mut cancel = false;
        egui::Window::new(title)
            .frame(widgets::dialog_frame(ctx))
            .default_size(vec2(w as f32, h as f32 + 30.))
            .default_pos(ctx.screen_rect().center() - vec2(w as f32, h as f32 + 30.) * 0.5)
            .title_bar(false)
            .resizable(false)
            .show(ctx, |ui| {
                caption_bar(ui, title, w as f32, &mut open);
                let o = ui.cursor().min;
                ui.set_min_size(vec2(w as f32, h as f32));
                match marker {
                    Marker::Jump(j) => {
                        group(ui, rect(o, 12, 10, 270, 49), "Destination Map");
                        pick(ui, rect(o, 18, 26, 252, 20), &mut j.dest.map, &j.choices);
                        group(ui, rect(o, 12, 68, 158, 86), "Destination Location");
                        for (cap, y, n) in [("X:", 88, &mut j.x), ("Y:", 119, &mut j.y)] {
                            label(ui, rect(o, 26, y, 15, 15), cap);
                            ui.put(
                                rect(o, 41, y, 108, 20),
                                egui::TextEdit::singleline(n)
                                    .horizontal_align(egui::Align::RIGHT)
                                    .char_limit(10),
                            );
                            n.retain(|c| c.is_ascii_digit());
                        }
                        ui.painter().line_segment(
                            [o + vec2(12., 163.), o + vec2(282., 163.)],
                            (1., Color32::GRAY),
                        );
                    }
                    Marker::Script(..) => unreachable!(),
                    Marker::Sector(id, p, choices) => match *id {
                        40158 | 40160 => {
                            group(ui, rect(o, 15, 8, 195, 41), "Scheme");
                            pick(ui, rect(o, 23, 24, 179, 21), &mut p.light, choices);
                            group(ui, rect(o, 15, 57, 195, 57), "Hour");
                            divider(ui, o, 15, 122, 195);
                            let enabled = *id == 40158;
                            if enabled {
                                ui.put(
                                    rect(o, 23, 81, 59, 21),
                                    egui::DragValue::new(&mut p.aptitude).range(0..=23),
                                );
                            } else {
                                bevel(ui, rect(o, 23, 81, 59, 21), true);
                            }
                            for (y, cap, add) in [(73, "+", 1), (89, "-", -1)] {
                                if button(ui, rect(o, 90, y, 15, 16), cap, enabled, false).clicked()
                                {
                                    p.aptitude = document::step_hour(p.aptitude, add > 0);
                                }
                            }
                        }
                        40159 => {
                            divider(ui, o, 8, 41, 255);
                            pick(ui, rect(o, 8, 8, 255, 20), &mut p.townmap, choices);
                            if button(
                                ui,
                                rect(o, 8, 49, 90, 23),
                                "Generate data",
                                !self.d.campaign() && !self.d.view.top_down && p.townmap != 0,
                                false,
                            )
                            .clicked()
                            {
                                if rfd::MessageDialog::new()
                                    .set_title("Generate Data?")
                                    .set_description(
                                        "Generate town map data and overwrite existing tiles?",
                                    )
                                    .set_buttons(rfd::MessageButtons::YesNo)
                                    .show()
                                    != rfd::MessageDialogResult::Yes
                                {
                                    return;
                                }
                                *id = 1083;
                                ok = true;
                            }
                        }
                        40161 => {
                            for (s, y, n) in
                                [("Music", 14, &mut p.music), ("Ambient", 42, &mut p.ambient)]
                            {
                                label(ui, rect(o, 11, y, 47, 19), s);
                                pick(ui, rect(o, 58, y, 192, 20), n, choices);
                            }
                        }
                        40171 => {
                            text(
                                ui,
                                rect(o, 128, 8, 75, 23),
                                &p.aptitude.to_string(),
                                Align2::CENTER_CENTER,
                                Color32::BLACK,
                            );
                            label(ui, rect(o, 8, 41, 38, 16), "Tech");
                            label(ui, rect(o, 285, 41, 38, 16), "Magic");
                            bevel(ui, rect(o, 128, 8, 75, 23), true);
                            divider(ui, o, 8, 98, 315);
                            ui.spacing_mut().slider_width = 214.;
                            ui.spacing_mut().slider_rail_height = 2.;
                            ui.spacing_mut().interact_size.y = 11.;
                            ui.visuals_mut().widgets.inactive.bg_fill = Color32::from_gray(120);
                            ui.put(
                                rect(o, 58, 42, 214, 11),
                                egui::Slider::new(&mut p.aptitude, -200..=200)
                                    .show_value(false)
                                    .handle_shape(egui::style::HandleShape::Rect {
                                        aspect_ratio: 0.45,
                                    }),
                            );
                            if button(ui, rect(o, 128, 67, 75, 23), "Reset", true, false).clicked()
                            {
                                p.aptitude = 0;
                            }
                        }
                        _ => {
                            label(
                                ui,
                                rect(o, 15, 12, 360, 20),
                                "Delete this sector and all objects in it?",
                            );
                            label(
                                ui,
                                rect(o, 15, 32, 360, 20),
                                "The sector will revert to its base terrain.",
                            );
                        }
                    },
                }
                let deleting = matches!(marker, Marker::Sector(40184, ..));
                ok |= button(
                    ui,
                    rect(o, x, y, 75, 23),
                    if deleting { "Yes" } else { "OK" },
                    true,
                    false,
                )
                .clicked();
                cancel = button(
                    ui,
                    rect(o, cancel_x, y, 75, 23),
                    if deleting { "No" } else { "Cancel" },
                    true,
                    false,
                )
                .clicked();
            });
        if !open || cancel || ctx.input(|i| i.key_pressed(Key::Escape)) {
            Some(false)
        } else if ok
            || (matches!(marker, Marker::Jump(_)) && ctx.input(|i| i.key_pressed(Key::Enter)))
        {
            Some(true)
        } else {
            None
        }
    }
    pub(super) fn apply_sector(
        &mut self,
        cmd: u32,
        p: SectorProperties,
        (x, y): Tile,
    ) -> Result<()> {
        let d = &mut self.d;
        let campaign = d.campaign();
        let m = d.map.as_mut().context("No active map")?;
        let a = &mut d.assets;
        self.dirty = true;
        let ask = |s: &str| {
            rfd::MessageDialog::new()
                .set_title(TITLE)
                .set_description(s)
                .set_buttons(rfd::MessageButtons::YesNo)
                .show()
                == rfd::MessageDialogResult::Yes
        };
        match cmd {
            40158 => {
                (d.view.indoor, d.view.outdoor) =
                    map::lighting::map_scheme(a, &m.info.name, p.light, p.aptitude)?;
                self.controls.hour = p.aptitude;
                return Ok(());
            }
            40160
                if map::lighting::map_default(a, &m.info.name)? != p.light
                    && !ask("Override the lighting scheme just for this sector?") =>
            {
                return Ok(())
            }
            40184 => {
                ensure!(!campaign, "Campaign resources are read-only");
                d.edit_map("Reset sector", |m, a, _| m.reset_sector(a, x, y))?;
                return Ok(());
            }
            1083 => ensure!(!campaign, "Campaign resources are read-only"),
            _ => {}
        }
        d.edit_map("Sector properties", |m, a, _| {
            m.set_sector_properties(a, x, y, p)
        })?;
        if cmd == 1083 {
            self.start_townmaps(Some((x, y)), true)?;
        }
        Ok(())
    }
}

// Resource 136. Sizes are sector counts, not tile coordinates.
impl Editor {
    pub(super) fn size_form(&mut self, ctx: &Ctx) {
        let rows = palette::terrains(&mut self.d.assets);
        let control = &mut self.controls;
        let mut terrain = rows.get(control.terrain).map_or(0, |t| t.0 as i32);
        let mut open = true;
        let mut ok = false;
        egui::Window::new("New Map")
            .title_bar(false)
            .resizable(false)
            .default_size(vec2(222., 236.))
            .default_pos(ctx.screen_rect().center() - vec2(111., 118.))
            .frame(widgets::dialog_frame(ctx))
            .show(ctx, |ui| {
                caption_bar(ui, "New Map", 222., &mut open);
                let o = ui.cursor().min;
                ui.set_min_size(vec2(222., 206.));
                group(ui, rect(o, 12, 10, 198, 52), "Base terrain:");
                pick(ui, rect(o, 21, 29, 180, 20), &mut terrain, &rows);
                group(ui, rect(o, 12, 68, 198, 78), "Sectors");
                for (s, y, n) in [
                    ("Width", 89, &mut control.size.0),
                    ("Height", 115, &mut control.size.1),
                ] {
                    text(
                        ui,
                        rect(o, 18, y, 60, 20),
                        s,
                        Align2::CENTER_CENTER,
                        Color32::BLACK,
                    );
                    ui.put(
                        rect(o, 84, y, 108, 20),
                        egui::DragValue::new(n).range(1..=4096),
                    );
                }
                widgets::bevel(ui, rect(o, 12, 159, 198, 2), true);
                ok = button(ui, rect(o, 60, 172, 72, 23), "OK", !rows.is_empty(), false).clicked();
                if button(ui, rect(o, 138, 172, 72, 23), "Cancel", true, false).clicked() {
                    open = false;
                }
            });
        control.terrain = rows
            .iter()
            .position(|v| v.0 as i32 == terrain)
            .unwrap_or_default();
        if !open || ctx.input(|i| i.key_pressed(Key::Escape)) {
            self.edit = None;
        } else if ok {
            self.edit = None;
            let (w, h) = control.size;
            // "New" has already confirmed abandoning the old document.
            if let Err(e) = self.perform(ctx, Action::Sized(w, h, terrain as u32)) {
                self.status = format!("{e:#}");
            }
        }
    }
}
