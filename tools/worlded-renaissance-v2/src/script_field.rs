use super::*;
use crate::{
    document::ScriptData,
    operations::ATTACHMENTS,
    scripts::{self, Inbox, Navigation, Resource},
};
use std::time::{Duration, Instant};

#[derive(Default)]
pub(super) struct Field {
    catalog: Option<Vec<Resource>>,
    search: String,
    preview: Option<(i32, Result<serde_json::Value>)>,
    message: String,
}
impl Field {
    pub(super) fn invalidate(&mut self) {
        self.catalog = None;
        self.preview = None;
    }
    pub(super) fn draw(&mut self, ui: &mut Ui, d: &mut Document, data: &mut ScriptData) {
        let rows = self
            .catalog
            .get_or_insert_with(|| scripts::catalog(&d.assets));
        let before = data.id;
        ui.horizontal_wrapped(|ui| {
            ui.label("Script ID");
            ui.add(
                egui::DragValue::new(&mut data.id)
                    .range(0..=i32::MAX)
                    .speed(0.2),
            );
            egui::ComboBox::from_id_salt("resource-list")
                .width(275.)
                .selected_text(rows.iter().find(|r| r.id == data.id && r.active).map_or(
                    if data.id == 0 {
                        "None"
                    } else {
                        "Missing script"
                    },
                    |s| &s.path[4..],
                ))
                .show_ui(ui, |ui| {
                    let response = ui.add(
                        egui::TextEdit::singleline(&mut self.search)
                            .hint_text("Name or number")
                            .desired_width(260.),
                    );
                    if !self.search.is_empty() && ui.small_button("Clear filter").clicked() {
                        self.search.clear();
                        response.request_focus();
                    }
                    let q = self.search.to_lowercase();
                    for r in rows.iter().filter(|r| r.active && r.path.contains(&q)) {
                        if ui.selectable_label(data.id == r.id, &r.path[4..]).clicked() {
                            data.id = r.id;
                            self.search.clear();
                            ui.close_menu();
                            break;
                        }
                    }
                });
            if ui
                .add_enabled(data.id > 0, egui::Button::new("Detach"))
                .clicked()
            {
                data.id = 0;
            }
        });
        if data.id == 0 {
            *data = ScriptData::default();
            ui.label("Choose a resource or enter the number of a new script.");
            return;
        }
        if before == 0 {
            data.assign(&mut d.assets, data.id);
        }
        if self.preview.as_ref().is_none_or(|(id, _)| *id != data.id) {
            self.preview = Some((data.id, scripts::preview(&mut d.assets, data.id, 0, 8)));
            self.message.clear();
        }
        let exists = rows.iter().any(|r| r.id == data.id);
        ui.horizontal_wrapped(|ui| {
            if ui
                .button(if exists {
                    "Open in ScrEditor"
                } else {
                    "Create in ScrEditor"
                })
                .clicked()
            {
                self.message = d
                    .launch_resource(Some((data.id, false)))
                    .err()
                    .map(|e| format!("{e:#}"))
                    .unwrap_or_default();
            }
            if ui
                .button("Dialogue…")
                .on_hover_text("Open the dialogue with the same number")
                .clicked()
            {
                self.message = d
                    .launch_resource(Some((data.id, true)))
                    .err()
                    .map(|e| format!("{e:#}"))
                    .unwrap_or_default();
            }
            if ui
                .add_enabled(exists, egui::Button::new("Reset locals"))
                .on_hover_text("Restore flags and counters from the SCR header")
                .clicked()
            {
                data.assign(&mut d.assets, data.id);
            }
        });
        if !self.message.is_empty() {
            ui.colored_label(ui.visuals().error_fg_color, &self.message);
        }
        if let Some((_, preview)) = &self.preview {
            match preview {
                Err(e) => {
                    ui.colored_label(ui.visuals().warn_fg_color, format!("{e:#}"));
                }
                Ok(v) => {
                    ui.label(format!(
                        "{}   •   {} lines   {}",
                        if v["archive"] == true {
                            "Game archive"
                        } else {
                            "Loose file"
                        },
                        v["lines"],
                        v["description"].as_str().unwrap_or_default()
                    ));
                    if let Some(lines) = v["rows"].as_array().filter(|l| !l.is_empty()) {
                        egui::ScrollArea::both()
                            .id_salt("script-lines")
                            .max_height(105.)
                            .show(ui, |ui| {
                                for line in lines {
                                    let parts = &line["parts"];
                                    let op = |i: usize| parts[i]["name"].as_str().unwrap_or("?");
                                    ui.monospace(format!(
                                        "{:>3}   {}   ->   {}   /   {}",
                                        line["row"],
                                        op(0),
                                        op(1),
                                        op(2)
                                    ))
                                    .on_hover_text(parts.to_string());
                                }
                            });
                    }
                }
            }
        }
        ui.separator();
        ui.horizontal_wrapped(|ui| {
            ui.label("Flags");
            ui.add(egui::DragValue::new(&mut data.flags).hexadecimal(8, false, true));
            ui.label("Counters");
            for n in &mut data.counters {
                ui.add(egui::DragValue::new(n));
            }
        });
        ui.collapsing("Individual flags", |ui| {
            egui::Grid::new("flags").num_columns(8).show(ui, |ui| {
                for i in 0..32 {
                    let mask = 1 << i;
                    let mut b = data.flags & mask != 0;
                    if ui.checkbox(&mut b, i.to_string()).changed() {
                        data.flags ^= mask;
                    }
                    if i % 8 == 7 {
                        ui.end_row();
                    }
                }
            });
        });
    }
}
#[derive(Default)]
pub(super) struct Links {
    pub field: Field,
    inbox: Option<Inbox>,
    last: Option<Instant>,
    pub generation: u64,
    deferred: Option<Navigation>,
    search: Option<std::thread::JoinHandle<()>>,
}

impl Editor {
    pub(super) fn poll_links(&mut self, ctx: &Ctx) {
        if self.d.module.is_empty() {
            return;
        }
        let interval = Duration::from_millis(180);
        ctx.request_repaint_after(interval);
        if self.links.last.is_some_and(|t| t.elapsed() < interval) {
            return;
        }
        self.links.last = Some(Instant::now());
        if self.links.inbox.is_none() {
            self.links.inbox = Inbox::new(&self.d.root, &self.d.module).ok();
        }
        let Some(inbox) = self.links.inbox.clone() else {
            return;
        };
        let mut requests = self.links.deferred.take().into_iter().collect::<Vec<_>>();
        requests.extend(inbox.receive(false));
        for request in requests {
            match request {
                Navigation::Uses { id, token } => {
                    if !inbox.valid_search(&token) || id <= 0 {
                        continue;
                    }
                    if self
                        .links
                        .search
                        .as_ref()
                        .is_some_and(|job| !job.is_finished())
                        || self.d.history.in_transaction()
                    {
                        inbox.answer(
                            &token,
                            Err(anyhow::anyhow!(
                                "WorldEd is busy. Finish the current edit or search and try again."
                            )),
                        );
                        continue;
                    }
                    let (root, module) = (self.d.root.clone(), self.d.module.clone());
                    let maps = self.studio.open_maps(&self.d);
                    let bridge = inbox.clone();
                    self.links.search = Some(std::thread::spawn(move || {
                        let report = scripts::open_references(&root, &module, maps, id);
                        bridge.answer(&token, report);
                    }));
                }
                Navigation::Refresh(id) => {
                    match self.d.assets.refresh_scripts(&self.d.root, &self.d.module) {
                        Ok(()) => {
                            self.links.field.invalidate();
                            self.links.generation += 1;
                            self.status = format!("Refreshed script resources for #{id}");
                        }
                        Err(e) => self.status = format!("{e:#}"),
                    }
                }
                Navigation::Locate {
                    map,
                    x,
                    y,
                    proto,
                    index,
                } => {
                    if self.navigation_busy() {
                        self.status = format!("Finish editing to visit {map} ({x}, {y})");
                        self.links.deferred = Some(Navigation::Locate {
                            map,
                            x,
                            y,
                            proto,
                            index,
                        });
                        continue;
                    }
                    if !self.d.map.as_ref().is_some_and(|m| m.info.name == map) {
                        if self.d.untitled && self.d.map.as_ref().is_some_and(map::Map::has_edits) {
                            self.status = format!("Save before visiting {map} ({x}, {y})");
                            continue;
                        }
                        if let Err(e) = self.perform(ctx, Action::Load(map)) {
                            self.status = format!("{e:#}");
                            continue;
                        }
                    }
                    if let Err(e) = self.focus_reference(x, y, proto, index) {
                        self.status = format!("{e:#}");
                    }
                    ctx.send_viewport_cmd(egui::ViewportCommand::Minimized(false));
                    ctx.send_viewport_cmd(egui::ViewportCommand::Focus);
                }
                _ => {}
            }
        }
        if self.studio.test.running() {
            inbox.testing();
        }
        for (id, code) in inbox.reloads() {
            if self.studio.test.running() {
                self.status = match self.studio.test.reload_bytes(id, code) {
                    Ok(()) => format!("Queued script #{id} for the current test"),
                    Err(e) => e.to_string(),
                };
            }
        }
    }

    pub(super) fn script_dialog(
        &mut self,
        ctx: &Ctx,
        data: &mut ScriptData,
        sector: bool,
    ) -> Option<bool> {
        let mut answer = None;
        let mut open = true;
        egui::Window::new(if sector {
            "Sector script"
        } else {
            "Tile script"
        })
        .open(&mut open)
        .collapsible(false)
        .default_width(510.)
        .show(ctx, |ui| {
            self.links.field.draw(ui, &mut self.d, data);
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
}

pub(super) fn events(ui: &mut Ui, selected: &mut usize, rows: &[(usize, Vec<u8>)]) {
    egui::ComboBox::from_label("Event")
        .selected_text(ATTACHMENTS.get(*selected).copied().unwrap_or("Unknown"))
        .show_ui(ui, |ui| {
            for (i, name) in ATTACHMENTS.iter().enumerate() {
                let id = ScriptData::attachment(rows, i).id;
                let label = if id == 0 {
                    format!("{i}  {name}")
                } else {
                    format!("{i}  {name}   [#{id}]")
                };
                ui.selectable_value(selected, i, label);
            }
        });
}
