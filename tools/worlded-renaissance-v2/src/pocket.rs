//! DLG_INV_CONTAINER and DLG_INV_CRITTER.
use super::*;
use crate::inv_catalog::Dialog;

pub(super) struct Inventory {
    layout: Template,
    pub(super) draft: Dialog,
    kind: usize,
    selection: [Option<usize>; 3],
}
impl Inventory {
    pub(super) fn new(editor: &mut Editor, s: &Sheet) -> Result<Self> {
        let kind = s.edit.obj.kind;
        let a = &mut editor.d.assets;
        if editor.palette.protos.is_empty() {
            editor.palette.protos = palette::objects(a);
        }
        let mut draft = Dialog::new(a, &editor.palette.protos, kind, &s.items)?;
        let at = if draft.critter { 0x1b5b10 } else { 0x1b5cb0 };
        draft.types.sort_by_cached_key(|r| r.1.to_lowercase());
        ensure!(!draft.types.is_empty(), "Missing item types");
        Ok(Self {
            layout: Template::parse(&editor.controls.data, at)?,
            draft,
            kind: 0,
            selection: [None; 3],
        })
    }
    pub(super) fn draw(&mut self, ctx: &Ctx) -> Option<bool> {
        let mut open = true;
        let mut accept = false;
        let title = &self.layout.title;
        let size = vec2(self.layout.w as f32, self.layout.h as f32 + 30.);
        egui::Window::new(title)
            .id(egui::Id::new(("inventory", self.draft.critter)))
            .default_size(size)
            .default_pos(ctx.screen_rect().center() - size * 0.5)
            .collapsible(false)
            .resizable(false)
            .title_bar(false)
            .frame(widgets::dialog_frame(ctx))
            .show(ctx, |ui| {
                widgets::caption_bar(ui, title, size.x, &mut open);
                ui.style_mut().override_font_id = Some(egui::FontId::proportional(11.));
                let o = ui.cursor().min;
                let area = |x, y, w, h| rect(o, unit_x(x), unit_y(y), unit_x(w), unit_y(h));
                ui.scope_builder(egui::UiBuilder::new().max_rect(area(5, 15, 94, 14)), |ui| {
                    egui::ComboBox::from_id_salt("inventory-type")
                        .width(141.)
                        .show_index(ui, &mut self.kind, self.draft.types.len(), |i| {
                            &self.draft.types[i].1
                        });
                });
                let kind = self.draft.types[self.kind].0;
                for column in 0..if self.draft.critter { 3 } else { 2 } {
                    let mut rows: Vec<(usize, String)> = if column == 0 {
                        self.draft
                            .catalog
                            .iter()
                            .filter(|(_, e)| e.kind == kind)
                            .map(|(&id, e)| (id as usize, e.text.clone()))
                            .collect()
                    } else {
                        self.draft
                            .items
                            .iter()
                            .enumerate()
                            .filter(|(_, e)| (e.slot >= 1000) == (column == 2))
                            .map(|(i, e)| {
                                (
                                    i,
                                    self.draft
                                        .catalog
                                        .get(&e.proto)
                                        .map_or_else(|| e.proto.to_string(), |p| p.text.clone()),
                                )
                            })
                            .collect()
                    };
                    rows.sort_by_cached_key(|(_, name)| name.to_lowercase());
                    let selected = &mut self.selection[column];
                    if !rows.iter().any(|r| Some(r.0) == *selected) {
                        *selected = rows.first().map(|r| r.0);
                    }
                    let r = if column == 0 {
                        area(5, 34, 94, 133)
                    } else {
                        area(5 + 100 * column as i32, 15, 94, 152)
                    };
                    ui.painter().rect_filled(r, 0., Color32::WHITE);
                    widgets::bevel(ui, r, true);
                    ui.scope_builder(egui::UiBuilder::new().max_rect(r.shrink(2.)), |ui| {
                        ui.spacing_mut().item_spacing = vec2(0., 0.);
                        ui.spacing_mut().button_padding = vec2(2., 0.);
                        ui.spacing_mut().interact_size.y = 14.;
                        egui::ScrollArea::both().id_salt(column).show(ui, |ui| {
                            for (i, label) in rows {
                                ui.selectable_value(selected, Some(i), label);
                            }
                        });
                    });
                }
                let [available, carried, worn] = self.selection;
                let slot = carried.and_then(|i| self.draft.free_slot(i));
                let mut cmd = 0;
                for c in &self.layout.controls {
                    let r = area(c.x, c.y, if c.id == 1176 { 94 } else { c.w }, c.h);
                    if c.class != 128 {
                        text(ui, r, &c.name, Align2::LEFT_CENTER, Color32::BLACK);
                        continue;
                    }
                    let enabled = match c.id {
                        1177 => available.is_some(),
                        1181 => carried.is_some(),
                        1180 => slot.is_some(),
                        1182 => worn.is_some(),
                        _ => true,
                    };
                    if button(ui, r, &c.name, enabled, false).clicked() {
                        cmd = c.id;
                    }
                }
                match cmd {
                    1 => accept = true,
                    1177 => {
                        self.selection[1] = Some(self.draft.items.len());
                        self.draft.items.push(Item {
                            id: [0; 24],
                            proto: available.unwrap() as u32,
                            slot: -1,
                        });
                    }
                    1181 => {
                        self.draft.items.remove(carried.unwrap());
                    }
                    1180 => {
                        self.draft.items[carried.unwrap()].slot = slot.unwrap();
                        self.selection[2] = carried;
                    }
                    1182 => {
                        self.draft.items[worn.unwrap()].slot = -1;
                        self.selection[1] = worn;
                    }
                    _ => {}
                }
                ui.advance_cursor_after_rect(rect(o, 0, 0, self.layout.w, self.layout.h));
            });
        if !open || ctx.input(|i| i.key_pressed(egui::Key::Escape)) {
            Some(false)
        } else {
            accept.then_some(true)
        }
    }
}
