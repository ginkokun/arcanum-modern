use super::*;
impl Editor {
    pub(super) fn library(&mut self, ui: &mut Ui) {
        ui.horizontal(|ui| {
            ui.strong("Library");
            egui::ComboBox::from_id_salt("type")
                .width((ui.available_width() - 38.).max(72.))
                .selected_text(NAMES[self.palette.tool()])
                .show_ui(ui, |ui| {
                    for (id, name) in NAMES.iter().enumerate() {
                        if ui
                            .selectable_label(id == self.palette.tool(), *name)
                            .clicked()
                        {
                            self.tool(id);
                        }
                    }
                });
            if self.studio.quick.preload.is_none() {
                self.name_settings(ui);
            }
        });
        let t = self.palette.tool();
        let kind = palette::tool_kind(t);
        if kind.is_none() && !matches!(t, 0 | 1 | 4 | 12) && self.palette.rows.is_empty() {
            if matches!(t, 5 | 11 | 14) {
                ui.label("The wall style determines which openings are available.");
            }
            for (tab, items) in TABS {
                ui.separator();
                ui.strong(tab);
                ui.horizontal_wrapped(|ui| {
                    for &n in items {
                        if n != 0 && ui.selectable_label(t == n, NAMES[n]).clicked() {
                            self.tool(n);
                        }
                    }
                });
            }
            return;
        }
        let p = &mut self.palette;
        ui.add(
            egui::TextEdit::singleline(&mut self.studio.query)
                .hint_text("Name, ID or category")
                .desired_width(f32::INFINITY),
        );
        let q = crate::landmarks::fold(&self.studio.query);
        let prototypes = t == 0 || kind.is_some();
        let shelf = &mut self.studio.shelf;
        let prefs = &mut self.studio.prefs;
        let mut rows: Vec<(usize, u32, u32, String)> = vec![];
        if prototypes {
            if p.protos.is_empty() && self.studio.quick.preload.is_some() {
                ui.horizontal(|ui| {
                    ui.spinner();
                    ui.label("Loading prototypes…");
                });
                return;
            }
            let mut choice = p.choices[t];
            if kind.is_some() {
                egui::ComboBox::from_id_salt("category")
                    .width(ui.available_width() - 10.)
                    .selected_text(
                        p.categories
                            .get(choice.saturating_sub(1))
                            .map_or("Categories", |r| &r.1),
                    )
                    .show_ui(ui, |ui| {
                        for (i, (_, label)) in p.categories.iter().enumerate() {
                            ui.selectable_value(&mut choice, i + 1, label);
                        }
                    });
                if choice != p.choices[t] {
                    p.choices[t] = choice;
                    self.studio.selection.reset_tool();
                    p.variants[t] = 0;
                    p.appearances[t] = None;
                    p.populate(&mut self.d);
                    self.studio.filter = 0;
                    shelf.global = false;
                }
            }
            ui.horizontal_wrapped(|ui| {
                if kind.is_some() {
                    ui.selectable_value(&mut self.studio.filter, 0, "Category");
                }
                for (i, label) in [(1, "All"), (2, "Recent"), (3, "Stars")] {
                    ui.selectable_value(&mut self.studio.filter, i, label);
                }
                shelf.collections(ui, prefs, &mut self.studio.filter);
                if kind.is_some() && self.studio.filter != 0 {
                    ui.checkbox(&mut shelf.global, "All types");
                }
            });
            if !shelf.group.is_empty() {
                ui.horizontal_wrapped(|ui| {
                    ui.weak(format!("Shift-click  ·  {}", shelf.group));
                    if ui
                        .small_button("×")
                        .on_hover_text("Leave this collection")
                        .clicked()
                    {
                        shelf.group.clear();
                        self.studio.filter = 1;
                    }
                });
            }
            let global = t == 0 || (shelf.global && self.studio.filter != 0);
            let current = p.categories.get(choice.saturating_sub(1)).map(|r| r.0);
            for (i, proto) in p.protos.iter().enumerate() {
                if (!global && kind != Some(proto.kind))
                    || (global && proto.tool().is_none())
                    || !proto.matches(&q)
                {
                    continue;
                }
                let show = match self.studio.filter {
                    0 => t == 0 || current == Some(proto.category_id),
                    2 => prefs.recent.contains(&proto.id),
                    3 => prefs.favorites.contains(&proto.id),
                    4 => prefs
                        .groups
                        .get(&shelf.group)
                        .is_some_and(|s| s.contains(&proto.id)),
                    _ => true,
                };
                if !show {
                    continue;
                }
                let name = if proto.name.is_empty() {
                    &proto.category
                } else {
                    &proto.name
                };
                rows.push((i, proto.preview, proto.id, format!("{} {}", proto.id, name)));
            }
            if self.studio.filter == 2 {
                rows.sort_by_key(|r| prefs.recent.iter().position(|&id| id == r.2));
            } else if let Ok(id) = q.trim_start_matches('#').parse::<u32>() {
                rows.sort_by_key(|r| r.2 != id);
            }
        } else {
            rows.extend(
                p.rows
                    .iter()
                    .enumerate()
                    .filter(|(_, r)| {
                        q.is_empty()
                            || crate::landmarks::fold(&r.1).contains(&q)
                            || r.0.to_string().contains(&q)
                    })
                    .map(|(i, r)| (i, r.0, r.0, r.1.clone())),
            );
        }
        if t == 1 {
            self.studio.terrain.controls(ui);
            ui.add(
                egui::Slider::new(&mut prefs.brush, 1..=64)
                    .text("Size")
                    .suffix(" tiles"),
            )
            .on_hover_text("Ctrl + wheel");
        }
        if t == 2
            && self
                .studio
                .decor
                .controls(ui, &mut prefs.scatter, &shelf.group)
        {
            self.studio.decor.clear(&mut self.d.view);
            self.d.view.placement = None;
            self.dirty = true;
        }
        if prototypes && !self.studio.decor.active {
            ui.checkbox(&mut prefs.snap, "Snap to tile centre");
        }
        ui.horizontal(|ui| {
            ui.weak(if rows.len() == 1 {
                "1 result".to_owned()
            } else {
                format!("{} results", rows.len())
            });
            ui.add(
                egui::Slider::new(&mut prefs.thumbs, 44.0..=110.)
                    .show_value(false)
                    .step_by(4.),
            )
            .on_hover_text("Thumbnail size");
        });
        ui.separator();
        let width = (ui.available_width() - 14.).max(96.);
        let cols = ((width / (prefs.thumbs + 4.)).floor() as usize).max(1);
        let cell = (width / cols as f32).floor();
        let height = prefs.thumbs + 23.;
        let selected = if prototypes {
            p.ids.get(p.variant()).copied()
        } else {
            Some(p.variant())
        };
        let mut clicked = None;
        egui::ScrollArea::vertical()
            .id_salt((
                "grid",
                t,
                p.choices[t],
                self.studio.filter,
                &q,
                &shelf.group,
                shelf.global,
            ))
            .show_rows(ui, height, rows.len().div_ceil(cols), |ui, range| {
                for row in range {
                    let (r, _) = ui.allocate_exact_size(vec2(width, height), egui::Sense::hover());
                    for col in 0..cols {
                        let Some((i, art, id, name)) = rows.get(row * cols + col) else {
                            break;
                        };
                        let rect = egui::Rect::from_min_size(
                            r.min + vec2(col as f32 * cell, 0.),
                            vec2(cell - 4., height),
                        );
                        let hit =
                            ui.interact(rect, ui.make_persistent_id((t, *i)), egui::Sense::click());
                        let fill = if selected == Some(*i) {
                            ui.visuals().selection.bg_fill
                        } else if hit.hovered() {
                            ui.visuals().widgets.hovered.bg_fill
                        } else {
                            ui.visuals().extreme_bg_color
                        };
                        ui.painter().rect_filled(rect, 4., fill);
                        let frame = egui::Rect::from_center_size(
                            rect.center_top() + vec2(0., prefs.thumbs * 0.5 + 2.),
                            vec2(rect.width() - 6., prefs.thumbs - 2.),
                        );
                        let missing = p.preview(ui, &mut self.d, frame, Some(*art), None);
                        if missing.is_some() {
                            ui.painter().text(frame.center(), egui::Align2::CENTER_CENTER,
                                "?", egui::FontId::proportional(26.), ui.visuals().warn_fg_color);
                        }
                        let caption = egui::Rect::from_min_size(
                            rect.left_bottom() + vec2(3., -20.),
                            vec2(rect.width() - 6., 20.),
                        );
                        ui.painter()
                            .with_clip_rect(caption.intersect(ui.clip_rect()))
                            .text(
                                caption.left_center(),
                                egui::Align2::LEFT_CENTER,
                                name,
                                egui::FontId::proportional(11.),
                                ui.visuals().text_color(),
                            );
                        if prototypes && prefs.favorites.contains(id) {
                            ui.painter().circle_filled(
                                rect.right_top() + vec2(-8., 8.),
                                4.,
                                Color32::GOLD,
                            );
                        }
                        if prototypes
                            && prefs
                                .groups
                                .get(&shelf.group)
                                .is_some_and(|g| g.contains(id))
                        {
                            ui.painter().circle_filled(
                                rect.left_top() + vec2(8., 8.),
                                4.,
                                Color32::LIGHT_GREEN,
                            );
                        }
                        if hit.clicked() {
                            if prototypes
                                && ui.input(|i| i.modifiers.shift)
                                && !shelf.group.is_empty()
                            {
                                let group = prefs.groups.entry(shelf.group.clone()).or_default();
                                if !group.remove(id) {
                                    group.insert(*id);
                                }
                            } else {
                                clicked = Some(*i);
                            }
                        }
                        if hit.secondary_clicked() && prototypes && !prefs.favorites.remove(id) {
                            prefs.favorites.insert(*id);
                        }
                        hit.on_hover_text(if let Some(error) = missing {
                            format!("{name}\n{error}")
                        } else if prototypes {
                            let p = &p.protos[*i];
                            let shown=self.d.assets.display_art(*art);
                            let fallback=if shown!=*art {format!("\nMissing art {art:#010x}. Preview uses {shown:#010x}.")} else {String::new()};
                            let alt = if p.alias.is_empty() {
                                String::new()
                            } else {
                                format!("  /  {}", p.alias)
                            };
                            format!(
                                "{name}{alt}\n{} · {}\n{}{fallback}\nRight-click to toggle favourite",
                                NAMES[p.tool().unwrap_or_default()],
                                p.category,
                                p.internal
                            )
                        } else {
                            name.clone()
                        });
                    }
                }
            });
        if let Some(i) = clicked {
            self.studio.selection.reset_tool();
            if prototypes {
                let id = p.protos[i].id;
                let query = std::mem::take(&mut self.studio.query);
                let filter = self.studio.filter;
                let global = t == 0 || shelf.global;
                if let Err(e) = self.choose_prototype(id) {
                    self.status = e.to_string();
                }
                self.studio.query = query;
                self.studio.filter = if t == 0 && filter == 0 { 1 } else { filter };
                self.studio.shelf.global = global;
            } else {
                p.variants[t] = i;
                if t == 1 {
                    self.d.ground.selected = i;
                }
            }
            self.clear_drag();
        }
    }
}

#[derive(Default)]
pub(super) struct Shelf {
    pub global: bool,
    pub(super) group: String,
    draft: String,
}
impl Shelf {
    fn collections(&mut self, ui: &mut Ui, prefs: &mut Preferences, filter: &mut usize) {
        let heading = if *filter == 4 {
            &self.group
        } else {
            "Collections"
        };
        let heading = heading.to_owned();
        ui.menu_button(heading, |ui| {
            ui.set_width(195.);
            ui.label("Shift-click a prototype to add or remove it from the active collection.");
            ui.separator();
            egui::ScrollArea::vertical()
                .max_height(190.)
                .show(ui, |ui| {
                    for (title, set) in &prefs.groups {
                        let selected = *filter == 4 && title == &self.group;
                        if ui
                            .selectable_label(selected, format!("{title}  ({})", set.len()))
                            .clicked()
                        {
                            self.group = title.clone();
                            *filter = 4;
                            ui.close_menu();
                        }
                    }
                });
            let text = ui.add(
                egui::TextEdit::singleline(&mut self.draft)
                    .hint_text("New collection")
                    .char_limit(45),
            );
            let name = self.draft.trim();
            let valid = !name.is_empty() && !prefs.groups.contains_key(name);
            if ui.add_enabled(valid, egui::Button::new("Create")).clicked()
                || (valid && text.lost_focus() && ui.input(|i| i.key_pressed(Key::Enter)))
            {
                self.group = name.to_owned();
                prefs.groups.entry(self.group.clone()).or_default();
                self.draft.clear();
                *filter = 1;
                ui.close_menu();
            }
            if prefs
                .groups
                .get(&self.group)
                .is_some_and(BTreeSet::is_empty)
                && ui
                    .button(format!("Remove empty collection “{}”", self.group))
                    .clicked()
            {
                prefs.groups.remove(&self.group);
                self.group.clear();
                *filter = 1;
                ui.close_menu();
            }
        });
    }
}
impl Editor {
    pub(super) fn choose_prototype(&mut self, id: u32) -> Result<()> {
        let prototype = self
            .palette
            .protos
            .iter()
            .find(|p| p.id == id)
            .context("Prototype unavailable")?;
        let t = prototype.tool().context("Use Build for this prototype")?;
        let category = prototype.category_id;
        self.tool(t);
        let p = &mut self.palette;
        p.choices[t] = p
            .categories
            .iter()
            .position(|c| c.0 == category)
            .context("Category not found")?
            + 1;
        p.populate(&mut self.d);
        p.variants[t] = p
            .ids
            .iter()
            .position(|&i| p.protos[i].id == id)
            .context("Missing prototype")?;
        p.appearances[t] = None;
        let ids = &mut self.studio.prefs.recent;
        ids.retain(|&n| n != id);
        ids.insert(0, id);
        ids.truncate(50);
        Ok(())
    }
    fn name_settings(&mut self, ui: &mut Ui) {
        ui.menu_button("…",|ui|{
            ui.set_width(235.);
            ui.label("Also search item names from another installed edition. Graphics and edits use this project.");
            if ui.button("Choose game folder…").clicked(){
                if let Some(path)=rfd::FileDialog::new().set_title("Second Arcanum installation").pick_folder(){
                    match palette::alternate_names(&mut self.palette.protos,&path,&self.d.module){
                        Ok(())=> self.studio.prefs.names_from=Some(path),
                        Err(e)=>self.status=format!("{e:#}")
                    }
                }
                ui.close_menu();
            }
            if let Some(source)=&self.studio.prefs.names_from{
                ui.weak(source.display().to_string());
                let n=self.palette.protos.iter().filter(|p|!p.alias.is_empty()).count();
                ui.label(format!("{n} alternate names"));
                if ui.button("Use this edition only").clicked(){
                    self.studio.prefs.names_from=None;
                    for p in &mut self.palette.protos {p.alias.clear();p.index_names();}
                    ui.close_menu();
                }
            }
        }).response.on_hover_text("Additional language for search");
    }
}
