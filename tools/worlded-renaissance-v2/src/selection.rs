use super::*;
use egui::{Modifiers, PointerState, Pos2, Rect};
use map::{instances::Instance, prefab::Prefab, Object};

#[derive(Clone, Copy)]
struct CommonField {
    value: i32,
    default: Option<i32>,
    multiple_defaults: bool,
    mixed: bool,
    explicit: bool,
    can_reset: bool,
}
impl CommonField {
    fn new(value: i32, default: Option<i32>, explicit: bool) -> Self {
        Self {
            value,
            default,
            multiple_defaults: false,
            mixed: false,
            explicit,
            can_reset: default.is_some(),
        }
    }
    fn include(&mut self, value: i32, default: Option<i32>, explicit: bool) {
        self.multiple_defaults |= self.default != default;
        self.mixed |= value != self.value;
        self.explicit |= explicit;
        self.can_reset &= default.is_some();
    }
}

struct Inspection {
    group: Vec<Object>,
    revision: u64,
    instance: Instance,
    fields: BTreeMap<usize, CommonField>,
}
impl Inspection {
    fn load(d: &mut Document, group: &[Object], revision: u64) -> Result<Self> {
        let m = d.map.as_mut().context("No active map")?;
        let (last, rest) = group.split_last().context("Empty selection")?;
        m.selected = Some(*last);
        let instance = m.instance(&mut d.assets, last.x, last.y)?;
        let mut fields = instance
            .properties()
            .into_iter()
            .map(|(field, _, value, default, explicit)| {
                (field, CommonField::new(value, default, explicit))
            })
            .collect::<BTreeMap<_, _>>();
        for &o in rest {
            m.selected = Some(o);
            let result = m.instance(&mut d.assets, o.x, o.y);
            m.selected = Some(*last);
            let properties = result?.properties();
            fields.retain(|field, state| {
                if let Some((_, _, value, default, explicit)) =
                    properties.iter().find(|row| row.0 == *field)
                {
                    state.include(*value, *default, *explicit);
                    true
                } else {
                    false
                }
            });
        }
        Ok(Self {
            group: group.to_vec(),
            revision,
            instance,
            fields,
        })
    }
}

#[derive(Default)]
pub(super) struct SelectionState {
    pub(super) objects: Vec<Object>,
    clipboard: Option<Prefab>,
    remembered: Option<Prefab>,
    drag: Option<(Tile, Tile, bool)>,
    marquee: Option<(Tile, Tile)>,
    pub(super) stack: Option<(Tile, Vec<Object>)>,
    rotation: usize,
    brush: Option<Placement>,
    hit_block: bool,
    filter: String,
    bounds: Option<(Tile, Tile)>,
    inspected: Option<Inspection>,
    pending_value: Option<(usize, i32)>,
}
impl SelectionState {
    pub fn clear(&mut self) {
        self.objects.clear();
        self.drag = None;
        self.marquee = None;
        self.stack = None;
        self.inspected = None;
        self.pending_value = None;
        self.bounds = None;
    }
    pub fn reset_tool(&mut self) {
        self.clear();
        self.rotation = 0;
        self.remembered = None;
        self.brush = None;
        self.hit_block = false;
    }
}
enum Edit {
    Move(Tile, Tile),
    Remove,
    Spin(usize),
    Field(usize, Option<i32>),
}

impl Editor {
    fn select_group(&mut self, group: Vec<Object>) {
        if let Some(m) = &mut self.d.map {
            m.selected = group.last().copied();
            m.selected_slot = None;
        }
        if let Some(o) = group.last() {
            self.studio.tile = Some((o.x, o.y));
        }
        self.studio.selection.inspected = None;
        self.studio.selection.objects = group;
        self.dirty = true;
    }
    fn edit_group(&mut self, edit: Edit) -> Result<()> {
        let mut group = self.studio.selection.objects.clone();
        let label = match edit {
            Edit::Move((x, y), _) => {
                group.sort_by_key(|o| {
                    -(i64::from(x) * i64::from(o.x) + i64::from(y) * i64::from(o.y))
                });
                "Move selection"
            }
            Edit::Remove => "Delete selection",
            Edit::Spin(_) => "Rotate selection",
            Edit::Field(..) => "Edit selection",
        };
        let updated = self.d.edit_map(label, |m, a, _| {
            let mut out = vec![];
            for o in group {
                let (x, y) = (o.x, o.y);
                m.selected = Some(o);
                m.selected_slot = None;
                match edit {
                    Edit::Move((dx, dy), (px, py)) => {
                        let off = (o.offset_x.saturating_add(px), o.offset_y.saturating_add(py));
                        let dest = (x + dx, y + dy);
                        let sel = Selection::Object(o);
                        m.drag_to(a, sel, dest, off, false)?;
                        if let Selection::Object(next) = sel.at(dest, off) {
                            out.push(next);
                        }
                    }
                    Edit::Remove => m.delete_from_menu(a, x, y)?,
                    _ => {
                        let mut instance = m.instance(a, x, y)?;
                        match edit {
                            Edit::Spin(n) => {
                                for _ in 0..n {
                                    instance.rotate()?;
                                }
                            }
                            Edit::Field(field, value) => instance.set_property(field, value)?,
                            _ => unreachable!(),
                        }
                        out.push(instance.obj);
                        m.update_instance(a, instance)?;
                    }
                }
            }
            Ok(out)
        })?;
        self.select_group(updated);
        Ok(())
    }
    fn copy_group(&mut self) -> Result<Prefab> {
        Prefab::selection(
            self.d.map.as_mut().context("No map")?,
            &mut self.d.assets,
            &self.studio.selection.objects,
        )
    }
    fn paste_group(&mut self, group: &Prefab, at: Tile) -> Result<()> {
        let added = self
            .d
            .edit_map("Paste selection", |m, a, _| group.paste(m, a, at))?;
        self.select_group(added);
        Ok(())
    }
    pub(super) fn selection_keys(&mut self, ctx: &Ctx) -> Result<()> {
        let mods = ctx.input(|i| i.modifiers);
        let hit = |k| ctx.input(|i| i.key_pressed(k));
        let (copy, cut, paste) = ctx.input(|i| {
            (
                i.events.iter().any(|e| matches!(e, egui::Event::Copy)),
                i.events.iter().any(|e| matches!(e, egui::Event::Cut)),
                i.events.iter().any(|e| matches!(e, egui::Event::Paste(_))),
            )
        });
        if paste || mods.command && hit(Key::V) {
            let clip = self
                .studio
                .selection
                .clipboard
                .clone()
                .context("Clipboard empty")?;
            self.tool(0);
            return self.paste_group(&clip, self.location);
        }
        let t = self.palette.tool();
        if !mods.alt && palette::tool_kind(t).is_some() && hit(Key::R) {
            let sel = &mut self.studio.selection;
            sel.rotation = (sel.rotation + if mods.shift { 7 } else { 1 }) % 8;
            self.dirty = true;
            return Ok(());
        }
        if t != 0 || self.studio.selection.objects.is_empty() {
            return Ok(());
        }
        if mods.command || copy || cut {
            if copy || cut || hit(Key::C) || hit(Key::X) {
                self.studio.selection.clipboard = Some(self.copy_group()?);
                if cut || hit(Key::X) {
                    self.edit_group(Edit::Remove)?;
                }
            } else if hit(Key::D) {
                let o = self.studio.selection.objects[0];
                let copy = self.copy_group()?;
                self.paste_group(&copy, (o.x + 1, o.y))?;
            }
            return Ok(());
        }
        if hit(Key::Delete) {
            return self.edit_group(Edit::Remove);
        }
        if !mods.alt && hit(Key::R) {
            return self.edit_group(Edit::Spin(if mods.shift { 7 } else { 1 }));
        }
        for (k, x, y) in [
            (Key::ArrowUp, 0, -1),
            (Key::ArrowDown, 0, 1),
            (Key::ArrowLeft, -1, 0),
            (Key::ArrowRight, 1, 0),
        ] {
            if hit(k) {
                return self.edit_group(if mods.alt {
                    Edit::Move((0, 0), (x, y))
                } else {
                    Edit::Move((-x, y), (0, 0))
                });
            }
        }
        Ok(())
    }

    pub(in crate::portable) fn sample_at(&mut self, p: Tile) -> Result<()> {
        let pos = self.d.view.pick(p.0, p.1);
        if let Some(o) = self.d.renderer.hit(&self.d.view, p.0, p.1) {
            self.choose_prototype(o.proto)?;
            self.studio.selection.remembered = Some(Prefab::selection(
                self.d.map.as_mut().unwrap(),
                &mut self.d.assets,
                &[o],
            )?);
            self.studio.selection.brush = Some(Placement::Object(o, None));
            self.status = format!("Sampled #{} with instance properties", o.proto);
        } else {
            let m = self.d.map.as_mut().context("No map")?;
            let art = m
                .tile(&mut self.d.assets, pos.0, pos.1)
                .context("No tile")?;
            let material = crate::assets::tile_indices(art).0;
            let n = self
                .d
                .ground
                .choices
                .iter()
                .position(|v| crate::assets::tile_indices(v.0).0 == material)
                .context("Unknown material")?;
            self.d.ground.selected = n;
            self.tool(1);
        }
        Ok(())
    }

    pub(super) fn placement_input(
        &mut self,
        p: Tile,
        mouse: &PointerState,
        mods: Modifiers,
    ) -> Result<()> {
        let pos = self.d.view.pick(p.0, p.1);
        let d = &mut self.d;
        let pal = &self.palette;
        let t = pal.tool();
        let m = d.map.as_mut().context("No map")?;
        let Some(&j) = pal.ids.get(pal.variant()) else {
            d.view.placement = None;
            return Ok(());
        };
        let proto = &pal.protos[j];
        let sel = &mut self.studio.selection;
        let mut brush = if let Some(b) = sel.brush {
            b
        } else {
            let brush = m.prototype_brush(&mut d.assets, proto, pal.appearances[t], self.gold)?;
            sel.brush = Some(brush);
            brush
        };
        let (u, w) = d.view.origin(pos.0, pos.1);
        let off = if self.studio.prefs.snap || d.view.top_down {
            (0, 0)
        } else {
            (p.0 - u - 40, p.1 - w - 20)
        };
        brush.position(pos, off);
        let Placement::Object(ref mut obj, _) = brush else {
            return Ok(());
        };
        for _ in 0..sel.rotation {
            obj.art = Instance::rotated_art(*obj);
        }
        let mut ghost = *obj;
        ghost.blit_flags = 0x100;
        ghost.blit_alpha = 148;
        if !matches!(d.view.placement,Some(Placement::Object(old,_))if old==ghost) {
            self.dirty = true;
        }
        d.view.placement = Some(Placement::Object(ghost, None));
        sel.hit_block = m.blocked(&mut d.assets, pos.0, pos.1)
            || m.objects(&mut d.assets, pos.0 >> 6, pos.1 >> 6)
                .iter()
                .any(|o| (o.x, o.y) == pos && o.blocking);
        if !mouse.primary_pressed() {
            return Ok(());
        }
        ensure!(
            !sel.hit_block || mods.alt,
            "Blocked tile. Hold Alt to place here."
        );
        if let Some(group) = &sel.remembered {
            let pose = *obj;
            d.edit_map("Place sampled object", |m, a, _| {
                group.paste_sample(m, a, pose)
            })?;
        } else {
            d.edit_map(format!("Place #{}", proto.id), |m, a, _| {
                m.commit_brush(a, brush)
            })?;
        }
        self.studio.tile = Some(pos);
        self.dirty = true;
        Ok(())
    }

    pub(in crate::portable) fn cancel_selection_drag(&mut self) {
        let s = &mut self.studio.selection;
        if s.drag.take().is_some() || s.marquee.is_some() {
            s.marquee = None;
            self.clear_drag();
        }
    }

    pub(super) fn select_input(
        &mut self,
        p: Tile,
        mouse: &PointerState,
        mods: Modifiers,
    ) -> Result<bool> {
        let pos = self.d.view.pick(p.0, p.1);
        let hit = self.d.renderer.hit(&self.d.view, p.0, p.1);
        let sel = &mut self.studio.selection;
        let m = self.d.map.as_mut().context("No map")?;
        if mouse.primary_pressed() {
            sel.drag = None;
            sel.marquee = None;
            self.studio.tile = Some(pos);
            sel.bounds = None;
            if mods.alt {
                let mut choices = self.d.renderer.stack(&self.d.view, p.0, p.1);
                for &o in m.checked_objects(&mut self.d.assets, pos.0 >> 6, pos.1 >> 6)? {
                    if (o.x, o.y) == pos && self.d.view.visible_object(&o) && !choices.contains(&o)
                    {
                        choices.push(o);
                    }
                }
                sel.stack = Some((pos, choices));
                return Ok(true);
            }
            if let Some(o) = hit {
                if mods.shift {
                    if let Some(i) = sel.objects.iter().position(|&n| n == o) {
                        sel.objects.remove(i);
                    } else {
                        sel.objects.push(o);
                    }
                } else if !sel.objects.contains(&o) {
                    sel.objects = vec![o];
                }
                if !mods.shift {
                    sel.drag = Some((p, pos, mods.command));
                }
                m.selected = sel.objects.last().copied();
                self.studio.tile = Some((o.x, o.y));
                self.dirty = true;
            } else {
                if !mods.shift {
                    sel.objects.clear();
                    m.selected = None;
                }
                if m.has_script(&mut self.d.assets, pos.0, pos.1)
                    || self.d.renderer.light_at(&self.d.view, p.0, p.1).is_some()
                    || m.has_jump(pos.0, pos.1)
                    || m.light(&mut self.d.assets, pos.0, pos.1).is_some()
                {
                    return Ok(false);
                }
                sel.marquee = Some((p, p));
            }
        }
        if let Some((start, _)) = sel.marquee {
            sel.marquee = Some((start, p));
            if mouse.primary_released() {
                let rect = Rect::from_two_pos(point(start), point(p));
                if rect.width() > 3. || rect.height() > 3. {
                    for &o in self.d.renderer.visible_objects() {
                        let (x, y) = self.d.view.origin(o.x, o.y);
                        let foot = (x + 40 + o.offset_x, y + 20 + o.offset_y);
                        if rect.contains(point(foot)) && !sel.objects.contains(&o) {
                            sel.objects.push(o);
                        }
                    }
                    sel.bounds = Some((self.d.view.pick(start.0, start.1), pos));
                    m.selected = sel.objects.last().copied();
                }
                sel.marquee = None;
                self.dirty = true;
            }
            return Ok(true);
        }
        if let Some((start, origin, copy)) = sel.drag {
            let Some(&o) = sel.objects.first() else {
                sel.drag = None;
                return Ok(true);
            };
            let (target, off) = if !self.studio.prefs.snap && !self.d.view.top_down {
                Move::new(Selection::Object(o), start, copy).dest(&self.d.view, p.0, p.1)
            } else {
                (
                    (o.x + pos.0 - origin.0, o.y + pos.1 - origin.1),
                    (o.offset_x, o.offset_y),
                )
            };

            let moved = (point(start) - point(p)).length() > 3.;
            if !mouse.primary_released() && moved && sel.objects.len() == 1 {
                let v = &mut self.d.view;
                if let Selection::Object(mut pose) = Selection::Object(o).at(target, off) {
                    pose.blit_flags = 0x100;
                    pose.blit_alpha = 148;
                    v.hidden = (!copy).then_some(Selection::Object(o));
                    if !matches!(v.placement,Some(Placement::Object(old,_))if old==pose) {
                        self.dirty = true;
                    }
                    v.placement = Some(Placement::Object(pose, None));
                }
            }
            if mouse.primary_released() {
                self.d.view.hidden = None;
                self.d.view.placement = None;
                self.dirty = true;
                sel.drag = None;
                if mouse.button_double_clicked(egui::PointerButton::Primary) {
                    if let Some(o) = hit {
                        self.open_object_sheet(o)?;
                    }
                } else if moved {
                    if sel.objects.len() == 1 && (5..=14).contains(&o.kind) {
                        if let Some(owner) = self
                            .d
                            .renderer
                            .hit_except(&self.d.view, p.0, p.1, Some(o.kind))
                            .filter(|other| matches!(other.kind, 2 | 16))
                        {
                            self.d.edit_map("Drop item into inventory", |m, a, _| {
                                ensure!(
                                    m.transfer_at(a, o, owner, (target, off), copy, mods.shift)?,
                                    "Owner cannot accept the item"
                                );
                                Ok(())
                            })?;
                            self.select_group(vec![owner]);
                            return Ok(true);
                        }
                    }
                    let delta = (target.0 - o.x, target.1 - o.y);
                    let pixel = (
                        off.0.saturating_sub(o.offset_x),
                        off.1.saturating_sub(o.offset_y),
                    );
                    if copy {
                        let group = self.copy_group()?;
                        let added = self.d.edit_map("Duplicate selection", |m, a, _| {
                            group.paste_at(m, a, target, pixel, None)
                        })?;
                        self.select_group(added);
                    } else if delta != (0, 0) || pixel != (0, 0) {
                        self.edit_group(Edit::Move(delta, pixel))?;
                    }
                }
            }
            return Ok(true);
        }
        Ok(sel.stack.is_some())
    }

    pub(in crate::portable) fn selection_overlay(&mut self, ui: &Ui, area: Rect, scale: f32) {
        let s = &mut self.studio.selection;
        let local = |p: Tile| area.min + point(p).to_vec2() * scale;
        let painter = ui.painter().with_clip_rect(area);
        if let Some((a, b)) = s.marquee {
            let rect = Rect::from_two_pos(local(a), local(b));
            painter.rect_filled(rect, 1., Color32::from_rgba_unmultiplied(55, 190, 175, 40));
            painter.rect_stroke(
                rect,
                1.,
                (1., Color32::LIGHT_GREEN),
                egui::StrokeKind::Inside,
            );
        }
        let v = &self.d.view;
        if let Some(plot) = v.plot {
            let outline = super::plot::outline(v, plot).map(local);
            for stroke in [(4., Color32::BLACK), (2., Color32::GOLD)] {
                painter.add(egui::Shape::closed_line(outline.to_vec(), stroke));
            }
        }
        if v.top_down {
            for o in &v.scenery_preview {
                let (x, y) = v.origin(o.x, o.y);
                painter.circle_filled(
                    local((x + v.size() / 2, y + v.size() / 2)),
                    (v.size() as f32 * scale * 0.28).max(2.),
                    Color32::LIGHT_GREEN,
                );
            }
        }
        if self.studio.checks.path.len() > 1 {
            let path = self
                .studio
                .checks
                .path
                .iter()
                .map(|&(x, y)| {
                    let (u, w) = v.origin(x, y);
                    let center = if v.top_down {
                        (u + v.size() / 2, w + v.size() / 2)
                    } else {
                        (u + 40, w + 20)
                    };
                    local(center)
                })
                .collect::<Vec<_>>();
            let color = Color32::from_rgb(62, 241, 213);
            painter.circle_filled(path[0], 4., color);
            painter.circle_filled(*path.last().unwrap(), 4., color);
            painter.add(egui::Shape::line(path, (2.5, color)));
        }
        let shift = s.drag.zip(v.hover).map_or((0, 0), |((_, start, _), end)| {
            (end.0 - start.0, end.1 - start.1)
        });
        for o in &s.objects {
            let (x, y) = v.origin(o.x + shift.0, o.y + shift.1);
            let foot = if v.top_down {
                (x + v.size() / 2, y + v.size() / 2)
            } else {
                (x + 40 + o.offset_x, y + 20 + o.offset_y)
            };
            painter.circle_stroke(local(foot), 8., (2., Color32::from_rgb(90, 240, 201)));
        }
        if s.hit_block && v.placement.is_some() {
            if let Some(p) = ui.input(|i| i.pointer.hover_pos()) {
                painter.text(
                    p + vec2(12., 16.),
                    egui::Align2::LEFT_TOP,
                    "Blocked • Alt to override",
                    egui::FontId::proportional(14.),
                    Color32::LIGHT_RED,
                );
            }
        }
        if ui.input(|i| !i.pointer.primary_down()) {
            s.drag = None;
            s.marquee = None;
        }
    }

    pub(super) fn pick_stack(&mut self, ctx: &Ctx) {
        let Some((pos, objects)) = self.studio.selection.stack.clone() else {
            if self.d.view.highlight.take().is_some() {
                self.dirty = true;
            }
            return;
        };
        let mut highlight = None;
        let mut open = true;
        let mut selected = None;
        let mut done = false;
        egui::Window::new("Under the cursor")
            .open(&mut open)
            .collapsible(false)
            .show(ctx, |ui| {
                ui.label(format!("Tile {}, {}", pos.0, pos.1));
                egui::ScrollArea::vertical()
                    .max_height(380.)
                    .show(ui, |ui| {
                        for o in objects {
                            let name = self
                                .palette
                                .protos
                                .iter()
                                .find(|p| p.id == o.proto)
                                .map_or("", |p| p.name.as_str());
                            let r = ui
                                .button(format!("#{}  {name}   ({}, {})", o.proto, o.x, o.y))
                                .on_hover_text(format!("Art {:#010x}", o.art));
                            if r.hovered() {
                                highlight = Some(o);
                            }
                            if r.clicked() {
                                selected = Some(o);
                                done = true;
                            }
                        }
                        let d = &mut self.d;
                        if let Some(m) = &mut d.map {
                            let (x, y) = pos;
                            if m.has_script(&mut d.assets, x, y)
                                && ui.button("Tile script…").clicked()
                            {
                                self.pending = Some(Action::Marker(
                                    pos,
                                    Marker::tile(document::ScriptData::read(
                                        m,
                                        &mut d.assets,
                                        x,
                                        y,
                                    )),
                                ));
                                done = true;
                            }
                            if let Some(l) = m.light(&mut d.assets, x, y) {
                                if ui.button("Light…").clicked() {
                                    self.context.show_light(l, &mut d.assets);
                                    done = true;
                                }
                            }
                            if let Some(j) = m.jump(x, y) {
                                if ui.button("Jump point…").clicked() {
                                    if let Ok(jump) =
                                        document::JumpDialog::new(&mut d.assets, Some(j))
                                    {
                                        self.pending =
                                            Some(Action::Marker(pos, Marker::Jump(jump)));
                                    }
                                    done = true;
                                }
                            }
                            if ui.button("Ground").clicked() {
                                self.studio.tile = Some(pos);
                                done = true;
                            }
                        }
                    });
            });
        if done {
            self.select_group(selected.into_iter().collect());
        }
        if done || !open || ctx.input(|i| i.key_pressed(Key::Escape)) {
            self.studio.selection.stack = None;
            highlight = None;
        }
        if self.d.view.highlight != highlight {
            self.d.view.highlight = highlight;
            self.dirty = true;
            ctx.request_repaint();
        }
    }
    pub(super) fn property_list(&mut self, ui: &mut Ui) -> Result<()> {
        let d = &mut self.d;
        let sel = &mut self.studio.selection;
        let Some(&o) = sel.objects.last() else {
            return Ok(());
        };
        let revision = d.history.revision();
        if sel
            .inspected
            .as_ref()
            .is_none_or(|s| s.group != sel.objects || s.revision != revision)
        {
            sel.inspected = Some(Inspection::load(d, &sel.objects, revision)?);
            sel.pending_value = None;
        }
        let inspection = sel.inspected.as_ref().unwrap();
        let edit = &inspection.instance;
        ui.separator();
        ui.strong(format!("{} selected   •   #{}", sel.objects.len(), o.proto));
        let multiple = sel.objects.len() > 1;
        if multiple {
            ui.weak("Shared fields apply to the entire selection.");
        }
        let show = ui
            .button(if multiple {
                "Last object's properties…"
            } else {
                "Full properties…"
            })
            .clicked();
        let mut event = None;
        let rows = edit.array(32)?;
        for (i, _) in &rows {
            let data = document::ScriptData::attachment(&rows, *i);
            if data.id > 0 {
                let name = crate::operations::ATTACHMENTS
                    .get(*i)
                    .copied()
                    .unwrap_or("Script");
                if ui
                    .button(format!("{name}  #{}", data.id))
                    .on_hover_text("Open in ScrEditor")
                    .clicked()
                {
                    event = Some(data.id);
                }
            }
        }
        ui.add(egui::TextEdit::singleline(&mut sel.filter).hint_text("Filter properties"));
        let mut change = None;
        for (&field, &state) in &inspection.fields {
            let key = crate::operations::OBJECT_FIELDS[field];
            let name = key.to_lowercase().replace('_', " ");
            if !name.contains(&sel.filter.to_lowercase())
                && !field.to_string().contains(&sel.filter)
            {
                continue;
            }
            ui.push_id(field, |ui| {
                ui.horizontal(|ui| {
                    let mut n = sel
                        .pending_value
                        .filter(|p| p.0 == field)
                        .map_or(state.value, |p| p.1);
                    let response = ui.add(egui::DragValue::new(&mut n).update_while_editing(false));
                    if response.dragged() {
                        sel.pending_value = Some((field, n));
                    } else if response.drag_stopped() || response.changed() {
                        sel.pending_value = None;
                        if n != state.value || (state.mixed && response.changed()) {
                            change = Some((field, Some(n)));
                        }
                    }
                    if ui
                        .add_enabled(
                            state.explicit && state.can_reset,
                            egui::Button::new("Reset").small(),
                        )
                        .on_hover_text("Inherit from each prototype")
                        .clicked()
                    {
                        change = Some((field, None));
                    }
                    let name = if state.mixed {
                        format!("≠ {name}")
                    } else {
                        name
                    };
                    let label = if state.explicit {
                        egui::RichText::new(name).strong()
                    } else {
                        egui::RichText::new(name).weak()
                    };
                    let base = if state.multiple_defaults {
                        "varies".to_string()
                    } else {
                        state
                            .default
                            .map_or_else(|| "unavailable".to_string(), |v| v.to_string())
                    };
                    let mixed = if state.mixed {
                        "\nMixed values. The last selected value is shown."
                    } else {
                        ""
                    };
                    ui.add(egui::Label::new(label).truncate())
                        .on_hover_text(format!(
                            "OBJ_F_{key} ({field})\nPrototype value {base}{mixed}"
                        ));
                });
            });
        }
        if !ui.input(|i| i.pointer.primary_down()) {
            sel.pending_value = None;
        }
        if let Some(id) = event {
            d.launch_resource(Some((id, false)))?;
        }
        if let Some((id, v)) = change {
            self.edit_group(Edit::Field(id, v))?;
        }
        if show {
            self.open_object_sheet(o)?;
        }
        Ok(())
    }

    pub(super) fn prefab_menu(&mut self, ui: &mut Ui) -> Result<()> {
        if ui.button("Copy selected objects   Ctrl+C").clicked() {
            self.studio.selection.clipboard = Some(self.copy_group()?);
            ui.close_menu();
        }
        if let Some((from, to)) = self.studio.selection.bounds {
            if ui.button("Copy area including terrain").clicked() {
                self.studio.selection.clipboard = Some(Prefab::area(
                    self.d.map.as_mut().context("No map")?,
                    &mut self.d.assets,
                    from,
                    to,
                    true,
                )?);
                ui.close_menu();
            }
        }
        if let Some(clip) = &self.studio.selection.clipboard {
            if ui
                .button(format!("Save prefab…  ({} objects)", clip.count()))
                .clicked()
            {
                if let Some(path) = rfd::FileDialog::new()
                    .set_file_name("selection.weprefab")
                    .save_file()
                {
                    use std::io::Write;
                    let mut file =
                        tempfile::NamedTempFile::new_in(path.parent().context("Choose a folder")?)?;
                    file.write_all(clip.encode()?.as_bytes())?;
                    file.persist_noclobber(path)?;
                }
                ui.close_menu();
            }
        }
        if ui.button("Load prefab…").clicked() {
            if let Some(path) = rfd::FileDialog::new()
                .add_filter("WorldEd prefab", &["weprefab"])
                .pick_file()
            {
                ensure!(
                    path.metadata()?.len() <= 32 * 1024 * 1024,
                    "Prefab exceeds 32 MiB"
                );
                self.studio.selection.clipboard =
                    Some(Prefab::decode(&std::fs::read_to_string(path)?)?);
                self.status = "Prefab loaded. Use Ctrl+V over the map.".into();
            }
            ui.close_menu();
        }
        Ok(())
    }
}
fn point((x, y): Tile) -> Pos2 {
    egui::pos2(x as f32, y as f32)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    #[ignore = "requires WORLDED_GAME"]
    fn installed_selection_drag_into_chest_preserves_undo() -> Result<()> {
        let root = PathBuf::from(std::env::var("WORLDED_GAME")?);
        let mut d = Document::open(&root, "Arcanum")?;
        d.blank()?;
        let prototypes = palette::objects(&mut d.assets);
        for (x, y, kind) in [(2046, 2050, 5), (2048, 2048, 2)] {
            let p = prototypes
                .iter()
                .find(|p| p.kind == kind && (kind != 2 || p.id == 3044))
                .context("Missing prototype")?;
            d.map
                .as_mut()
                .unwrap()
                .place(&mut d.assets, x, y, p.id, p.art)?;
        }
        let mut e = Editor::new(d, vec![]);

        e.d.view.logical = true;
        e.d.view.roofs = false;
        e.d.view.width = 640;
        e.d.view.height = 480;
        e.d.center(2048, 2048);
        let draw = |d: &mut Document| {
            d.renderer
                .draw(d.map.as_mut().unwrap(), &mut d.assets, &d.view);
        };
        draw(&mut e.d);
        let locate = |kind| {
            (0..480)
                .flat_map(|y| (0..640).map(move |x| (x, y)))
                .find(|&(x, y)| {
                    e.d.renderer
                        .hit(&e.d.view, x, y)
                        .is_some_and(|o| o.kind == kind)
                })
        };
        let from = locate(5).context("No item pixels")?;
        let to = locate(2).context("No container pixels")?;
        let ctx = Ctx::default();
        for (pos, press) in [(from, Some(true)), (to, None), (to, Some(false))] {
            let mut input = egui::RawInput::default();
            input.events.push(egui::Event::PointerMoved(point(pos)));
            if let Some(pressed) = press {
                input.events.push(egui::Event::PointerButton {
                    pos: point(pos),
                    button: egui::PointerButton::Primary,
                    pressed,
                    modifiers: Default::default(),
                });
            }
            let _ = ctx.run(input, |_| {});
            let pointer = ctx.input(|i| i.pointer.clone());
            assert!(e.select_input(pos, &pointer, Modifiers::default())?);
            if press.is_none() {
                assert!(e.d.view.placement.is_some());
            }
            draw(&mut e.d);
        }
        let count = |d: &mut Document| -> Result<usize> {
            Ok(d.map
                .as_mut()
                .unwrap()
                .inventory(&mut d.assets, 2048, 2048)?
                .len())
        };
        assert_eq!(count(&mut e.d)?, 1);
        assert!(e.d.view.hidden.is_none() && e.d.view.placement.is_none());
        e.d.undo()?;
        assert_eq!(count(&mut e.d)?, 0);
        e.d.redo()?;
        assert_eq!(count(&mut e.d)?, 1);
        Ok(())
    }
}

#[test]
fn shared_fields_track_mixed_values_and_inheritance_independently() {
    let mut f = CommonField::new(75, Some(75), false);
    f.include(75, Some(100), true);
    assert!(!f.mixed && f.multiple_defaults && f.explicit && f.can_reset);
    f.include(100, Some(100), false);
    assert!(f.mixed && f.can_reset);
    f.include(100, None, true);
    assert!(!f.can_reset);
}
