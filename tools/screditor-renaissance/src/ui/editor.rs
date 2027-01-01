use super::*;
use native::{Operation, Script};
use std::fmt::Write as _;

type Table = BTreeMap<i32, String>;

#[derive(Default)]
pub(super) struct Labels {
    conditions: Table,
    actions: Table,
    focus: Table,
    values: Table,
}
impl Labels {
    pub fn load(a: &mut Assets) -> Self {
        let mut table = |path| a.table(path).cloned().unwrap_or_default();
        Self {
            conditions: table("semes/condition.mes"),
            actions: table("semes/action.mes"),
            focus: table("semes/focus.mes"),
            values: table("semes/value.mes"),
        }
    }

    fn label(&self, part: usize, opcode: u32) -> String {
        let table = if part == 0 {
            &self.conditions
        } else {
            &self.actions
        };
        table
            .get(&(opcode as i32))
            .cloned()
            .unwrap_or_else(|| name(part, opcode))
    }
}

fn name(part: usize, opcode: u32) -> String {
    let names: &[&str] = if part == 0 { &CONDITIONS } else { &ACTIONS };
    names
        .get(opcode as usize)
        .map(|s| s[4..].to_ascii_lowercase())
        .unwrap_or_else(|| format!("OPCODE_{opcode}"))
}

fn masks(part: usize, code: u32) -> (u8, u8) {
    let (active, objects): (&[u8], &[u8]) = if part == 0 {
        (&CONDITION_MASKS, &CONDITION_OBJECTS)
    } else {
        (&ACTION_MASKS, &ACTION_OBJECTS)
    };
    (
        active.get(code as usize).copied().unwrap_or(255),
        objects.get(code as usize).copied().unwrap_or(0),
    )
}

fn summarize(op: Operation, part: usize) -> String {
    let (active, _) = masks(part, op.opcode);
    let args: Vec<_> = (0..8)
        .filter(|i| active & (1 << i) != 0)
        .map(|i| format!("{}:{}", op.types[i], op.values[i]))
        .collect();
    format!("{}({})", name(part, op.opcode), args.join(", "))
}

pub(super) fn listing(script: &Script, lines: &[usize]) -> Result<String> {
    let mut text = String::new();
    for row in 0..script.rows.len() {
        if let Some(line) = lines.get(row) {
            write!(text, "L{line:<5}")?;
        }
        writeln!(
            text,
            "{row:>5}   IF {}   THEN {}   ELSE {}",
            summarize(script.operation(row, 0)?, 0),
            summarize(script.operation(row, 1)?, 1),
            summarize(script.operation(row, 2)?, 2)
        )?;
    }
    Ok(text)
}

fn type_label(labels: &Labels, object: bool, kind: u8) -> String {
    let table = if object {
        &labels.focus
    } else {
        &labels.values
    };
    if let Some(text) = table.get(&i32::from(kind)) {
        return text.clone();
    }
    let names: &[&str] = if object {
        &[
            "Triggerer",
            "Attachee",
            "Every follower",
            "Any follower",
            "Everyone in party",
            "Anyone in party",
            "Everyone in team",
            "Anyone in team",
            "Everyone nearby",
            "Anyone nearby",
            "Current",
            "Local object",
            "Extra",
            "Everyone in group",
            "Anyone in group",
            "Every scenery",
            "Any scenery",
            "Every container",
            "Any container",
            "Every portal",
            "Any portal",
            "Player",
            "Every item",
            "Any item",
        ]
    } else {
        &[
            "Counter",
            "Global variable",
            "Local variable",
            "Number",
            "Global flag",
            "PC variable",
            "PC flag",
        ]
    };
    names
        .get(kind as usize)
        .map(|s| s.to_string())
        .unwrap_or_else(|| format!("Type {kind}"))
}

fn select_type(ui: &mut Ui, labels: &Labels, id: &str, object: bool, kind: &mut u8) {
    egui::ComboBox::from_id_salt(id)
        .width(140.0)
        .selected_text(type_label(labels, object, *kind))
        .show_ui(ui, |ui| {
            for i in 0..if object { 24 } else { 7 } {
                ui.selectable_value(kind, i, type_label(labels, object, i));
            }
        });
}

fn operands(ui: &mut Ui, labels: &Labels, part: usize, op: &mut Operation) {
    let (active, objects) = masks(part, op.opcode);
    for i in 0..8 {
        if active & (1 << i) == 0 {
            continue;
        }
        let object = objects & (1 << i) != 0;
        ui.push_id(i, |ui| {
            ui.horizontal_wrapped(|ui| {
                ui.label(format!(
                    "{}  {}",
                    i + 1,
                    if object { "Object" } else { "Value" }
                ));
                select_type(ui, labels, "kind", object, &mut op.types[i]);
                let ty = op.types[i];
                if !object && matches!(ty, 5 | 6) {
                    let mut focus = (op.values[i] as u32 >> 16) as u8;
                    let mut n = op.values[i] as u16;
                    let old = (focus, n);
                    select_type(ui, labels, "focus", true, &mut focus);
                    ui.add(egui::DragValue::new(&mut n));
                    if (focus, n) != old {
                        op.values[i] = ((focus as i32) << 16) | i32::from(n);
                    }
                } else {
                    let max = match (object, ty) {
                        (true, 11) | (false, 2) => 9,
                        (false, 0) => 3,
                        (false, 1) => 1999,
                        (false, 4) => 3199,
                        _ => i32::MAX,
                    };
                    let min = if max == i32::MAX { i32::MIN } else { 0 };
                    ui.add(
                        egui::DragValue::new(&mut op.values[i])
                            .range(min..=max)
                            .clamp_existing_to_range(false),
                    );
                }
            })
        });
    }
}

#[derive(Clone, Copy)]
enum RowEdit {
    Insert(bool),
    Move(isize),
    Duplicate,
    Delete,
}

impl Document {
    pub(super) fn source(&mut self, ui: &mut Ui) {
        let native_edit = self.draft.is_some();
        let text = match (&mut self.body, &mut self.draft) {
            (Body::Source(s), _) | (_, Some(s)) => s,
            _ => return,
        };
        let id = ui.id().with(("code", self.revision));
        let mut area = egui::ScrollArea::both().id_salt("source");
        if native_edit && std::mem::take(&mut self.reveal) {
            let mut state = egui::TextEdit::load_state(ui.ctx(), id).unwrap_or_default();
            state
                .cursor
                .set_char_range(Some(egui::text::CCursorRange::one(
                    egui::text::CCursor::new(self.cursor),
                )));
            state.store(ui.ctx(), id);
            ui.memory_mut(|m| m.request_focus(id));
            let line = text
                .chars()
                .take(self.cursor)
                .filter(|c| *c == '\n')
                .count();
            let height = ui.fonts(|f| f.row_height(&egui::FontId::monospace(15.)));
            area = area.vertical_scroll_offset(line.saturating_sub(3) as f32 * height);
        }
        let result = area
            .show(ui, |ui| {
                let mut editor = egui::TextEdit::multiline(text)
                    .code_editor()
                    .id(id)
                    .desired_width(ui.available_width())
                    .desired_rows(42);
                if native_edit {
                    editor = editor.font(egui::FontId::monospace(15.));
                }
                ui.add(editor)
            })
            .inner;
        if result.changed() {
            self.dirty = true;
            self.listing = None;
        }
        if let Some(state) = egui::TextEdit::load_state(ui.ctx(), id) {
            if let Some(range) = state.cursor.char_range() {
                self.cursor = range.primary.index;
            }
        }
        let Some(filter) = &mut self.completion else {
            return;
        };
        let mut open = true;
        let mut insert = None;
        egui::Window::new("Insert statement or expression")
            .id(ui.id().with("completion"))
            .open(&mut open)
            .default_size([440.0, 360.0])
            .show(ui.ctx(), |ui| {
                let response = ui.add(
                    egui::TextEdit::singleline(filter)
                        .desired_width(f32::INFINITY)
                        .hint_text("Search by name"),
                );
                response.request_focus();
                let enter = ui.input(|i| i.key_pressed(Key::Enter));
                let query = filter.to_ascii_lowercase();
                egui::ScrollArea::vertical().show(ui, |ui| {
                    let mut offer = |s: String| {
                        if s.to_ascii_lowercase().contains(&query)
                            && (ui
                                .selectable_label(false, egui::RichText::new(&s).monospace())
                                .clicked()
                                || enter && insert.is_none())
                        {
                            insert = Some(s);
                        }
                    };
                    for s in [
                        "let value = 0;",
                        "if (true) {\n    \n}",
                        "while (true) {\n    break;\n}",
                        "return;",
                        "return default;",
                        "label next:",
                        "goto next;",
                        "global(0)",
                        "counter(0)",
                        "flag(0)",
                    ] {
                        offer(s.to_owned());
                    }
                    for (part, count) in [(1, ACTIONS.len()), (0, CONDITIONS.len())] {
                        for n in 0..count as u32 {
                            let (mask, obj) = masks(part, n);
                            let args: Vec<_> = (0..8)
                                .filter(|i| mask & (1 << i) != 0)
                                .map(|i| if obj & (1 << i) != 0 { "self" } else { "0" })
                                .collect();
                            offer(format!(
                                "{}({}){}",
                                name(part, n),
                                args.join(", "),
                                if part == 1 { ";" } else { "" }
                            ));
                        }
                    }
                });
            });
        if let Some(s) = insert {
            let offset = text
                .char_indices()
                .nth(self.cursor)
                .map_or(text.len(), |(i, _)| i);
            text.insert_str(offset, &s);
            self.cursor += s.chars().count();
            if let Some(mut state) = egui::TextEdit::load_state(ui.ctx(), id) {
                let cursor = egui::text::CCursor::new(self.cursor);
                state
                    .cursor
                    .set_char_range(Some(egui::text::CCursorRange::one(cursor)));
                state.store(ui.ctx(), id);
            }
            result.request_focus();
            self.dirty = true;
            self.listing = None;
            open = false;
        }
        if !open || ui.input(|i| i.key_pressed(Key::Escape)) {
            self.completion = None;
        }
    }

    fn dialogue(&mut self, ui: &mut Ui) {
        let Body::Dialogue(dlg) = &mut self.body else {
            return;
        };
        for warning in &dlg.warnings {
            ui.colored_label(egui::Color32::DARK_RED, warning);
        }
        let rows = &mut dlg.lines;
        ui.horizontal_wrapped(|ui| {
            for (name, reply) in [("Add NPC line", false), ("Add response", true)] {
                if ui
                    .add_enabled(!reply || !rows.is_empty(), egui::Button::new(name))
                    .clicked()
                {
                    let mut id = rows
                        .iter()
                        .filter_map(|r| r[0].parse::<i32>().ok())
                        .max()
                        .unwrap_or(0)
                        .saturating_add(1);
                    let mut at = rows.len();
                    if reply {
                        at = self.row + 1;
                        while at < rows.len() && !rows[at][3].trim().is_empty() {
                            at += 1;
                        }
                        id = rows[at - 1][0]
                            .parse::<i32>()
                            .unwrap_or_default()
                            .saturating_add(1);
                        if rows.iter().any(|r| r[0].parse::<i32>().ok() == Some(id)) {
                            id = 0;
                        }
                    }
                    let mut row = ["", "", "", "", "", "0", ""].map(String::from);
                    row[0] = if id == 0 {
                        String::new()
                    } else {
                        id.to_string()
                    };
                    if reply {
                        row[3] = "1".to_string();
                    }
                    rows.insert(at, row);
                    self.row = at;
                    self.dirty = true;
                    self.preview = None;
                }
            }
            if ui
                .add_enabled(!rows.is_empty(), egui::Button::new("Delete line"))
                .clicked()
            {
                rows.remove(self.row);
                self.row = self.row.min(rows.len().saturating_sub(1));
                self.dirty = true;
                self.preview = None;
            }
            if ui.button("Preview conversation").clicked() {
                self.preview = (0..=self.row)
                    .rev()
                    .find(|&i| rows.get(i).is_some_and(|r| r[3].trim().is_empty()));
            }
        });
        ui.add(
            egui::TextEdit::singleline(&mut self.filter)
                .hint_text("Find text or ID")
                .desired_width(270.0),
        );
        let query = self.filter.to_lowercase();
        let visible: Vec<_> = rows
            .iter()
            .enumerate()
            .filter(|(_, r)| {
                query.is_empty() || r.iter().any(|s| s.to_lowercase().contains(&query))
            })
            .map(|(i, _)| i)
            .collect();
        let mut list = egui::ScrollArea::vertical()
            .id_salt("lines")
            .max_height(ui.available_height() * 0.35);
        if std::mem::take(&mut self.reveal) {
            list = list.vertical_scroll_offset(
                self.row.saturating_sub(2) as f32 * (20. + ui.spacing().item_spacing.y),
            );
        }
        list.show_rows(ui, 20.0, visible.len(), |ui, range| {
            for i in range {
                let index = visible[i];
                let line = &rows[index];
                let speaker = if line[3].trim().is_empty() {
                    "NPC"
                } else {
                    "     Reply"
                };
                let text = format!("{:>5}    {speaker}    {}", line[0], line[1]);
                if ui
                    .add_sized(
                        [ui.available_width(), 20.0],
                        egui::Button::new(text)
                            .truncate()
                            .selected(index == self.row),
                    )
                    .clicked()
                {
                    self.row = index;
                }
            }
        });
        ui.separator();
        if rows
            .get(self.row)
            .is_some_and(|row| !row[3].trim().is_empty())
        {
            let mut target = rows[self.row][5].clone();
            ui.horizontal_wrapped(|ui| {
                egui::ComboBox::from_id_salt("target")
                    .selected_text("Choose destination…")
                    .show_ui(ui, |ui| {
                        ui.selectable_value(&mut target, "0".to_owned(), "End conversation");
                        for npc in rows.iter().filter(|row| row[3].trim().is_empty()) {
                            ui.selectable_value(
                                &mut target,
                                npc[0].clone(),
                                format!(
                                    "{}   {}",
                                    npc[0],
                                    npc[1].chars().take(55).collect::<String>()
                                ),
                            );
                        }
                    });
                if target != rows[self.row][5] {
                    rows[self.row][5] = target.clone();
                    self.dirty = true;
                }
                if let Some(i) = rows
                    .iter()
                    .position(|row| row[0] == target && row[3].trim().is_empty())
                {
                    if ui.button("Go to line").clicked() {
                        self.row = i;
                        self.filter.clear();
                        self.reveal = true;
                    }
                }
            });
        }
        let Some(row) = rows.get_mut(self.row) else {
            return;
        };
        egui::ScrollArea::vertical()
            .id_salt("fields")
            .show(ui, |ui| {
                egui::Grid::new(("row", self.row))
                    .num_columns(2)
                    .show(ui, |ui| {
                        let npc = row[3].trim().is_empty();
                        for (i, key) in [
                            "Line ID",
                            "Text",
                            if npc {
                                "Female player text"
                            } else {
                                "Gender (0 / 1)"
                            },
                            "Intelligence",
                            "Condition",
                            "Destination",
                            "Effect",
                        ]
                        .iter()
                        .enumerate()
                        {
                            ui.label(*key);
                            let edit = if i == 1 || i == 2 && npc {
                                egui::TextEdit::multiline(&mut row[i]).desired_rows(2)
                            } else {
                                egui::TextEdit::singleline(&mut row[i])
                            };
                            let hint = match i {
                                3 => "Blank for an NPC line",
                                5 => "Line ID, 0 to end, or @label",
                                _ => "",
                            };
                            if ui
                                .add(
                                    edit.desired_width(ui.available_width().min(680.0))
                                        .hint_text(hint),
                                )
                                .changed()
                            {
                                self.dirty = true;
                            }
                            ui.end_row();
                        }
                    });
            });
        if let Some(index) = self.preview {
            let mut open = true;
            egui::Window::new("Conversation preview")
                .id(ui.id().with("preview"))
                .open(&mut open)
                .show(ui.ctx(), |ui| {
                    ui.label(&rows[index][1]);
                    ui.separator();
                    for r in rows
                        .iter()
                        .skip(index + 1)
                        .take_while(|r| !r[3].trim().is_empty())
                    {
                        if ui.button(&r[1]).clicked() {
                            self.preview = rows
                                .iter()
                                .position(|other| other[0] == r[5] && other[3].trim().is_empty());
                        }
                    }
                    ui.small(
                        "Text and links only. Conditions, scripts and effects are not simulated.",
                    );
                });
            if !open {
                self.preview = None;
            }
        }
    }

    fn reorder(&mut self, change: RowEdit) -> Result<()> {
        let row = self.row;
        let mut order: Vec<i32> = (0..self.script.rows.len() as i32).collect();
        let next = match change {
            RowEdit::Insert(_) | RowEdit::Duplicate => {
                let at = (row + 1).min(order.len());
                order.insert(at, -1);
                at
            }
            RowEdit::Move(delta) => {
                let to = row.saturating_add_signed(delta);
                if to >= order.len() {
                    return Ok(());
                }
                order.swap(row, to);
                to
            }
            RowEdit::Delete => {
                order.remove(row);
                row.min(order.len().saturating_sub(1))
            }
        };
        let bytes = native::script_reorder(&self.script.bytes()?, &order, true)?;
        let mut script = Script::parse(&bytes)?;
        match change {
            RowEdit::Insert(condition) => {
                self.part = usize::from(!condition);
                if condition {
                    let mut op = Operation {
                        opcode: 4,
                        ..Default::default()
                    };
                    op.types[..2].fill(3);
                    script.set_operation(next, 0, &op)?;
                }
            }
            RowEdit::Duplicate => script.rows[next] = script.rows[row],
            _ => {}
        }
        self.edit(script);
        self.row = next;
        Ok(())
    }

    fn instructions(&mut self, ui: &mut Ui, labels: &Labels, status: &mut String) -> Result<()> {
        let empty = self.script.rows.is_empty();
        let mut change = None;
        ui.horizontal_wrapped(|ui| {
            for (text, edit) in [
                ("Add action", RowEdit::Insert(false)),
                ("Add condition", RowEdit::Insert(true)),
                ("Duplicate", RowEdit::Duplicate),
                ("Move up", RowEdit::Move(-1)),
                ("Move down", RowEdit::Move(1)),
                ("Delete", RowEdit::Delete),
            ] {
                if ui
                    .add_enabled(
                        !empty || matches!(edit, RowEdit::Insert(_)),
                        egui::Button::new(text),
                    )
                    .clicked()
                {
                    change = Some(edit);
                }
            }
            let undo = ui
                .add_enabled(!self.undo.is_empty(), egui::Button::new("Undo"))
                .clicked()
                || ui.input_mut(|i| i.consume_key(Modifiers::COMMAND, Key::Z));
            let redo = ui
                .add_enabled(!self.redo.is_empty(), egui::Button::new("Redo"))
                .clicked()
                || ui.input_mut(|i| i.consume_key(Modifiers::COMMAND, Key::Y));
            if undo || redo {
                self.history(redo);
            }
        });
        if let Some(edit) = change {
            self.reorder(edit)?;
            *status="Review dialogue targets and calls from other scripts after changing instruction numbers.".into();
        }
        if self.script.rows.is_empty() {
            ui.label("Add an action or condition to begin.");
            return Ok(());
        }
        let w = (ui.available_width() - 86.0) / 3.0;
        ui.horizontal(|ui| {
            ui.add_sized([40.0, 20.0], egui::Label::new("Line"));
            for text in ["Condition", "Then", "Else"] {
                ui.add_sized(
                    [w, 20.0],
                    egui::Label::new(egui::RichText::new(text).strong()),
                );
            }
        });
        let mut list = egui::ScrollArea::vertical()
            .id_salt("instructions")
            .max_height(ui.available_height() * 0.54);
        if std::mem::take(&mut self.reveal) {
            list = list.vertical_scroll_offset(
                self.row.saturating_sub(2) as f32 * (22. + ui.spacing().item_spacing.y),
            );
        }
        list.show_rows(ui, 22.0, self.script.rows.len(), |ui, range| {
            for row in range {
                ui.horizontal(|ui| {
                    ui.add_sized([40.0, 22.0], egui::Label::new(row.to_string()));
                    for part in 0..3 {
                        let op = self.script.operation(row, part).unwrap();
                        let selected = self.row == row && self.part == part;
                        let text = summarize(op, part);
                        let r = ui.add_sized(
                            [w, 22.0],
                            egui::Button::new(&text).selected(selected).truncate(),
                        );
                        let mut hint = format!("{}\n{text}", labels.label(part, op.opcode));
                        if let Some(target) = dialogue_target(part, op) {
                            hint.push_str(&format!(
                                "\nDouble-click or F12 · {}",
                                structured::target_label(target)
                            ));
                            if r.double_clicked() {
                                self.follow = Some(target);
                            }
                        }
                        if r.on_hover_text(hint).clicked() {
                            self.row = row;
                            self.part = part;
                            self.filter.clear();
                        }
                    }
                });
            }
        });
        ui.separator();
        let old = self.script.operation(self.row, self.part)?;
        let mut op = old;
        let names: &[&str] = if self.part == 0 {
            &CONDITIONS
        } else {
            &ACTIONS
        };
        ui.horizontal_wrapped(|ui| {
            ui.strong(format!(
                "{}   {}",
                self.row,
                ["Condition", "Then action", "Else action"][self.part]
            ));
            ui.add(
                egui::TextEdit::singleline(&mut self.filter)
                    .hint_text("Filter operations")
                    .desired_width(155.0),
            );
            let needle = self.filter.to_ascii_lowercase();
            egui::ComboBox::from_id_salt("ops")
                .width(275.0)
                .selected_text(name(self.part, op.opcode))
                .show_ui(ui, |ui| {
                    for (i, key) in names.iter().enumerate() {
                        let text =
                            format!("{i}   {}    {}", key, labels.label(self.part, i as u32));
                        if text.to_ascii_lowercase().contains(&needle) {
                            ui.selectable_value(&mut op.opcode, i as u32, text);
                        }
                    }
                });
        });
        if op.opcode != old.opcode {
            let (active, objects) = masks(self.part, op.opcode);
            for i in 0..8 {
                if active & (1 << i) != 0 {
                    op.types[i] = if objects & (1 << i) != 0 { 1 } else { 3 };
                    op.values[i] = 0;
                }
            }
        }
        ui.horizontal_wrapped(|ui| {
            ui.label(labels.label(self.part, op.opcode));
            if let Some(target) = dialogue_target(self.part, op) {
                if ui
                    .button(structured::target_label(target))
                    .on_hover_text("Follow dialogue    F12")
                    .clicked()
                    || ui.input_mut(|input| input.consume_key(Modifiers::NONE, Key::F12))
                {
                    self.follow = Some(target);
                }
            }
        });
        egui::ScrollArea::vertical()
            .id_salt("operands")
            .show(ui, |ui| operands(ui, labels, self.part, &mut op));
        if old != op {
            let mut next = self.script.clone();
            next.set_operation(self.row, self.part, &op)?;
            self.edit(next);
        }
        Ok(())
    }

    pub fn display(&mut self, ui: &mut Ui, labels: &Labels, status: &mut String) -> Result<()> {
        if matches!(self.body, Body::Dialogue(_)) {
            self.dialogue(ui);
            return Ok(());
        }
        let mut switch = None;
        let mut show_listing = false;
        ui.horizontal_wrapped(|ui| {
            if matches!(self.body, Body::Native) {
                let active = self.structured.is_some();
                if ui.selectable_label(!active, "Native").clicked() && active {
                    switch = Some(false);
                }
                if ui
                    .selectable_label(active, "Structured")
                    .on_hover_text("Read and edit this script as structured code")
                    .clicked()
                    && !active
                {
                    switch = Some(true);
                }
                ui.separator();
            }
            if ui.button("Properties…").clicked() {
                self.props = Some(self.script.properties());
            }
            match self.body {
                Body::Source(_) => {
                    if ui.button("Insert…   Ctrl+Space").clicked() {
                        self.completion = Some(String::new());
                    }
                }
                Body::Native => {
                    if ui.button("Native listing").clicked() {
                        show_listing = true;
                    }
                }
                _ => {}
            }
            ui.label(&self.script.properties().description);
        });
        if show_listing {
            self.listing = Some(if self.draft.is_some() {
                let edit = self.compiled_edit()?;
                listing(&edit.script, &edit.lines)?
            } else {
                listing(&self.script, &[])?
            });
        }
        if let Some(enabled) = switch {
            self.set_structured(enabled)?;
        }
        self.properties_window(ui)?;
        if self.structured.is_some() {
            self.structured_view(ui)?;
        } else if matches!(self.body, Body::Native) {
            self.instructions(ui, labels, status)?;
        } else {
            self.source(ui);
            if ui.input_mut(|input| input.consume_key(Modifiers::NONE, Key::F12)) {
                self.follow_source()?;
            }
        }
        if let Some(text) = &mut self.listing {
            let mut open = true;
            egui::Window::new("Compiled instructions")
                .id(ui.id().with("listing"))
                .open(&mut open)
                .default_size([840.0, 380.0])
                .show(ui.ctx(), |ui| {
                    egui::ScrollArea::both().show(ui, |ui| {
                        ui.add(
                            egui::TextEdit::multiline(&mut text.as_str())
                                .font(egui::TextStyle::Monospace)
                                .desired_width(f32::INFINITY),
                        );
                    });
                });
            if !open {
                self.listing = None;
            }
        }
        Ok(())
    }

    fn properties_window(&mut self, ui: &mut Ui) -> Result<()> {
        let Some(info) = &mut self.props else {
            return Ok(());
        };
        let mut open = true;
        let mut apply = false;
        egui::Window::new("Script properties")
            .id(ui.id().with("properties"))
            .open(&mut open)
            .resizable(false)
            .show(ui.ctx(), |ui| {
                ui.label("Description");
                ui.text_edit_singleline(&mut info.description);
                ui.horizontal(|ui| {
                    ui.label("Local flags");
                    ui.add(egui::DragValue::new(&mut info.local_flags).hexadecimal(8, false, true));
                });
                ui.horizontal_wrapped(|ui| {
                    ui.label("Counters");
                    let mut bytes = info.counters.to_le_bytes();
                    for b in &mut bytes {
                        ui.add(egui::DragValue::new(b));
                    }
                    info.counters = u32::from_le_bytes(bytes);
                });
                let flags = [
                    "Nonmagical trap",
                    "Magical trap",
                    "Auto-removing",
                    "Death speech",
                    "Surrender speech",
                    "Radius two",
                    "Radius three",
                    "Radius five",
                    "Teleport trigger",
                ];
                ui.separator();
                for (i, label) in flags.iter().enumerate() {
                    let mut on = info.flags & (1 << i) != 0;
                    if ui.checkbox(&mut on, *label).changed() {
                        info.flags ^= 1 << i;
                    }
                }
                ui.separator();
                if ui.button("Apply").clicked() {
                    apply = true;
                }
            });
        if apply {
            let mut next = self.script.clone();
            next.set_properties(info)?;
            self.edit(next);
            open = false;
        }
        if !open {
            self.props = None;
        }
        Ok(())
    }
}
