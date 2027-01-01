use super::*;
use map::diagnostics::{Issue, Report};
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

#[derive(Default)]
pub(super) struct Checks {
    from: Option<Tile>,
    closed: bool,
    pub(super) path: Vec<Tile>,
    job: Option<JoinHandle<Result<Report>>>,
    map: String,
    revision: u64,
    generation: u64,
    stale: bool,
    requested: bool,
    navigate: bool,
    scheduled: Option<Instant>,
    full: bool,
    report: Option<Report>,
    selected: Option<usize>,
    thumbnails: Option<[TextureHandle; 2]>,
    scroll: bool,
    message: String,
}

impl Editor {
    pub(super) fn validate_map(&mut self) {
        self.studio.bottom = 3;
        self.studio.prefs.height = self.studio.prefs.height.max(190.);
        self.studio.hidden = false;
        self.studio.prefs.bottom = true;
        self.studio.checks.requested = true;
    }
    pub(super) fn poll_checks(&mut self, ctx: &Ctx) {
        let Some(m) = &self.d.map else { return };
        let check = &mut self.studio.checks;
        let key = format!("{}/{}", self.d.module, m.info.name);
        let rev = self.d.history.revision();
        let now = Instant::now();
        if key != check.map || rev != check.revision || check.generation != self.links.generation {
            check.path.clear();
            if key != check.map {
                check.from = None;
                check.navigate = false;
            }
            check.stale = true;
            check.map = key;
            check.generation = self.links.generation;
            check.revision = rev;
            check.report = None;
            check.selected = None;
            check.thumbnails = None;
            check.message.clear();
            check.scheduled =
                (self.shot.is_none() && m.has_edits()).then_some(now + Duration::from_secs(2));
        }
        if check.job.as_ref().is_some_and(|j| j.is_finished()) {
            let result = check.job.take().unwrap().join();
            if !check.stale && !check.requested {
                match result {
                    Ok(Ok(report)) => check.report = Some(report),
                    Ok(Err(e)) => check.message = format!("{e:#}"),
                    Err(_) => check.message = "Map check interrupted".into(),
                }
            }
        }
        if check.navigate && check.report.is_some() {
            check.navigate = false;
            self.next_issue();
            return;
        }
        if check.job.is_some() || self.d.history.in_transaction() {
            return;
        }
        if !check.requested && !check.scheduled.is_some_and(|t| t <= now) {
            return;
        }
        let full = std::mem::take(&mut check.requested);
        check.full = full;
        check.stale = false;
        check.scheduled = None;
        check.message.clear();
        check.report = None;
        check.selected = None;
        check.thumbnails = None;
        let (root, module, maps, campaign) = (
            self.d.root.clone(),
            self.d.module.clone(),
            self.d.maps.clone(),
            self.d.campaign(),
        );
        let mut map = m.checkpoint();
        let ctx = ctx.clone();
        check.job = Some(std::thread::spawn(move || {
            let report = crate::assets::Assets::open(&root, &module)
                .and_then(|mut a| map.validate(&mut a, &maps, !full, campaign));
            ctx.request_repaint();
            report
        }));
    }
    pub(super) fn next_issue(&mut self) {
        let c = &mut self.studio.checks;
        let Some(report) = &c.report else {
            c.navigate = true;
            if c.job.is_none() {
                self.validate_map();
            }
            return;
        };
        if report.issues.is_empty() {
            self.status = "No problems found in the checked sectors".into();
            return;
        }
        let i = c.selected.map_or(0, |n| (n + 1) % report.issues.len());
        let issue = report.issues[i].clone();
        c.selected = Some(i);
        c.scroll = true;
        self.studio.hidden = false;
        self.studio.prefs.bottom = true;
        self.studio.bottom = 3;
        self.visit_issue(issue);
    }
    fn visit_issue(&mut self, issue: Issue) {
        self.studio.checks.thumbnails = None;
        if let Some((x, y)) = issue.tile {
            self.tool(0);
            self.studio.cam.remember(&self.d);
            self.d.center(x, y);
            self.studio.tile = Some((x, y));
            self.dirty = true;
        }
        self.status = issue.message;
    }
    pub(super) fn path_panel(&mut self, ui: &mut Ui) {
        let c = &mut self.studio.checks;
        let tile = self.studio.tile.unwrap_or((self.d.view.x, self.d.view.y));
        ui.horizontal_wrapped(|ui| {
            ui.label(format!("Tile {}, {}", tile.0, tile.1));
            if ui.button("Set start").clicked() {
                c.from = Some(tile);
                c.path.clear();
            }
            if let Some(from) = c.from {
                ui.label(format!("From {}, {}", from.0, from.1));
                if ui.checkbox(&mut c.closed, "Closed doors").changed() {
                    c.path.clear();
                }
                if ui.button("Find path to tile").clicked() {
                    c.path.clear();
                    if let Some(m) = self.d.map.as_mut() {
                        match m.accessibility(&mut self.d.assets, from, tile, 16, !c.closed) {
                            Ok(access) if access.reachable => {
                                self.status =
                                    format!("{} steps in this area", access.path.len() - 1);
                                c.path = access.path;
                            }
                            Ok(_) => {
                                self.status =
                                    "No clear path within 16 tiles of the selected area".into()
                            }
                            Err(e) => self.status = e.to_string(),
                        }
                    }
                }
                if ui.button("Clear").clicked() {
                    c.from = None;
                    c.path.clear();
                }
            }
        });
        ui.weak("Select two tiles on the map. This check uses four directions, walls and static obstacles. Test scripts and keys in game.");
    }
    pub(super) fn problems(&mut self, ui: &mut Ui) {
        let c = &mut self.studio.checks;
        ui.horizontal_wrapped(|ui| {
            if ui.button("Check map   F7").clicked() {
                c.requested = true;
            }
            if c.job.is_some() {
                ui.spinner();
                ui.label("Checking map…");
            }
            if let Some(r) = &c.report {
                let scope = if c.full { "Full map" } else { "Edited sectors" };
                ui.label(format!(
                    "{scope} · {} sectors · {} objects · {} errors · {} warnings",
                    r.sectors, r.objects, r.errors, r.warnings
                ));
                if r.omitted > 0 {
                    ui.label(format!("{} more results omitted", r.omitted));
                }
            }
            if !c.message.is_empty() {
                ui.label(&c.message);
            }
        });
        let Some(report) = &c.report else {
            return;
        };
        let mut selected = None;
        let mut apply = None;
        let mut cancel = false;
        for (i, issue) in report.issues.iter().enumerate() {
            ui.horizontal(|ui| {
                if issue.error {
                    ui.colored_label(ui.visuals().error_fg_color, "Error");
                } else {
                    ui.colored_label(ui.visuals().warn_fg_color, "Warning");
                }
                let pos = issue
                    .tile
                    .map_or_else(|| "Map".into(), |(x, y)| format!("{x}, {y}"));
                let row = ui
                    .selectable_label(c.selected == Some(i), format!("{pos}   {}", issue.message));
                if c.scroll && c.selected == Some(i) {
                    row.scroll_to_me(Some(if issue.repair.is_some() {
                        egui::Align::Min
                    } else {
                        egui::Align::Center
                    }));
                    c.scroll = false;
                }
                if row.clicked() {
                    selected = Some((i, issue.clone()));
                }
                if issue.repair.is_some()
                    && c.selected != Some(i)
                    && ui.small_button("Preview repair").clicked()
                {
                    selected = Some((i, issue.clone()));
                }
                if let Some(id) = issue.script {
                    if ui.small_button("ScrEditor").clicked() {
                        if let Err(e) = self.d.launch_resource(Some((id, false))) {
                            self.status = e.to_string();
                        }
                    }
                }
            });
            if let (true, Some(tile), Some(pair)) =
                (c.selected == Some(i), issue.tile, issue.repair)
            {
                let thumbs = c.thumbnails.get_or_insert_with(|| {
                    [pair.0, pair.1].map(|art| {
                        let mut data = vec![0x25282b; 160 * 80];
                        crate::preview::ground_thumbnail(
                            &mut self.d.assets,
                            art,
                            &mut data,
                            160,
                            80,
                        );
                        ui.ctx().load_texture(
                            "transition",
                            pixels(160, 80, &data),
                            egui::TextureOptions::NEAREST,
                        )
                    })
                });
                ui.horizontal_wrapped(|ui| {
                    for (title, texture, art) in [
                        ("Current", &thumbs[0], pair.0),
                        ("Suggested", &thumbs[1], pair.1),
                    ] {
                        ui.vertical(|ui| {
                            ui.label(format!("{title}  {art:#010x}"));
                            ui.image((texture.id(), texture.size_vec2()));
                        });
                    }
                    ui.vertical(|ui| {
                        if ui
                            .add_enabled(
                                !self.studio.review.original(),
                                egui::Button::new("Apply repair"),
                            )
                            .on_hover_text("Change this tile only where all three neighbours agree")
                            .clicked()
                        {
                            apply = Some((tile, pair));
                        }
                        if ui.button("Cancel").clicked() {
                            cancel = true;
                        }
                    });
                });
            }
        }
        if cancel {
            c.selected = None;
            c.thumbnails = None;
        }
        if let Some((tile, pair)) = apply {
            match self.d.repair_ground(tile, pair) {
                Ok(()) => {
                    self.status = format!("Repaired terrain at {}, {}", tile.0, tile.1);
                    self.dirty = true;
                    c.requested = c.full;
                }
                Err(e) => c.message = e.to_string(),
            }
        }
        if let Some((i, issue)) = selected {
            c.selected = Some(i);
            c.scroll = issue.repair.is_some();
            self.visit_issue(issue);
        }
    }
    pub(super) fn problem_button(&mut self, ui: &mut Ui) {
        let c = &self.studio.checks;
        if let Some(r) = &c.report {
            let count = r.errors + r.warnings;
            if ui
                .button(format!("{count} problems"))
                .on_hover_text("F7 checks the map. F8 goes to the next problem.")
                .clicked()
            {
                self.studio.bottom = 3;
                self.studio.prefs.bottom = true;
            }
        }
    }
}
