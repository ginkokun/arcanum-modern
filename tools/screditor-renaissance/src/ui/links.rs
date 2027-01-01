use super::*;
use std::time::{Duration, Instant};
use worlded_renaissance_v2::{
    document::Document as World,
    scripts::{self, References},
};

#[derive(Default)]
pub(super) struct Usages {
    id: i32,
    result: Option<References>,
    worker: Option<std::sync::mpsc::Receiver<(bool, Result<References>)>>,
}

impl Editor {
    pub(super) fn navigate(&mut self, request: Navigation) -> Result<()> {
        self.select_resource(request)?;
        if let Some(doc) = self.docs.get(self.active) {
            self.status = doc
                .origin
                .clone()
                .or_else(|| doc.path.as_ref().map(|p| p.display().to_string()))
                .unwrap_or_else(|| doc.name.clone());
        }
        Ok(())
    }
    fn select_resource(&mut self, request: Navigation) -> Result<()> {
        let (id, source, binary) = match request {
            Navigation::Script(id) => (id, "wscript", "scr"),
            Navigation::Dialogue(id) => (id, "wdlg", "dlg"),
            _ => return Ok(()),
        };
        ensure!(id > 0, "Invalid resource number");
        let matches = |p: &Path| scripts::number(p) == Some(id);
        if let Some(i) = self.docs.iter().position(|doc| {
            let p = Path::new(&doc.name);
            doc.origin.is_none()
                && doc.path.is_none()
                && matches(p)
                && [source, binary].contains(&suffix(p).as_str())
        }) {
            self.active = i;
            self.status = self.docs[i].name.clone();
            return Ok(());
        }
        let mut sources = self
            .library
            .files
            .iter()
            .filter(|p| matches(p) && suffix(p) == source);
        if let Some(path) = sources.next() {
            ensure!(
                sources.next().is_none(),
                "Multiple project sources for {id}"
            );
            return self.open_file(&path.clone());
        }
        let a = self.assets.as_ref().context("Select a game folder first")?;
        let path = if binary == "scr" {
            a.script_path(id)
        } else {
            a.dialogue_path(id)
        };
        if let Some(path) = path {
            if let Some(file) = a.loose_path(&path) {
                if self
                    .root
                    .as_ref()
                    .is_some_and(|root| file.canonicalize().is_ok_and(|f| f.starts_with(root)))
                {
                    let file = file.to_owned();
                    return self.open_file(&file);
                }
            }
            return self.open_resource(&path);
        }
        self.new_doc(source)?;
        self.docs[self.active].name = format!("{id:05}.{source}");
        self.status = format!("New {source} {id} • Choose a project location when saving");
        Ok(())
    }

    // Following an existing call is a lookup only. Do not silently create a
    // blank WDLG like the explicit "Create" workflow from WorldEd.
    fn open_companion(&mut self) -> Result<()> {
        let doc = &self.docs[self.active];
        let stem = doc.stem();
        let id = scripts::number(Path::new(&doc.name));
        let matches = |path: &Path| {
            path.file_stem()
                .and_then(|s| s.to_str())
                .is_some_and(|s| s.eq_ignore_ascii_case(&stem))
                || id.is_some() && scripts::number(path) == id
        };
        let local = doc.path.clone();
        let from_game = doc.origin.is_some();
        if from_game {
            let resource = format!("scr/{}", doc.name);
            let origin = format!(
                "{} / {} / {resource}",
                self.game.as_deref().unwrap_or(Path::new("")).display(),
                self.module
            );
            ensure!(
                doc.origin
                    .as_ref()
                    .is_some_and(|o| o.eq_ignore_ascii_case(&origin)),
                "Select the script's original game and module first"
            );
        }
        for ext in ["wdlg", "dlg"] {
            if let Some(i) = self.docs.iter().position(|other| {
                let name = Path::new(&other.name);
                other.origin.is_none()
                    && other.path.is_none()
                    && suffix(name) == ext
                    && matches(name)
            }) {
                self.active = i;
                return Ok(());
            }
            let mut candidates = std::collections::BTreeSet::new();
            if let Some(path) = &local {
                if let Some(dir) = path.parent() {
                    let mut dirs = vec![dir.to_owned()];
                    if dir.file_name().is_some_and(|s| {
                        s.eq_ignore_ascii_case("scr") || s.eq_ignore_ascii_case("script-sources")
                    }) {
                        if let Some(root) = dir.parent() {
                            dirs.push(root.join("dlg"));
                        }
                    }
                    for dir in dirs {
                        let exact = dir.join(format!("{stem}.{ext}"));
                        if exact.is_file() {
                            return self.open_file(&exact);
                        }
                        if !dir.is_dir() {
                            continue;
                        }
                        for entry in fs::read_dir(dir)? {
                            let entry = entry?;
                            let p = entry.path();
                            if suffix(&p) == ext && matches(&p) && entry.file_type()?.is_file() {
                                candidates.insert(p);
                            }
                        }
                    }
                }
            }
            if candidates.is_empty() {
                candidates.extend(
                    self.library
                        .files
                        .iter()
                        .filter(|p| suffix(p) == ext && matches(p))
                        .cloned(),
                );
            }
            let choices = candidates.into_iter().collect::<Vec<_>>();
            if !choices.is_empty() {
                let exact = choices
                    .iter()
                    .filter(|p| p.file_stem().is_some_and(|s| s.eq_ignore_ascii_case(&stem)))
                    .collect::<Vec<_>>();
                let path = match (exact.as_slice(), choices.as_slice()) {
                    ([exact], _) => exact.as_path(),
                    (_, [one]) => one.as_path(),
                    _ => {
                        bail!("Multiple project dialogues match {stem}. Choose a unique companion.")
                    }
                }
                .to_path_buf();
                return self.open_file(&path);
            }
        }
        let id = id.context("Give this script a numeric ID or a matching dialogue file")?;
        let path = self
            .assets
            .as_ref()
            .and_then(|a| a.dialogue_path(id))
            .with_context(|| format!("No dialogue found for script {id}"))?;
        self.open_resource(&path)
    }

    pub(super) fn follow_dialogue(&mut self, target: DialogueTarget) -> Result<()> {
        self.open_companion()?;
        let doc = &mut self.docs[self.active];
        let Body::Dialogue(dlg) = &doc.body else {
            bail!("Expected a dialogue")
        };
        doc.filter.clear();
        doc.preview = None;
        match target {
            DialogueTarget::Computed => {
                self.status = format!("{} · The game determines the line at runtime.", doc.name)
            }
            DialogueTarget::Line(id) => {
                if let Some(row) = dlg
                    .lines
                    .iter()
                    .position(|r| r[0].trim().parse::<i32>() == Ok(id))
                {
                    doc.row = row;
                    doc.reveal = true;
                    self.status = format!("{} · Line {id}", doc.name);
                } else {
                    self.status = format!("{} · Dialogue line {id} was not found", doc.name);
                }
            }
        }
        Ok(())
    }

    pub(super) fn poll_links(&mut self, ctx: &egui::Context) {
        let Some(inbox) = &self.inbox else { return };
        let interval = Duration::from_millis(180);
        ctx.request_repaint_after(interval);
        if self.last_poll.is_some_and(|t| t.elapsed() < interval) {
            return;
        }
        self.last_poll = Some(Instant::now());
        for request in inbox.receive(true) {
            if let Err(e) = self.navigate(request) {
                self.status = format!("{e:#}");
            }
            ctx.send_viewport_cmd(egui::ViewportCommand::Minimized(false));
            ctx.send_viewport_cmd(egui::ViewportCommand::Focus);
        }
    }

    pub(super) fn usage_button(&mut self, ui: &mut Ui) {
        let id = self
            .docs
            .get(self.active)
            .and_then(|d| scripts::number(Path::new(&d.name)));
        let Some((id, root)) = id.zip(self.game.clone()) else {
            return;
        };
        if ui
            .add_enabled(self.usages.worker.is_none(), egui::Button::new("Find uses"))
            .on_hover_text("Search open WorldEd tabs first, then the remaining saved maps")
            .clicked()
        {
            let (tx, rx) = std::sync::mpsc::channel();
            let module = self.module.clone();
            let bridge = self.inbox.clone();
            let ctx = ui.ctx().clone();
            std::thread::spawn(move || {
                let report = World::open(&root, &module).and_then(|mut d| {
                    scripts::project_references(&mut d, id, bridge.as_ref(), |open| {
                        let _ = tx.send((false, Ok(open.clone())));
                        ctx.request_repaint();
                    })
                });
                let _ = tx.send((true, report));
                ctx.request_repaint();
            });
            self.usages = Usages {
                id,
                result: None,
                worker: Some(rx),
            };
        }
    }

    pub(super) fn usage_panel(&mut self, ctx: &egui::Context) {
        if self.usages.id == 0 {
            return;
        }
        if let Some(rx) = &self.usages.worker {
            match rx.try_recv() {
                Ok((done, Ok(report))) => {
                    if done {
                        self.usages.worker = None;
                    } else {
                        ctx.request_repaint();
                    }
                    self.usages.result = Some(report);
                }
                Err(std::sync::mpsc::TryRecvError::Empty) => {}
                result => {
                    self.status = match result {
                        Ok((_, Err(e))) => format!("{e:#}"),
                        _ => "Search interrupted".into(),
                    };
                    self.usages = Default::default();
                    return;
                }
            }
        }
        let mut close = false;
        egui::SidePanel::right("usages")
            .default_width(260.)
            .min_width(218.)
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    ui.heading(format!("Script #{}", self.usages.id));
                    close = ui.button("Close").clicked();
                });
                let Some(report) = &self.usages.result else {
                    ui.spinner();
                    return;
                };
                let count = report.results.len();
                ui.label(if count == 1 {
                    "1 reference".into()
                } else {
                    format!("{count} references")
                });
                if !report.open_maps.is_empty() {
                    ui.label(format!("WorldEd tabs · {}", report.open_maps.len()))
                        .on_hover_text(report.open_maps.join("\n"));
                }
                if self.usages.worker.is_some() {
                    ui.horizontal(|ui| {
                        ui.spinner();
                        ui.label("Searching saved maps…");
                    });
                }
                egui::ScrollArea::vertical().show(ui, |ui| {
                    for err in &report.errors {
                        ui.colored_label(ui.visuals().error_fg_color, err);
                    }
                    for r in &report.results {
                        let detail = r
                            .event
                            .and_then(|event| ATTACHMENTS.get(event))
                            .copied()
                            .unwrap_or(&r.kind);
                        let prefix = if report.open_maps.contains(&r.map) {
                            "Open · "
                        } else {
                            ""
                        };
                        let label = format!("{prefix}{} • {}\n({}, {})", r.map, detail, r.x, r.y);
                        if ui
                            .button(label)
                            .on_hover_text("Locate in the running World Editor")
                            .clicked()
                        {
                            let nav = Navigation::Locate {
                                map: r.map.clone(),
                                x: r.x,
                                y: r.y,
                                proto: r.proto,
                                index: r.index,
                            };
                            self.status = match self
                                .inbox
                                .as_ref()
                                .context("No local inbox")
                                .and_then(|i| i.send(&nav))
                            {
                                Ok(_) => "Sent to World Editor".into(),
                                Err(e) => format!("{e:#}"),
                            };
                        }
                    }
                });
            });
        if close {
            self.usages = Default::default();
        }
    }
}
