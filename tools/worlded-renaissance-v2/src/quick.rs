use super::*;
use crate::project_search::{Hit, Target};
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

#[derive(Clone)]
enum ActionItem {
    Resource(Target),
    Tool(usize),
    Command(&'static str),
}
const ACTIONS: &[&str] = &[
    "Undo",
    "Redo",
    "Save or export",
    "Compare changes",
    "Check map",
    "Next problem",
    "Check accessibility",
    "Open ScrEditor",
    "Go to tile",
    "World map landmarks",
    "Toggle grid",
    "Toggle roofs",
    "Toggle layers",
    "Switch projection",
    "Hide panels",
    "Reset zoom",
];

#[derive(Default)]
pub(super) struct Quick {
    pub open: bool,
    commands: bool,
    focus: bool,
    query: String,
    selected: usize,
    due: Option<Instant>,
    rows: Vec<(String, ActionItem)>,
    error: String,
    job: Option<JoinHandle<(String, Result<Vec<Hit>>)>>,
    accept: bool,
    pub(super) preload: Option<JoinHandle<Result<Vec<Proto>>>>,
    started: bool,
}

impl Quick {
    pub fn show(&mut self, commands: bool) {
        self.commands = commands;
        self.focus = true;
        self.open = true;
        self.accept = false;
        self.query.clear();
        self.selected = 0;
        self.rows.clear();
        self.error.clear();
        self.due = Some(Instant::now());
    }
    fn commands(&mut self, campaign: bool) {
        let q = self.query.to_lowercase();
        let tools = NAMES
            .iter()
            .enumerate()
            .map(|(i, name)| (format!("Tool · {name}"), ActionItem::Tool(i)));
        self.rows = ACTIONS
            .iter()
            .filter(|&&s| campaign || s != "World map landmarks")
            .map(|&s| (s.to_owned(), ActionItem::Command(s)))
            .chain(tools)
            .filter(|(s, _)| {
                q.split_whitespace()
                    .all(|word| s.to_lowercase().contains(word))
            })
            .collect();
    }
}

impl Editor {
    pub(super) fn preload_library(&mut self, ctx: &Ctx) {
        if self.shot.is_some() || self.d.module.is_empty() {
            return;
        }
        let q = &mut self.studio.quick;
        if !q.started && self.palette.protos.is_empty() {
            q.started = true;
            let (root, module, ctx) = (self.d.root.clone(), self.d.module.clone(), ctx.clone());
            let other = self.studio.prefs.names_from.clone();
            q.preload = Some(std::thread::spawn(move || {
                let result = crate::assets::Assets::open(&root, &module).map(|mut a| {
                    let mut list = palette::objects(&mut a);
                    if let Some(other) = other {
                        let _ = palette::alternate_names(&mut list, &other, &module);
                    }
                    list
                });
                ctx.request_repaint();
                result
            }));
        }
        if q.preload.as_ref().is_some_and(|j| j.is_finished()) {
            let result = q.preload.take().unwrap().join();
            if !self.palette.protos.is_empty() {
                return;
            }
            match result {
                Ok(Ok(list)) => {
                    self.palette.protos = list;
                    if palette::tool_kind(self.palette.tool()).is_some() {
                        self.palette.refresh(&mut self.d);
                        self.dirty = true;
                    }
                }
                _ => self.status = "Prototype preload failed. Select a tool to retry.".into(),
            }
        }
    }
    fn run_quick(&mut self, ctx: &Ctx, pick: ActionItem) -> Result<()> {
        self.studio.review.working();
        match pick {
            ActionItem::Tool(t) => self.tool(t),
            ActionItem::Resource(target) => match target {
                Target::Landmark { id, x, y } => self.visit_world(x, y, Some(id))?,
                Target::Map { name } => self.request(ctx, Action::Load(name)),
                Target::Object { x, y, .. } | Target::Tile { x, y } => {
                    self.tool(0);
                    self.studio.cam.remember(&self.d);
                    self.d.center(x, y);
                    self.studio.tile = Some((x, y));
                    if let Target::Object { proto, .. } = target {
                        if let Some(o) = self
                            .d
                            .map
                            .as_mut()
                            .context("No map")?
                            .checked_objects(&mut self.d.assets, x >> 6, y >> 6)?
                            .iter()
                            .find(|o| o.x == x && o.y == y && o.proto == proto)
                        {
                            self.studio.selection.objects = vec![*o];
                        }
                    }
                }
                Target::Script { id } | Target::Variable { id, .. } => {
                    self.d.launch_resource(Some((id, false)))?
                }
                Target::Dialogue { id } => self.d.launch_resource(Some((id, true)))?,
                Target::Prototype { id } => {
                    self.choose_prototype(id)?;
                    self.studio.query = id.to_string();
                    self.studio
                        .show_side(false, ctx.screen_rect().width() > 910., true);
                    self.studio.hidden = false;
                }
            },
            ActionItem::Command(s) => match s {
                "Undo" => self.history_action(false),
                "Redo" => self.history_action(true),
                "Save or export" => self.save(),
                "Compare changes" | "Check accessibility" => {
                    self.studio.prefs.bottom = true;
                    self.studio.hidden = false;
                    self.studio.bottom = if s == "Compare changes" { 1 } else { 4 };
                }
                "World map landmarks" => self.open_atlas(),
                "Check map" => self.validate_map(),
                "Next problem" => self.next_issue(),
                "Open ScrEditor" => self.d.launch_scripts()?,
                "Go to tile" => self.studio.cam.jump = Some(self.location),
                "Toggle grid" => self.d.view.grid ^= true,
                "Toggle roofs" => self.d.view.roofs ^= true,
                "Toggle layers" => {
                    self.studio.layer_tab ^= true;
                    self.studio.hidden = false;
                    self.studio
                        .show_side(true, ctx.screen_rect().width() > 910., true);
                }
                "Switch projection" => self.d.view.top_down ^= true,
                "Hide panels" => self.studio.hidden ^= true,
                "Reset zoom" => self.studio.cam.zoom = 1.,
                _ => {}
            },
        }
        self.dirty = true;
        Ok(())
    }
    pub(super) fn quick_dialog(&mut self, ctx: &Ctx) {
        let q = &mut self.studio.quick;
        if !q.open {
            return;
        }
        if ctx.input(|i| i.key_pressed(Key::Escape)) {
            q.open = false;
            return;
        }
        let mut pick = None;
        let modal = egui::Modal::new(egui::Id::new("worlded-find")).show(ctx, |ui| {
            ui.set_width(540f32.min(ctx.screen_rect().width() - 60.));
            ui.horizontal(|ui| {
                if ui.selectable_label(!q.commands, "Search project").clicked() {
                    q.show(false);
                }
                if ui.selectable_label(q.commands, "Commands").clicked() {
                    q.show(true);
                }
                if ui.button("Close").clicked() {
                    q.open = false;
                }
            });
            ui.set_min_height(360f32.min(ctx.screen_rect().height() - 110.));
            let text = ui.add(
                egui::TextEdit::singleline(&mut q.query)
                    .desired_width(f32::INFINITY)
                    .hint_text(if q.commands {
                        "Command or tool"
                    } else {
                        "Name, number, x,y, global(12), flag(3) or counter(0)"
                    }),
            );
            if q.focus {
                text.request_focus();
                q.focus = false;
            }
            if text.changed() {
                q.rows.clear();
                q.error.clear();
                q.selected = 0;
                q.accept = false;
                q.due = Some(Instant::now() + Duration::from_millis(160));
            }
            if q.job.as_ref().is_some_and(|j| j.is_finished()) {
                match q.job.take().unwrap().join() {
                    Ok((query, answer)) if !q.commands && query == q.query && q.due.is_none() => {
                        match answer {
                            Ok(rows) => {
                                q.rows = rows
                                    .into_iter()
                                    .map(|h| (h.label, ActionItem::Resource(h.target)))
                                    .collect()
                            }
                            Err(e) => q.error = e.to_string(),
                        }
                    }
                    Err(_) => q.error = "Search interrupted".into(),
                    _ => {}
                }
            }
            if q.commands && q.due.take().is_some() {
                q.commands(self.d.campaign());
            }
            if !q.commands
                && q.due.is_some_and(|t| t <= Instant::now())
                && q.job.is_none()
                && q.preload.is_none()
            {
                q.due = None;
                if q.query.trim().is_empty() {
                    q.rows = self
                        .d
                        .maps
                        .iter()
                        .map(|m| {
                            (
                                format!("Map · {}", m.name),
                                ActionItem::Resource(Target::Map {
                                    name: m.name.clone(),
                                }),
                            )
                        })
                        .collect();
                } else {
                    let query = q.query.clone();
                    let mut map = self.d.map.as_ref().map(map::Map::checkpoint);
                    let (maps, protos, root, module, ctx) = (
                        self.d.maps.clone(),
                        self.palette.protos.clone(),
                        self.d.root.clone(),
                        self.d.module.clone(),
                        ctx.clone(),
                    );
                    q.job = Some(std::thread::spawn(move || {
                        let answer =
                            crate::assets::Assets::open(&root, &module).and_then(|mut a| {
                                crate::project_search::search(
                                    &query,
                                    &maps,
                                    map.as_mut(),
                                    &mut a,
                                    &protos,
                                )
                            });
                        ctx.request_repaint();
                        (query, answer)
                    }));
                }
            }
            let loading = !q.commands && (q.job.is_some() || q.due.is_some());
            if loading {
                ui.spinner();
                ctx.request_repaint_after(Duration::from_millis(70));
            }
            if !q.error.is_empty() {
                ui.label(&q.error);
            }
            if ui.input(|i| i.key_pressed(Key::Enter)) {
                q.accept = true;
            }
            let step = ui.input(|i| {
                i.key_pressed(Key::ArrowDown) as isize - i.key_pressed(Key::ArrowUp) as isize
            });
            q.selected = q
                .selected
                .saturating_add_signed(step)
                .min(q.rows.len().min(250).saturating_sub(1));
            if !loading {
                ui.label(format!("{} results", q.rows.len()));
                egui::ScrollArea::vertical()
                    .max_height(270f32.min(ctx.screen_rect().height() - 205.))
                    .show(ui, |ui| {
                        for (n, (label, item)) in q.rows.iter().take(250).enumerate() {
                            let row = ui.selectable_label(n == q.selected, label);
                            if n == q.selected && step != 0 {
                                row.scroll_to_me(None);
                            }
                            if row.clicked() || q.accept && n == q.selected {
                                pick = Some(item.clone());
                            }
                        }
                        if q.rows.len() > 250 {
                            ui.weak("Showing the first 250 results. Refine the query.");
                        }
                    });
            }
        });
        if modal.should_close() {
            q.open = false;
        }
        if let Some(item) = pick {
            q.open = false;
            if let Err(e) = self.run_quick(ctx, item) {
                self.status = format!("{e:#}");
            }
        }
    }
}
