//! Dialog 157 for both placed lights and lights attached to objects.
use super::widgets::{bevel, button, caption_bar, rect, text};
use super::*;
use egui::{Align2, Key};

pub(super) struct LightSheet {
    pub original: Light,
    pub value: Light,
    picker: Palette,
    preview: Option<(Light, TextureHandle)>,
}
impl LightSheet {
    pub fn new(light: Light, a: &mut crate::assets::Assets) -> Self {
        let mut picker = Palette {
            rows: palette::art_choices(a, 6),
            ..Default::default()
        };
        picker.select_tool(6);
        Self {
            original: light,
            value: light,
            picker,
            preview: None,
        }
    }

    pub fn draw(&mut self, ctx: &Ctx, d: &mut Document) -> Option<bool> {
        let mut open = true;
        let mut answer = None;
        let nested = self.picker.page.is_some();
        let l = &mut self.value;
        egui::Window::new("Edit Light")
            .title_bar(false)
            .resizable(false)
            .default_size(vec2(324., 280.))
            .default_pos(ctx.screen_rect().center() - vec2(162., 140.))
            .frame(widgets::dialog_frame(ctx))
            .show(ctx, |ui| {
                caption_bar(ui, "Edit Light", 324., &mut open);
                let o = ui.cursor().min;
                ui.set_min_size(vec2(324., 250.));
                map_forms::group(ui, rect(o, 6, 7, 138, 202), "Art");
                map_forms::group(ui, rect(o, 153, 7, 165, 85), "Flags");
                map_forms::group(ui, rect(o, 153, 98, 165, 111), "Color");
                let r = rect(o, 12, 20, 126, 137);
                bevel(ui, r, true);
                if self.preview.as_ref().is_none_or(|(old, _)| old != l) {
                    let data =
                        render::light_thumbnail(&mut d.assets, *l, &d.view, 120, 130, 0xf0f0f0);
                    self.preview = Some((
                        *l,
                        ctx.load_texture(
                            "Edit Light",
                            pixels(120, 130, &data),
                            egui::TextureOptions::NEAREST,
                        ),
                    ));
                }
                if let Some((_, tex)) = &self.preview {
                    show_texture(ui, tex, rect(o, 15, 23, 120, 130));
                }
                let name = self
                    .picker
                    .rows
                    .iter()
                    .find(|p| p.0 >> 19 == l.art >> 19)
                    .map_or("<empty>", |p| &p.1);
                text(
                    ui,
                    rect(o, 12, 163, 126, 16),
                    name,
                    Align2::CENTER_CENTER,
                    Color32::BLACK,
                );
                if button(ui, rect(o, 75, 185, 63, 20), "Select...", true, false).clicked() {
                    self.picker.page = Some(0);
                }
                for (y, mask, cap) in [
                    (26, 2, "Dark (shadow)"),
                    (46, 32, "Don't animate"),
                    (65, 64, "Don't cast shadow"),
                ] {
                    let mut b = l.flags & mask != 0;
                    ui.add_enabled_ui(mask != 32, |ui| {
                        if ui
                            .put(rect(o, 165, y, 141, 19), egui::Checkbox::new(&mut b, cap))
                            .changed()
                        {
                            l.flags ^= mask;
                        }
                    });
                }
                let mut mode = match l.flags & 24 {
                    8 => 8,
                    16 => 16,
                    _ => 0,
                };
                for (y, value, cap) in [
                    (115, 8, "Indoor Ambient"),
                    (137, 16, "Outdoor Ambient"),
                    (159, 0, "Custom"),
                ] {
                    if ui
                        .put(
                            rect(o, 162, y, if value == 0 { 100 } else { 148 }, 20),
                            egui::RadioButton::new(mode == value, cap),
                        )
                        .clicked()
                    {
                        mode = value;
                        l.flags = (l.flags & !24) | value;
                    }
                }
                let [_, red, green, blue] = l.color.to_be_bytes();
                let mut rgb = [red, green, blue];
                ui.scope_builder(
                    egui::UiBuilder::new().max_rect(rect(o, 264, 159, 48, 20)),
                    |ui| {
                        if l.flags & 24 != 0 {
                            ui.disable();
                        }
                        ui.spacing_mut().interact_size = vec2(48., 20.);
                        if ui.color_edit_button_srgb(&mut rgb).changed() {
                            l.color = u32::from_be_bytes([0, rgb[0], rgb[1], rgb[2]]);
                        }
                    },
                );
                bevel(ui, rect(o, 6, 215, 308, 2), true);
                if button(ui, rect(o, 162, 224, 75, 23), "OK", true, false).clicked() {
                    answer = Some(true);
                }
                if button(ui, rect(o, 240, 224, 75, 23), "Cancel", true, false).clicked() {
                    answer = Some(false);
                }
            });
        if self.picker.page.is_some() {
            if let Some(i) = self.picker.picker(ctx, d) {
                l.art = self.picker.rows[i].0;
            }
            return None;
        }
        if !open || !nested && ctx.input(|i| i.key_pressed(Key::Escape)) {
            return Some(false);
        }
        answer
    }
}
