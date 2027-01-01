//! Right-click routing and native object sheets. The DIALOGEX templates
//! supply static text and anchors. Dynamic fields use the object schema.
use super::widgets::{button, rect, text};
use super::*;
use crate::{
    map::{
        instances::{
            inventory::{InventoryPreview, Item},
            Instance,
        },
        Object,
    },
    schema::{self, Property},
};
use egui::{Align2, Rect, Response};

#[derive(Default)]
pub(super) struct ContextState {
    pub(super) target: Option<(u32, Tile, Option<Object>, Option<Light>)>,
    object_id: Option<String>,
    links: schema::ObjectLinks,
    pub(super) patrol_shown: bool,
    pub(super) has_patrol: bool,
    sheet: Option<Sheet>,
    lamp: Option<LightSheet>,
    pub(super) fill: Option<Tile>,
}
impl ContextState {
    #[cfg(test)]
    pub(super) fn edited_light(&self) -> Option<Light> {
        self.lamp.as_ref().map(|l| l.value)
    }
    pub(super) fn show_light(&mut self, l: Light, a: &mut crate::assets::Assets) {
        self.lamp = Some(LightSheet::new(l, a));
    }
    pub(super) fn open_subpage(&mut self, id: i32) {
        if let Some(sheet) = &mut self.sheet {
            sheet.subpage = id;
        }
    }
    pub(super) fn world_block(&self, d: &Document) -> Option<bool> {
        let (_, (x, y), _, _) = self.target?;
        Some(d.map.as_ref()?.blocked_on_world_map(x, y))
    }
    pub(super) fn busy(&self) -> bool {
        self.sheet.is_some() || self.lamp.is_some()
    }
    pub(super) fn pointer(&mut self, r: &Response, p: Option<Tile>, d: &mut Document) {
        if !r.secondary_clicked() {
            return;
        }
        self.target = None;
        if self.busy() {
            return;
        }
        let Some((px, py)) = p else { return };
        let Some(m) = &mut d.map else { return };
        let v = &d.view;
        let a = &mut d.assets;
        let (x, y) = v.pick(px, py);
        if !(0..m.width).contains(&x) || !(0..m.height).contains(&y) {
            return;
        }
        let roof = d.renderer.roof_at(v, m, a, px, py);
        let obj = if roof.is_none() {
            d.renderer.hit(v, px, py).filter(|o| o.kind != 15)
        } else {
            None
        };
        let lamp = if obj.is_none() && roof.is_none() {
            d.renderer.light_at(v, px, py)
        } else {
            None
        };
        let menu = if obj.is_some() {
            137
        } else if lamp.is_some() {
            156
        } else if m.has_jump(x, y) {
            148
        } else if m.has_script(a, x, y) {
            d.last_script = document::ScriptData::read(m, a, x, y);
            166
        } else {
            151
        };
        let pos = obj.map_or((x, y), |o| (o.x, o.y));
        m.selected = obj;
        let object = obj.and_then(|_| m.menu_instance(a, pos.0, pos.1, true).ok());
        self.patrol_shown = object.as_ref().is_some_and(|o| m.patrols.shown(o));
        self.has_patrol = object
            .as_ref()
            .filter(|o| o.obj.kind == 16)
            .is_some_and(|o| o.waypoints(false).is_ok_and(|p| !p.is_empty()));
        self.object_id = object.and_then(|o| o.id_label());
        self.target = Some((menu, pos, obj, lamp));
    }
}
impl Editor {
    pub(super) fn context_menu(&mut self, r: &Response) {
        let Some((kind, (x, y), obj, _)) = self.context.target else {
            return;
        };
        let mut choice = None;
        r.context_menu(|ui| {
            if let Some(items) = self.controls.menus.get(&kind) {
                let rows = if let Some(o) = obj {
                    items.get(o.kind as usize)
                } else {
                    items.first()
                };
                if let Some(menu) = rows {
                    commands::tree(ui, &menu.children, self, &mut choice);
                }
            } else {
                let basic: &[(u32, &str)] = if kind == 151 {
                    &[
                        (40129, "Remember for jump point"),
                        (40174, "Set as start location"),
                        (40155, "Sector script…"),
                        (40159, "Town map…"),
                        (40160, "Lighting scheme…"),
                        (40161, "Sound scheme…"),
                        (40171, "Magic/tech aptitude…"),
                        (40176, "Block on world map"),
                    ]
                } else {
                    &[(40099, "Edit"), (40091, "Delete")]
                };
                for &(id, name) in basic {
                    if ui.button(name).clicked() {
                        choice = Some((id, String::new()));
                        ui.close_menu();
                    }
                }
            }
            if self.context.has_patrol && ui.button("Clear waypoints").clicked() {
                if let Err(e) = self.d.edit_map("Clear waypoints", |m, a, _| {
                    let npc = m.instance(a, x, y)?;
                    m.begin_patrol(a, npc)?;
                    m.finish_patrol(a)?;
                    Ok(())
                }) {
                    self.status = format!("{e:#}");
                }
                self.dirty = true;
                ui.close_menu();
            }
            if let Some(id) = &self.context.object_id {
                if ui.button(id.as_str()).clicked() {
                    ui.ctx().copy_text(id.clone());
                    ui.close_menu();
                }
            } else if obj.is_some()
                && !self.d.campaign()
                && ui.button("Assign and copy ID").clicked()
            {
                match self
                    .d
                    .edit_map("Assign object ID", |m, a, _| m.assign_object_id(a, x, y))
                {
                    Ok(id) => ui.ctx().copy_text(id),
                    Err(e) => self.status = format!("{e:#}"),
                }
                ui.close_menu();
            }
        });
        if let Some((id, _)) = choice {
            self.dirty = true;
            if let Err(e) = self.apply_context(id) {
                self.status = format!("{e:#}");
            }
        }
    }
    pub(super) fn open_object_sheet(&mut self, o: map::Object) -> Result<()> {
        self.context.target = Some((137, (o.x, o.y), Some(o), None));
        self.apply_context(40099)
    }
    fn apply_context(&mut self, id: u32) -> Result<()> {
        let label = match id {
            40091 => "Delete",
            40090 => "Damage",
            40092 => "Change palette",
            40093 => "Rotate",
            40136 | 40085 | 40088 => "Change structure",
            40154 | 40166 => "Update link",
            40157 => "Drop inventory",
            40107 => "Set patrol",
            40108 | 40109 | 40174 => "Set location",
            40176 => "World map blocking",
            _ => return self.apply_context_inner(id),
        };
        self.d.begin_transaction(label)?;
        if let Err(e) = self.apply_context_inner(id) {
            self.d.rollback()?;
            return Err(e);
        }
        if id == 40107 && self.d.map.as_ref().is_some_and(|m| m.patrols.placing()) {
            self.status = "Click to add waypoints. Right-click to finish, Esc to cancel.".into();
            return Ok(());
        }
        self.d.commit_transaction()
    }
    fn apply_context_inner(&mut self, id: u32) -> Result<()> {
        let c = &mut self.context;
        let (kind, pos @ (x, y), object, lamp) = c.target.take().context("Choose a target")?;
        let d = &mut self.d;
        let m = d.map.as_mut().context("No map")?;
        let a = &mut d.assets;
        m.selected = object;
        if let Some(o) = object {
            let mut edit = m.instance(a, x, y)?;
            match id {
                40099 => {
                    c.sheet = Some(Sheet::new(&self.controls.data, d, edit, false)?);
                    return Ok(());
                }
                40091 => {
                    m.delete_from_menu(a, x, y)?;
                    return Ok(());
                }
                40090 => return m.damage_object(a, edit),
                40092 => edit.palette()?,
                40093 => edit.rotate()?,
                40136 | 40085 => {
                    let tool = if id == 40136 {
                        4
                    } else if o.art & 0x400 != 0 {
                        5
                    } else {
                        11
                    };
                    map::building::click(m, a, tool, Some(o), true)?;
                    return Ok(());
                }
                40088 => schema::toggle_portal(&mut edit, a.frame_count(o.art)?)?,
                40153 => {
                    c.links.remember_npc(&edit);
                    return Ok(());
                }
                40154 => c.links.notify(&mut edit)?,
                40165 => {
                    c.links.remember_container(&edit);
                    return Ok(());
                }
                40166 => c.links.substitute(&mut edit)?,
                40157 => return m.drop_inventory(a, x, y),
                40107 => return m.begin_patrol(a, edit),
                40178 => return m.patrols.toggle(&edit),
                40108 | 40109 => edit.stand(id == 40109, x, y)?,
                _ => return Ok(()),
            }
            m.update_instance(a, edit)?;
        } else {
            match id {
                40129 => {
                    d.remembered = Some(Jump {
                        map: if m.info.id == 0 { -1 } else { m.info.id },
                        x,
                        y,
                        flags: 0,
                    })
                }
                40174 => m.set_start(x, y)?,
                40155 | 40159 | 40160 | 40161 | 40171 | 40176 | 40184 => {
                    let mut props = m.sector_properties(a, x, y)?;
                    if id == 40176 {
                        props.blocked_on_world_map = !props.blocked_on_world_map;
                        m.set_sector_properties(a, x, y, props)?;
                    } else {
                        if id == 40160
                            && props.light == map::lighting::map_default(a, &m.info.name)?
                        {
                            props.light = 0;
                        }
                        self.pending = Some(Action::Marker(pos, Marker::sector(a, id, props)?));
                    }
                }
                40147 => {
                    c.fill = Some(pos);
                    self.palette.activate(d, 1);
                    self.palette.page = Some(0);
                }
                40099 if kind == 156 => {
                    let l = lamp.context("No light")?;
                    c.show_light(l, a);
                }
                40099 if kind == 148 => {
                    d.remembered = Some(m.jump(x, y).context("No jump point")?);
                    self.pending = Some(Action::Marker(
                        pos,
                        Marker::Jump(document::JumpDialog::new(a, d.remembered)?),
                    ))
                }
                40099 => self.pending = Some(Action::Marker(pos, Marker::tile(d.last_script))),
                40091 if kind == 156 => m.replace_light(a, lamp.context("No light")?, None)?,
                40091 if kind == 148 => m.set_jump(x, y, None)?,
                40091 => m.set_script(a, x, y, None)?,
                _ => {}
            }
        }
        Ok(())
    }
    pub(super) fn prototype(&mut self) -> Result<()> {
        let p = &self.palette;
        let Some(&ix) = p.ids.get(p.variant()) else {
            return Ok(());
        };
        let edit = Instance::prototype(&mut self.d.assets, p.protos[ix].id)?;
        self.context.sheet = Some(Sheet::new(&self.controls.data, &mut self.d, edit, true)?);
        Ok(())
    }
    pub(super) fn inspect(&mut self, ctx: &Ctx) {
        if let Some(mut lamp) = self.context.lamp.take() {
            match lamp.draw(ctx, &mut self.d) {
                None => self.context.lamp = Some(lamp),
                Some(false) => {}
                Some(true) => {
                    if let Err(e) = self.d.edit_map("Edit light", |m, a, _| {
                        m.replace_light(a, lamp.original, Some(lamp.value))
                    }) {
                        self.status = format!("{e:#}");
                    }
                    self.dirty = true;
                }
            }
        } else if let Some(mut sheet) = self.context.sheet.take() {
            let answer = if let Some(review) = &mut sheet.review {
                match review.show(ctx, sheet.edit.obj.proto) {
                    Some(true) => {
                        sheet.review = None;
                        Some(true)
                    }
                    Some(false) => {
                        sheet.review = None;
                        None
                    }
                    None => None,
                }
            } else {
                let choice = sheet.draw(ctx, self);
                if choice == Some(true)
                    && sheet.prototype
                    && !self.d.campaign()
                    && sheet
                        .edit
                        .bytes()
                        .is_ok_and(|bytes| bytes != sheet.original)
                {
                    sheet.review = Some(prototype_review::Review::start(self, sheet.edit.clone()));
                    None
                } else {
                    choice
                }
            };
            if answer == Some(true) {
                match sheet.commit(self) {
                    Ok(()) => self.dirty = true,
                    Err(e) => {
                        sheet.error = format!("{e:#}");
                        self.context.sheet = Some(sheet);
                    }
                }
            } else if answer.is_none() {
                self.context.sheet = Some(sheet);
            }
        }
    }
}

const PAGES: [usize; 18] = [
    0x1b0dc0, 0x1b1540, 0x1b10e8, 0x1b2e08, 0, 0x1b1f08, 0x1aeb78, 0x1af1d0, 0x1b31e8, 0x1afbb0,
    0x1b07c8, 0x1b01a8, 0x1b1908, 0x1b6538, 0x1b3810, 0, 0x1b3e18, 0x1b8c00,
];
struct Control {
    id: i32,
    style: u32,
    class: u16,
    name: String,
    x: i32,
    y: i32,
    w: i32,
    h: i32,
}
struct Template {
    title: String,
    w: i32,
    h: i32,
    controls: Vec<Control>,
}
fn unit_x(x: i32) -> i32 {
    (x * 6 + 2) / 4
}
fn unit_y(y: i32) -> i32 {
    (y * 13 + 4) / 8
}
fn flag_column(
    ui: &mut Ui,
    origin: egui::Pos2,
    available: i32,
    flags: &[(String, Property)],
    edit: &mut Instance,
) -> Result<()> {
    let step = schema::flag_pitch(available, flags.len(), unit_y(10));
    let width = unit_x(schema::FLAG_WIDTH);
    for (i, (name, prop)) in flags.iter().enumerate() {
        let r = rect(origin, 0, i as i32 * step, width, step);
        let mut value = prop.read(edit)? != 0;
        // The native controls have BS_LEFTTEXT. The entire row toggles
        // the flag, including the text to the left of the check mark.
        let mut response = ui.allocate_rect(r, egui::Sense::click());
        if response.clicked() {
            value = !value;
            prop.write(edit, i32::from(value))?;
            response.mark_changed();
        }
        response.widget_info(|| {
            egui::WidgetInfo::selected(egui::WidgetType::Checkbox, ui.is_enabled(), value, name)
        });
        let check = rect(r.min, width - 13, (step - 13) / 2, 13, 13);
        let label = Rect::from_min_max(r.min, egui::pos2(check.left() - 2., r.bottom()));
        text(ui, label, name, Align2::LEFT_CENTER, Color32::BLACK);
        ui.painter().rect_filled(check, 0., Color32::WHITE);
        widgets::bevel(ui, check, true);
        if value {
            ui.painter().add(egui::Shape::line(
                vec![
                    check.min + vec2(3.5, 6.5),
                    check.min + vec2(5.5, 8.5),
                    check.min + vec2(9.5, 4.),
                ],
                (2., Color32::BLACK),
            ));
        }
        if response.has_focus() {
            ui.painter().rect_stroke(
                label,
                0.,
                (1., Color32::DARK_GRAY),
                egui::StrokeKind::Inside,
            );
        }
        response.on_hover_text(name);
    }
    Ok(())
}
impl Template {
    fn decode(data: &[u8], kind: u32) -> Result<Self> {
        // Only the pinned resource image is accepted by Controls::load.
        let at = *PAGES.get(kind as usize).context("Unknown object type")?;
        ensure!(at != 0, "Missing property template");
        Self::parse(data, at)
    }
    fn parse(data: &[u8], mut at: usize) -> Result<Self> {
        let u16at = |i: usize| -> Result<u16> {
            Ok(u16::from_le_bytes(
                data.get(i..i + 2)
                    .context("Truncated DIALOGEX")?
                    .try_into()?,
            ))
        };
        let u32at = |i: usize| -> Result<u32> {
            Ok(u32::from_le_bytes(
                data.get(i..i + 4)
                    .context("Truncated DIALOGEX")?
                    .try_into()?,
            ))
        };
        let string = |i: &mut usize| -> Result<(u16, String)> {
            let mut chars = Vec::new();
            loop {
                let c = u16at(*i)?;
                *i += 2;
                if c == 0 {
                    break;
                }
                if c == 65535 {
                    let id = u16at(*i)?;
                    *i += 2;
                    return Ok((id, String::new()));
                }
                chars.push(c);
            }
            Ok((0, String::from_utf16(&chars)?))
        };
        let extended = u32at(at)? == 0xffff0001;
        let style = u32at(at + if extended { 12 } else { 0 })?;
        let head = at + if extended { 16 } else { 8 };
        let count = u16at(head)?;
        let w = unit_x(i32::from(u16at(head + 6)?));
        let h = unit_y(i32::from(u16at(head + 8)?));
        at = head + 10;
        string(&mut at)?;
        string(&mut at)?;
        let (_, title) = string(&mut at)?;
        if style & 64 != 0 {
            at += if extended { 6 } else { 2 };
            string(&mut at)?;
        }
        let mut controls = Vec::new();
        for _ in 0..count {
            at = (at + 3) & !3;
            let style = u32at(at + if extended { 8 } else { 0 })?;
            if !extended {
                at -= 4;
            }
            let x = i32::from(u16at(at + 12)? as i16);
            let y = i32::from(u16at(at + 14)? as i16);
            let width = i32::from(u16at(at + 16)?);
            let height = i32::from(u16at(at + 18)?);
            let id = if extended {
                u32at(at + 20)? as i32
            } else {
                u16at(at + 20)? as i32
            };
            at += if extended { 24 } else { 22 };
            let (class, _) = string(&mut at)?;
            let (_, name) = string(&mut at)?;
            at += 2 + usize::from(u16at(at)?);
            controls.push(Control {
                id,
                style,
                class,
                name,
                x,
                y,
                w: width,
                h: height,
            });
        }
        Ok(Self {
            title,
            w,
            h,
            controls,
        })
    }
}
struct List {
    prop: Property,
    rows: Vec<(i32, String)>,
    width: i32,
}
#[path = "pocket.rs"]
mod pocket;
#[path = "prototype_review.rs"]
mod prototype_review;
struct Sheet {
    review: Option<prototype_review::Review>,
    edit: Instance,
    prototype: bool,
    original: Vec<u8>,
    layout: Template,
    lists: BTreeMap<i32, List>,
    numbers: BTreeMap<i32, Property>,
    summaries: BTreeMap<i32, String>,
    flags: Vec<(String, Property)>,
    items: Vec<Item>,
    preview: Option<InventoryPreview>,
    modified: bool,
    subpage: i32,
    popup: Option<popup::Popup>,

    inventory: Option<pocket::Inventory>,
    pictures: Option<Palette>,
    destroyed: bool,
    light: Option<LightSheet>,
    error: String,
    art: Option<TextureHandle>,
    armor: Option<(u32, TextureHandle)>,
}
impl Sheet {
    fn new(data: &[u8], d: &mut Document, edit: Instance, prototype: bool) -> Result<Self> {
        let obj = edit.obj;
        let kind = obj.kind;
        let layout = if data.is_empty() {
            let controls = vec![
                Control {
                    id: 1,
                    style: 0x50010001,
                    class: 128,
                    name: "OK".into(),
                    x: 120,
                    y: 4,
                    w: 48,
                    h: 14,
                },
                Control {
                    id: 2,
                    style: 0x50010000,
                    class: 128,
                    name: "Cancel".into(),
                    x: 170,
                    y: 4,
                    w: 48,
                    h: 14,
                },
                Control {
                    id: 1080,
                    style: 0,
                    class: 130,
                    name: String::new(),
                    x: 12,
                    y: 30,
                    w: 80,
                    h: 8,
                },
            ];
            Template {
                title: format!("Object {}", obj.proto),
                w: 360,
                h: 550,
                controls,
            }
        } else {
            Template::decode(data, kind)?
        };
        let mut lists = BTreeMap::new();
        for (anchor, _, width, prop, source) in schema::selectors(kind) {
            let (rows, extra) = source.rows(&mut d.assets, |offset| {
                let raw = data
                    .get(offset..)
                    .unwrap_or_default()
                    .split(|&b| b == 0)
                    .next()
                    .unwrap();
                String::from_utf8_lossy(raw).to_string()
            });
            let mut rows: Vec<_> = rows.into_iter().collect();
            rows.sort_by_cached_key(|r| r.1.to_lowercase());
            if let Some(entry) = extra {
                rows.insert(0, entry);
            }
            lists.insert(anchor, List { prop, rows, width });
        }
        let numbers = schema::numbers(kind)
            .into_iter()
            .map(|(anchor, _, p)| (anchor, p))
            .collect();
        let captions = d.assets.table("oemes/oeflags.mes").ok();
        let flags = schema::flag_ids(kind)
            .into_iter()
            .filter_map(|(id, f, bit)| {
                Some((captions?.get(&id)?.clone(), Property::Bits(f, bit, 1)))
            })
            .collect();
        let items = if !prototype && matches!(kind, 2 | 16) {
            d.map
                .as_mut()
                .context("No map")?
                .inventory(&mut d.assets, obj.x, obj.y)?
        } else {
            vec![]
        };
        Ok(Self {
            review: None,
            original: edit.bytes()?,
            summaries: schema::summaries(&edit, &mut d.assets, 0)?,
            edit,
            prototype,
            layout,
            lists,
            numbers,
            flags,
            items,
            preview: None,
            modified: false,
            subpage: 0,
            popup: None,

            inventory: None,
            pictures: None,
            destroyed: false,
            light: None,
            error: String::new(),
            art: None,
            armor: None,
        })
    }
    fn commit(&mut self, editor: &mut Editor) -> Result<()> {
        let d = &mut editor.d;
        let edit = self.edit.clone();
        if self.prototype {
            if edit.bytes()? == self.original {
                return Ok(());
            }
            ensure!(
                !d.module.eq_ignore_ascii_case("Arcanum"),
                "Campaign prototypes are read-only"
            );
            let id = edit.obj.proto;
            d.write_prototype(edit)?;
            editor.studio.prototype_changed(&mut d.assets, id)?;
            editor.status = format!("Saved module prototype #{id}");
            let p = &mut editor.palette;
            p.protos = palette::objects(&mut d.assets);
            if let Some(path) = editor.studio.alternate_names() {
                let _ = palette::alternate_names(&mut p.protos, path, &d.module);
            }
            p.appearances[p.tool()] = None;
            p.thumbs.clear();
            p.populate(d);
        } else {
            d.edit_map("Object properties", |m, a, _| {
                if let Some(preview) = self.preview.clone() {
                    preview.commit(m, a, edit, self.modified.then_some(self.items.as_slice()))
                } else if self.modified {
                    m.edit_with_inventory(a, edit, &self.items)
                } else {
                    m.update_instance(a, edit)
                }
            })?;
        }
        Ok(())
    }
    fn controls(&mut self, ui: &mut Ui, d: &mut Document) -> Result<Option<bool>> {
        let o = ui.cursor().min;
        let mut result = None;
        let k = self.edit.obj.kind;
        for c in &self.layout.controls {
            let y = if k == 7 && c.id == 1027 {
                schema::ARMOR_RESISTANCE_Y
            } else {
                c.y
            };
            let r = rect(o, unit_x(c.x), unit_y(y), unit_x(c.w), unit_y(c.h));
            if c.id == 1080 {
                flag_column(
                    ui,
                    r.min,
                    self.layout.h - unit_y(c.y),
                    &self.flags,
                    &mut self.edit,
                )?;
            }
            if c.style & 0x10000000 == 0 {
                continue;
            }
            if c.class == 128 {
                if c.style & 15 == 7 {
                    ui.painter().rect_stroke(
                        r,
                        0.,
                        (1., Color32::from_gray(155)),
                        egui::StrokeKind::Inside,
                    );
                    let mut r = r;
                    r.min.y -= 7.;
                    r.min.x += 5.;
                    r.max.y = r.min.y + 14.;
                    text(ui, r, &c.name, Align2::LEFT_CENTER, Color32::BLACK);
                } else if c.id == 1243 {
                    if button(ui, r, &c.name, true, self.destroyed).clicked() {
                        self.destroyed = !self.destroyed;
                        self.art = None;
                    }
                } else if k == 7 && (1246..=1249).contains(&c.id) {
                    let p = Property::Bits(95, 4, 3);
                    if ui
                        .put(
                            r,
                            egui::RadioButton::new(p.read(&self.edit)? == c.id - 1246, &c.name),
                        )
                        .clicked()
                    {
                        p.write(&mut self.edit, c.id - 1246)?;
                    }
                } else if c.id == 1228 {
                    let p = Property::Bits(218, 0, 1);
                    let mut active = p.read(&self.edit)? != 0;
                    if ui
                        .put(r, egui::Checkbox::new(&mut active, &c.name))
                        .changed()
                    {
                        p.write(&mut self.edit, active as i32)?;
                    }
                } else if button(
                    ui,
                    r,
                    self.summaries.get(&c.id).unwrap_or(&c.name),
                    matches!(
                        c.id,
                        1 | 2
                            | 1079
                            | 1081
                            | 1082
                            | 1183
                            | 1185
                            | 1200
                            | 1235
                            | 1254
                            | 1266
                            | 1267
                            | 1269
                            | 1270
                    ),
                    false,
                )
                .clicked()
                {
                    match c.id {
                        1 | 2 => result = Some(c.id == 1),
                        _ => self.subpage = c.id,
                    }
                }
            } else {
                if c.h > 12 {
                    widgets::wrapped_text(ui, r, &c.name);
                } else {
                    text(ui, r, &c.name, Align2::LEFT_CENTER, Color32::BLACK);
                }
                if k == 7 && c.id == 1053 {
                    let area = rect(r.left_bottom().round(), 0, unit_y(2), 54, 59);
                    let id = schema::armor_preview(&self.edit, self.edit.get(95) >> 4) as u32;
                    if self.armor.as_ref().map(|a| a.0) != Some(id) {
                        let data = crate::preview::property_image(
                            &mut d.assets,
                            &d.view,
                            id,
                            54,
                            59,
                            false,
                        );
                        self.armor = Some((
                            id,
                            ui.ctx().load_texture(
                                "armor-art",
                                pixels(54, 59, &data),
                                egui::TextureOptions::NEAREST,
                            ),
                        ));
                    }
                    show_texture(ui, &self.armor.as_ref().unwrap().1, area);
                }
                if c.id == 1002 {
                    let area = rect(r.left_bottom().round(), 0, unit_y(2), 54, 59);
                    let (field, picture) = if (5..=14).contains(&k) {
                        (93, schema::ITEM)
                    } else if self.destroyed {
                        (25, schema::DESTROYED)
                    } else {
                        (24, schema::BASE)
                    };
                    let mut id = self.edit.get(field) as u32;
                    if self.art.is_none() {
                        let data = crate::preview::property_image(
                            &mut d.assets,
                            &d.view,
                            id,
                            54,
                            59,
                            true,
                        );
                        self.art = Some(ui.ctx().load_texture(
                            "object-art",
                            pixels(54, 59, &data),
                            egui::TextureOptions::NEAREST,
                        ));
                    }
                    show_texture(ui, self.art.as_ref().unwrap(), area);
                    if ui.allocate_rect(area, egui::Sense::click()).clicked() {
                        if matches!(id, 0 | u32::MAX) {
                            id = self.edit.obj.art;
                        }
                        let mut rows = palette::property_appearances(&mut d.assets, id);
                        if rows.is_empty() {
                            rows = palette::objects(&mut d.assets)
                                .into_iter()
                                .filter(|p| p.kind == k)
                                .map(|p| (p.art, p.name))
                                .collect();
                        }
                        if !rows.is_empty() {
                            self.subpage = picture;
                            self.pictures = Some(Palette {
                                alternates: Some(rows),
                                page: Some(0),
                                ..Default::default()
                            });
                        }
                    }
                }
                if c.id == 1031 {
                    if let Some((_, f)) = schema::lock_stat(k) {
                        let bounds = rect(r.right_top(), 0, -2, 31, 16);
                        widgets::bevel(ui, bounds, true);
                        text(
                            ui,
                            bounds.shrink2(vec2(2., 0.)),
                            &self.edit.get(f).to_string(),
                            Align2::RIGHT_CENTER,
                            Color32::BLACK,
                        );
                    }
                }
                if let Some(&p) = self.numbers.get(&c.id) {
                    if let Ok(mut n) = p.read(&self.edit) {
                        let before = n;
                        map_forms::numeric_spinner(
                            ui,
                            rect(r.right_top(), 0, -2, 63, 21),
                            &mut n,
                            -32768..=32767,
                        );
                        if n != before {
                            p.write(&mut self.edit, n)?;
                        }
                    }
                }
                if let Some(list) = self.lists.get(&c.id) {
                    let before = list.prop.read(&self.edit)?;
                    let mut value = before;
                    let field = rect(
                        o,
                        unit_x(c.x + c.w),
                        unit_y(c.y - 2),
                        unit_x(list.width),
                        20,
                    );
                    let name = list
                        .rows
                        .iter()
                        .find(|r| r.0 == value)
                        .map_or_else(|| format!("[{value}]"), |r| r.1.clone());
                    ui.scope_builder(egui::UiBuilder::new().max_rect(field), |ui| {
                        egui::ComboBox::from_id_salt(("field", c.id))
                            .width(field.width())
                            .selected_text(name)
                            .show_ui(ui, |ui| {
                                egui::ScrollArea::vertical().show_rows(
                                    ui,
                                    18.,
                                    list.rows.len(),
                                    |ui, range| {
                                        for i in range {
                                            let (n, name) = &list.rows[i];
                                            ui.selectable_value(&mut value, *n, name);
                                        }
                                    },
                                );
                            });
                    });
                    if before != value {
                        if !self.prototype && matches!(list.prop, Property::Number(61 | 239)) {
                            let m = d.map.as_mut().context("No map")?;
                            self.preview = m.preview_inventory(&mut d.assets, &self.edit, value)?;
                            if let Some(p) = &self.preview {
                                self.items = p.items.clone();
                                self.modified = false;
                            }
                        }
                        list.prop.write(&mut self.edit, value)?;
                    }
                }
            }
        }
        if !self.prototype && matches!(k, 2 | 16) {
            let r = if k == 2 {
                rect(o, 173, 117, 98, 23)
            } else {
                rect(o, 465, 398, 75, 23)
            };
            if button(ui, r, "Inventory", true, false).clicked() {
                self.subpage = 1174;
            }
        }
        ui.advance_cursor_after_rect(rect(o, 0, 0, self.layout.w, self.layout.h));
        Ok(result)
    }
    fn draw(&mut self, ctx: &Ctx, editor: &mut Editor) -> Option<bool> {
        let mut open = true;
        let mut result = None;
        let available = ctx.screen_rect().size() - vec2(60., 110.);
        let sheet_size = vec2(self.layout.w as f32, self.layout.h as f32).min(available);
        egui::Window::new(&self.layout.title)
            .default_size(sheet_size + vec2(0., 30.))
            .title_bar(false)
            .frame(widgets::dialog_frame(ctx))
            .default_pos(ctx.screen_rect().center() - sheet_size * 0.5 - vec2(0., 15.))
            .collapsible(false)
            .resizable(false)
            .show(ctx, |ui| {
                let caption = if self.prototype {
                    format!(
                        "Prototype #{} · {}",
                        self.edit.obj.proto,
                        if editor.d.campaign() {
                            "Read only"
                        } else {
                            "Module defaults"
                        }
                    )
                } else {
                    self.layout.title.clone()
                };
                widgets::caption_bar(ui, &caption, sheet_size.x, &mut open);
                ui.set_min_size(sheet_size);
                ui.spacing_mut().interact_size = vec2(16., 15.);
                ui.spacing_mut().icon_width = 12.;
                ui.style_mut().override_font_id = Some(egui::FontId::proportional(11.));
                egui::ScrollArea::both()
                    .max_height((ctx.screen_rect().height() - 110.).max(200.))
                    .max_width((ctx.screen_rect().width() - 60.).max(240.))
                    .show(ui, |ui| {
                        ui.scope(|ui| match self.controls(ui, &mut editor.d) {
                            Ok(choice) => result = choice,
                            Err(e) => self.error = format!("{e:#}"),
                        });
                    });
                if !self.error.is_empty() {
                    ui.colored_label(Color32::DARK_RED, &self.error);
                }
            });
        if self.subpage == 0 && ctx.input(|i| i.key_pressed(egui::Key::Escape)) {
            open = false;
        }
        if let Some(at) = popup::offset(self.subpage, self.edit.obj.kind) {
            if self.popup.is_none() {
                match popup::Popup::new(
                    &editor.controls.data,
                    at,
                    self,
                    &mut editor.d.last_generator,
                ) {
                    Ok(p) => self.popup = Some(p),
                    Err(e) => {
                        self.error = format!("{e:#}");
                        self.subpage = 0;
                    }
                }
            }
            if let Some(mut page) = self.popup.take() {
                let answer = if self.subpage == 1079 {
                    page.script_draw(ctx, editor)
                } else {
                    page.draw(ctx, &mut editor.d, &self.flags)
                };
                match answer {
                    Some(true) => {
                        self.edit = page.edit;
                        match schema::summaries(&self.edit, &mut editor.d.assets, self.subpage) {
                            Ok(labels) => self.summaries.extend(labels),
                            Err(err) => self.error = format!("{err:#}"),
                        }
                        self.subpage = 0;
                    }
                    Some(false) => self.subpage = 0,
                    None => self.popup = Some(page),
                }
            }
        } else if self.subpage == 1174 {
            if self.inventory.is_none() {
                match pocket::Inventory::new(editor, self) {
                    Ok(inv) => self.inventory = Some(inv),
                    Err(e) => {
                        self.error = format!("{e:#}");
                        self.subpage = 0;
                    }
                }
            }
            if let Some(mut inv) = self.inventory.take() {
                match inv.draw(ctx) {
                    None => self.inventory = Some(inv),
                    Some(accept) => {
                        if accept && inv.draft.items != self.items {
                            self.items = inv.draft.items;
                            self.modified = true;
                        }
                        self.subpage = 0;
                    }
                }
            }
        } else if let Some(mut picker) = self.pictures.take() {
            let index = picker.picker(ctx, &mut editor.d);
            if index.is_some() {
                let aid = picker.appearances[picker.tool()].unwrap();
                if let Err(e) = schema::select_picture(&mut self.edit, self.subpage, aid as i32) {
                    self.error = e.to_string();
                }
                self.art = None;
            }
            if picker.page.is_some() {
                self.pictures = Some(picker);
            } else {
                self.subpage = 0;
            }
        } else if self.subpage == 1235 {
            let lamp = self.light.get_or_insert_with(|| {
                let art = self.edit.get(14) as u32;
                LightSheet::new(
                    Light {
                        art: if art == u32::MAX { 0x90000000 } else { art },
                        flags: self.edit.get(13) as u32,
                        color: self.edit.get(15) as u32,
                        ..Default::default()
                    },
                    &mut editor.d.assets,
                )
            });
            if let Some(ok) = lamp.draw(ctx, &mut editor.d) {
                if ok {
                    let l = lamp.value;
                    let mut next = self.edit.clone();
                    match [(13, l.flags), (14, l.art), (15, l.color)]
                        .into_iter()
                        .try_for_each(|(id, n)| next.set(id, n as i32))
                    {
                        Ok(()) => self.edit = next,
                        Err(e) => self.error = e.to_string(),
                    }
                }
                self.light = None;
                self.subpage = 0;
            }
        }
        if !open {
            Some(false)
        } else {
            result
        }
    }
}

#[path = "popup.rs"]
mod popup;

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_portable_property_templates() -> Result<()> {
        let ctx = Ctx::default();
        let root = PathBuf::from(std::env::var("WORLDED_GAME")?);
        let reference = PathBuf::from(std::env::var("WORLDED_REFERENCE")?);
        let mut d = Document::open(&root, "Arcanum")?;
        d.blank()?;
        let mut e = Editor::new(d, vec!["Arcanum".into()]);
        e.shot = None;
        e.setup(&ctx, Some(&reference));
        assert_eq!(e.controls.menus.len(), 5);
        let mut seen = std::collections::BTreeSet::new();
        let ids = e.d.assets.list("proto/");
        for name in ids {
            let Some(id) = name
                .rsplit('/')
                .next()
                .and_then(|v| v.get(..6))
                .and_then(|s| s.parse::<u32>().ok())
            else {
                continue;
            };
            let Ok(edit) = Instance::prototype(&mut e.d.assets, id) else {
                continue;
            };
            let kind = edit.obj.kind;
            if PAGES[kind as usize] == 0 || !seen.insert(kind) {
                continue;
            }
            let before = edit.bytes()?;
            let mut s = Sheet::new(&e.controls.data, &mut e.d, edit, true)?;
            let mut pages = vec![0, 1079, 1185, 1235];
            if matches!(kind, 2 | 16) {
                pages.push(1174);
            }
            if kind == 16 {
                pages.extend([1081, 1183, 1200, 1254, 1266, 1267, 1269, 1270]);
            }
            if kind == 5 {
                pages.extend([1081, 1082]);
            }
            if kind == 3 {
                pages.push(1081);
            }
            for page in pages {
                s.subpage = page;
                s.popup = None;
                let _ = ctx.run(
                    egui::RawInput {
                        screen_rect: Some(Rect::from_min_size(egui::Pos2::ZERO, vec2(1280., 900.))),
                        ..Default::default()
                    },
                    |ctx| {
                        s.draw(ctx, &mut e);
                    },
                );
                assert_eq!(s.error, "", "kind {kind} page {page}");
                if let Some(sub) = &s.popup {
                    assert_eq!(sub.error, "", "kind {kind} page {page}");
                    assert!(sub.edit.bytes()? == before, "kind {kind} page {page}");
                }
                assert!(s.edit.bytes()? == before, "kind {kind} page {page}");
            }
            if seen.len() == 16 {
                break;
            }
        }
        assert_eq!(seen.len(), 16);
        Ok(())
    }
}
