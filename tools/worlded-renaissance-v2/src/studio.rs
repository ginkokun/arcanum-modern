//! Cross-platform editor workspace.
use super::*;
#[path = "atlas.rs"]
mod atlas;
#[path = "autosave.rs"]
mod autosave;
#[path = "construction.rs"]
mod construction;
#[path = "decor.rs"]
mod decor;
#[path = "library.rs"]
mod library;
#[path = "overview.rs"]
mod overview;
#[path = "plot.rs"]
mod plot;
#[path = "problems.rs"]
mod problems;
#[path = "quick.rs"]
mod quick;
#[path = "review.rs"]
mod review;
#[path = "selection.rs"]
mod selection;
#[path = "toolbar.rs"]
mod toolbar;
use camera::{Camera, Places};
use egui::Key;
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Serialize, Deserialize)]
#[serde(default)]
pub(super) struct Preferences {
    pub places: BTreeMap<String, Places>,
    pub speed: f32,
    pub edge: f32,
    pub azerty: bool,
    pub brush: u8,
    test_pc: u8,
    test_hour: u8,
    dark: bool,
    scale: f32,
    library: bool,
    inspector: bool,
    bottom: bool,
    swap: bool,
    thumbs: f32,
    left: f32,
    right: f32,
    height: f32,
    pub snap: bool,
    scatter: crate::commands_api::Scatter,
    names_from: Option<PathBuf>,
    groups: BTreeMap<String, BTreeSet<u32>>,
    favorites: BTreeSet<u32>,
    recent: Vec<u32>,
}
impl Default for Preferences {
    fn default() -> Self {
        Self {
            places: Default::default(),
            speed: 650.,
            edge: 0.,
            azerty: false,
            brush: 1,
            test_pc: 1,
            test_hour: 12,
            dark: true,
            scale: 1.,
            library: true,
            inspector: true,
            bottom: false,
            swap: false,
            thumbs: 72.,
            left: 248.,
            right: 242.,
            height: 148.,
            snap: true,
            groups: Default::default(),
            scatter: Default::default(),
            names_from: None,
            favorites: Default::default(),
            recent: vec![],
        }
    }
}
struct Tab {
    map: map::Map,
    history: crate::history::History,
    view: render::View,
}
#[derive(Default)]
pub(super) struct Workspace {
    pub prefs: Preferences,
    pub cam: Camera,
    path: Option<PathBuf>,
    hidden: bool,
    narrow: Option<(bool, bool)>,
    tabs: BTreeMap<String, Tab>,
    bottom: usize,
    query: String,
    filter: usize,
    shelf: library::Shelf,
    pub decor: decor::Brush,
    pub gesture: bool,
    selection: selection::SelectionState,
    pub terrain: terrain_tool::TerrainTool,
    tile: Option<Tile>,
    wide_map: bool,
    overview: overview::Overview,
    layer_tab: bool,
    pub listing_draft: Option<map::updates::housing::Listing>,
    plot: plot::Guide,
    drafts: autosave::Copies,
    pub review: review::Review,
    pub host: Option<crate::commands_api::live::Host>,
    checks: problems::Checks,
    quick: quick::Quick,
    atlas: atlas::Navigator,
    pub room: construction::Construction,
    pub(super) test: crate::playtest::Player,
    watch_global: usize,
    watch_flag: usize,
    watch_script: i32,
    paused: Option<std::sync::Arc<crate::playtest::Trace>>,
    testing: bool,
}
impl Workspace {
    pub fn open(&self, name: &str) -> bool {
        self.tabs.keys().any(|key| key.eq_ignore_ascii_case(name))
    }
    pub fn clear_module(&mut self) {
        self.host = None;
        self.listing_draft = None;
        self.plot = Default::default();
        self.narrow = None;
        self.test = Default::default();
        self.testing = false;
        self.paused = None;
        self.drafts.discard_session();
        self.review = Default::default();
        self.quick = Default::default();
        self.atlas = Default::default();
        self.room = Default::default();
        self.tabs.clear();
        self.selection = Default::default();
        self.terrain = Default::default();
        self.cam = Default::default();
        self.overview = Default::default();
        self.tile = None;
        self.gesture = false;
        self.query.clear();
        self.shelf = Default::default();
        self.decor = Default::default();
    }
    pub fn alternate_names(&self) -> Option<&std::path::Path> {
        self.prefs.names_from.as_deref()
    }
    pub fn prototype_changed(&mut self, a: &mut crate::assets::Assets, id: u32) -> Result<()> {
        self.review = Default::default();
        self.selection.reset_tool();
        self.quick = Default::default();
        self.shelf = Default::default();
        for tab in self.tabs.values_mut() {
            tab.history.prototype_changed(id);
            tab.map.invalidate_prototype(a, id)?;
        }
        Ok(())
    }
    pub fn open_maps(&self, d: &Document) -> Vec<map::Map> {
        d.map
            .iter()
            .chain(self.tabs.values().map(|t| &t.map))
            .map(map::Map::checkpoint)
            .collect()
    }
    pub fn has_edits(&self) -> bool {
        self.tabs.values().any(|t| t.map.has_edits())
    }
    pub fn persist(&self) {
        let Some(path) = &self.path else { return };
        let save = || -> Result<()> {
            let dir = path.parent().unwrap();
            std::fs::create_dir_all(dir)?;
            let mut file = tempfile::NamedTempFile::new_in(dir)?;
            serde_json::to_writer(&mut file, &self.prefs)?;
            file.persist(path)?;
            Ok(())
        };
        if let Err(e) = save() {
            eprintln!("Cannot save WorldEd preferences: {e:#}");
        }
    }
}
impl Editor {
    pub(super) fn start_studio(&mut self, ctx: &Ctx) {
        if self.shot.is_none() {
            if let Some(base) = std::env::var_os(if cfg!(windows) {
                "LOCALAPPDATA"
            } else {
                "HOME"
            }) {
                let path = PathBuf::from(base).join(".arcanum-renaissance/worlded.json");
                self.studio.prefs = std::fs::read(&path)
                    .ok()
                    .and_then(|b| serde_json::from_slice(&b).ok())
                    .unwrap_or_default();
                self.studio.path = Some(path);
            }
        }
        let p = &mut self.studio.prefs;
        p.brush = p.brush.clamp(1, 64);
        p.scale = p.scale.clamp(0.8, 1.5);
        p.speed = p.speed.clamp(100., 1800.);
        p.thumbs = p.thumbs.clamp(44., 110.);
        ctx.set_zoom_factor(p.scale);
        ctx.options_mut(|o| o.zoom_with_keyboard = false);
        ctx.all_styles_mut(|s| {
            s.override_font_id = None;
            s.spacing.item_spacing = vec2(6., 5.);
            s.spacing.interact_size.y = 22.;
            s.spacing.button_padding = vec2(7., 4.);
        });
        self.studio.theme(ctx);
        self.d.view.logical = true;
        self.d.view.blockers = false;
        self.d.view.sectors = false;
        if self.d.map.is_some() && self.shot.is_none() {
            self.tool(0);
        } else if self.shot.is_some() && std::env::var("WORLDED_SCREEN").as_deref() == Ok("atlas") {
            self.tool(0);
            self.open_atlas();
        }
    }
}
impl Workspace {
    fn visible_sides(&self, wide: bool, house: bool) -> (bool, bool) {
        let p = &self.prefs;
        if self.hidden {
            return (false, false);
        }
        if wide {
            return (p.library, p.inspector);
        }
        self.narrow.unwrap_or({
            if house && p.inspector {
                (false, true)
            } else {
                (p.library, p.inspector && !p.library)
            }
        })
    }
    fn show_side(&mut self, inspector: bool, wide: bool, show: bool) {
        self.hidden = false;
        if !wide {
            self.narrow = Some((show && !inspector, show && inspector));
        } else if inspector {
            self.prefs.inspector = show;
        } else {
            self.prefs.library = show;
        }
    }
    pub fn is_dark(&self) -> bool {
        self.prefs.dark
    }
    pub fn toggle_theme(&mut self, ctx: &Ctx) {
        self.prefs.dark = !self.prefs.dark;
        self.theme(ctx);
        self.persist();
        ctx.request_repaint();
    }
    fn theme(&self, ctx: &Ctx) {
        let mut v = if self.prefs.dark {
            ctx.set_theme(egui::Theme::Dark);
            egui::Visuals::dark()
        } else {
            ctx.set_theme(egui::Theme::Light);
            egui::Visuals::light()
        };
        if v.dark_mode {
            v.panel_fill = Color32::from_rgb(35, 39, 45);
            v.window_fill = Color32::from_rgb(43, 48, 55);
            v.extreme_bg_color = Color32::from_rgb(22, 25, 30);
            v.error_fg_color = Color32::from_rgb(255, 145, 137);
            v.widgets.inactive.bg_fill = Color32::from_rgb(54, 60, 69);
            v.widgets.inactive.weak_bg_fill = v.widgets.inactive.bg_fill;
            v.widgets.noninteractive.fg_stroke.color = Color32::from_rgb(212, 217, 224);
            v.widgets.inactive.fg_stroke.color = Color32::from_rgb(222, 227, 233);
        }
        v.selection.bg_fill = if v.dark_mode {
            Color32::from_rgb(24, 103, 103)
        } else {
            Color32::from_rgb(166, 225, 222)
        };
        v.selection.stroke = egui::Stroke::new(
            1.0_f32,
            if v.dark_mode {
                Color32::WHITE
            } else {
                Color32::BLACK
            },
        );
        ctx.set_visuals(v);
    }
}
impl Editor {
    pub(super) fn reload_map(&mut self, name: &str) -> Result<()> {
        ensure!(
            !self.d.history.in_transaction()
                && !self.d.untitled
                && self.d.map.as_ref().is_some_and(|m| m.info.name == name),
            "Select a saved map first"
        );
        self.d.load(name)?;
        self.studio.forget_draft(name);
        self.studio.host = None;
        self.studio.decor = Default::default();
        self.studio.review = Default::default();
        self.studio.room = Default::default();
        self.studio.plot = Default::default();
        self.studio.tile = None;
        self.studio.selection.reset_tool();
        self.studio.terrain.reset();
        self.controls.reset_document();
        self.refresh_cache(false);
        Ok(())
    }
    pub(super) fn switch_map(&mut self, name: &str) -> Result<()> {
        if self.d.map.as_ref().is_some_and(|m| m.info.name == name) {
            return Ok(());
        }
        ensure!(
            !self.d.history.in_transaction(),
            "Finish the active edit first"
        );
        self.studio.room.reset(&mut self.d.view);
        self.clear_drag();
        let d = &mut self.d;
        let next = if let Some(tab) = self.studio.tabs.remove(name) {
            tab
        } else {
            let info = d
                .maps
                .iter()
                .find(|i| i.name.eq_ignore_ascii_case(name))
                .context("Unknown map")?
                .clone();
            let map = map::Map::open(&mut d.assets, info)?;
            Tab {
                map,
                history: Default::default(),
                view: render::View {
                    plot: None,
                    ..d.view.clone()
                },
            }
        };
        if let Some(mut map) = d.map.take().filter(|_| !d.untitled) {
            map.flush_clean();
            self.studio.tabs.insert(
                map.info.name.clone(),
                Tab {
                    map,
                    history: std::mem::take(&mut d.history),
                    view: d.view.clone(),
                },
            );
        }
        self.studio.host = None;
        self.studio.decor = Default::default();
        self.studio.review = Default::default();
        self.studio.room = Default::default();
        d.view = next.view;
        let plot = d.view.plot;
        d.select(next.map, false);
        d.view.plot = plot;
        self.studio.plot = Default::default();
        d.history = next.history;
        self.studio.cam.sync(d, &mut self.studio.prefs.places);
        self.studio.tile = None;
        self.studio.selection.reset_tool();
        self.studio.terrain.reset();
        self.dirty = true;
        Ok(())
    }

    fn tool(&mut self, t: usize) {
        self.studio.decor = Default::default();
        self.studio.room.reset(&mut self.d.view);
        if TABS.iter().any(|(_, tools)| tools.contains(&t)) {
            self.studio.selection.reset_tool();
            if let Some(m) = &mut self.d.map {
                m.selected = None;
                m.selected_slot = None;
            }
            self.studio.terrain.reset();
            if self.studio.quick.preload.is_some()
                && self.palette.protos.is_empty()
                && palette::tool_kind(t).is_some()
            {
                self.palette.select_tool(t);
                self.palette.ids.clear();
                self.palette.rows.clear();
                self.palette.categories.clear();
            } else {
                self.palette.activate(&mut self.d, t);
            }
            self.studio.query.clear();
            self.studio.shelf.global = t == 0;
            self.studio.filter = usize::from(t == 0);
            self.clear_drag();
        }
    }

    fn test_menu(&mut self, ui: &mut Ui) {
        if self.studio.testing {
            if ui.button("Stop test    Shift+F5").clicked() {
                self.studio.test.stop();
                ui.close_menu();
            }
        } else {
            if ui.button("Test at centre    F5").clicked() {
                self.play(false);
                ui.close_menu();
            }
            if ui.button("Test at cursor    Ctrl+F5").clicked() {
                self.play(true);
                ui.close_menu();
            }
            ui.menu_button("Test settings",|ui|{
                                    ui.add(egui::Slider::new(&mut self.studio.prefs.test_pc,1..=8).text("Preset character"));
                                    ui.add(egui::Slider::new(&mut self.studio.prefs.test_hour,0..=23).text("Start hour"));
                                    ui.label("The active map and its edits run in a temporary game copy. Saves stay separate.");
                                });
        }
        ui.separator();
    }

    fn play(&mut self, at_cursor: bool) {
        let at = if at_cursor {
            self.location
        } else {
            (self.d.view.x, self.d.view.y)
        };
        let w = &mut self.studio;
        if w.room.draft.is_some() || w.review.original() {
            self.status = "Return to the edited map and finish the preview first.".into();
            return;
        }
        match w
            .test
            .start(&self.d, at, w.prefs.test_pc, w.prefs.test_hour)
        {
            Ok(()) => {
                w.testing = true;
                w.paused = None;
                self.status = format!("Preparing a test copy at {}, {}", at.0, at.1);
            }
            Err(e) => self.status = format!("{e:#}"),
        }
    }

    pub(super) fn test_purchase(&mut self, request: crate::playtest::Purchase) -> Result<()> {
        let w = &mut self.studio;
        ensure!(
            w.room.draft.is_none() && !w.review.original(),
            "Finish the preview first"
        );
        w.test
            .purchase(&self.d, request, w.prefs.test_pc, w.prefs.test_hour)?;
        w.testing = true;
        w.paused = None;
        self.status = "Preparing a private purchase with Edwin next to the test character".into();
        Ok(())
    }
    fn poll_test(&mut self, ctx: &Ctx) {
        if !self.studio.testing {
            return;
        }
        ctx.request_repaint_after(std::time::Duration::from_millis(200));
        if self.studio.test.running() || self.d.history.in_transaction() {
            return;
        }
        self.studio.testing = false;
        let s = self.studio.test.status();
        if let Some(error) = s.error {
            self.status = error;
            return;
        }
        if let Some(result) = s.purchase {
            self.status = format!("Purchase test · {result}");
            return;
        }
        self.status = "Test stopped.".into();
        if let Some([id, x, y]) = s.position {
            if let Some(name) = self
                .d
                .maps
                .iter()
                .find(|m| m.id == id)
                .map(|m| m.name.clone())
            {
                self.studio.cam.remember(&self.d);
                if let Err(e) = self.switch_map(&name) {
                    self.status = e.to_string();
                    return;
                }
                self.d.center(x, y);
                self.dirty = true;
                self.status = format!("Last player position on {name} at {x}, {y}");
            }
        }
    }

    fn workspace_busy(&self) -> bool {
        self.studio.quick.open
            || self.studio.atlas.open
            || self.studio.drafts.showing()
            || self.studio.selection.stack.is_some()
            || self.context.busy()
            || self.listing.is_some()
            || self.edit.is_some()
            || self.pending.is_some()
            || self.palette.page.is_some()
            || self.studio.cam.jump.is_some()
            || self.terrain.is_some()
    }
    pub(super) fn navigation_busy(&self) -> bool {
        self.workspace_busy() || self.d.history.in_transaction() || self.studio.room.draft.is_some()
    }
    pub(super) fn focus_reference(
        &mut self,
        x: i32,
        y: i32,
        proto: Option<u32>,
        index: Option<usize>,
    ) -> Result<()> {
        ensure!(
            self.d.map.as_ref().is_some_and(|m| m.inside(x, y)),
            "Script reference outside the map"
        );
        self.studio.review.working();
        self.studio.cam.remember(&self.d);
        self.tool(0);
        self.d.center(x, y);
        self.location = (x, y);
        self.studio.tile = Some((x, y));
        self.studio.hidden = false;
        self.studio.prefs.inspector = true;
        self.studio.narrow = Some((false, true));
        self.studio.layer_tab = false;
        self.dirty = true;
        self.status = format!("Script reference · {x}, {y}");
        if let (Some(proto), Some(slot)) = (proto, index) {
            let m = self.d.map.as_mut().unwrap();
            let object =
                crate::commands_api::target(m, &mut self.d.assets, (x, y), Some(proto), Some(slot))
                    .context("The referenced object changed. Run Find uses again.")?;
            self.studio.selection.objects = vec![object];
            m.selected = Some(object);
        }
        Ok(())
    }
    pub(super) fn workspace(&mut self, ctx: &Ctx) {
        self.poll_test(ctx);
        self.poll_host(ctx);
        if self.studio.testing && ctx.input(|i| i.modifiers.shift && i.key_pressed(Key::F5)) {
            self.studio.test.stop();
        }
        if self.studio.review.original() && ctx.input(|i| i.key_pressed(Key::Escape)) {
            self.studio.review.working();
            self.dirty = true;
        }
        let old = (self.d.view.x, self.d.view.y);
        self.studio
            .cam
            .sync(&mut self.d, &mut self.studio.prefs.places);
        if old != (self.d.view.x, self.d.view.y) || self.d.view.hover.is_none() {
            self.location = (self.d.view.x, self.d.view.y);
        }
        self.recovery_tick(ctx);
        self.poll_checks(ctx);
        self.preload_library(ctx);
        let busy = self.workspace_busy();
        self.check_room(ctx, busy || ctx.wants_keyboard_input());
        if !busy && !ctx.wants_keyboard_input() {
            if ctx.input(|i| i.key_pressed(Key::Escape)) {
                if self.d.map.as_ref().is_some_and(|m| m.patrols.placing()) {
                    self.status = self
                        .d
                        .rollback()
                        .err()
                        .map(|e| e.to_string())
                        .unwrap_or_default();
                    self.dirty = true;
                }
                if self.studio.gesture {
                    self.end_stroke(true);
                }
                self.tool(0);
            }
            if ctx.input(|i| i.key_pressed(Key::Tab)) {
                self.studio.hidden = !self.studio.hidden;
            }
            if !self.studio.gesture && !self.d.history.in_transaction() {
                let mods = ctx.input(|i| i.modifiers);
                let key = |key| ctx.input(|i| i.key_pressed(key));
                if key(Key::M) && mods.command && self.d.campaign() {
                    self.open_atlas();
                }
                if key(Key::P) && mods.command {
                    self.studio.quick.show(mods.shift);
                }
                if key(Key::F5) && !mods.shift && !self.studio.testing {
                    self.play(mods.command);
                }
                if key(Key::F7) {
                    self.validate_map();
                }
                if key(Key::F8) {
                    self.next_issue();
                }
                if self.studio.review.original() {
                    self.camera_keys(ctx);
                } else {
                    self.workspace_shortcuts(ctx);
                    if mods.command && !mods.alt {
                        if key(Key::Z) || key(Key::Y) {
                            self.history_action(mods.shift || key(Key::Y));
                        }
                        if key(Key::S) {
                            self.save();
                        }
                        if key(Key::O) {
                            self.execute(ctx, 40004, String::new());
                        }
                        if key(Key::N) {
                            self.request(ctx, Action::New);
                        }
                    }
                    if let Err(e) = self.selection_keys(ctx) {
                        self.status = format!("{e:#}");
                    }
                    if !(mods.alt
                        && !self.studio.selection.objects.is_empty()
                        && (key(Key::ArrowLeft) || key(Key::ArrowRight)))
                    {
                        self.camera_keys(ctx);
                    }
                }
            }
        }
        let t = self.palette.tool();
        let variant = self.palette.appearances[t];
        self.workspace_content(ctx);
        if self.palette.appearances[t] != variant {
            self.studio.selection.reset_tool();
            self.clear_drag();
        }
        self.recovery_dialog(ctx);
        self.quick_dialog(ctx);
        self.atlas_dialog(ctx);
        self.jump_dialog(ctx);
        self.pick_stack(ctx);
        if self.studio.wide_map {
            let mut open = true;
            egui::Window::new("Map overview")
                .default_width(430.)
                .open(&mut open)
                .show(ctx, |ui| self.overview(ui));
            self.studio.wide_map = open;
        }
    }

    fn history_action(&mut self, redo: bool) {
        self.studio.selection.clear();
        let result = if redo { self.d.redo() } else { self.d.undo() };
        self.status = result.err().map(|e| e.to_string()).unwrap_or_default();
        self.clear_drag();
    }

    pub(super) fn end_stroke(&mut self, cancel: bool) {
        if std::mem::take(&mut self.studio.gesture) {
            let changed = if cancel {
                self.d.rollback()
            } else {
                self.d.commit_transaction()
            };
            if let Err(e) = changed {
                self.status = format!("{e:#}");
            }
        }
        self.clear_drag();
    }
    pub(super) fn studio_stroke(
        &mut self,
        p: Tile,
        mouse: &egui::PointerState,
        mods: egui::Modifiers,
    ) {
        let pressed = mouse.primary_pressed();
        let released = mouse.primary_released();
        let t = self.palette.tool();
        let pos = self.d.view.pick(p.0, p.1);
        if !self.d.map.as_ref().is_some_and(|m| m.inside(pos.0, pos.1)) {
            self.dirty |= self.studio.decor.clear(&mut self.d.view);
            if self.studio.gesture {
                self.end_stroke(true);
            }
            return;
        }
        if !self.d.map.as_ref().is_some_and(|m| m.patrols.placing()) {
            if t == 2 && self.studio.decor.active {
                if let Err(e) = self.scatter_input(pos, mouse) {
                    self.status = e.to_string();
                    self.studio.decor.clear(&mut self.d.view);
                    self.dirty = true;
                }
                return;
            }
            if palette::tool_kind(t).is_some() {
                if let Err(e) = self.placement_input(p, mouse, mods) {
                    self.status = format!("{e:#}");
                }
                return;
            }
            if t == 0 && self.stroke.start.is_none() {
                match self.select_input(p, mouse, mods) {
                    Ok(true) => return,
                    Err(e) => {
                        self.status = format!("{e:#}");
                        return;
                    }
                    _ => {}
                }
            }
        }
        if pressed {
            self.studio.tile = Some(pos);
            if t == 0 && self.d.renderer.hit(&self.d.view, p.0, p.1).is_none() {
                if let Some(m) = &mut self.d.map {
                    m.selected = None;
                    if !m.has_script(&mut self.d.assets, pos.0, pos.1)
                        && self.d.renderer.light_at(&self.d.view, p.0, p.1).is_none()
                        && m.jump(pos.0, pos.1).is_none()
                        && m.light(&mut self.d.assets, pos.0, pos.1).is_none()
                    {
                        return;
                    }
                }
            }
            if !matches!(t, 0 | 16 | 21) {
                if let Err(e) = self.d.begin_transaction(NAMES[t]) {
                    self.status = e.to_string();
                    return;
                }
                self.studio.gesture = true;
            }
        }
        if !pressed && self.stroke.start.is_none() {
            return;
        }
        if t == 0
            && released
            && self
                .stroke
                .moving
                .as_ref()
                .is_some_and(|v| v.start != p || v.copy)
        {
            if self.d.begin_transaction("Move selection").is_err() {
                self.clear_drag();
                return;
            }
            self.studio.gesture = true;
        }
        self.dirty = true;
        if let Err(e) = self.stroke(p, pressed, released, mods) {
            self.status = format!("{e:#}");
            self.end_stroke(true);
        } else if released {
            self.end_stroke(false);
        }
    }

    pub(super) fn studio_panels(&mut self, ctx: &Ctx) {
        let wide = ctx.screen_rect().width() > 910.;
        let compact = ctx.screen_rect().width() < 740.;
        if wide {
            self.studio.narrow = None;
        }
        egui::TopBottomPanel::top("workspace").show(ctx, |ui| {
            if self.studio.review.original() {
                ui.horizontal(|ui| {
                    ui.heading(self.studio.review.heading());
                    if ui.button("Return to edited map   Esc").clicked() {
                        self.studio.review.working();
                        self.dirty = true;
                    }
                });
                ui.disable();
            } else {
                self.top_menu(ui);
            }
            if self.d.map.is_none() {
                return;
            }
            ui.separator();
            use toolbar::Icon;
            let width = ui.available_width();
            let labels = width >= if self.d.campaign() { 1210. } else { 1110. };
            let actions = width >= 790.;
            egui::ScrollArea::horizontal()
                .id_salt("actions")
                .show(ui, |ui| {
                    ui.horizontal(|ui| {
                        ui.spacing_mut().item_spacing.x = 3.;
                        let (icon, title) = if self.d.campaign() {
                            (Icon::Export, "Export")
                        } else {
                            (Icon::Save, "Save")
                        };
                        if icon
                            .button(ui, title, actions, false, true)
                            .on_hover_text(format!("{title}    Ctrl+S"))
                            .clicked()
                        {
                            self.save();
                        }
                        let last = self
                            .d
                            .history
                            .actions()
                            .next_back()
                            .map(|(s, _)| s.to_owned());
                        let next = self.d.history.next_redo().map(str::to_owned);
                        for (redo, icon, name, key, label) in [
                            (false, Icon::Undo, "Undo", "Ctrl+Z", last),
                            (true, Icon::Redo, "Redo", "Ctrl+Y", next),
                        ] {
                            if icon
                                .button(ui, name, labels, false, label.is_some())
                                .on_hover_text(format!(
                                    "{name}    {key}\n{}",
                                    label.unwrap_or_default()
                                ))
                                .clicked()
                            {
                                self.history_action(redo);
                            }
                        }
                        ui.separator();
                        for (t, icon, name, hint) in [
                            (
                                0,
                                Icon::Select,
                                "Select",
                                "Click to select · Shift adds · Alt lists stacked objects",
                            ),
                            (
                                1,
                                Icon::Ground,
                                "Terrain",
                                "Paint ground · Ctrl+wheel changes brush size",
                            ),
                            (
                                4,
                                Icon::Build,
                                "Build",
                                "Drag to draw a room · Shift for a wall",
                            ),
                            (
                                2,
                                Icon::Tree,
                                "Scenery",
                                "Place scenery or paint a collection",
                            ),
                            (
                                9,
                                Icon::Chest,
                                "Objects",
                                "Place containers · R rotates · Esc returns to selection",
                            ),
                            (8, Icon::Actor, "NPCs", "Place a character"),
                            (6, Icon::Light, "Lights", "Choose a light and its colour"),
                            (
                                21,
                                Icon::Script,
                                "Scripts",
                                "Attach or inspect a tile script",
                            ),
                            (3, Icon::Erase, "Erase", "Remove objects"),
                        ] {
                            if icon
                                .button(ui, name, labels, self.palette.tool() == t, true)
                                .on_hover_text(format!("{name} · {hint}"))
                                .clicked()
                            {
                                self.tool(t);
                            }
                        }
                        ui.separator();
                        if Icon::Plan
                            .button(ui, "Top down", actions, self.d.view.top_down, true)
                            .on_hover_text("Switch between isometric and top-down views")
                            .clicked()
                        {
                            self.studio.cam.remember(&self.d);
                            self.d.view.top_down ^= true;
                            self.d.view.shift = (0, 0);
                            self.dirty = true;
                        }
                        if self.studio.testing {
                            let s = self.studio.test.status();
                            let label = if s.phase == "Copying" {
                                format!("Copying {}  ·  Stop", s.files)
                            } else if let Some(receipt) =
                                s.purchase.as_deref().filter(|_| s.phase == "Playing")
                            {
                                format!("Purchase · {receipt}  ·  Stop")
                            } else {
                                format!("{}  ·  Stop", s.phase)
                            };
                            if ui
                                .button(label)
                                .on_hover_text("Stop test    Shift+F5")
                                .clicked()
                            {
                                self.studio.test.stop();
                            }
                        } else if Icon::Play
                            .button(ui, "Test", actions, false, true)
                            .on_hover_text(
                                "F5 at view centre · Ctrl+F5 at cursor · Project for options",
                            )
                            .clicked()
                        {
                            self.play(false);
                        }
                        if self.d.campaign()
                            && Icon::World
                                .button(ui, "World map", actions, false, true)
                                .on_hover_text("Browse landmarks    Ctrl+M")
                                .clicked()
                        {
                            self.open_atlas();
                        }
                        if Icon::Grid
                            .button(ui, "Grid", labels, self.d.view.grid, true)
                            .on_hover_text("Toggle tile grid")
                            .clicked()
                        {
                            self.d.view.grid ^= true;
                            self.dirty = true;
                        }
                    })
                });
            ui.separator();
            self.map_tabs(ui);
        });
        if self.d.map.is_none() {
            egui::CentralPanel::default().show(ctx, |_| {});
            return;
        }
        egui::TopBottomPanel::bottom("footer").show(ctx, |ui| {
            ui.horizontal(|ui| {
                let (x, y) = self.location;
                if ui
                    .button(format!("{x}, {y}"))
                    .on_hover_text("Go to tile   Ctrl+G")
                    .clicked()
                {
                    self.studio.cam.jump = Some((x, y));
                }
                if !compact {
                    ui.weak(format!("Sector {} / {}", x >> 6, y >> 6));
                }
                ui.separator();
                if ui.button("-").clicked() {
                    self.studio.cam.zoom = (self.studio.cam.zoom / 1.25).max(0.25);
                }
                if ui
                    .button(format!("{:.0}%", self.studio.cam.zoom * 100.))
                    .on_hover_text("Reset zoom   Ctrl+0")
                    .clicked()
                {
                    self.studio.cam.zoom = 1.;
                }
                if ui.button("+").clicked() {
                    self.studio.cam.zoom = (self.studio.cam.zoom * 1.25).min(4.);
                }
                ui.toggle_value(&mut self.studio.prefs.bottom, "Activity");
                if let Some(host) = &self.studio.host {
                    if ui
                        .button(if host.offer.is_some() {
                            "Review proposal"
                        } else {
                            "Sharing"
                        })
                        .clicked()
                    {
                        self.show_agents();
                    }
                }
                self.problem_button(ui);
                let (lib, inspect) = self.studio.visible_sides(wide, self.house);
                for (inspector, label, visible) in
                    [(false, "Library", lib), (true, "Inspector", inspect)]
                {
                    if ui.selectable_label(visible, label).clicked() {
                        self.studio.show_side(inspector, wide, !visible);
                    }
                }
                if ui
                    .add(
                        egui::Label::new(if self.status.is_empty() {
                            NAMES[self.palette.tool()]
                        } else {
                            &self.status
                        })
                        .truncate()
                        .sense(egui::Sense::click()),
                    )
                    .on_hover_text(&self.status)
                    .clicked()
                {
                    self.status.clear();
                }
            });
        });
        if !self.studio.hidden && self.studio.prefs.bottom {
            let panel = egui::TopBottomPanel::bottom("activity")
                .resizable(true)
                .default_height(self.studio.prefs.height)
                .height_range(74.0..=320.)
                .show(ctx, |ui| self.activity(ui));
            self.studio.prefs.height = panel.response.rect.height();
        }
        if !self.studio.hidden {
            let swap = self.studio.prefs.swap;
            let (lib, inspect) = self.studio.visible_sides(wide, self.house);
            for (index, show) in [(0, lib), (1, inspect)] {
                if !show {
                    continue;
                }
                let left = (index == 0) ^ swap;
                let id = if left { "studio-left" } else { "studio-right" };
                let panel = if left {
                    egui::SidePanel::left(id)
                } else {
                    egui::SidePanel::right(id)
                };
                let width = if index == 0 {
                    self.studio.prefs.left
                } else {
                    self.studio.prefs.right
                };
                let response = panel
                    .default_width(width)
                    .width_range(174.0..=440.)
                    .resizable(true)
                    .show(ctx, |ui| {
                        if self.studio.review.original() {
                            ui.disable();
                        }
                        if index == 0 {
                            self.library(ui);
                        } else {
                            self.properties(ui);
                        }
                    });
                let w = response.response.rect.width();
                if index == 0 {
                    self.studio.prefs.left = w;
                } else {
                    self.studio.prefs.right = w;
                }
            }
        }
        egui::CentralPanel::default()
            .frame(egui::Frame::NONE)
            .show(ctx, |ui| self.viewport(ui));
    }
    fn top_menu(&mut self, ui: &mut Ui) {
        let mut chosen = None;
        egui::menu::bar(ui, |ui| {
            for (i, name) in [
                "File", "Edit", "View", "Tools", "Scripts", "Project", "Help",
            ]
            .iter()
            .enumerate()
            {
                ui.menu_button(*name, |ui| {
                    if i == 0
                        && self.d.archive_target().ok().flatten().is_some()
                        && ui
                            .add_enabled(
                                !self.has_edits(),
                                egui::Button::new("Pack saved module..."),
                            )
                            .clicked()
                    {
                        chosen = Some((40180, String::new()));
                        ui.close_menu();
                    }
                    match i {
                        0 if self.controls.entries.is_empty() => {
                            if ui.button("Load WorldEd resources...").clicked() {
                                ui.close_menu();
                                if let Some(path) = rfd::FileDialog::new()
                                    .set_title("Select WorldEd.exe 1.0.7.4")
                                    .pick_file()
                                {
                                    self.controls.load(Some(&path));
                                    self.status = if self.controls.data.is_empty() {
                                        "Expected WorldEd.exe 1.0.7.4".into()
                                    } else {
                                        "WorldEd resources loaded".into()
                                    };
                                }
                            }
                            for (id, label) in [
                                (40179, "Choose module…"),
                                (40003, "New map…"),
                                (40004, "Open map…"),
                                (40005, "Save"),
                                (40007, "Revert..."),
                                (40006, "Save as…"),
                                (40002, "Exit"),
                            ] {
                                let enabled = match id {
                                    40003 | 40006 => !self.d.campaign(),
                                    40007 => {
                                        !self.d.untitled && self.d.map.is_some() && !self.house
                                    }
                                    _ => true,
                                };
                                if ui.add_enabled(enabled, egui::Button::new(label)).clicked() {
                                    chosen = Some((id, label.to_owned()));
                                    ui.close_menu();
                                }
                            }
                        }
                        1 => {
                            if ui.button("Search project   Ctrl+P").clicked() {
                                self.studio.quick.show(false);
                                ui.close_menu();
                            }
                            if ui.button("Commands   Ctrl+Shift+P").clicked() {
                                self.studio.quick.show(true);
                                ui.close_menu();
                            }
                            ui.menu_button("Clipboard and prefabs", |ui| {
                                if let Err(e) = self.prefab_menu(ui) {
                                    self.status = format!("{e:#}");
                                }
                            });
                            if ui.button("Undo     Ctrl+Z").clicked() {
                                self.history_action(false);
                                ui.close_menu();
                            }
                            if ui.button("Redo     Ctrl+Y").clicked() {
                                self.history_action(true);
                                ui.close_menu();
                            }
                            ui.separator();
                        }
                        2 => {
                            if ui.button("Go to tile…      Ctrl+G").clicked() {
                                self.studio.cam.jump = Some(self.location);
                                ui.close_menu();
                            }
                            if self.controls.entries.is_empty() {
                                let v = &mut self.d.view;
                                for (label, value) in [
                                    ("Crosshair", &mut v.crosshair),
                                    ("Sectors", &mut v.sectors),
                                    ("Tile blockers", &mut v.blockers),
                                    ("Waypoints", &mut v.waypoints),
                                    ("Game window", &mut v.game_window),
                                    ("Ambient lighting", &mut v.ambient),
                                ] {
                                    self.dirty |= ui.checkbox(value, label).changed();
                                }
                            }
                            if self.d.campaign() && ui.button("World map…    Ctrl+M").clicked() {
                                self.open_atlas();
                                ui.close_menu();
                            }
                            ui.menu_button("Bookmarks", |ui| self.bookmarks(ui));
                            ui.separator();
                            for (dark, label) in [(false, "Light theme"), (true, "Dark theme")] {
                                if ui
                                    .radio_value(&mut self.studio.prefs.dark, dark, label)
                                    .clicked()
                                {
                                    self.studio.theme(ui.ctx());
                                    self.studio.persist();
                                    ui.ctx().request_repaint();
                                    ui.close_menu();
                                }
                            }
                            ui.separator();
                            for (label, flush) in [
                                ("Refresh view    U", false),
                                ("Reload clean sectors    Shift+U", true),
                            ] {
                                if ui.button(label).clicked() {
                                    self.refresh_cache(flush);
                                    ui.close_menu();
                                }
                            }
                            ui.menu_button("Workspace", |ui| {
                                let wide = ui.ctx().screen_rect().width() > 910.;
                                let (mut lib, mut inspect) =
                                    self.studio.visible_sides(wide, self.house);
                                if ui.checkbox(&mut lib, "Library").changed() {
                                    self.studio.show_side(false, wide, lib);
                                }
                                if ui.checkbox(&mut inspect, "Inspector").changed() {
                                    self.studio.show_side(true, wide, inspect);
                                }
                                let p = &mut self.studio.prefs;
                                ui.checkbox(&mut p.bottom, "Activity");
                                ui.checkbox(&mut p.swap, "Swap side panels");
                                if ui
                                    .add(
                                        egui::Slider::new(&mut p.scale, 0.8..=1.5).text("UI scale"),
                                    )
                                    .changed()
                                {
                                    ui.ctx().set_zoom_factor(p.scale);
                                }
                                ui.checkbox(&mut p.azerty, "ZQSD instead of WASD");
                                ui.add(
                                    egui::Slider::new(&mut p.speed, 100.0..=1800.)
                                        .text("Pan speed"),
                                );
                                ui.add(
                                    egui::Slider::new(&mut p.edge, 0.0..=1400.).text("Edge speed"),
                                );
                            });
                            ui.separator();
                        }
                        3 => {
                            if ui
                                .add_enabled(
                                    self.d.map.is_some()
                                        && !self.d.campaign()
                                        && !self.navigation_busy(),
                                    egui::Button::new("Sector terrain..."),
                                )
                                .on_hover_text(
                                    "Paint base terrain in module sectors without authored data",
                                )
                                .clicked()
                            {
                                match widgets::Terrain::open(&mut self.d) {
                                    Ok(t) => self.terrain = Some(t),
                                    Err(e) => self.status = format!("{e:#}"),
                                }
                                ui.close_menu();
                            }
                            if self.controls.entries.is_empty()
                                && ui.button("Export terrain bitmap...").clicked()
                            {
                                chosen = Some((40175, String::new()));
                                ui.close_menu();
                            }
                            for (group, items) in TABS {
                                ui.menu_button(group, |ui| {
                                    for &t in items {
                                        if ui
                                            .selectable_label(self.palette.tool() == t, NAMES[t])
                                            .clicked()
                                        {
                                            self.tool(t);
                                            ui.close_menu();
                                        }
                                    }
                                });
                            }
                            ui.separator();
                        }
                        4 => {
                            if ui.button("Open ScrEditor").clicked() {
                                if let Err(e) = self.d.launch_scripts() {
                                    self.status = e.to_string();
                                }
                                ui.close_menu();
                            }
                            if ui.button("Tile script").clicked() {
                                self.tool(21);
                                ui.close_menu();
                            }
                        }
                        5 => {
                            self.test_menu(ui);
                            if ui.button("Agent proposals…").clicked() {
                                self.show_agents();
                                ui.close_menu();
                            }
                            if ui.button("Check map    F7").clicked() {
                                self.validate_map();
                                ui.close_menu();
                            }
                            if ui.button("Next problem    F8").clicked() {
                                self.next_issue();
                                ui.close_menu();
                            }
                            if ui.button("Compare changes…").clicked() {
                                self.studio.bottom = 1;
                                self.studio.prefs.bottom = true;
                                self.studio.hidden = false;
                                ui.close_menu();
                            }
                            if ui.button("Module…").clicked() {
                                chosen = Some((40179, String::new()));
                                ui.close_menu();
                            }
                            for (id, label) in document::MODES {
                                if ui.button(label).clicked() {
                                    self.request(ui.ctx(), Action::Campaign(id == 41002));
                                    ui.close_menu();
                                }
                            }
                        }
                        6 => {
                            ui.label(TITLE);
                            ui.label(format!(
                                "worlded-renaissance-v2 {}",
                                env!("CARGO_PKG_VERSION")
                            ));
                            ui.label("Pan with the middle button, Space + drag or the keypad.");
                            ui.label("Tab hides panels. Alt + Left / Right revisits views.");
                            ui.label("Use Ctrl + a digit to store a view.");
                        }
                        _ => {}
                    }
                    if let Some(entry) = self.controls.entries.get(i).filter(|_| i < 4) {
                        commands::tree(ui, &entry.children, self, &mut chosen);
                    }
                });
            }
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                ui.weak(if self.house {
                    "Edwin Harrow"
                } else {
                    &self.d.module
                });
            });
        });
        if let Some((id, name)) = chosen {
            self.execute(ui.ctx(), id, name);
        }
    }

    fn map_tabs(&mut self, ui: &mut Ui) {
        let mut choose = None;
        let mut close = None;
        let mut names = self
            .studio
            .tabs
            .iter()
            .map(|(name, tab)| (name.clone(), tab.map.has_edits(), false))
            .collect::<Vec<_>>();
        if let Some(m) = &self.d.map {
            names.push((m.info.name.clone(), m.has_edits(), true));
        }
        names.sort();
        egui::ScrollArea::horizontal()
            .id_salt("maps")
            .show(ui, |ui| {
                ui.horizontal(|ui| {
                    for (name, dirty, active) in names {
                        if ui
                            .selectable_label(
                                active,
                                format!("{name}{}", if dirty { " *" } else { "" }),
                            )
                            .clicked()
                            && !active
                        {
                            choose = Some(name.clone());
                        }
                        if !active
                            && !dirty
                            && ui.small_button("x").on_hover_text("Close tab").clicked()
                        {
                            close = Some(name);
                        }
                    }
                    ui.menu_button("+  Open map", |ui| {
                        egui::ScrollArea::vertical()
                            .max_height(380.)
                            .show(ui, |ui| {
                                for m in &self.d.maps {
                                    if ui.button(&m.name).clicked() {
                                        choose = Some(m.name.clone());
                                        ui.close_menu();
                                    }
                                }
                            });
                    });
                })
            });
        if let Some(name) = close {
            self.studio.tabs.remove(&name);
        }
        if let Some(name) = choose {
            self.request(ui.ctx(), Action::Load(name));
        }
    }

    fn properties(&mut self, ui: &mut Ui) {
        ui.horizontal(|ui| {
            ui.selectable_value(&mut self.studio.layer_tab, false, "Properties");
            ui.selectable_value(&mut self.studio.layer_tab, true, "Layers");
        });
        ui.separator();
        egui::ScrollArea::vertical()
            .id_salt("property-list")
            .show(ui, |ui| {
                if self.house && !self.studio.layer_tab {
                    self.house_guide(ui);
                    ui.separator();
                }
                if self.studio.layer_tab {
                    let v = &mut self.d.view;
                    use map::layers::Layer;
                    ui.horizontal_wrapped(|ui| {
                        if ui
                            .selectable_label(v.focus.is_none(), "All")
                            .on_hover_text("Leave single-layer view")
                            .clicked()
                        {
                            v.focus = None;
                            self.dirty = true;
                        }
                        self.dirty |= ui
                            .checkbox(&mut v.dim, "Dim others")
                            .on_hover_text(
                                "Keep other layers faintly visible while focusing a layer",
                            )
                            .changed();
                    });
                    ui.separator();
                    egui::Grid::new("layer-access")
                        .num_columns(3)
                        .spacing(vec2(8., 4.))
                        .show(ui, |ui| {
                            ui.weak("Show");
                            ui.weak("Lock");
                            ui.weak("Focus");
                            ui.end_row();
                            for l in Layer::ALL {
                                self.dirty |= ui
                                    .checkbox(v.layer(l), "")
                                    .on_hover_text(format!("Show {}", l.name()))
                                    .changed();
                                let mut locked = v.locks.has(l);
                                if ui
                                    .checkbox(&mut locked, "")
                                    .on_hover_text(format!("Protect {} from edits", l.name()))
                                    .changed()
                                {
                                    v.locks.set(l, locked);
                                }
                                if ui
                                    .selectable_label(v.focus == Some(l), l.name())
                                    .on_hover_text("Click to isolate or return to all layers")
                                    .clicked()
                                {
                                    v.focus = (v.focus != Some(l)).then_some(l);
                                    self.dirty = true;
                                }
                                ui.end_row();
                            }
                        });
                    ui.separator();
                    if ui.button("Unlock all").clicked() {
                        v.locks = Default::default();
                    }
                    if v.focus.is_some() {
                        ui.weak("Click the active layer again to restore the previous view.");
                    }
                } else {
                    let p = &mut self.palette;
                    let t = p.tool();
                    ui.heading(NAMES[t]);
                    if !p.rows.is_empty() {
                        ui.horizontal_wrapped(|ui| {
                            if ui.button("Browse...").clicked() {
                                p.selected = p.variant();
                                let size = if matches!(t, 1 | 6) { 18 } else { 10 };
                                p.page = Some(p.selected / size * size);
                            }
                            if matches!(t, 4 | 12) {
                                for (label, forward) in [("Previous", false), ("Next", true)] {
                                    if ui
                                        .button(label)
                                        .on_hover_text("Hold Ctrl to step by ten")
                                        .clicked()
                                    {
                                        if let Some(i) = palette::step_art(
                                            t,
                                            &p.rows,
                                            p.variant(),
                                            forward,
                                            ui.input(|i| i.modifiers.command),
                                        ) {
                                            p.variants[t] = i;
                                        }
                                    }
                                }
                            }
                        });
                        if t == 12 {
                            ui.weak(format!("Facade {}", crate::assets::facade_index(p.art())));
                        }
                    }
                    if let Some((_, name)) = p.rows.get(p.variant()) {
                        ui.label(name);
                    }
                    let mut edit = false;
                    if let Some(&j) = p.ids.get(p.variant()) {
                        let proto = &p.protos[j];
                        ui.weak(format!("Prototype {}   /   {}", proto.id, proto.category));
                        ui.horizontal_wrapped(|ui| {
                            if ui.button("Variants").clicked() {
                                p.alternates =
                                    Some(palette::appearances(&mut self.d.assets, proto));
                                if p.alternates.as_ref().is_some_and(|r| !r.is_empty()) {
                                    p.selected = 0;
                                    p.page = Some(0);
                                } else {
                                    p.alternates = None;
                                }
                            }
                            edit = ui
                                .button(if self.d.campaign() {
                                    "View prototype"
                                } else {
                                    "Edit prototype"
                                })
                                .on_hover_text("Module defaults shared by all instances")
                                .clicked();
                        });
                    }
                    if edit {
                        if let Err(e) = self.prototype() {
                            self.status = e.to_string();
                        }
                    }
                    if t == 6 {
                        let [r, g, b] = self.light;
                        if ui
                            .button(
                                egui::RichText::new("Light color...")
                                    .color(
                                        if u16::from(r) + u16::from(g) * 2 + u16::from(b) > 510 {
                                            Color32::BLACK
                                        } else {
                                            Color32::WHITE
                                        },
                                    )
                                    .background_color(Color32::from_rgb(r, g, b)),
                            )
                            .clicked()
                        {
                            self.controls.color = Color32::from_rgb(r, g, b);
                            self.edit = Some(6);
                        }
                    }
                    if t == 19
                        && ui
                            .button(format!("Gold amount: {}...", self.gold))
                            .clicked()
                    {
                        self.controls.pending_gold = self.gold;
                        self.edit = Some(19);
                    }
                    if t == 4 {
                        self.room_controls(ui);
                    } else if matches!(t, 5 | 11 | 14) {
                        self.opening_controls(ui);
                    }
                    ui.separator();
                    let (x, y) = self.studio.tile.unwrap_or((self.d.view.x, self.d.view.y));
                    ui.strong(format!("Tile {x}, {y}"));
                    if let Some(m) = &mut self.d.map {
                        if let Some(art) = m.tile(&mut self.d.assets, x, y) {
                            ui.monospace(format!("Art  {art:#010x}"));
                        }
                        let script = document::ScriptData::read(m, &mut self.d.assets, x, y);
                        if let Some(o) = m.selected {
                            ui.label(format!("Object #{}   {}, {}", o.proto, o.x, o.y));
                            ui.label(format!("Offset   {} / {}", o.offset_x, o.offset_y));
                        }
                        if ui
                            .button(if script.id == 0 {
                                "Attach script…".into()
                            } else {
                                format!("Script #{}…", script.id)
                            })
                            .clicked()
                        {
                            self.pending = Some(Action::Marker((x, y), Marker::tile(script)));
                        }
                    }
                }
                if !self.studio.layer_tab {
                    if let Err(e) = self.property_list(ui) {
                        ui.colored_label(ui.visuals().error_fg_color, e.to_string());
                    }
                }
                ui.separator();
                ui.horizontal(|ui| {
                    ui.strong("Overview");
                    ui.toggle_value(&mut self.studio.wide_map, "Expand");
                    if self.d.campaign()
                        && ui
                            .button("World map")
                            .on_hover_text("Browse landmarks    Ctrl+M")
                            .clicked()
                    {
                        self.open_atlas();
                    }
                });
                if !self.studio.wide_map {
                    self.overview(ui);
                }
            });
    }
    fn activity(&mut self, ui: &mut Ui) {
        ui.set_min_height(ui.available_height());
        ui.horizontal_wrapped(|ui| {
            for (i, label) in [
                "History",
                "Changes",
                "Scripts",
                "Problems",
                "Access",
                "Script trace",
                "Agents",
            ]
            .iter()
            .enumerate()
            {
                ui.selectable_value(&mut self.studio.bottom, i, *label);
            }
        });
        egui::ScrollArea::vertical()
            .id_salt(("activity", self.studio.bottom))
            .auto_shrink([false, false])
            .show(ui, |ui| match self.studio.bottom {
                0 => {
                    for (label, time) in self.d.history.actions().rev() {
                        ui.label(format!(
                            "{label}    •    {} s ago",
                            time.elapsed().unwrap_or_default().as_secs()
                        ));
                    }
                }
                1 => self.review_panel(ui),
                3 => self.problems(ui),
                4 => self.path_panel(ui),
                5 => self.trace_panel(ui),
                6 => self.agent_panel(ui),
                _ => {
                    if ui.button("Open ScrEditor").clicked() {
                        if let Err(e) = self.d.launch_scripts() {
                            self.status = e.to_string();
                        }
                    }
                }
            });
    }
}

impl Editor {
    fn trace_panel(&mut self, ui: &mut Ui) {
        let s = &mut self.studio;
        let trace = match s.test.trace() {
            Ok(Some(t)) => s.paused.clone().unwrap_or(t),
            Ok(None) => {
                ui.label("Start a test with F5 to inspect script execution.");
                return;
            }
            Err(e) => {
                ui.label(e.to_string());
                return;
            }
        };
        ui.horizontal_wrapped(|ui| {
            if s.paused.is_some() {
                if ui.button("Resume trace").clicked() {
                    s.paused = None;
                }
            } else if ui
                .button("Freeze trace")
                .on_hover_text("Hold this snapshot while the game continues")
                .clicked()
            {
                s.paused = Some(trace.clone());
            }
            ui.label("Global");
            ui.add(egui::DragValue::new(&mut s.watch_global).range(0..=1999));
            ui.monospace(format!(
                "= {}",
                trace.global(s.watch_global).unwrap_or_default()
            ));
            ui.label("Flag");
            ui.add(egui::DragValue::new(&mut s.watch_flag).range(0..=3199));
            ui.monospace(format!(
                "= {}",
                trace.flag(s.watch_flag).unwrap_or_default()
            ));
            ui.label("Script");
            ui.add(egui::DragValue::new(&mut s.watch_script).range(0..=99999))
                .on_hover_text("0 shows every script");
            if ui
                .add_enabled(
                    s.test.running() && s.watch_script > 0,
                    egui::Button::new("Reload"),
                )
                .clicked()
            {
                self.status = match s.test.reload(&mut self.d, s.watch_script, None) {
                    Ok(()) => format!("Queued script #{}", s.watch_script),
                    Err(e) => e.to_string(),
                };
            }
            if trace.reload > 0 {
                ui.label(format!("Reloaded #{} (v{})", trace.reload, trace.revision));
            } else if trace.reload < 0 {
                ui.colored_label(
                    ui.visuals().error_fg_color,
                    format!("Reload rejected for #{}", -trace.reload),
                );
            }
        });
        ui.separator();
        let mut shown = false;
        for e in trace
            .events
            .iter()
            .rev()
            .filter(|e| s.watch_script == 0 || e.id == s.watch_script)
        {
            shown = true;
            let name = crate::operations::ATTACHMENTS
                .get(e.attachment as usize)
                .copied()
                .unwrap_or("Script");
            ui.horizontal_wrapped(|ui| {
                if ui
                    .link(format!("#{}", e.id))
                    .on_hover_text("Open in ScrEditor")
                    .clicked()
                {
                    if let Err(err) = self.d.launch_resource(Some((e.id, false))) {
                        self.status = err.to_string();
                    }
                }
                ui.label(format!("{name} · line {}", e.line + 1));
                ui.label(crate::scripts::operation_name(0, e.condition));
                ui.strong(if e.passed { "then" } else { "else" });
                ui.label(crate::scripts::operation_name(1, e.action));
                ui.monospace(format!(
                    "Flags {:#010x}   Counters {:?}",
                    e.flags,
                    e.counters.to_le_bytes()
                ))
                .on_hover_text(format!("Local variables before the action  {:?}", e.locals));
            });
        }
        if !shown {
            ui.label("Waiting for matching script events…");
        }
    }
}

#[cfg(test)]
mod theme_tests {
    use super::*;
    #[test]
    fn narrow_panel_switches_in_one_click_and_preserves_wide_layout() {
        let mut ws = Workspace::default();
        assert_eq!(ws.visible_sides(false, true), (false, true));
        assert_eq!(ws.visible_sides(false, false), (true, false));
        ws.show_side(true, false, true);
        assert_eq!(ws.visible_sides(false, false), (false, true));
        ws.show_side(false, false, true);
        assert_eq!(ws.visible_sides(false, true), (true, false));
        assert_eq!(ws.visible_sides(true, true), (true, true));
    }

    #[test]
    fn chosen_theme_survives_restart_and_opposite_system_theme() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let path = temp.path().join("worlded.json");
        let mut editor = Editor::new(Document::open(temp.path(), "")?, vec![]);
        editor.studio.path = Some(path.clone());
        for (dark, system) in [(false, egui::Theme::Dark), (true, egui::Theme::Light)] {
            editor.studio.prefs.dark = dark;
            editor.studio.persist();
            editor.studio.prefs = serde_json::from_slice(&std::fs::read(&path)?)?;
            let ctx = Ctx::default();
            editor.studio.theme(&ctx);
            let _ = ctx.run(
                egui::RawInput {
                    system_theme: Some(system),
                    ..Default::default()
                },
                |ctx| {
                    assert_ne!(ctx.theme(), system);
                    assert_eq!(ctx.style().visuals.dark_mode, dark);
                },
            );
        }
        Ok(())
    }
}
