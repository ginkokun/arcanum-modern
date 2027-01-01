//! Workspace commands and optional menu resources from the verified editor image.
use super::*;
use crate::map::batch;
use sha2::{Digest, Sha256};
use std::io::Write;
use std::process::Command;

pub(super) struct Entry {
    id: u32,
    title: String,
    pub(super) children: Vec<Entry>,
}
fn read_menu(data: &mut &[u8]) -> Result<Vec<Entry>> {
    fn word(data: &mut &[u8]) -> Result<u16> {
        let (b, rest) = data.split_at_checked(2).context("Truncated menu")?;
        *data = rest;
        Ok(u16::from_le_bytes([b[0], b[1]]))
    }
    let mut items = Vec::new();
    loop {
        let flags = word(data)?;
        let nested = flags & 16 != 0;
        let id = if nested { 0 } else { word(data)? as u32 };
        let mut name = Vec::new();
        loop {
            let c = word(data)?;
            if c == 0 {
                break;
            }
            name.push(c);
        }
        let title = String::from_utf16(&name)?.replace('&', "");
        let children = if nested { read_menu(data)? } else { Vec::new() };
        items.push(Entry {
            id,
            title,
            children,
        });
        if flags & 128 != 0 {
            return Ok(items);
        }
    }
}
#[derive(Default)]
pub(super) struct Controls {
    pub(super) entries: Vec<Entry>,
    pub(super) data: Vec<u8>,
    pub(super) menus: BTreeMap<u32, Vec<Entry>>,
    files: BTreeMap<u32, String>,
    search: Option<(u64, bool, Vec<Tile>, usize)>,
    pub(super) init_name: bool,
    picker: Picker,
    pub(super) name: String,
    pub(super) multi: bool,
    pub(super) size: Tile,
    pub(super) terrain: usize,
    pub(super) pending_gold: i32,
    pub(super) color: Color32,
    pub(super) hour: i32,
}
impl Controls {
    pub(super) fn reset_document(&mut self) {
        self.search = None;
        self.hour = 12;
        self.terrain = 0;
    }
    pub(super) fn load(&mut self, reference: Option<&Path>) {
        self.init_name = true;
        self.hour = 12;
        self.size = (64, 64);
        let Some(bytes) = reference.and_then(|path| std::fs::read(path).ok()) else {
            return;
        };
        if format!("{:x}", Sha256::digest(&bytes)) != crate::REFERENCE_SHA {
            return;
        }
        for (id, offset) in [
            (137, 0x1a8770),
            (148, 0x1a8ed0),
            (151, 0x1a8f18),
            (156, 0x1a90e0),
            (166, 0x1a92b0),
        ] {
            if let Ok(items) = read_menu(&mut &bytes[offset + 4..]) {
                self.menus.insert(id, items);
            }
        }
        self.entries = read_menu(&mut &bytes[0x1a7674..0x1a7670 + 4350]).unwrap_or_default();
        if let Some(menu) = self.entries.first_mut() {
            if let Some(i) = menu.children.iter().position(|e| e.id == 40002) {
                menu.children.splice(
                    i..i,
                    document::MODES.map(|(id, title)| Entry {
                        id,
                        title: title.into(),
                        children: Vec::new(),
                    }),
                );
            }
        }
        let word =
            |offset: usize| u32::from_le_bytes(bytes[offset..offset + 4].try_into().unwrap());
        for i in 0..46 {
            let id = word(0x177508 + 4 * i);
            let offset = word(0x1775c0 + 4 * i) as usize - 0x400000;
            let raw = bytes[offset..].split(|&b| b == 0).next().unwrap();
            self.files
                .insert(id, String::from_utf8_lossy(raw).replace('\\', "/"));
        }
        self.data = bytes;
    }
}
const PAN_SPEEDS: [f32; 4] = [200., 400., 650., 1300.];
fn checked(v: &render::View, id: u32, speed: f32) -> Option<bool> {
    Some(match id {
        40046..=40049 => speed == PAN_SPEEDS[(id - 40046) as usize],
        40034 => v.tiles,
        40035 => v.roofs,
        40036 => v.scenery,
        40037 => v.portals,
        40038 => v.walls,
        40039 => v.items,
        40041 => v.critters,
        40162 => v.jumps,
        40163 => v.scripts,
        40164 => v.waypoints,
        40173 => v.blockers,
        40150 => v.game_window,
        40199 => v.crosshair,
        40044 => v.sectors,
        40080 => v.ambient,
        _ => return None,
    })
}
pub(super) fn tree(
    ui: &mut Ui,
    items: &[Entry],
    editor: &Editor,
    chosen: &mut Option<(u32, String)>,
) {
    for item in items {
        if !item.children.is_empty() {
            ui.menu_button(&item.title, |ui| tree(ui, &item.children, editor, chosen));
        } else if item.title.is_empty() {
            ui.separator();
        } else {
            let id = item.id;
            let d = &editor.d;
            let v = &d.view;
            let enabled = match id {
                40040
                | 40042
                | 40043
                | 40190
                | 40115..=40121
                | 40128
                | 40130
                | 40131
                | 40134
                | 40135
                | 40137
                | 40138
                | 40139
                | 40140
                | 40141
                | 40142
                | 40146
                | 40183 => false,
                40003 | 40006 | 40184 => !d.campaign(),
                40133 | 40167 | 40172 | 40181 => d.map.is_some() && !d.campaign(),
                40007 => !d.untitled && d.map.is_some() && !editor.house,
                40029 | 40030 | 40044 => v.top_down,
                40150 => !v.top_down,
                _ => true,
            };
            let (name, key) = item.title.split_once('\t').unwrap_or((&item.title, ""));
            let name = if id == 40107 {
                if editor.context.has_patrol {
                    "Waypoints *"
                } else {
                    "Waypoints"
                }
            } else if id == 40005 && editor.house {
                "Export Edwin Harrow property..."
            } else if id == 40005 && d.campaign() {
                "Export Renaissance update..."
            } else {
                name
            };
            let key = match id {
                40003..=40005
                | 40029
                | 40030
                | 40034
                | 40037
                | 40041
                | 40162..=40164
                | 40173
                | 40197
                | 40198
                | 40200
                | 40201 => key,
                40179 if !d.campaign() => key,
                40035 => "Ctrl+Alt+R",
                40036 => "Ctrl+Alt+S",
                40038 => "Ctrl+Alt+W",
                40039 => "Ctrl+Alt+I",
                _ => "",
            };
            let response = ui
                .add_enabled_ui(enabled, |ui| {
                    let state = if id == 40178 {
                        Some(editor.context.patrol_shown)
                    } else if id == 40176 {
                        editor.context.world_block(d)
                    } else {
                        checked(v, id, editor.studio.prefs.speed)
                    };
                    if let Some(mut value) = state {
                        ui.checkbox(&mut value, name).on_hover_text(key)
                    } else {
                        ui.add(egui::Button::new(name).shortcut_text(key))
                    }
                })
                .inner;
            if response.clicked() {
                *chosen = Some((id, name.to_owned()));
                ui.close_menu();
            }
        }
    }
}
impl Editor {
    pub(super) fn workspace_shortcuts(&mut self, ctx: &Ctx) {
        use egui::Key::*;
        let id = ctx.input(|i| {
            let keys: &[(egui::Key, u32)] = if i.modifiers.command && i.modifiers.alt {
                &[(R, 40035), (S, 40036), (W, 40038), (I, 40039)]
            } else if i.modifiers.command {
                if self.d.campaign() {
                    return None;
                }
                &[(M, 40179)]
            } else if i.modifiers.shift {
                &[
                    (N, 40197),
                    (P, 40198),
                    (C, 40200),
                    (X, 40201),
                    (Plus, 40029),
                ]
            } else {
                &[
                    (T, 40034),
                    (P, 40037),
                    (C, 40041),
                    (J, 40162),
                    (E, 40163),
                    (Y, 40164),
                    (B, 40173),
                    (Plus, 40029),
                    (Minus, 40030),
                ]
            };
            keys.iter()
                .find(|(k, _)| i.key_pressed(*k))
                .map(|(_, id)| *id)
        });
        if let Some(id) = id {
            self.execute(ctx, id, String::new());
        }
        if ctx.input(|i| !i.modifiers.command && i.key_pressed(U)) {
            self.refresh_cache(ctx.input(|i| i.modifiers.shift));
        }
    }
    pub(super) fn refresh_cache(&mut self, flush: bool) {
        if flush {
            if let Some(m) = &mut self.d.map {
                m.flush_clean();
            }
        }
        self.d.renderer = Default::default();
        self.dirty = true;
    }
    pub(super) fn execute(&mut self, ctx: &Ctx, id: u32, title: String) {
        if let Err(e) = self.command(ctx, id, title) {
            self.status = format!("{e:#}");
        }
    }
    fn command(&mut self, ctx: &Ctx, id: u32, title: String) -> Result<()> {
        let d = &mut self.d;
        let v = &mut d.view;
        self.dirty = true;
        match id {
            41001 | 41002 => self.request(ctx, Action::Campaign(id == 41002)),
            40001 => {
                self.status = format!(
                    "{TITLE}\nworlded-renaissance-v2 {}",
                    env!("CARGO_PKG_VERSION")
                )
            }
            40002 => self.request(ctx, Action::Quit),
            40003 => self.request(ctx, Action::New),
            40158 => {
                self.pending = Some(Action::Marker(
                    (0, 0),
                    Marker::sector(
                        &mut d.assets,
                        id,
                        map::SectorProperties {
                            aptitude: self.controls.hour,
                            ..Default::default()
                        },
                    )?,
                ))
            }
            40004 | 40179 | 40081 | 40082 => {
                self.controls.name.clear();
                self.controls.multi = false;
                self.controls.init_name = true;
                let [_, red, green, blue] =
                    if id == 40081 { v.indoor } else { v.outdoor }.to_be_bytes();
                self.controls.color = Color32::from_rgb(red, green, blue);
                self.edit = Some(id as usize);
            }
            40005 => self.save(),
            40006 => self.request(ctx, Action::SaveAs),
            40007 if !d.untitled && !self.house => {
                let name = d.map.as_ref().context("No map")?.info.name.clone();
                self.pending = Some(Action::Reload(name));
            }
            40029 | 40030 if v.top_down => {
                v.zoom = (v.zoom + if id == 40029 { 2 } else { -2 }).clamp(12, 64)
            }
            40046..=40049 => self.studio.prefs.speed = PAN_SPEEDS[(id - 40046) as usize],
            40034 => v.tiles = !v.tiles,
            40035 => v.roofs = !v.roofs,
            40036 => v.scenery = !v.scenery,
            40037 => v.portals = !v.portals,
            40038 => v.walls = !v.walls,
            40039 => v.items = !v.items,
            40041 => v.critters = !v.critters,
            40164 => v.waypoints = !v.waypoints,
            40162 => v.jumps = !v.jumps,
            40163 => v.scripts = !v.scripts,
            40173 => v.blockers = !v.blockers,
            40150 => v.game_window = !v.game_window,
            40199 => v.crosshair = !v.crosshair,
            40044 => v.sectors = !v.sectors,
            40080 => v.ambient = !v.ambient,
            40180 => {
                ensure!(
                    !self.has_edits(),
                    "Save the open maps before packing the module"
                );
                self.finish_module()?;
            }
            40175 => {
                if let Some(path) = rfd::FileDialog::new()
                    .set_file_name("terrain.bmp")
                    .save_file()
                {
                    render::export_terrain(
                        &path,
                        d.map.as_ref().context("No map")?,
                        &mut d.assets,
                    )?;
                }
            }
            40197 | 40198 | 40200 | 40201 => {
                let m = d.map.as_mut().context("No map")?;
                let rev = batch::revision(m);
                let containers = id >= 40200;
                let back = matches!(id, 40198 | 40201);
                let search = &mut self.controls.search;
                if search
                    .as_ref()
                    .is_none_or(|(key, c, _, _)| *key != rev || containers != *c)
                {
                    let list = batch::search(m, &mut d.assets, containers)?;
                    ensure!(!list.is_empty(), "No matching object");
                    *search = Some((rev, containers, list, 0));
                } else if let Some((_, _, list, index)) = search {
                    *index = (*index + if back { list.len() - 1 } else { 1 }) % list.len();
                }
                let (_, _, list, index) = search.as_ref().unwrap();
                self.location = list[*index];
                d.center(self.location.0, self.location.1);
            }
            40133 | 40167 | 40172 => {
                ensure!(!d.campaign(), "Campaign resources are read-only");
                let (title, text) = batch::inventory_report(
                    d.map.as_mut().context("No map")?,
                    &mut d.assets,
                    id,
                    &self.controls.data,
                )?;
                self.pending = Some(Action::Report(title, text));
                self.status.clear();
            }
            40181 => {
                ensure!(!d.campaign(), "Campaign resources are read-only");
                let map = d.map.as_ref().context("No map")?;
                self.pending = Some(if map.dirty() {
                    Action::SaveBeforeTownmaps
                } else {
                    Action::Townmaps(map::townmaps::Prompt::Start)
                });
            }
            40156 | 40168 | 40182 | 40191 | 40192 | 40194..=40196 | 40202..=40206 => {
                self.pending = Some(Action::Batch(id, title))
            }
            40265 => d.launch_scripts()?,
            _ if self.controls.files.contains_key(&id) => {
                ensure!(
                    !d.module.eq_ignore_ascii_case("arcanum"),
                    "Campaign resources are read-only"
                );
                let rel = &self.controls.files[&id];
                let path = d.root.join("modules").join(&d.module).join(rel);
                if !path.try_exists()? {
                    let bytes = if d.assets.contains(rel) {
                        d.assets.read(rel)?
                    } else {
                        Vec::new()
                    };
                    std::fs::create_dir_all(path.parent().unwrap())?;
                    std::fs::File::create_new(&path)?.write_all(&bytes)?;
                }
                #[cfg(target_os = "linux")]
                Command::new("xdg-open").arg(path).spawn()?;
                #[cfg(target_os = "macos")]
                Command::new("open").arg("-t").arg(path).spawn()?;
                #[cfg(windows)]
                Command::new("notepad.exe").arg(path).spawn()?;
            }
            _ => {}
        }
        Ok(())
    }
    pub(super) fn townmap_prompt(&mut self, ctx: &Ctx, action: Action) -> Result<()> {
        use map::townmaps::Prompt;
        use widgets::{button, caption_bar, rect, wrapped_text};
        ensure!(!self.d.campaign(), "Campaign resources are read-only");
        let text = |offset: usize| -> Result<String> {
            let bytes = self
                .controls
                .data
                .get(offset..)
                .context("Missing townmap message")?;
            Ok(encoding_rs::WINDOWS_1252
                .decode(std::ffi::CStr::from_bytes_until_nul(bytes)?.to_bytes())
                .0
                .into_owned())
        };
        let saving = matches!(action, Action::SaveBeforeTownmaps);
        let (caption, body) = if let Action::Townmaps(p) = action {
            let (title, question) = p.offsets();
            (text(title)?, text(question)?)
        } else {
            let map = self.d.map.as_ref().context("No map")?;
            (TITLE.into(), text(0x178260)?.replace("%s", &map.info.name))
        };
        let mut open = true;
        let mut answer = None;
        let (w, h) = (379, if saving { 130 } else { 113 });
        egui::Window::new(caption.as_str())
            .id(egui::Id::new(("townmap_prompt", &caption)))
            .frame(widgets::dialog_frame(ctx))
            .default_pos(ctx.screen_rect().center() - vec2(w as f32, (h + 27) as f32) * 0.5)
            .title_bar(false)
            .resizable(false)
            .show(ctx, |ui| {
                caption_bar(ui, &caption, w as f32, &mut open);
                let o = ui.cursor().min;
                ui.set_min_size(vec2(w as f32, h as f32));
                wrapped_text(ui, rect(o, 12, 16, w - 24, h - 53), &body);
                let x = w - if saving { 248 } else { 167 };
                if button(ui, rect(o, x, h - 33, 75, 23), "Yes", true, false).clicked() {
                    answer = Some(true);
                }
                if button(ui, rect(o, x + 81, h - 33, 75, 23), "No", true, false).clicked() {
                    answer = Some(false);
                }
                if saving
                    && button(ui, rect(o, x + 162, h - 33, 75, 23), "Cancel", true, false).clicked()
                {
                    open = false;
                }
            });
        if !open || ctx.input(|i| i.key_pressed(egui::Key::Escape)) {
            return Ok(());
        }
        if answer.is_none() {
            if ctx.input(|i| i.key_pressed(egui::Key::Y) || i.key_pressed(egui::Key::Enter)) {
                answer = Some(true);
            } else if ctx.input(|i| i.key_pressed(egui::Key::N)) {
                answer = Some(false);
            }
        }
        let Some(yes) = answer else {
            self.pending = Some(action);
            return Ok(());
        };
        match (action, yes) {
            (Action::SaveBeforeTownmaps, _) => {
                if yes && self.d.untitled {
                    self.controls.init_name = true;
                    self.pending = Some(Action::NameBeforeTownmaps);
                    return Ok(());
                }
                if yes {
                    self.d.save(None)?;
                }
                self.pending = Some(Action::Townmaps(Prompt::Start));
            }
            (Action::Townmaps(Prompt::Start), true) => {
                self.pending = Some(Action::Townmaps(Prompt::Overwrite))
            }
            (Action::Townmaps(Prompt::Overwrite), true) => {
                self.pending = Some(Action::Townmaps(Prompt::Replace))
            }
            (Action::Townmaps(Prompt::Overwrite), false)
            | (Action::Townmaps(Prompt::Replace), true) => {
                self.start_townmaps(None, yes)?;
            }
            _ => {}
        }
        Ok(())
    }
    pub(super) fn batch(&mut self, id: u32) -> Result<()> {
        let d = &mut self.d;
        ensure!(
            !d.module.eq_ignore_ascii_case("arcanum") || matches!(id, 40195 | 40196),
            "Campaign resources are read-only"
        );
        let dest = if id == 40196 {
            d.root.clone()
        } else {
            d.root.join("modules").join(&d.module)
        };
        if id == 40156 {
            d.save(Some(&self.save_name))?;
            self.save_name.clear();
        }
        let m = d.map.as_mut().context("No map")?;
        let a = &mut d.assets;
        let n = match id {
            40168 => batch::check_waypoints(m, a)?.len(),
            40156 => m.purge_destroyed(a)?,
            40194 => {
                let (a, b, c) = batch::remove_invalid(m, a, &dest)?;
                a + b + c
            }
            _ => batch::run(m, a, &dest, id)?,
        };
        self.status = format!("{n} records");
        self.dirty = true;
        Ok(())
    }
}

impl Editor {
    pub(super) fn options(&mut self, ctx: &Ctx) {
        let Some(t) = self.edit else { return };
        if matches!(t, 40004 | 40179) {
            self.file_dialog(ctx, t);
            return;
        }
        if t == 40003 {
            self.size_form(ctx);
            return;
        }
        let c = &mut self.controls;
        let mut cancel = false;
        let mut ok = false;
        egui::Modal::new("brush-value".into()).show(ctx, |ui| {
            if t == 19 {
                ui.heading("Gold amount");
                ui.horizontal(|ui| {
                    let n = &mut c.pending_gold;
                    if ui.button("-10").clicked() {
                        *n = n.saturating_sub(10).max(1);
                    }
                    ui.add(egui::DragValue::new(n).range(1..=i32::MAX));
                    if ui.button("+10").clicked() {
                        *n = n.saturating_add(10);
                    }
                });
            } else {
                ui.heading(match t {
                    40081 => "Indoor lighting",
                    40082 => "Outdoor lighting",
                    _ => "Light color",
                });
                ui.spacing_mut().slider_width = 280.;
                egui::color_picker::color_picker_color32(
                    ui,
                    &mut c.color,
                    egui::color_picker::Alpha::Opaque,
                );
            }
            ui.separator();
            ui.horizontal(|ui| {
                ok = ui.button("Apply").clicked();
                cancel = ui.button("Cancel").clicked();
            });
        });
        if cancel || ctx.input(|i| i.key_pressed(egui::Key::Escape)) {
            self.edit = None;
        } else if ok || ctx.input(|i| i.key_pressed(egui::Key::Enter)) {
            let [r, g, b, _] = c.color.to_array();
            let rgb = u32::from_be_bytes([0, r, g, b]);
            match t {
                19 => self.gold = c.pending_gold,
                40081 => self.d.view.indoor = rgb,
                40082 => self.d.view.outdoor = rgb,
                _ => self.light = [r, g, b],
            }
            self.dirty = true;
            self.edit = None;
        }
    }
}

impl Editor {
    // Resource 176 uses a sorted list followed by a single editable name.
    pub(super) fn file_dialog(&mut self, ctx: &Ctx, id: usize) {
        let module = id == 40179;
        let load = id == 40004;
        let start = if load {
            map::registry::start_map(&mut self.d.assets).ok().flatten()
        } else {
            None
        };
        let mut list: Vec<_> = if module {
            self.modules
                .iter()
                .filter(|name| !name.eq_ignore_ascii_case("Arcanum"))
                .map(|name| (name.clone(), name.clone()))
                .collect()
        } else {
            self.d
                .maps
                .iter()
                .map(|map| {
                    let item = if load {
                        format!(
                            "{:04} - {}",
                            if map.id > 0 { map.id + 4999 } else { 0 },
                            map.name
                        )
                    } else {
                        map.name.clone()
                    };
                    (item, map.name.clone())
                })
                .collect()
        };
        list.sort_by_cached_key(|r| r.0.to_lowercase());
        let control = &mut self.controls;
        let initial = control.init_name;
        if initial {
            control.name = list.first().map_or_else(String::new, |v| v.1.clone());
            control.init_name = false;
        }
        let editable = !self.d.campaign();
        if initial {
            control.picker = Picker {
                focus: true,
                ..Default::default()
            };
        }
        let response = control.pick_document(
            ctx,
            id,
            &list,
            editable,
            start.as_deref(),
            self.studio.is_dark(),
        );
        let ok = response.accept;
        let cancel = response.cancel;
        let mode = response.mode;
        let delete = response.delete;

        if response.toggle_theme {
            self.studio.toggle_theme(ctx);
        }
        if cancel || ctx.input(|i| i.key_pressed(egui::Key::Escape)) {
            self.edit = None;
            if module && self.d.module.is_empty() {
                self.request(ctx, Action::Quit);
            }
            if id == 40006 {
                self.pending = None;
            }
            return;
        }
        if delete {
            if self.studio.open(&control.name) {
                self.status = "Close the map tab before deleting it".into();
                return;
            }
            if rfd::MessageDialog::new()
                .set_title("Delete map")
                .set_description(format!("Delete {} and its map files?", control.name))
                .set_buttons(rfd::MessageButtons::YesNo)
                .show()
                != rfd::MessageDialogResult::Yes
            {
                return;
            }
            match self.d.delete_map(&control.name) {
                Ok(()) => control.init_name = true,
                Err(e) => self.status = e.to_string(),
            }
            return;
        }
        if let Some(cmd) = mode {
            self.edit = None;
            self.request(ctx, Action::Campaign(cmd == 41002));
            return;
        }
        if !ok {
            return;
        }
        self.edit = None;
        let name = control.name.clone();
        if module {
            if name.eq_ignore_ascii_case("Arcanum") {
                self.request(ctx, Action::Campaign(false));
            } else if let Some(target) = self.modules.iter().find(|n| n.eq_ignore_ascii_case(&name))
            {
                self.request(ctx, Action::Module(target.clone()));
            } else {
                self.pending = Some(Action::CreateModule(name, self.controls.multi));
            }
        } else if load {
            self.request(ctx, Action::Load(name));
        } else {
            self.save_name = name;
            let resume = matches!(self.pending, Some(Action::NameBeforeTownmaps));
            self.pending = None;
            if let Err(e) = self.perform(ctx, Action::SaveAs) {
                self.status = format!("{e:#}");
            } else if resume {
                self.pending = Some(Action::Townmaps(map::townmaps::Prompt::Start));
            }
        }
    }
}

#[derive(Default)]
struct Picker {
    filter: String,
    creating: bool,
    focus: bool,
}

#[derive(Default)]
struct PickResult {
    accept: bool,
    cancel: bool,
    mode: Option<u32>,
    delete: bool,
    toggle_theme: bool,
}

impl Controls {
    fn pick_document(
        &mut self,
        ctx: &Ctx,
        id: usize,
        list: &[(String, String)],
        editable: bool,
        start: Option<&str>,
        dark: bool,
    ) -> PickResult {
        use egui::Key;
        let module = id == 40179;
        let load = id == 40004;
        let title = if module {
            "Open project"
        } else if load {
            "Open map"
        } else {
            "Save map as"
        };
        let mut result = PickResult::default();
        let size = ctx.screen_rect().size();
        let picker = &mut self.picker;
        let name = &mut self.name;
        let modal = egui::Modal::new(egui::Id::new(("project-picker", id))).show(ctx, |ui| {
            ui.set_width((size.x - 52.).clamp(240., 500.));
            ui.horizontal(|ui| {
                ui.heading(title);
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    result.toggle_theme = ui
                        .button(if dark { "Light theme" } else { "Dark theme" })
                        .clicked();
                });
            });
            ui.separator();
            if module {
                ui.columns(2, |columns| {
                    for (col, (mode, label)) in columns.iter_mut().zip(document::START_CHOICES) {
                        let button = egui::Button::new(egui::RichText::new(label).strong());
                        let help = if mode == 41001 {
                            "Edit the main campaign and review changes for export"
                        } else {
                            "Design a property for sale and test the purchase"
                        };
                        if col
                            .add_sized([col.available_width(), 36.], button)
                            .on_hover_text(help)
                            .clicked()
                        {
                            result.mode = Some(mode);
                        }
                    }
                });
                ui.separator();
                ui.horizontal(|ui| {
                    ui.strong("Modules");
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if ui
                            .button(if picker.creating {
                                "Existing modules"
                            } else {
                                "+ New module"
                            })
                            .clicked()
                        {
                            picker.creating = !picker.creating;
                            picker.focus = true;
                            name.clear();
                        }
                    });
                });
            }
            let create = module && picker.creating;
            let edit = if create || (!module && !load) {
                let hint = if create {
                    "New module name"
                } else {
                    "Map name"
                };
                ui.add(
                    egui::TextEdit::singleline(name)
                        .hint_text(hint)
                        .desired_width(f32::INFINITY),
                )
            } else {
                let hint = if module {
                    "Find a module"
                } else {
                    "Find a map by name or number"
                };
                ui.add(
                    egui::TextEdit::singleline(&mut picker.filter)
                        .hint_text(hint)
                        .desired_width(f32::INFINITY),
                )
            };
            if std::mem::take(&mut picker.focus) {
                edit.request_focus();
            }
            let filter = picker.filter.to_lowercase();
            let rows: Vec<_> = list
                .iter()
                .filter(|(label, _)| label.to_lowercase().contains(&filter))
                .collect();
            let mut selected = rows.iter().position(|row| row.1 == *name);
            if create {
                ui.checkbox(&mut self.multi, "Allow multiplayer");
            } else {
                let available = (size.y - if module { 288. } else { 205. }).clamp(50., 294.);
                let height = available.min(list.len().max(3) as f32 * 27.);
                let mut scroll = edit.changed() && (module || load);
                if (module || load) && selected.is_none() {
                    selected = (!rows.is_empty()).then_some(0);
                    *name = rows.first().map_or_else(String::new, |row| row.1.clone());
                }
                if !rows.is_empty() {
                    let step = ((height / 27.).floor() as usize).max(1);
                    let pos = selected.unwrap_or(0);
                    let last = rows.len() - 1;
                    let to = ctx.input(|i| {
                        if i.key_pressed(Key::ArrowDown) {
                            Some((pos + 1).min(last))
                        } else if i.key_pressed(Key::ArrowUp) {
                            Some(pos.saturating_sub(1))
                        } else if i.key_pressed(Key::PageDown) {
                            Some((pos + step).min(last))
                        } else if i.key_pressed(Key::PageUp) {
                            Some(pos.saturating_sub(step))
                        } else {
                            None
                        }
                    });
                    if let Some(to) = to {
                        selected = Some(to);
                        name.clone_from(&rows[to].1);
                        scroll = true;
                    }
                }
                egui::Frame::group(ui.style()).show(ui, |ui| {
                    egui::ScrollArea::vertical()
                        .id_salt(("files", id))
                        .auto_shrink([false, false])
                        .max_height(height)
                        .show(ui, |ui| {
                            if rows.is_empty() {
                                ui.label(if module {
                                    "No matching modules"
                                } else {
                                    "No matching maps"
                                });
                            }
                            for (index, (label, value)) in rows.iter().enumerate() {
                                let active = selected == Some(index);
                                let label = if start.is_some_and(|s| s.eq_ignore_ascii_case(value))
                                {
                                    format!("{label}   ·   Start map")
                                } else {
                                    label.clone()
                                };
                                let row = ui.add_sized(
                                    [ui.available_width(), 22.],
                                    egui::SelectableLabel::new(active, label),
                                );
                                if active && scroll {
                                    row.scroll_to_me(None);
                                }
                                if row.clicked() {
                                    name.clone_from(value);
                                }
                                if row.double_clicked() {
                                    result.accept = true;
                                }
                            }
                        });
                });
            }
            let duplicate = create
                && (name.eq_ignore_ascii_case("Arcanum")
                    || list.iter().any(|r| r.1.eq_ignore_ascii_case(name)));
            if duplicate {
                ui.colored_label(
                    ui.visuals().error_fg_color,
                    "A module with this name already exists.",
                );
            }
            let valid = map::valid_name(name) && !duplicate;
            ui.separator();
            ui.horizontal_wrapped(|ui| {
                if load && editable {
                    result.delete = ui
                        .add_enabled(valid, egui::Button::new("Delete map…"))
                        .clicked();
                    ui.separator();
                }
                let action = if create {
                    "Create module"
                } else if module {
                    "Open module"
                } else if load {
                    "Open map"
                } else {
                    "Save as"
                };
                let confirm = ui.add_enabled(valid, egui::Button::new(action)).clicked();
                result.accept =
                    valid && (result.accept || confirm || ctx.input(|i| i.key_pressed(Key::Enter)));
                result.cancel = ui.button("Cancel").clicked();
            });
        });
        // Clicking outside the project chooser must never quit WorldEd.
        result.cancel |= !module && modal.should_close();
        result
    }
}

#[cfg(test)]
impl Controls {
    pub(super) fn check_reference_commands(&self) {
        fn collect(entries: &[Entry], ids: &mut Vec<u32>) {
            for entry in entries {
                if entry.id != 0 && !matches!(entry.id, 41001 | 41002) {
                    ids.push(entry.id);
                }
                collect(&entry.children, ids);
            }
        }
        let mut ids = Vec::new();
        collect(&self.entries, &mut ids);
        assert_eq!(ids.len(), 105);
        assert_eq!(self.files.len(), 46);
        for (id, path) in &self.files {
            assert!(ids.contains(id) && path.ends_with(".mes") && !path.contains(".."));
        }
        let mut unsupported=ids.into_iter().filter(|id|!self.files.contains_key(id) && !matches!(*id,
40001..=40007|40265|40179|40029|40030|40034..=40039|40041|40044|40046..=40049|40080..=40082|40158|40150|40162..=40164|40173|40175|40181|40199|40133|40167|40172|40156|40168|40182|40191|40192|40194..=40198|40200..=40206)).collect::<Vec<_>>();
        unsupported.sort_unstable();
        assert_eq!(unsupported, [40040, 40042, 40043, 40190]);
    }
}
