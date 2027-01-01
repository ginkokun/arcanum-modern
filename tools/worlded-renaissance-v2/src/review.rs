//! Compare against the last saved map without replacing the document.
use super::*;

#[derive(Default, PartialEq, Eq, Clone, Copy)]
enum Mode {
    #[default]
    Working,
    Saved,
    Highlight,
    Proposal,
    Delta,
    Selected,
}
#[derive(Default)]
pub(in super::super) struct Review {
    mode: Mode,
    baseline: Option<map::Map>,
    changes: Vec<map::layers::Change>,
    revision: u64,
    changed_pixels: usize,
    rows: Vec<map::updates::PatchRow>,
    keys: BTreeSet<String>,
    subset: Option<map::Map>,
    error: String,
}
impl Review {
    pub(super) fn heading(&self) -> &'static str {
        match self.mode {
            Mode::Selected => "Selected campaign changes",
            Mode::Proposal => "Agent proposal",
            Mode::Delta => "Proposed changes",
            _ => "Original map",
        }
    }
    pub(super) fn working(&mut self) {
        self.mode = Mode::Working;
    }
    pub(in super::super) fn original(&self) -> bool {
        matches!(
            self.mode,
            Mode::Saved | Mode::Proposal | Mode::Delta | Mode::Selected
        )
    }
    fn update(&mut self, d: &mut Document) -> Result<()> {
        if self.baseline.is_none() {
            self.baseline = Some(d.saved_version()?);
        }
        let stale = self.revision != d.history.revision() && !self.rows.is_empty();
        self.revision = d.history.revision();
        self.changes = d
            .map
            .as_mut()
            .context("Open a map")?
            .changes_since(self.baseline.as_mut().unwrap(), &mut d.assets)?;
        self.rows.clear();
        self.keys.clear();
        self.subset = None;
        self.error.clear();
        if self.mode == Mode::Selected {
            self.working();
        }
        if d.campaign() && !self.changes.is_empty() {
            match d
                .map
                .as_mut()
                .unwrap()
                .campaign_update(&mut d.assets, "review")
            {
                Ok(u) => {
                    self.rows = u.rows();
                    if !stale {
                        self.keys = self.rows.iter().map(|r| r.key.clone()).collect();
                    }
                }
                Err(e) => self.error = format!("Cannot export this selection. {e:#}"),
            }
        }
        Ok(())
    }
    pub(in super::super) fn draw(
        &mut self,
        d: &mut Document,
        offer: Option<&mut crate::commands_api::live::Offer>,
    ) -> egui::ColorImage {
        let v = &d.view;
        let m = d.map.as_mut().unwrap();
        if self.mode == Mode::Selected {
            if let Some(ref mut map) = self.subset {
                return pixels(v.width, v.height, d.renderer.draw(map, &mut d.assets, v));
            }
        }
        if let Some(o) = offer {
            match self.mode {
                Mode::Proposal => {
                    return pixels(
                        v.width,
                        v.height,
                        d.renderer.draw(&mut o.map, &mut d.assets, v),
                    )
                }
                Mode::Delta => {
                    let delta = d.renderer.difference(m, &mut o.map, &mut d.assets, v);
                    self.changed_pixels = delta.changed;
                    return pixels(v.width, v.height, &delta.pixels);
                }
                _ => {}
            }
        }
        let data = match (self.mode, self.baseline.as_mut()) {
            (Mode::Saved, Some(base)) => d.renderer.draw(base, &mut d.assets, v),
            (Mode::Highlight, Some(base)) => {
                let delta = d.renderer.difference(base, m, &mut d.assets, v);
                self.changed_pixels = delta.changed;
                return pixels(v.width, v.height, &delta.pixels);
            }
            _ => d.renderer.draw(m, &mut d.assets, v),
        };
        pixels(v.width, v.height, data)
    }
}
impl Editor {
    pub(super) fn review_panel(&mut self, ui: &mut Ui) {
        let s = &mut self.studio.review;
        if self.d.untitled {
            ui.label("Save this map once to compare later changes.");
            return;
        }
        let mut refresh = false;
        ui.horizontal_wrapped(|ui| {
            if ui
                .button("Compare")
                .on_hover_text("Read the saved map and locate edits")
                .clicked()
            {
                *s = Default::default();
                refresh = true;
            }
            if s.baseline.is_some() {
                for (mode, label) in [
                    (Mode::Working, "Edited"),
                    (Mode::Saved, "Original"),
                    (Mode::Highlight, "Highlight differences"),
                ] {
                    if ui.selectable_value(&mut s.mode, mode, label).changed() {
                        self.dirty = true;
                        self.d.view.placement = None;
                        self.d.view.terrain_preview = None;
                    }
                }
                if s.mode == Mode::Highlight {
                    ui.label(format!("{} changed pixels in view", s.changed_pixels));
                }
                if s.original() {
                    ui.weak("Read-only preview");
                }
            }
        });
        if refresh
            || (s.baseline.is_some()
                && self.d.history.revision() != s.revision
                && !self.d.history.in_transaction())
        {
            if let Err(e) = s.update(&mut self.d) {
                *s = Default::default();
                self.status = format!("{e:#}");
            }
            self.dirty = true;
        }
        if s.baseline.is_none() {
            if let Some(m) = &self.d.map {
                for file in m.pending_files() {
                    ui.monospace(file);
                }
            }
            return;
        }
        if !s.rows.is_empty() && !self.house {
            self.patch_rows(ui);
            return;
        }
        if !s.error.is_empty() {
            ui.colored_label(ui.visuals().error_fg_color, &s.error);
        }
        if s.changes.is_empty() {
            ui.weak("No changes");
        }
        for c in &s.changes {
            ui.horizontal(|ui| {
                if ui
                    .button(format!("{}, {}", c.x, c.y))
                    .on_hover_text("Center on this change")
                    .clicked()
                {
                    self.studio.cam.remember(&self.d);
                    self.d.center(c.x, c.y);
                    self.dirty = true;
                }
                ui.label(c.layer.name());
                if c.count > 1 {
                    ui.weak(format!("× {}", c.count));
                }
                ui.monospace(&c.file);
            });
        }
    }
}

impl Editor {
    pub(super) fn show_agents(&mut self) {
        self.studio.hidden = false;
        self.studio.prefs.bottom = true;
        self.studio.bottom = 6;
    }
    pub(super) fn poll_host(&mut self, ctx: &Ctx) {
        let Some(host) = &mut self.studio.host else {
            return;
        };
        ctx.request_repaint_after(std::time::Duration::from_millis(220));
        match host.tick(&mut self.d) {
            Ok(false) => (),
            Ok(true) => {
                let pending = host.offer.is_some();
                self.studio.review.working();
                self.dirty = true;
                if pending {
                    self.status = "Agent proposal ready for review".into();
                    self.show_agents();
                } else {
                    self.status = "Map changed. The previous proposal is stale.".into();
                }
            }
            Err(e) => {
                self.studio.host = None;
                self.studio.review.working();
                self.dirty = true;
                self.status = format!("Sharing stopped. {e:#}");
            }
        }
    }

    pub(super) fn agent_panel(&mut self, ui: &mut Ui) {
        let s = &mut self.studio;
        let Some(host) = &mut s.host else {
            ui.label("Share this map and unsaved edits with local agents. Review their changes here before applying them. Switching maps ends sharing.");
            if ui.button("Share this map").clicked() {
                match crate::commands_api::live::Host::start(&self.d) {
                    Ok(h) => s.host = Some(h),
                    Err(e) => self.status = format!("{e:#}"),
                }
            }
            return;
        };
        let mut stop = false;
        ui.horizontal_wrapped(|ui| {
            ui.label("Local session");
            ui.monospace(host.name());
            if ui.button("Copy command").clicked() {
                ui.ctx().copy_text(format!(
                    "worlded-renaissance-v2 --game \"{}\" --module \"{}\" --attach {} --mcp",
                    self.d.root.display(),
                    self.d.module,
                    host.name()
                ));
            }
            stop = ui.button("Stop sharing").clicked();
        });
        if stop {
            s.host = None;
            s.review.working();
            self.dirty = true;
            return;
        }
        let Some(offer) = &host.offer else {
            ui.weak("No pending proposals");
            return;
        };
        let mut decide = None;
        ui.horizontal_wrapped(|ui| {
            ui.strong(&offer.title);
            for (mode, label) in [
                (Mode::Working, "Current"),
                (Mode::Proposal, "Proposed"),
                (Mode::Delta, "Highlight differences"),
            ] {
                if ui
                    .selectable_value(&mut s.review.mode, mode, label)
                    .changed()
                {
                    s.room.reset(&mut self.d.view);
                    self.d.view.placement = None;
                    self.d.view.terrain_preview = None;
                    self.dirty = true;
                }
            }
            if ui
                .button("Apply")
                .on_hover_text("One undoable edit. Save separately.")
                .clicked()
            {
                decide = Some(true);
            }
            if ui.button("Decline").clicked() {
                decide = Some(false);
            }
        });
        for c in &offer.changes {
            ui.horizontal_wrapped(|ui| {
                if ui.button(format!("{}, {}", c.x, c.y)).clicked() {
                    s.cam.remember(&self.d);
                    self.d.center(c.x, c.y);
                    self.dirty = true;
                }
                ui.label(format!("{} × {}", c.layer.name(), c.count));
                ui.monospace(&c.file);
            });
        }
        if let Some(accept) = decide {
            match host.decide(&mut self.d, accept) {
                Ok(()) => {
                    s.selection = Default::default();
                    s.review = Default::default();
                    self.dirty = true;
                    self.status = if accept {
                        "Proposal applied. Undo with Ctrl+Z."
                    } else {
                        "Proposal declined."
                    }
                    .into();
                }
                Err(e) => self.status = format!("{e:#}"),
            }
        }
    }
}

impl Editor {
    pub(in crate::portable) fn review_campaign(&mut self) {
        if self.d.history.in_transaction() {
            self.status = "Finish the current edit first".into();
            return;
        }
        let s = &mut self.studio;
        s.hidden = false;
        s.bottom = 1;
        s.prefs.bottom = true;
        if s.review.baseline.is_none() || s.review.revision != self.d.history.revision() {
            if let Err(e) = s.review.update(&mut self.d) {
                s.review = Default::default();
                self.status = format!("{e:#}");
            }
        }
        self.dirty = true;
    }
    fn patch_rows(&mut self, ui: &mut Ui) {
        let s = &mut self.studio.review;
        let mut changed = false;
        let mut export = false;
        let mut preview = false;
        let mut revert = false;
        let active = !self.d.history.in_transaction() && s.revision == self.d.history.revision();
        ui.horizontal_wrapped(|ui| {
            ui.strong(format!("{} / {} selected", s.keys.len(), s.rows.len()));
            if ui.button("All").clicked() {
                s.keys = s.rows.iter().map(|r| r.key.clone()).collect();
                changed = true;
            }
            if ui.button("None").clicked() {
                s.keys.clear();
                changed = true;
            }
            ui.add_enabled_ui(active && !s.keys.is_empty(), |ui| {
                preview = ui
                    .button("Preview selection")
                    .on_hover_text("View only the checked changes over the original map")
                    .clicked();
                export = ui
                    .button("Export selected…")
                    .on_hover_text("Write a new conditional update outside the campaign")
                    .clicked();
                revert = ui
                    .button("Revert selected")
                    .on_hover_text("Restore just the checked objects and cells. Undo with Ctrl+Z.")
                    .clicked();
            });
            ui.weak("Old saves keep values that differ from the original.");
        });
        if s.rows.len() > 30 {
            ui.weak("Changes to one object stay together");
        }
        let height = ui.spacing().interact_size.y.max(23.) + ui.spacing().item_spacing.y;
        let clip = ui.clip_rect();
        let top = ui.cursor().min.y;
        let start = (((clip.top() - top) / height).floor() as usize).min(s.rows.len());
        let end = (((clip.bottom() - top) / height).ceil() as usize).min(s.rows.len());
        ui.add_space(start as f32 * height);
        for row in &s.rows[start..end.max(start)] {
            ui.push_id(&row.key, |ui| {
                ui.horizontal(|ui| {
                    ui.set_height(height - ui.spacing().item_spacing.y);
                    let mut include = s.keys.contains(&row.key);
                    if ui.checkbox(&mut include, "").changed() {
                        if include {
                            s.keys.insert(row.key.clone());
                        } else {
                            s.keys.remove(&row.key);
                        }
                        changed = true;
                    }
                    if ui.button(format!("{}, {}", row.x, row.y)).clicked() {
                        self.studio.cam.remember(&self.d);
                        self.d.center(row.x, row.y);
                        self.dirty = true;
                    }
                    if let Some(id) = row.prototype {
                        let name = self
                            .palette
                            .protos
                            .iter()
                            .find(|p| p.id == id)
                            .map_or("", |p| p.name.as_str());
                        ui.strong(format!("#{id}  {name}"));
                    }
                    let summary = row.changes.join("   ·   ");
                    ui.add(egui::Label::new(&summary).truncate())
                        .on_hover_text(summary);
                });
            });
        }
        ui.add_space((s.rows.len() - end.max(start)) as f32 * height);
        if changed {
            s.subset = None;
            if s.mode == Mode::Selected {
                s.working();
                self.dirty = true;
            }
        }
        if preview {
            let omitted = s
                .rows
                .iter()
                .filter(|r| !s.keys.contains(&r.key))
                .map(|r| r.key.clone())
                .collect::<BTreeSet<_>>();
            let m = self.d.map.as_ref().unwrap();
            let subset = if omitted.is_empty() {
                Ok(m.checkpoint())
            } else {
                m.without_patch_rows(&mut self.d.assets, &omitted)
            };
            match subset {
                Ok(map) => {
                    s.subset = Some(map);
                    s.mode = Mode::Selected;
                    self.studio.room.reset(&mut self.d.view);
                    self.clear_drag();
                }
                Err(e) => self.status = format!("Cannot preview changes. {e:#}"),
            }
        } else if revert {
            let count = s.keys.len();
            let result = self
                .d
                .edit_map(format!("Revert {count} campaign changes"), |m, a, _| {
                    *m = m.without_patch_rows(a, &s.keys)?;
                    Ok(())
                });
            match result {
                Ok(()) => {
                    s.working();
                    self.studio.selection.clear();
                    self.studio.room.reset(&mut self.d.view);
                    self.clear_drag();
                    self.status = format!("Reverted {count} changes. Undo with Ctrl+Z.");
                }
                Err(e) => self.status = format!("{e:#}"),
            }
        } else if export {
            match document::export_selection(&mut self.d, Some(&s.keys)) {
                Ok(Some(folder)) => {
                    self.status =
                        format!("Exported {}. Campaign files unchanged.", folder.display())
                }
                Ok(None) => (),
                Err(e) => self.status = format!("{e:#}"),
            }
        }
    }
}
