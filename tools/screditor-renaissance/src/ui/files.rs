use super::*;
use std::collections::BTreeSet;

pub(crate) fn resources(root: &Path) -> Result<Vec<PathBuf>> {
    let mut dirs = vec![root.to_owned()];
    let mut files = Vec::new();
    while let Some(dir) = dirs.pop() {
        for entry in fs::read_dir(dir)? {
            let entry = entry?;
            let path = entry.path();
            let ty = entry.file_type()?;
            if ty.is_dir() {
                if !matches!(
                    entry.file_name().to_string_lossy().to_lowercase().as_str(),
                    "save" | "players" | "tigcache" | ".git"
                ) {
                    dirs.push(path);
                }
            } else if ty.is_file()
                && matches!(suffix(&path).as_str(), "scr" | "dlg" | "wscript" | "wdlg")
            {
                files.push(path);
            }
        }
    }
    files.sort();
    Ok(files)
}

fn confirm(path: &Path) -> bool {
    !path.exists()
        || MessageDialog::new()
            .set_title("Replace file?")
            .set_description(format!("Replace {}?", path.display()))
            .set_buttons(MessageButtons::YesNo)
            .show()
            == MessageDialogResult::Yes
}

impl Editor {
    pub fn install(&mut self, root: &Path, module: &str) -> Result<()> {
        let mut a = Assets::open(root, module)?;
        let mut names = BTreeSet::new();
        if let Ok(files) = fs::read_dir(root.join("modules")) {
            for entry in files {
                let path = entry?.path();
                if path.is_dir() || suffix(&path) == "dat" {
                    if let Some(name) = path.file_stem() {
                        names.insert(name.to_string_lossy().to_string());
                    }
                }
            }
        }
        names.insert(module.to_owned());
        self.library.modules = names.into_iter().collect();
        self.library.resources = a
            .list("scr/")
            .into_iter()
            .chain(a.list("dlg/"))
            .filter(|s| s.ends_with(".scr") || s.ends_with(".dlg"))
            .collect();
        self.labels = editor::Labels::load(&mut a);
        self.assets = Some(a);
        self.game = Some(root.to_owned());
        self.module = module.into();
        self.inbox = Inbox::new(root, module).ok();
        self.usages = Default::default();
        self.status = format!(
            "{} resources in {}",
            self.library.resources.len(),
            root.display()
        );
        self.library.project_only = false;
        Ok(())
    }

    pub fn project(&mut self, path: &Path) -> Result<()> {
        let root = path.canonicalize()?;
        self.library.files = resources(&root)?;
        self.library.game_only = false;
        self.status = format!(
            "{} project files in {}",
            self.library.files.len(),
            root.display()
        );
        self.root = Some(root);
        Ok(())
    }

    pub fn library_ui(&mut self, ui: &mut Ui, cmd: &mut Option<Cmd>) -> Result<()> {
        ui.heading("Scripts and dialogues");
        ui.horizontal_wrapped(|ui| {
            if ui.button("Project…").clicked() {
                *cmd = Some(Cmd::Project);
            }
            if ui.button("Game…").clicked() {
                *cmd = Some(Cmd::Install);
            }
        });
        if let Some(root) = &self.root {
            ui.label(format!("Project   {}", file_name(root)))
                .on_hover_text(root.display().to_string());
        }
        if let Some(root) = self.game.clone() {
            let mut module = self.module.clone();
            egui::ComboBox::from_label("Module")
                .selected_text(&module)
                .show_ui(ui, |ui| {
                    for name in &self.library.modules {
                        ui.selectable_value(&mut module, name.clone(), name);
                    }
                });
            if module != self.module {
                self.install(&root, &module)?;
            }
        }
        let lib = &mut self.library;
        if self.root.is_some() && self.game.is_some() {
            ui.horizontal(|ui| {
                if ui
                    .selectable_label(!lib.game_only && !lib.project_only, "All")
                    .clicked()
                {
                    lib.game_only = false;
                    lib.project_only = false;
                }
                if ui.selectable_label(lib.project_only, "Project").clicked() {
                    lib.game_only = false;
                    lib.project_only = true;
                }
                if ui.selectable_label(lib.game_only, "Game").clicked() {
                    lib.game_only = true;
                    lib.project_only = false;
                }
            });
        }
        ui.add(
            egui::TextEdit::singleline(&mut lib.search)
                .hint_text("Filter by ID or name")
                .desired_width(f32::INFINITY),
        );
        let needle = lib.search.to_lowercase();
        let files: Vec<_> = lib
            .files
            .iter()
            .filter(|p| {
                !lib.game_only
                    && (needle.is_empty() || file_name(p).to_lowercase().contains(&needle))
            })
            .collect();
        let resources: Vec<_> = lib
            .resources
            .iter()
            .filter(|p| !lib.project_only && p.contains(&needle))
            .collect();
        ui.small(format!("{} files", files.len() + resources.len()));
        ui.separator();
        let mut file = None;
        let mut resource = None;
        egui::ScrollArea::vertical().id_salt("library").show_rows(
            ui,
            20.0,
            files.len() + resources.len(),
            |ui, rows| {
                for i in rows {
                    let (name, selected) = if i < files.len() {
                        let path = files[i];
                        (
                            path.strip_prefix(self.root.as_deref().unwrap_or(Path::new("")))
                                .unwrap_or(path)
                                .display()
                                .to_string(),
                            self.docs
                                .get(self.active)
                                .is_some_and(|d| d.path.as_ref() == Some(path)),
                        )
                    } else {
                        let path = resources[i - files.len()];
                        (
                            format!("Game / {path}"),
                            self.docs
                                .get(self.active)
                                .and_then(|d| d.origin.as_ref())
                                .is_some_and(|o| o.ends_with(path)),
                        )
                    };
                    let response = ui
                        .add_sized(
                            [ui.available_width(), 20.0],
                            egui::Button::new(&name)
                                .selected(selected)
                                .frame(selected)
                                .truncate(),
                        )
                        .on_hover_text(name);
                    if response.double_clicked() {
                        if i < files.len() {
                            file = Some(files[i].clone());
                        } else {
                            resource = Some(resources[i - files.len()].clone());
                        }
                    }
                }
            },
        );
        if let Some(path) = file {
            self.open_file(&path)?;
        }
        if let Some(path) = resource {
            self.open_resource(&path)?;
        }
        Ok(())
    }

    pub(super) fn edit_plan(&mut self, dest: &Path) -> Result<crate::structured::workspace::Plan> {
        let doc = &self.docs[self.active];
        let edit = doc.compiled_edit()?;
        if let Some(origin) = &doc.origin {
            let game = self
                .game
                .as_ref()
                .context("Select the original game folder")?;
            ensure!(
                *origin == format!("{} / {} / scr/{}", game.display(), self.module, doc.name),
                "Switch back to the original module before saving"
            );
        }
        if edit.moved() {
            for other in &self.docs {
                if other.id != doc.id && other.dirty {
                    ensure!(
                        other.origin.is_none() && other.path.is_none(),
                        "Save or close {} before relocating script references",
                        other.name
                    );
                }
            }
        }
        let src = doc.path.as_deref().unwrap_or_else(|| Path::new(&doc.name));
        crate::structured::workspace::plan(
            edit,
            src,
            doc.original.as_deref(),
            dest,
            self.root.as_deref(),
            self.assets.as_mut(),
        )
    }

    fn save_edit(&mut self, path: &Path, export: bool) -> Result<bool> {
        let plan = self.edit_plan(path)?;
        let report = plan.report();
        if (plan.changes.len() > 1 || plan.entries > 0)
            && MessageDialog::new()
                .set_title("Save script and update references?")
                .set_description(&report)
                .set_buttons(MessageButtons::YesNo)
                .show()
                != MessageDialogResult::Yes
        {
            return Ok(false);
        }
        let mut replacements = Vec::new();
        for change in &plan.changes {
            for (i, doc) in self.docs.iter().enumerate() {
                if i == self.active && export && doc.path.as_ref() != Some(&change.path) {
                    continue;
                }
                let target = i == self.active && change.path == plan.changes.last().unwrap().path;
                if !target && doc.path.as_ref() != Some(&change.path) {
                    continue;
                }
                ensure!(target || !doc.dirty, "Save {} first", doc.name);
                let mut next = Document::from_bytes(
                    self.serial + replacements.len(),
                    &change.path,
                    &change.bytes,
                    None,
                )?;
                next.path = Some(change.path.clone());
                next.row = doc.row.min(next.script.rows.len().saturating_sub(1));
                next.part = doc.part;
                if doc.structured.is_some() {
                    next.set_structured(true)?;
                    if doc.draft.is_some() {
                        next.start_edit()?;
                    }
                }
                replacements.push((i, next));
            }
        }
        plan.publish()?;
        self.serial += replacements.len();
        for (i, next) in replacements {
            self.docs[i] = next;
        }
        self.usages = Default::default();
        self.status = format!("Saved {} files\n{report}", plan.changes.len());
        if let Some(root) = &self.root {
            self.library.files = resources(root)?;
        }
        if let Some(inbox) = &self.inbox {
            for c in &plan.changes {
                if let Some(id) = worlded_renaissance_v2::scripts::number(&c.path) {
                    let _ = inbox.send(&Navigation::Refresh(id));
                    if suffix(&c.path) == "scr" {
                        if let Err(e) = inbox.compiled(id, &c.bytes) {
                            self.status.push_str(&format!("\nLive reload failed: {e}"));
                        }
                    }
                }
            }
        }
        Ok(true)
    }

    pub fn validate(&mut self) -> Result<()> {
        if self.docs[self.active].draft.is_some() {
            let doc = &self.docs[self.active];
            let temp = tempfile::tempdir()?;
            let path = doc
                .path
                .clone()
                .unwrap_or_else(|| temp.path().join(&doc.name));
            let plan = self.edit_plan(&path)?;
            let bytes = &plan.changes.last().unwrap().bytes;
            self.docs[self.active].listing =
                Some(editor::listing(&native::Script::parse(bytes)?, &[])?);
            self.status = format!("Checked references. Planned output\n{}", plan.report());
            return Ok(());
        }
        let doc = &self.docs[self.active];
        let (listing, warnings) = if let Body::Dialogue(dlg) = &doc.body {
            let lines = self.resolved(doc, dlg)?;
            let mut warnings = dlg.warnings.clone();
            warnings.extend(native::validate_dialogue(&lines)?);
            (None, warnings)
        } else {
            let (bytes, lines) = if let Body::Source(text) = &doc.body {
                let built = compiler::compile(text, &doc.script.header)?;
                (built.bytes, built.source_lines)
            } else {
                (doc.script.bytes()?, Vec::new())
            };
            let script = native::Script::parse(&bytes)?;
            (
                Some(editor::listing(&script, &lines)?),
                native::script_warnings(&bytes)?,
            )
        };
        self.docs[self.active].listing = listing;
        self.status = if warnings.is_empty() {
            "Validation passed".into()
        } else {
            warnings.join("\n")
        };
        Ok(())
    }

    pub fn save(&mut self, cmd: Cmd) -> Result<bool> {
        let doc = &self.docs[self.active];
        let export = matches!(cmd, Cmd::Export);
        let ext = if export {
            if matches!(doc.body, Body::Dialogue(_)) {
                "dlg".into()
            } else {
                "scr".into()
            }
        } else {
            suffix(Path::new(&doc.name))
        };
        let mut path = if matches!(cmd, Cmd::Save) {
            doc.path.clone()
        } else {
            None
        };
        if path.is_none() {
            let mut dialog = FileDialog::new().set_file_name(format!("{}.{ext}", doc.stem()));
            if let Some(dir) = doc
                .path
                .as_deref()
                .and_then(Path::parent)
                .or(self.root.as_deref())
            {
                dialog = dialog.set_directory(dir);
            }
            dialog = dialog.add_filter(ext.to_uppercase(), &[&ext]);
            if !export && matches!(doc.body, Body::Dialogue(_)) {
                let other = if ext == "wdlg" { "dlg" } else { "wdlg" };
                dialog = dialog.add_filter(other.to_uppercase(), &[other]);
            }
            path = dialog.save_file();
        }
        let Some(mut path) = path else {
            return Ok(false);
        };
        if path.extension().is_none() {
            path.set_extension(&ext);
            if !confirm(&path) {
                return Ok(false);
            }
        }
        let chosen = suffix(&path);
        ensure!(
            chosen == ext
                || (!export
                    && matches!(doc.body, Body::Dialogue(_))
                    && matches!(chosen.as_str(), "dlg" | "wdlg")),
            "Expected .{ext}"
        );
        ensure!(
            !self
                .docs
                .iter()
                .any(|d| d.id != doc.id && d.path.as_ref() == Some(&path)),
            "Close the target tab first"
        );
        if doc.draft.is_some() {
            return self.save_edit(&path, export);
        }
        let mut companion = None;
        let bytes = match &doc.body {
            Body::Dialogue(dlg) if chosen == "wdlg" => native::dialogue_source(&dlg.lines)?,
            Body::Dialogue(dlg) if !dlg.lines.iter().any(|r| r[5].trim().starts_with('@')) => {
                dlg.bytes()?
            }
            Body::Dialogue(dlg) => {
                ensure!(
                    export,
                    "Use Export to resolve named targets, or save a WDLG source"
                );
                native::encode_dialogue(&self.resolved(doc, dlg)?)?
            }
            Body::Source(text) if !export => {
                let target = path.with_extension("scr");
                ensure!(
                    !self.docs.iter().any(|d| d.path.as_ref() == Some(&target)),
                    "Close the compiled SCR tab before replacing it"
                );
                if doc.path.as_ref() != Some(&path) && !confirm(&target) {
                    return Ok(false);
                }
                companion = Some((target, doc.script_bytes()?));
                text.as_bytes().to_vec()
            }
            _ => doc.script_bytes()?,
        };
        write_file(&path, &bytes)?;
        if let Some((target, binary)) = &companion {
            write_file(target, binary)?;
        }
        if !export {
            let doc = &mut self.docs[self.active];
            doc.name = file_name(&path);
            doc.path = Some(path.clone());
            doc.origin = None;
            doc.dirty = false;
            if matches!(doc.body, Body::Native) {
                doc.original = Some(bytes.clone());
            }
            if let Some(root) = &self.root {
                self.library.files = resources(root)?;
            }
        }
        if let (Some(inbox), Some(id)) =
            (&self.inbox, worlded_renaissance_v2::scripts::number(&path))
        {
            let _ = inbox.send(&Navigation::Refresh(id));
            let code = companion
                .as_ref()
                .map(|(_, b)| b)
                .or_else(|| (chosen == "scr").then_some(&bytes));
            if let Some(code) = code {
                if let Err(e) = inbox.compiled(id, code) {
                    self.status = format!("Saved {}. Live reload failed: {e}", path.display());
                    return Ok(true);
                }
            }
        }
        self.status = format!("Saved {}", path.display());
        Ok(true)
    }
}
