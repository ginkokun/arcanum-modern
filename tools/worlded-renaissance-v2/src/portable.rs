//! Native window and input for all three desktop platforms. Map operations,
//! asset decoding and viewport projection are shared with the resource UI.
use crate::{
    document::{self, Document, Move, TITLE},
    map::{self, drag::Selection, lighting::Light, Jump, Placement},
    palette::{self, Proto},
    render, Options,
};
use anyhow::{ensure, Context, Result};
use eframe::egui::{self, vec2, Color32, Context as Ctx, TextureHandle, Ui};
use std::{
    collections::BTreeMap,
    path::{Path, PathBuf},
};

const TABS: [(&str, &[usize]); 5] = [
    ("Edit", &[0, 3, 21, 16, 25]),
    ("Build", &[0, 3, 4, 5, 11, 14, 7]),
    ("Environment", &[0, 3, 1, 2, 9, 24, 12, 6]),
    ("Items", &[0, 3, 15, 10, 13, 18, 20, 23, 17, 19, 22]),
    ("Critters", &[0, 3, 8]),
];
const NAMES: [&str; 26] = [
    "Select",
    "Ground",
    "Scenery",
    "Erase",
    "Structure",
    "Door",
    "Light",
    "Damage",
    "NPC",
    "Container",
    "Weapon",
    "Window",
    "Facade",
    "Armor",
    "Arch",
    "Generic",
    "Jump",
    "Ammo",
    "Food",
    "Gold",
    "Written",
    "Script",
    "Key",
    "Scroll",
    "Trap",
    "Block",
];
type Tile = (i32, i32);
type ThumbnailKey = (Option<u32>, usize, usize, Option<u32>, usize, bool);
type Rows = Vec<(u32, String)>;

#[derive(Default)]
struct Palette {
    active: usize,
    protos: Vec<Proto>,
    categories: Rows,
    rows: Rows,
    ids: Vec<usize>,
    choices: [usize; 26],
    variants: [usize; 26],
    page: Option<usize>,
    thumbs: BTreeMap<ThumbnailKey, (TextureHandle, Option<String>)>,
    selected: usize,
    appearances: [Option<u32>; 26],
    alternates: Option<Rows>,
}
impl Palette {
    fn tool(&self) -> usize {
        self.active
    }
    fn select_tool(&mut self, tool: usize) {
        self.active = tool;
    }
    fn variant(&self) -> usize {
        self.variants[self.tool()]
    }
    fn art(&self) -> u32 {
        self.rows.get(self.variant()).map_or(0, |v| v.0)
    }
    fn activate(&mut self, d: &mut Document, tool: usize) {
        self.select_tool(tool);
        self.refresh(d);
    }
    fn refresh(&mut self, d: &mut Document) {
        let tool = self.tool();
        if self.protos.is_empty() && palette::tool_kind(tool).is_some() {
            self.protos = palette::objects(&mut d.assets);
        }
        self.categories = palette::categories(&mut d.assets, tool);
        if d.view.logical {
            if let Some(kind) = palette::tool_kind(tool) {
                let mut known: std::collections::BTreeSet<_> =
                    self.categories.iter().map(|r| r.0).collect();
                for p in self.protos.iter().filter(|p| p.kind == kind) {
                    if known.insert(p.category_id) {
                        self.categories
                            .push((p.category_id, format!("Category #{}", p.category_id)));
                    }
                }
            }
        }
        self.categories
            .sort_by_cached_key(|(_, name)| name.to_lowercase());
        if let Some(ix) = self.categories.iter().position(|(id, _)| {
            if tool == 19 {
                *id == 8001
            } else {
                id % 1000 == 0 && self.protos.iter().any(|p| p.category_id == *id)
            }
        }) {
            if self.choices[tool] == 0 {
                self.choices[tool] = ix + 1;
            }
        }
        self.choices[tool] = self.choices[tool].max(1);
        self.populate(d);
    }
    fn populate(&mut self, d: &mut Document) {
        self.page = None;
        self.alternates = None;
        self.ids.clear();
        self.rows.clear();
        let t = self.tool();
        if t == 1 {
            self.rows = d.ground.choices.clone();
            self.variants[t] = d.ground.selected;
        } else if let Some(kind) = palette::tool_kind(t) {
            let Some((id, _)) = self.categories.get(self.choices[t] - 1) else {
                return;
            };
            for (i, p) in self
                .protos
                .iter()
                .enumerate()
                .filter(|(_, p)| p.kind == kind && p.category_id == *id)
            {
                self.ids.push(i);
                self.rows.push((
                    p.preview,
                    if p.name.is_empty() {
                        p.category.clone()
                    } else {
                        p.name.clone()
                    },
                ));
            }
        } else {
            self.rows = palette::art_choices(&mut d.assets, t);
        }
        if self.variants[t] >= self.rows.len() {
            self.variants[t] = 0;
        }
    }
}
#[path = "commands.rs"]
mod commands;
#[path = "inspector.rs"]
mod inspector;
#[path = "townmap_dialog.rs"]
mod townmap_dialog;
#[path = "widgets.rs"]
mod widgets;
fn pixels(w: usize, h: usize, data: &[u32]) -> egui::ColorImage {
    egui::ColorImage {
        size: [w, h],
        pixels: data
            .iter()
            .map(|&v| Color32::from_rgb((v >> 16) as u8, (v >> 8) as u8, v as u8))
            .collect(),
    }
}
fn show_texture(ui: &Ui, tex: &TextureHandle, rect: egui::Rect) {
    ui.painter().image(
        tex.id(),
        rect,
        egui::Rect::from_min_max(egui::Pos2::ZERO, egui::pos2(1., 1.)),
        Color32::WHITE,
    );
}

#[derive(Default)]
struct Stroke {
    start: Option<Tile>,
    last: Option<Tile>,
    moving: Option<Move>,
    block: bool,
    pan: Option<Tile>,
}
#[path = "camera.rs"]
mod camera;
#[path = "light_sheet.rs"]
mod light_sheet;
#[path = "map_forms.rs"]
mod map_forms;
#[path = "script_field.rs"]
mod script_field;
#[path = "studio.rs"]
mod studio;
#[path = "terrain_tool.rs"]
mod terrain_tool;
use light_sheet::LightSheet;
enum Marker {
    Jump(document::JumpDialog),
    Script(document::ScriptData, Option<map::SectorProperties>),
    Sector(u32, map::SectorProperties, Vec<(u32, String)>),
}
enum Action {
    Load(String),
    Reload(String),
    Module(String),
    Campaign(bool),
    New,
    Sized(i32, i32, u32),
    CreateModule(String, bool),
    Quit,
    SaveAs,
    Batch(u32, String),
    SaveBeforeTownmaps,
    NameBeforeTownmaps,
    Townmaps(map::townmaps::Prompt),
    Report(String, String),
    Marker(Tile, Marker),
}
#[path = "estate.rs"]
mod estate;
struct Editor {
    studio: studio::Workspace,
    links: script_field::Links,
    d: Document,
    house: bool,
    listing: Option<estate::Form>,
    modules: Vec<String>,
    edit: Option<usize>,
    previous_title: String,
    terrain: Option<widgets::Terrain>,
    controls: commands::Controls,
    context: inspector::ContextState,
    palette: Palette,
    stroke: Stroke,
    dirty: bool,
    canvas: Option<TextureHandle>,
    pending: Option<Action>,
    exporting: Option<townmap_dialog::Export>,
    save_name: String,
    status: String,
    location: Tile,
    light: [u8; 3],
    gold: i32,
    allow_close: bool,
    shot: Option<PathBuf>,
}
pub(crate) fn modules(root: &Path) -> Result<Vec<String>> {
    let mut names = BTreeMap::new();
    for file in std::fs::read_dir(root.join("modules"))? {
        let path = file?.path();
        let name = if path.is_dir() {
            path.file_name()
        } else if path
            .extension()
            .is_some_and(|s| s.eq_ignore_ascii_case("dat"))
        {
            path.file_stem()
        } else {
            None
        };
        if let Some(name) = name.and_then(|v| v.to_str()).filter(|s| map::valid_name(s)) {
            names.insert(name.to_lowercase(), name.to_owned());
        }
    }
    Ok(names.into_values().collect())
}
pub(super) fn run(opts: Options) -> Result<()> {
    let Options {
        root,
        module,
        map,
        reference,
        ..
    } = opts;
    let modules = modules(&root)?;
    let choose_module = module.is_empty() && map.is_none();
    let module = if module.is_empty() && !choose_module {
        modules
            .iter()
            .find(|m| !m.eq_ignore_ascii_case("Arcanum"))
            .or_else(|| modules.first())
            .context("No module")?
    } else {
        &module
    };
    let mut d = Document::open(&root, module)?;
    if let Some(name) = map {
        d.load(&name)?;
    } else if !choose_module {
        d.blank()?;
    }
    let native = eframe::NativeOptions {
        // The CPU renderer has already quantized every channel to DIB values.
        dithering: false,
        viewport: egui::ViewportBuilder::default()
            .with_inner_size(if std::env::var_os("WORLDED_SCREENSHOT").is_some() {
                [1136., 861.]
            } else {
                [1240., 820.]
            })
            .with_min_inner_size([680., 480.]),
        ..Default::default()
    };
    let mut editor = Editor::new(d, modules);
    editor.house = opts.house;
    if editor.house {
        editor.d.house_view();
    }
    if choose_module {
        editor.edit = Some(40179);
    }
    eframe::run_native(
        TITLE,
        native,
        Box::new(move |cc| {
            editor.setup(&cc.egui_ctx, reference.as_deref());
            editor.start_studio(&cc.egui_ctx);
            Ok(Box::new(editor))
        }),
    )
    .map_err(|e| anyhow::anyhow!("{e}"))
}
impl Editor {
    fn new(d: Document, modules: Vec<String>) -> Self {
        let location = (d.view.x, d.view.y);
        Self {
            studio: Default::default(),
            links: Default::default(),
            d,
            modules,
            edit: None,
            previous_title: String::new(),
            house: false,
            listing: None,
            terrain: None,
            controls: Default::default(),
            context: Default::default(),
            palette: Palette::default(),
            stroke: Stroke::default(),
            dirty: true,
            canvas: None,
            pending: None,
            exporting: None,
            save_name: String::new(),
            status: String::new(),
            location,
            light: [255; 3],
            gold: 50,
            allow_close: false,
            shot: std::env::var_os("WORLDED_SCREENSHOT").map(PathBuf::from),
        }
    }
    fn clear_drag(&mut self) {
        self.stroke = Stroke::default();
        let v = &mut self.d.view;
        v.hidden = None;
        v.preview = None;
        v.placement = None;
        v.terrain_preview = None;
        self.studio.decor.clear(v);
        v.facade = None;
        self.dirty = true;
    }
    fn stroke(
        &mut self,
        pixel: Tile,
        pressed: bool,
        released: bool,
        mods: egui::Modifiers,
    ) -> Result<()> {
        let (px, py) = pixel;
        let d = &mut self.d;
        let v = &mut d.view;
        let a = &mut d.assets;
        let m = d.map.as_mut().context("No map")?;
        let tool = self.palette.tool();
        if m.patrols.placing() {
            if pressed {
                self.stroke.start = Some(v.pick(px, py));
            }
            if released {
                m.append_waypoint(a, v.pick(px, py))?;
            }
            return Ok(());
        }
        if pressed && map::building::targets_sprite(tool, v.top_down) {
            let hit = d.renderer.hit(v, px, py);
            if !map::building::click(m, a, tool, hit, mods.ctrl)? {
                self.stroke.pan = Some(pixel);
            }
            return Ok(());
        }
        let pos @ (x, y) = v.pick(px, py);
        if !(0..m.width).contains(&x) || !(0..m.height).contains(&y) {
            return Ok(());
        }
        let pal = &self.palette;
        let t = pal.tool();
        let s = &mut self.stroke;
        if pressed {
            s.start = Some(pos);
            if matches!(t, 0 | 3) {
                let roof = d.renderer.roof_at(v, m, a, px, py);
                let sprite = roof.is_none().then(|| d.renderer.hit(v, px, py)).flatten();
                let lamp = if roof.is_none() && sprite.is_none() {
                    d.renderer.light_at(v, px, py)
                } else {
                    None
                };
                m.selected = sprite;
                if t == 3 {
                    if let Some((u, w)) = roof.filter(|_| mods.ctrl) {
                        m.erase_roof(a, u, w)?;
                    } else if let Some(o) = sprite {
                        if o.kind <= 1 {
                            m.erase_structure(a, o, mods.ctrl)?;
                        } else {
                            m.delete_object(a, o.x, o.y)?;
                        }
                    } else if let Some(l) = lamp {
                        m.replace_light(a, l, None)?;
                    } else if !m.erase_facade(a, &mut d.ground, x, y)? && !v.top_down {
                        if m.has_jump(x, y) {
                            m.set_jump(x, y, None)?;
                        } else if m.has_script(a, x, y) {
                            m.set_script(a, x, y, None)?;
                        }
                    }
                    return Ok(());
                }
                let selected = if v.top_down {
                    None
                } else if let Some(o) = sprite {
                    (o.kind != 0).then_some(Selection::Object(o))
                } else if let Some(l) = lamp {
                    Some(Selection::Light(l))
                } else if m.has_jump(x, y) {
                    Some(Selection::Jump(pos))
                } else {
                    m.has_script(a, x, y).then_some(Selection::Script(pos))
                };
                if let Some(sel) = selected {
                    if let Selection::Jump((x, y)) = sel {
                        d.remembered = m.jump(x, y);
                    }
                    if let Selection::Script((x, y)) = sel {
                        d.last_script = document::ScriptData::read(m, a, x, y);
                    }
                    let mv = Move::new(sel, pixel, mods.ctrl);
                    v.hidden = (!mv.copy).then_some(sel);
                    s.moving = Some(mv);
                } else {
                    d.center(x, y);
                    return Ok(());
                }
            } else if t == 25 {
                s.block = !m.blocked(a, x, y);
            } else if t == 12 {
                v.facade = Some(map::eraser::Facade::load(a, pal.art())?);
            } else if t == 6 || palette::tool_kind(t).is_some() {
                ensure!(!v.top_down, "Select isometric view");
                ensure!(!pal.rows.is_empty(), "Choose a prototype");
                v.placement = Some(if t == 6 {
                    let [r, g, b] = self.light;
                    Placement::Light(Light {
                        art: pal.art(),
                        color: u32::from_be_bytes([0, r, g, b]),
                        flags: if mods.shift { 2 } else { 0 },
                        ..Default::default()
                    })
                } else {
                    let p = &pal.protos[pal.ids[pal.variant()]];
                    m.prototype_brush(a, p, pal.appearances[t], self.gold)?
                });
            }
        }
        let Some(start) = s.start else { return Ok(()) };
        let (u, w) = v.origin(x, y);
        if let Some(mv) = &s.moving {
            let (target, off) = mv.dest(v, px, py);
            v.preview = Some(mv.sel.at(target, off));
            if released && (mv.copy || pixel != mv.start) {
                if let Selection::Object(o) = mv.sel {
                    if let Some(other) = d.renderer.hit_except(v, px, py, Some(o.kind)) {
                        if m.transfer_at(a, o, other, (target, off), mv.copy, mods.shift)? {
                            return Ok(());
                        }
                    }
                }
                m.drag_to(a, mv.sel, target, off, mv.copy)?;
            } else if released {
                if let Selection::Script(tile) = mv.sel {
                    self.pending = Some(Action::Marker(tile, Marker::tile(d.last_script)));
                }
            }
        } else if let Some(brush) = &mut v.placement {
            brush.position(
                pos,
                if self.studio.prefs.snap {
                    (0, 0)
                } else {
                    (px - u - 40, py - w - 20)
                },
            );
            if released {
                m.commit_brush(a, *brush)?;
            }
        } else if matches!(t, 16 | 21) {
            v.preview = Some(if t == 16 {
                Selection::Jump(pos)
            } else {
                Selection::Script(pos)
            });
            if released {
                let marker = if t == 16 {
                    if let Some(j) = m.jump(x, y) {
                        d.remembered = Some(j);
                    }
                    Marker::Jump(document::JumpDialog::new(a, d.remembered)?)
                } else {
                    let current = document::ScriptData::read(m, a, x, y);
                    Marker::tile(if current.id == 0 || mods.shift {
                        d.last_script
                    } else {
                        current
                    })
                };
                self.pending = Some(Action::Marker(pos, marker));
            }
        } else if matches!(t, 4 | 12) && released {
            map::building::apply(m, a, t, pal.art(), start, pos, v.top_down)?;
        } else if s.last != Some(pos) {
            if t == 1 {
                d.ground.paint(m, a, pos, mods.ctrl)?;
            }
            if t == 25 {
                m.set_blocked(a, x, y, s.block)?;
            }
        }
        s.last = Some(pos);
        Ok(())
    }
    fn pan(&mut self, delta: Tile) {
        if let Some(m) = &self.d.map {
            document::pan(&mut self.d.view, m.width, m.height, delta);
            self.location = (self.d.view.x, self.d.view.y);
            self.dirty = true;
        }
    }
    fn viewport(&mut self, ui: &mut Ui) {
        let size = ui.available_size().max(vec2(1., 1.)).floor();
        let (area, r) = ui.allocate_exact_size(size, egui::Sense::click_and_drag());
        let available = self.listing.is_none()
            && !self.context.busy()
            && self.edit.is_none()
            && self.pending.is_none()
            && self.palette.page.is_none()
            && self.terrain.is_none()
            && self.studio.cam.jump.is_none();
        let scale = self.camera_input(ui, area, available && r.hovered());
        let size = (size / scale).ceil();
        let v = &mut self.d.view;
        if (v.width, v.height) != (size.x as usize, size.y as usize) {
            (v.width, v.height) = (size.x as usize, size.y as usize);
            self.dirty = true;
        }
        let (mouse, mods) = ui.input(|i| (i.pointer.clone(), i.modifiers));
        let px = mouse
            .interact_pos()
            .map(|p| (p - area.min) / scale)
            .map(|p| (p.x.floor() as i32, p.y.floor() as i32));
        if r.secondary_clicked() && self.d.map.as_ref().is_some_and(|m| m.patrols.placing()) {
            self.dirty = true;
            self.context.target = None;
            let d = &mut self.d;
            self.status = d
                .complete_route()
                .err()
                .map(|e| format!("{e:#}"))
                .unwrap_or_default();
        } else if available && !self.studio.review.original() && self.studio.room.draft.is_none() {
            self.context.pointer(&r, px, &mut self.d);
        }
        let v = &mut self.d.view;
        let active = available;
        let over = active
            && (r.hovered() || r.is_pointer_button_down_on())
            && mouse.interact_pos().is_some_and(|p| area.contains(p));
        let hover = px.filter(|_| over).map(|(x, y)| v.pick(x, y));
        if v.hover != hover {
            if let Some((x, y)) = hover {
                if self
                    .d
                    .map
                    .as_ref()
                    .is_some_and(|m| (0..m.width).contains(&x) && (0..m.height).contains(&y))
                {
                    self.location = (x, y);
                }
            }
            v.hover = hover;
            self.dirty = true;
        }
        if !over || self.palette.tool() != 1 {
            if v.terrain_preview.take().is_some() {
                self.dirty = true;
            }
            if !mouse.primary_down() {
                self.studio.terrain.cancel_drag();
            }
        }
        if let Some(p) = px.filter(|_| over) {
            if mouse.middle_down()
                || (mouse.primary_down()
                    && (self.stroke.pan.is_some()
                        || ui.input(|i| i.key_down(egui::Key::Space))
                            && self.stroke.start.is_none()))
            {
                if self.stroke.pan.is_none() {
                    self.studio.cam.remember(&self.d);
                }
                ui.ctx().set_cursor_icon(egui::CursorIcon::Grabbing);
                if let Some(old) = self.stroke.pan.replace(p) {
                    self.pan((p.0 - old.0, p.1 - old.1));
                }
            } else if self.studio.review.original() {
                // Comparison is read-only. Navigation is handled above.
            } else {
                if self.d.map.as_ref().is_some_and(|m| m.patrols.placing()) {
                    if mouse.primary_released() {
                        let d = &mut self.d;
                        if let Err(e) = d
                            .map
                            .as_mut()
                            .unwrap()
                            .append_waypoint(&mut d.assets, d.view.pick(p.0, p.1))
                        {
                            self.status = format!("{e:#}");
                        }
                        self.dirty = true;
                    }
                } else if ui.input(|i| !i.modifiers.alt && i.key_down(egui::Key::I))
                    && !ui.ctx().wants_keyboard_input()
                {
                    if mouse.primary_pressed() {
                        if let Err(e) = self.sample_at(p) {
                            self.status = format!("{e:#}");
                        }
                    }
                } else if matches!(self.palette.tool(), 5 | 11 | 14) {
                    if let Err(e) = self.opening_input(p, mouse.primary_pressed()) {
                        self.status = format!("{e:#}");
                    }
                } else if self.palette.tool() == 4 {
                    if let Err(e) = self.room_input(p, &mouse, mods) {
                        self.status = e.to_string();
                    }
                } else if self.palette.tool() == 1 {
                    if let Err(e) = self.terrain_input(&mouse, mods) {
                        self.status = format!("{e:#}");
                        self.studio.terrain.reset();
                        self.end_stroke(true);
                    }
                } else {
                    self.studio_stroke(p, &mouse, mods);
                }
            }
        }
        if !over
            && self
                .studio
                .room
                .leave(&mut self.d.view, active && mouse.primary_down())
        {
            self.dirty = true;
        }
        if !over && self.studio.decor.clear(&mut self.d.view) {
            self.dirty = true;
        }
        if !over && self.d.view.placement.take().is_some() {
            self.dirty = true;
        }
        if !active || (!mouse.middle_down() && !mouse.primary_down()) {
            self.stroke.pan = None;
        }
        if !mouse.primary_down() || !active {
            self.cancel_selection_drag();
        }
        if self.studio.gesture && (!mouse.primary_down() || !active) {
            self.end_stroke(!over);
        }
        if self.stroke.start.is_some() && (!mouse.primary_down() || !active) {
            self.clear_drag();
        }
        if self.dirty {
            let d = &mut self.d;
            if d.map.is_some() {
                let image = if let Some(draft) = &mut self.studio.room.draft {
                    pixels(
                        d.view.width,
                        d.view.height,
                        d.renderer.draw(draft, &mut d.assets, &d.view),
                    )
                } else {
                    self.studio
                        .review
                        .draw(d, self.studio.host.as_mut().and_then(|h| h.offer.as_mut()))
                };
                update_texture(ui, &mut self.canvas, "map", image);
                ui.ctx().request_repaint();
            }
            self.dirty = false;
        }
        if let Some(canvas) = &self.canvas {
            show_texture(ui, canvas, area);
        }
        if !self.studio.review.original() {
            self.selection_overlay(ui, area, scale);
        }
        self.context_menu(&r);
    }

    fn has_edits(&self) -> bool {
        self.d.map.as_ref().is_some_and(map::Map::has_edits) || self.studio.has_edits()
    }
    fn request(&mut self, ctx: &Ctx, action: Action) {
        if self.d.campaign() && matches!(action, Action::New | Action::Sized(..)) {
            return;
        }
        if matches!(action, Action::SaveAs) {
            if self.d.campaign() {
                self.save();
                return;
            }
            self.controls.init_name = true;
        }
        if matches!(action, Action::Load(_)) && !self.d.untitled {
            if let Err(e) = self.perform(ctx, action) {
                self.status = format!("{e:#}");
            }
            return;
        }
        if self.has_edits() || matches!(action, Action::SaveAs) {
            self.pending = Some(action);
        } else if let Err(e) = self.perform(ctx, action) {
            self.status = format!("{e:#}");
        }
    }
    fn finish_module(&mut self) -> Result<()> {
        use rfd::{MessageButtons, MessageDialog, MessageDialogResult, MessageLevel};
        let d = &mut self.d;
        let Some(target) = d.archive_target()? else {
            return Ok(());
        };
        let prompt = || {
            MessageDialog::new()
                .set_title(TITLE)
                .set_level(MessageLevel::Warning)
        };
        if map::registry::start_map(&mut d.assets)?.is_none() {
            prompt()
                .set_description(
                    "No start map. The module files remain on disk without a new archive.",
                )
                .show();
            return Ok(());
        }
        let replace = target.try_exists()?;
        if replace
            && prompt()
                .set_description(format!("Replace {}?", target.display()))
                .set_buttons(MessageButtons::OkCancel)
                .show()
                != MessageDialogResult::Ok
        {
            return Ok(());
        }
        let size = crate::assets::Assets::pack_module(&d.root, &d.module, replace)?;
        d.pending_pack = false;
        MessageDialog::new()
            .set_title(TITLE)
            .set_description(format!("{} ({size} bytes)", target.display()))
            .show();
        Ok(())
    }
    fn perform(&mut self, ctx: &Ctx, action: Action) -> Result<()> {
        if matches!(
            action,
            Action::Quit | Action::Module(_) | Action::Campaign(_) | Action::CreateModule(..)
        ) {
            self.finish_module()?;
        }
        self.clear_drag();
        if matches!(
            &action,
            Action::New
                | Action::Load(_)
                | Action::Reload(_)
                | Action::Module(_)
                | Action::Campaign(_)
                | Action::Sized(..)
        ) {
            self.context = Default::default();
            self.terrain = None;
        }
        match action {
            Action::Module(_) | Action::Campaign(_) => {
                let house = matches!(action, Action::Campaign(true));
                self.d = match action {
                    Action::Module(name) if !name.eq_ignore_ascii_case("Arcanum") => {
                        let mut next = Document::open(&self.d.root, &name)?;
                        next.blank()?;
                        next
                    }
                    _ => Document::open_campaign(&self.d.root, house)?,
                };
                self.house = house;
                self.links = Default::default();
                self.studio.clear_module();
                self.d.view.logical = true;
                self.d.view.blockers = false;
                self.d.view.sectors = false;
                self.controls.reset_document();
                self.light = [255; 3];
                self.gold = 50;
                self.listing = None;
                self.palette = Palette::default();
                self.dirty = true;
                self.canvas = None;
            }
            Action::Reload(name) => self.reload_map(&name)?,
            Action::Load(name) => self.switch_map(&name)?,
            Action::New => self.edit = Some(40003),
            Action::Sized(w, h, terrain) => {
                self.studio.room.reset(&mut self.d.view);
                self.studio.review = Default::default();
                let info = map::MapInfo {
                    id: 0,
                    name: "untitled".into(),
                    x: w * 32,
                    y: h * 32,
                };
                self.d
                    .select(map::Map::new(info, w * 64, h * 64, terrain)?, true);
            }
            Action::CreateModule(name, multi) => {
                ensure!(
                    map::valid_name(&name)
                        && !self.modules.iter().any(|n| n.eq_ignore_ascii_case(&name)),
                    "Invalid module name"
                );
                let path = self.d.root.join("modules").join(&name);
                crate::assets::Assets::open(&self.d.root, "")?
                    .create_module(&path, multi.then_some("Boo!"))?;
                self.modules = modules(&self.d.root)?;
                return self.perform(ctx, Action::Module(name));
            }
            Action::Quit => {
                self.studio.end_session();
                self.allow_close = true;
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            }
            Action::Batch(id, _) => return self.batch(id),
            Action::Report(..)
            | Action::SaveBeforeTownmaps
            | Action::NameBeforeTownmaps
            | Action::Townmaps(_) => return Ok(()),
            Action::SaveAs => {
                let previous = self.d.map.as_ref().context("No map")?.info.name.clone();
                self.d.save(Some(&self.save_name))?;
                self.studio.review = Default::default();
                self.studio.forget_draft(&previous);
                self.save_name.clear();
            }
            Action::Marker((x, y), marker) => match marker {
                Marker::Jump(jump) => {
                    let dest = jump.destination()?;
                    self.d
                        .edit_map("Jump point", |m, _, _| m.set_jump(x, y, Some(dest)))?;
                    self.d.remembered = Some(dest);
                    self.dirty = true;
                }
                Marker::Script(s, None) => {
                    self.d
                        .edit_map("Tile script", |m, a, _| s.apply(m, a, x, y))?;
                    self.dirty = true;
                    self.d.last_script = s.remember();
                }
                Marker::Script(s, Some(mut props)) => {
                    props.script = s.id;
                    props.flags = s.flags;
                    props.counters = s.counters;
                    self.d.edit_map("Sector script", |m, a, _| {
                        m.set_sector_properties(a, x, y, props)
                    })?;
                    self.dirty = true;
                }
                Marker::Sector(id, p, _) => self.apply_sector(id, p, (x, y))?,
            },
        }
        self.location = (self.d.view.x, self.d.view.y);
        self.status.clear();
        Ok(())
    }
    fn dialog(&mut self, ctx: &Ctx) {
        if matches!(
            self.pending,
            Some(Action::SaveAs | Action::NameBeforeTownmaps)
        ) {
            self.file_dialog(ctx, 40006);
            return;
        }
        let Some(mut action) = self.pending.take() else {
            return;
        };
        if matches!(action, Action::SaveBeforeTownmaps | Action::Townmaps(_)) {
            if let Err(e) = self.townmap_prompt(ctx, action) {
                self.status = format!("{e:#}");
            }
            return;
        }
        if let Action::Report(title, text) = &action {
            let mut open = true;
            let mut ok = false;
            let width = if text.contains('\n') { 224. } else { 154. };
            let height = 74. + (text.lines().count() as f32) * 15.;
            egui::Window::new(title.as_str())
                .id(egui::Id::new(("tool_result", text.lines().count())))
                .frame(widgets::dialog_frame(ctx))
                .default_pos(ctx.screen_rect().center() - vec2(width, height + 27.) * 0.5)
                .default_size(vec2(width, height + 27.))
                .title_bar(false)
                .resizable(false)
                .show(ctx, |ui| {
                    widgets::caption_bar(ui, title, width, &mut open);
                    let o = ui.cursor().min;
                    ui.set_min_size(vec2(width, height));
                    widgets::wrapped_text(
                        ui,
                        widgets::rect(o, 11, 16, width as i32 - 22, height as i32 - 51),
                        text,
                    );
                    ok = widgets::button(
                        ui,
                        widgets::rect(o, (width as i32 - 75) / 2, height as i32 - 33, 75, 23),
                        "OK",
                        true,
                        false,
                    )
                    .clicked();
                });
            if open
                && !ok
                && !ctx
                    .input(|i| i.key_pressed(egui::Key::Escape) || i.key_pressed(egui::Key::Enter))
            {
                self.pending = Some(action);
            }
            return;
        }
        if let Action::Marker(pos, mut marker) = action {
            match self.map_form(ctx, &mut marker) {
                Some(true) => {
                    if let Err(e) = self.perform(ctx, Action::Marker(pos, marker)) {
                        self.status = format!("{e:#}");
                    }
                }
                Some(false) => {}
                None => self.pending = Some(Action::Marker(pos, marker)),
            }
            return;
        }
        let mut cancel = false;
        let mut ok = false;
        egui::Modal::new("confirm".into()).show(ctx, |ui| {
            let accept = match &mut action {
                Action::Reload(name) => {
                    ui.heading(format!("Reload {name}?"));
                    ui.label("Discard changes in this tab and reopen the saved map.");
                    "Reload"
                }
                Action::CreateModule(name, _) => {
                    ui.heading(format!("Create module {name}?"));
                    "Create"
                }
                Action::Batch(id, name) => {
                    ui.heading(name.as_str());
                    if matches!(*id, 40182 | 40191 | 40192 | 40194 | 40202) {
                        ui.label("This operation writes files for the entire module.");
                    }
                    if *id == 40156 {
                        ui.label("Save map as");
                        ui.text_edit_singleline(&mut self.save_name);
                    }
                    "Continue"
                }
                Action::SaveAs => {
                    ui.heading("Save map as");
                    ui.text_edit_singleline(&mut self.save_name);
                    "Save"
                }
                _ => {
                    ui.heading("Discard unsaved changes?");
                    "Discard"
                }
            };
            ui.horizontal(|ui| {
                cancel = ui.button("Cancel").clicked();
                ok = ui.button(accept).clicked();
            });
        });
        if ok {
            if let Err(e) = self.perform(ctx, action) {
                self.status = format!("{e:#}");
            }
        } else if !cancel && !ctx.input(|i| i.key_pressed(egui::Key::Escape)) {
            self.pending = Some(action);
        }
    }
    fn save(&mut self) {
        if self.house {
            if let Err(e) = self.open_listing() {
                self.status = format!("{e:#}");
            }
        } else if self.d.campaign() {
            self.review_campaign();
        } else if self.d.untitled {
            self.controls.init_name = true;
            self.pending = Some(Action::SaveAs);
        } else if let Err(e) = self.d.save(None) {
            self.status = format!("{e:#}");
        } else if let Some(m) = &self.d.map {
            self.studio.review = Default::default();
            self.studio.forget_draft(&m.info.name);
        }
    }
    fn draw(&mut self, ctx: &Ctx) {
        if self.poll_townmaps(ctx) {
            return;
        }
        if ctx.input(|i| i.viewport().close_requested())
            && !self.allow_close
            && (self.has_edits() || self.d.pending_pack)
        {
            ctx.send_viewport_cmd(egui::ViewportCommand::CancelClose);
            self.request(ctx, Action::Quit);
        }
        self.poll_links(ctx);
        self.workspace(ctx);
        self.dialog(ctx);
        self.draw_listing(ctx);
        if let Some(job) = &mut self.exporting {
            job.background = ctx.graphics(|g| {
                g.get(egui::LayerId::background())
                    .cloned()
                    .unwrap_or_default()
            });
        }
    }
}
fn update_texture(ui: &Ui, tex: &mut Option<TextureHandle>, name: &str, image: egui::ColorImage) {
    if let Some(existing) = tex {
        existing.set(image, egui::TextureOptions::NEAREST);
    } else {
        *tex = Some(
            ui.ctx()
                .load_texture(name, image, egui::TextureOptions::NEAREST),
        );
    }
}
impl eframe::App for Editor {
    fn on_exit(&mut self, _: Option<&eframe::glow::Context>) {
        self.studio.end_session();
        self.studio.persist();
    }
    fn update(&mut self, ctx: &Ctx, _frame: &mut eframe::Frame) {
        self.draw(ctx);
        if let Some(path) = &self.shot {
            if let Some(image) = ctx.input(|i| {
                i.events.iter().find_map(|e| {
                    if let egui::Event::Screenshot { image, .. } = e {
                        Some(image.clone())
                    } else {
                        None
                    }
                })
            }) {
                let bytes: Vec<_> = image.pixels.iter().flat_map(|p| p.to_array()).collect();
                image::save_buffer(
                    path,
                    &bytes,
                    image.width() as u32,
                    image.height() as u32,
                    image::ColorType::Rgba8,
                )
                .expect("Cannot save screenshot");
                self.shot = None;
                self.allow_close = true;
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            } else if ctx.cumulative_pass_nr() >= 3 {
                ctx.send_viewport_cmd(egui::ViewportCommand::Screenshot(Default::default()));
            } else {
                ctx.request_repaint();
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use egui::{Event, PointerButton, Pos2, RawInput};
    fn frame(e: &mut Editor, ctx: &Ctx, events: Vec<Event>) {
        let _ = ctx.run(
            RawInput {
                screen_rect: Some(egui::Rect::from_min_size(Pos2::ZERO, vec2(900., 800.))),
                events,
                ..Default::default()
            },
            |ctx| e.draw(ctx),
        );
    }
    fn click(e: &mut Editor, ctx: &Ctx, x: f32, y: f32) {
        let pos = egui::pos2(x, y);
        frame(e, ctx, vec![Event::PointerMoved(pos)]);
        for pressed in [true, false] {
            frame(
                e,
                ctx,
                vec![Event::PointerButton {
                    pos,
                    button: PointerButton::Primary,
                    pressed,
                    modifiers: Default::default(),
                }],
            );
        }
    }
    #[test]
    fn revert_only_reloads_the_requested_tab_and_home_respects_modals() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let mut d = Document::open(temp.path(), "Fixture")?;
        for name in ["Home", "Annex"] {
            d.blank()?;
            d.save(Some(name))?;
        }
        let mut e = Editor::new(d, vec!["Fixture".into()]);
        let ctx = Ctx::default();
        for name in ["Annex", "Home"] {
            e.switch_map(name)?;
            e.d.edit_map("Start", |m, _, _| m.set_start(10, 12))?;
        }
        e.execute(&ctx, 40007, String::new());
        assert!(matches!(e.pending, Some(Action::Reload(_))));
        let old = (e.d.view.x, e.d.view.y);
        press(&mut e, &ctx, egui::Key::Home);
        assert_eq!((e.d.view.x, e.d.view.y), old);
        press(&mut e, &ctx, egui::Key::Escape);
        assert!(e.d.map.as_ref().unwrap().has_edits());
        e.execute(&ctx, 40007, String::new());
        let reload = e.pending.take().unwrap();
        e.perform(&ctx, reload)?;
        assert!(!e.d.map.as_ref().unwrap().has_edits());
        assert!(e.studio.has_edits());
        press(&mut e, &ctx, egui::Key::Home);
        assert_eq!((e.d.view.x, e.d.view.y), (64, 64));
        e.switch_map("Annex")?;
        assert!(e.d.map.as_ref().unwrap().has_edits());
        e.d.undo()?;
        assert!(!e.d.map.as_ref().unwrap().has_edits());
        for (id, speed) in [(40046, 200.), (40047, 400.), (40048, 650.), (40049, 1300.)] {
            e.execute(&ctx, id, String::new());
            assert_eq!(e.studio.prefs.speed, speed);
        }
        Ok(())
    }
    #[test]
    fn studio_pans_during_key_holds_and_stops_on_release_or_dialog() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let mut d = Document::open(temp.path(), "")?;
        d.blank()?;
        let mut e = Editor::new(d, vec![]);
        let ctx = Ctx::default();
        for _ in 0..3 {
            frame(&mut e, &ctx, vec![]);
        }
        let key = |key, pressed| Event::Key {
            key,
            physical_key: Some(key),
            pressed,
            repeat: false,
            modifiers: Default::default(),
        };
        let camera = |e: &Editor| (e.d.view.x, e.d.view.y, e.d.view.shift);
        for k in [egui::Key::W, egui::Key::Num8, egui::Key::Num3] {
            let original = camera(&e);
            frame(&mut e, &ctx, vec![key(k, true)]);
            let first = camera(&e);
            for _ in 0..4 {
                frame(&mut e, &ctx, vec![]);
            }
            assert_ne!(original, first);
            assert_ne!(first, camera(&e));
            frame(&mut e, &ctx, vec![key(k, false)]);
            let end = camera(&e);
            frame(&mut e, &ctx, vec![]);
            assert_eq!(end, camera(&e));
            e.studio.cam.jump = Some((1, 1));
            frame(&mut e, &ctx, vec![key(k, true)]);
            frame(&mut e, &ctx, vec![key(k, false)]);
            assert_eq!(end, camera(&e));
            e.studio.cam.jump = None;
        }
        Ok(())
    }
    #[test]
    fn script_flags_counters_and_mode_change_are_transactional() -> Result<()> {
        use document::ScriptData;
        let ctx = Ctx::default();
        let temp = tempfile::tempdir()?;
        std::fs::create_dir_all(temp.path().join("data/terrain"))?;
        std::fs::write(temp.path().join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        let mut d = Document::open(temp.path(), "Fixture")?;
        d.blank()?;
        let mut e = Editor::new(d, vec!["Fixture".into()]);
        e.setup(&ctx, None);
        let script = ScriptData {
            id: 70,
            flags: 0x80000001,
            counters: [1, 2, 3, 255],
        };
        e.pending = Some(Action::Marker((9, 10), Marker::tile(script)));
        for _ in 0..3 {
            frame(&mut e, &ctx, vec![]);
        }
        press(&mut e, &ctx, egui::Key::Escape);
        assert!(e.pending.is_none());
        assert!(!e.d.map.as_mut().unwrap().has_script(&mut e.d.assets, 9, 10));
        e.perform(&ctx, Action::Marker((9, 10), Marker::tile(script)))?;
        e.request(&ctx, Action::Campaign(true));
        assert!(matches!(e.pending, Some(Action::Campaign(true))));
        e.pending = None;
        let d = &mut e.d;
        let m = d.map.as_mut().unwrap();
        assert_eq!(ScriptData::read(m, &mut d.assets, 9, 10), script);
        ScriptData::default().apply(m, &mut d.assets, 9, 10)?;
        assert!(!m.has_script(&mut d.assets, 9, 10));
        Ok(())
    }
    #[test]
    fn jump_point_dialog_uses_the_registry_and_remembers_the_last_destination() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let rules = temp.path().join("modules/Fixture/rules");
        std::fs::create_dir_all(&rules)?;
        std::fs::write(
            rules.join("maplist.mes"),
            b"{5000}{ShopMap,31,29}{5001}{start,2048,2048}{5002}{Atelier,512,512}{5004}{Gap,10,10}",
        )?;
        let mut d = Document::open(temp.path(), "Fixture")?;
        assert!(d.maps.is_empty());
        d.blank()?;
        let mut e = Editor::new(d, vec!["Fixture".into()]);
        let ctx = Ctx::default();
        e.setup(&ctx, None);
        e.palette.activate(&mut e.d, 16);
        let place = |e: &mut Editor, y: i32| -> Result<()> {
            let (x0, y0) = e.d.view.origin(e.d.view.x, y);
            let at = (x0 + 40, y0 + 20);
            e.stroke(at, true, false, Default::default())?;
            assert!(e.pending.is_none());
            e.stroke(at, false, true, Default::default())?;
            e.clear_drag();
            for _ in 0..3 {
                frame(e, &ctx, vec![]);
            }
            Ok(())
        };
        e.d.center(512, 512);
        place(&mut e, 512)?;
        let Some(Action::Marker(_, Marker::Jump(j))) = &mut e.pending else {
            panic!("missing jump dialog")
        };
        assert_eq!(
            j.choices,
            vec![
                (u32::MAX, "<this map>".into()),
                (3, "Atelier".into()),
                (1, "ShopMap".into()),
                (2, "start".into())
            ]
        );
        assert_eq!(
            j.destination()?,
            Jump {
                map: -1,
                x: 0,
                y: 0,
                flags: 0
            }
        );
        j.dest.map = 1;
        j.x = "107".into();
        j.y = "72".into();
        let wanted = j.destination()?;
        click(&mut e, &ctx, 463., 493.);
        assert_eq!(e.d.remembered, Some(wanted));
        assert_eq!(e.d.map.as_ref().unwrap().jump(512, 512), Some(wanted));
        place(&mut e, 513)?;
        let Some(Action::Marker(_, Marker::Jump(j))) = &mut e.pending else {
            panic!("missing repeated jump")
        };
        assert_eq!(j.destination()?, wanted);
        j.y.clear();
        assert_eq!(j.destination()?.y, 0);
        click(&mut e, &ctx, 548., 493.);
        assert!(e.pending.is_none());
        assert_eq!(e.d.remembered, Some(wanted));
        assert!(!e.d.map.as_ref().unwrap().has_jump(512, 513));
        assert_eq!(e.d.map.as_ref().unwrap().jump(512, 512), Some(wanted));
        e.palette.activate(&mut e.d, 0);
        let (u, v) = e.d.view.origin(512, 512);
        let ctrl = egui::Modifiers {
            ctrl: true,
            ..Default::default()
        };
        e.stroke((u + 40, v + 20), true, false, ctrl)?;
        e.stroke((u + 40, v + 100), false, true, ctrl)?;
        e.clear_drag();
        assert_eq!(e.d.map.as_ref().unwrap().jump(512, 512), None);
        assert_eq!(e.d.map.as_ref().unwrap().jump(514, 514), Some(wanted));
        e.palette.activate(&mut e.d, 16);
        e.d.center(514, 514);
        place(&mut e, 514)?;
        click(&mut e, &ctx, 548., 493.);
        assert_eq!(e.d.map.as_ref().unwrap().jump(514, 514), Some(wanted));
        Ok(())
    }

    #[test]
    fn picking_a_script_sets_the_brush_and_cancel_preserves_the_map() -> Result<()> {
        use document::ScriptData;
        let temp = tempfile::tempdir()?;
        std::fs::create_dir_all(temp.path().join("data/terrain"))?;
        std::fs::write(temp.path().join("data/terrain/terrain.mes"), b"{0}{grass}")?;
        let mut d = Document::open(temp.path(), "Fixture")?;
        d.blank()?;
        let copied = ScriptData {
            id: 894,
            flags: 0x80000006,
            counters: [255, 1, 2, 3],
        };
        copied.apply(d.map.as_mut().unwrap(), &mut d.assets, 9, 10)?;
        ScriptData::initial().apply(d.map.as_mut().unwrap(), &mut d.assets, 9, 11)?;
        let mut e = Editor::new(d, vec!["Fixture".into()]);
        let ctx = Ctx::default();
        e.setup(&ctx, None);
        e.d.center(9, 10);
        for (tool, y) in [(0, 10), (21, 11)] {
            e.palette.activate(&mut e.d, tool);
            let (x0, y0) = e.d.view.origin(9, y);
            let at = (x0 + 40, y0 + 20);
            e.stroke(at, true, false, Default::default())?;
            assert!(e.pending.is_none());
            e.stroke(at, false, true, egui::Modifiers::SHIFT)?;
            if tool == 0 {
                assert!(
                    matches!(e.pending.take(),Some(Action::Marker((9,10),Marker::Script(data,None))) if data==copied)
                );
            }
            e.clear_drag();
            assert_eq!(e.d.last_script, copied);
        }
        let Some(Action::Marker(_, Marker::Script(ref mut dialog, _))) = e.pending else {
            panic!("missing dialog")
        };
        assert_eq!(*dialog, copied);
        press(&mut e, &ctx, egui::Key::Escape);
        assert!(e.pending.is_none());
        let m = e.d.map.as_mut().unwrap();
        assert_eq!(ScriptData::read(m, &mut e.d.assets, 9, 10), copied);
        assert_eq!(
            ScriptData::read(m, &mut e.d.assets, 9, 11),
            ScriptData::initial()
        );
        e.palette.activate(&mut e.d, 0);
        let (x, y) = e.d.view.origin(9, 10);
        let start = (x + 40, y + 20);
        let dest = (x + 40, y + 100);
        let mut stroke = |pressed: bool, at: Tile| {
            let _ = ctx.run(
                RawInput {
                    events: vec![Event::PointerButton {
                        pos: egui::pos2(at.0 as f32, at.1 as f32),
                        button: egui::PointerButton::Primary,
                        pressed,
                        modifiers: Default::default(),
                    }],
                    ..Default::default()
                },
                |ctx| {
                    let mouse = ctx.input(|i| i.pointer.clone());
                    e.studio_stroke(at, &mouse, Default::default());
                },
            );
        };
        stroke(true, start);
        stroke(false, dest);
        assert!(e.pending.is_none());
        let m = e.d.map.as_mut().unwrap();
        assert_eq!(ScriptData::read(m, &mut e.d.assets, 11, 12), copied);
        assert!(!m.has_script(&mut e.d.assets, 9, 10));
        e.d.undo()?;
        assert_eq!(
            ScriptData::read(e.d.map.as_mut().unwrap(), &mut e.d.assets, 9, 10),
            copied
        );
        Ok(())
    }

    fn press(e: &mut Editor, ctx: &Ctx, key: egui::Key) {
        let event = |pressed| Event::Key {
            key,
            physical_key: Some(key),
            pressed,
            repeat: false,
            modifiers: Default::default(),
        };
        frame(e, ctx, vec![event(true)]);
        frame(e, ctx, vec![event(false)]);
    }

    #[test]
    fn townmap_confirmations_preserve_the_open_map_on_cancel() -> Result<()> {
        use egui::Key::*;
        use map::townmaps::Prompt::*;
        let ctx = Ctx::default();
        let mut d = Document::open(Path::new("nonexistent-worlded-fixture"), "Fixture")?;
        d.blank()?;
        let mut e = Editor::new(d, Vec::new());
        e.shot = None;
        e.setup(&ctx, None);
        e.controls.data = vec![0; 0x179150];
        e.pending = Some(Action::SaveBeforeTownmaps);
        for _ in 0..3 {
            frame(&mut e, &ctx, vec![]);
        }
        press(&mut e, &ctx, N);
        assert!(matches!(e.pending, Some(Action::Townmaps(Start))));
        press(&mut e, &ctx, Y);
        assert!(matches!(e.pending, Some(Action::Townmaps(Overwrite))));
        press(&mut e, &ctx, Y);
        assert!(matches!(e.pending, Some(Action::Townmaps(Replace))));
        press(&mut e, &ctx, N);
        assert!(e.pending.is_none());
        e.pending = Some(Action::SaveBeforeTownmaps);
        press(&mut e, &ctx, Y);
        assert!(matches!(e.pending, Some(Action::NameBeforeTownmaps)));
        press(&mut e, &ctx, Escape);
        assert!(e.pending.is_none());
        assert!(e.d.untitled && e.d.map.is_some() && !e.d.pending_pack);
        Ok(())
    }

    #[test]
    fn studio_picker_filters_projects_and_handles_navigation_without_panning() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let mut d = Document::open(temp.path(), "")?;
        d.blank()?;
        let mut e = Editor::new(
            d,
            vec![
                "West".into(),
                "Arcanum".into(),
                "East".into(),
                "West Two".into(),
            ],
        );
        let ctx = Ctx::default();
        e.setup(&ctx, None);
        e.edit = Some(40179);
        let original = (e.d.view.x, e.d.view.y);
        for _ in 0..3 {
            frame(&mut e, &ctx, vec![]);
        }
        assert_eq!(e.controls.name, "East");
        frame(&mut e, &ctx, vec![Event::Text("wes".into())]);
        assert_eq!(e.controls.name, "West");
        press(&mut e, &ctx, egui::Key::ArrowDown);
        assert_eq!(e.controls.name, "West Two");
        assert_eq!(original, (e.d.view.x, e.d.view.y));
        assert_eq!(e.edit, Some(40179));
        Ok(())
    }

    #[test]
    fn cancel_gold_and_light_keeps_previous_values() -> Result<()> {
        let ctx = Ctx::default();
        let mut d = Document::open(Path::new("nonexistent-worlded-fixture"), "Fixture")?;
        d.blank()?;
        let mut e = Editor::new(d, vec!["Fixture".into()]);
        e.setup(&ctx, None);
        e.controls.pending_gold = e.gold;
        e.edit = Some(19);
        for _ in 0..3 {
            frame(&mut e, &ctx, vec![]);
        }
        e.controls.pending_gold = 60;
        press(&mut e, &ctx, egui::Key::Escape);
        assert!(e.edit.is_none());
        assert_eq!(e.gold, 50);

        let original = Light {
            flags: 0x10000,
            offset_x: 5,
            ..Default::default()
        };
        e.context.show_light(original, &mut e.d.assets);
        for _ in 0..3 {
            frame(&mut e, &ctx, vec![]);
        }
        click(&mut e, &ctx, 506., 324.);
        click(&mut e, &ctx, 484., 412.);
        assert_eq!(
            e.context.edited_light(),
            Some(Light {
                flags: 0x1000a,
                ..original
            })
        );
        click(&mut e, &ctx, 565., 524.);
        assert!(!e.context.busy());
        assert!(!e.has_edits());
        Ok(())
    }
    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_native_editor_controls() -> Result<()> {
        let ctx = Ctx::default();
        let root = PathBuf::from(std::env::var("WORLDED_GAME")?);
        let reference = PathBuf::from(std::env::var("WORLDED_REFERENCE")?);
        let module = std::env::var("WORLDED_MODULE").unwrap_or_else(|_| "Arcanum".into());
        let mut d = Document::open(&root, &module)?;
        d.blank()?;
        let mut e = Editor::new(d, vec![module]);
        e.shot = None;
        e.setup(&ctx, Some(&reference));
        e.controls.check_reference_commands();
        let exe = std::fs::read(&reference)?;
        for (tab, (_, tools)) in TABS.iter().enumerate() {
            let base = 0x1762d0 + 56 * tab;
            let mut found = Vec::new();
            for bytes in exe[base..base + 48].chunks_exact(4) {
                if let Ok(id) = usize::try_from(i32::from_le_bytes(bytes.try_into()?)) {
                    if !found.contains(&id) {
                        found.push(id);
                    }
                }
            }
            assert_eq!(found, *tools);
        }
        for (tool, label) in NAMES.iter().enumerate() {
            if let Some(kind) = palette::tool_kind(tool) {
                let offset = 0x176e70 + 4 * kind as usize;
                let start =
                    u32::from_le_bytes(exe[offset..offset + 4].try_into()?) as usize - 0x400000;
                let expected = std::ffi::CStr::from_bytes_until_nul(&exe[start..])?.to_str()?;
                assert_eq!(*label, expected, "prototype title for tool {tool}");
            }
        }
        e.palette.activate(&mut e.d, 9);
        assert_eq!(e.palette.ids.len(), 23);
        e.palette.selected = 20;
        e.palette.page = Some(20);
        frame(&mut e, &ctx, vec![]);
        press(&mut e, &ctx, egui::Key::Enter);
        assert_eq!(e.palette.variant(), 20);
        assert_eq!(e.palette.page, None);
        e.prototype()?;
        frame(&mut e, &ctx, vec![]);
        assert!(e.context.busy());
        assert!(!e.d.map.as_ref().unwrap().has_edits());
        Ok(())
    }
}
