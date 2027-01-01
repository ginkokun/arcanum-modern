use super::*;
use worlded_renaissance_v2::scripts::structured::render;

pub(super) fn target_label(target: DialogueTarget) -> String {
    match target {
        DialogueTarget::Line(line) => format!("Open dialogue · line {line}"),
        DialogueTarget::Computed => "Open dialogue · dynamic line".to_owned(),
    }
}

impl Document {
    pub(super) fn set_structured(&mut self, enabled: bool) -> Result<()> {
        if let Some(text) = &self.draft {
            ensure!(
                *text == crate::structured::draft(&self.script)?,
                "Save your Structured edits before switching views, or undo the changes."
            );
        }
        self.draft = None;
        self.structured = if enabled {
            Some(render(&self.script, 0..self.script.rows.len())?)
        } else {
            None
        };
        self.filter.clear();
        self.reveal = true;
        Ok(())
    }

    pub(super) fn compiled_edit(&self) -> Result<crate::structured::Edit> {
        crate::structured::compile(
            &self.script,
            self.draft.as_deref().context("No Structured draft")?,
        )
    }

    pub(super) fn start_edit(&mut self) -> Result<()> {
        if let Some(bytes) = &self.original {
            ensure!(
                native::Script::parse(bytes)?.rows == self.script.rows,
                "Save your Native changes before editing Structured code."
            );
        }
        let text = crate::structured::draft(&self.script)?;
        let marker = format!("label row_{}: ", self.row);
        self.cursor = text
            .find(&marker)
            .map_or(0, |i| text[..i + marker.len()].chars().count());
        self.draft = Some(text);
        self.revision += 1;
        self.reveal = true;
        Ok(())
    }

    pub(super) fn follow_source(&mut self) -> Result<()> {
        if let Some(text) = &self.draft {
            let i = text
                .chars()
                .take(self.cursor)
                .filter(|c| *c == '\n')
                .count();
            let line = text.lines().nth(i).unwrap_or_default();
            let stmt = line
                .split("//")
                .next()
                .unwrap_or_default()
                .rsplit(':')
                .next()
                .unwrap_or_default();
            let built = compiler::compile(stmt, &self.script.header)?;
            let script = native::Script::parse(&built.bytes)?;
            ensure!(
                script.rows.len() == 2,
                "Place one dialog(...) call on this line"
            );
            self.follow = Some(
                dialogue_target(1, script.operation(0, 1)?)
                    .context("Place the caret on a dialog(...) statement")?,
            );
            return Ok(());
        }
        let Body::Source(text) = &self.body else {
            return Ok(());
        };
        let line = text
            .chars()
            .take(self.cursor)
            .filter(|c| *c == '\n')
            .count()
            + 1;
        let compiled = compiler::compile(text, &self.script.header)?;
        let script = native::Script::parse(&compiled.bytes)?;
        let mut target = None;
        for (row, &source) in compiled.source_lines.iter().enumerate() {
            if source != line {
                continue;
            }
            if let Some(t) = dialogue_target(1, script.operation(row, 1)?) {
                ensure!(
                    target.is_none_or(|old| old == t),
                    "Multiple dialogue calls on this line. Put each call on its own line."
                );
                target = Some(t);
            }
        }
        self.follow = Some(target.context("Place the caret on a dialog(...) statement")?);
        Ok(())
    }

    pub(super) fn structured_view(&mut self, ui: &mut Ui) -> Result<()> {
        if self.draft.is_some() {
            let mut browse = false;
            ui.horizontal_wrapped(|ui| {
                browse = ui.button("Browse").clicked();
                if ui.button("Insert…   Ctrl+Space").clicked() {
                    self.completion = Some(String::new());
                }
                if ui.button("Open dialogue   F12").clicked() {
                    self.follow_source()?;
                }
                ui.weak("Move row labels with their instructions. New lines need no label.");
                Ok::<_, anyhow::Error>(())
            })
            .inner?;
            self.source(ui);
            if ui.input_mut(|input| input.consume_key(Modifiers::NONE, Key::F12)) {
                self.follow_source()?;
            }
            if browse {
                self.set_structured(true)?;
            }
            return Ok(());
        }
        let mut edit = false;
        let lines = self.structured.as_ref().unwrap();
        ui.horizontal_wrapped(|ui| {
            edit = ui
                .button("Edit code")
                .on_hover_text("Edit Structured code and update references on save")
                .clicked();
            ui.label("Numbers refer to native rows");
            if ui
                .button("Copy code")
                .on_hover_text(
                    "Recompiling can change instruction numbers. Review external references.",
                )
                .clicked()
            {
                ui.ctx().copy_text(
                    lines
                        .iter()
                        .map(|line| line.text.as_str())
                        .collect::<Vec<_>>()
                        .join("\n"),
                );
            }
        });
        if edit {
            return self.start_edit();
        }
        if lines.is_empty() {
            ui.label("No instructions.");
            return Ok(());
        }
        let mut list = egui::ScrollArea::both()
            .id_salt("structured")
            .auto_shrink([false, false]);
        if std::mem::take(&mut self.reveal) {
            let i = lines
                .iter()
                .position(|l| l.row == self.row && l.part == self.part)
                .or_else(|| lines.iter().position(|l| l.row == self.row))
                .unwrap_or(0);
            list = list.vertical_scroll_offset(
                i.saturating_sub(3) as f32 * (22. + ui.spacing().item_spacing.y),
            );
        }
        let mut native = false;

        egui::Frame::group(ui.style())
            .fill(ui.visuals().extreme_bg_color)
            .show(ui, |ui| {
                list.show_rows(ui, 22., lines.len(), |ui, range| {
                    for i in range {
                        let line = &lines[i];
                        let active = self.row == line.row && self.part == line.part;
                        let first = i == 0 || lines[i - 1].row != line.row;
                        ui.horizontal(|ui| {
                            let n = if first {
                                format!("{:>5}", line.row)
                            } else {
                                String::new()
                            };
                            if ui
                                .add_sized(
                                    [48., 22.],
                                    egui::Button::new(egui::RichText::new(n).monospace().weak())
                                        .frame(false),
                                )
                                .on_hover_text("Edit native instruction")
                                .clicked()
                            {
                                self.row = line.row;
                                self.part = line.part;
                                native = true;
                            }
                            let mut text = egui::RichText::new(&line.text).monospace().size(15.);
                            if line.dialogue.is_some() {
                                text = text.color(egui::Color32::from_rgb(0, 68, 135)).underline();
                            } else if line.part == 0 {
                                text = text.color(egui::Color32::from_rgb(112, 60, 158));
                            }
                            let response =
                                ui.add(egui::Button::new(text).frame(false).selected(active));
                            if response.clicked() {
                                self.row = line.row;
                                self.part = line.part;
                                self.follow = line.dialogue;
                                native |= response.double_clicked() && line.dialogue.is_none();
                            }
                            if let Some(t) = line.dialogue {
                                response.on_hover_text(target_label(t));
                            } else {
                                response.on_hover_text("Double-click to edit in Native");
                            }
                        });
                    }
                });
            });
        if ui.input_mut(|input| input.consume_key(Modifiers::NONE, Key::F12)) {
            self.follow = dialogue_target(self.part, self.script.operation(self.row, self.part)?);
        }
        if native {
            self.set_structured(false)?;
        }
        Ok(())
    }
}
