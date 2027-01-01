//! Map and viewport state shared by the Windows and portable frontends.
use crate::{
    assets::Assets,
    map::{self, Jump, Map, MapInfo},
    render::{Renderer, View},
};
use anyhow::{ensure, Context, Result};
use std::{
    fs,
    path::{Path, PathBuf},
};
pub const TITLE: &str = "Arcanum Renaissance World Editor";
pub(crate) const MODES: [(u32, &str); 2] = [
    (41001, "Open Arcanum campaign..."),
    (41002, "Edwin Harrow properties..."),
];
pub(crate) const START_CHOICES: [(u32, &str); 2] =
    [(41001, "Arcanum campaign"), (41002, "Edwin Harrow")];

pub struct Document {
    pub history: crate::history::History,
    pub root: PathBuf,
    pub module: String,
    pub assets: Assets,
    pub ground: map::ground::Ground,
    pub maps: Vec<MapInfo>,
    pub map: Option<Map>,
    pub untitled: bool,
    pub pending_pack: bool,
    pub view: View,
    pub renderer: Renderer,
    pub remembered: Option<Jump>,
    pub(crate) last_script: ScriptData,
    pub(crate) last_generator: i32,
}
impl Document {
    pub fn open(root: &Path, module: &str) -> Result<Self> {
        let mut assets = Assets::open(root, module)?;
        let maps = map::maps(&mut assets)?;
        let zoom = fs::read_to_string(root.join("worlded.cfg"))
            .unwrap_or_default()
            .lines()
            .find_map(|s| s.strip_prefix("worlded_zoom=")?.trim().parse::<i32>().ok())
            .unwrap_or(42)
            .clamp(12, 64);
        Ok(Self {
            history: Default::default(),
            root: root.to_owned(),
            module: module.to_owned(),
            ground: map::ground::Ground::load(&mut assets),
            assets,
            maps,
            map: None,
            untitled: false,
            pending_pack: false,
            view: View {
                zoom,
                ..Default::default()
            },
            renderer: Renderer::default(),
            remembered: None,
            last_script: ScriptData::initial(),
            last_generator: 0,
        })
    }
    pub(crate) fn open_campaign(root: &Path, house: bool) -> Result<Self> {
        let mut next = Self::open(root, "Arcanum")?;
        next.load(map::updates::housing::MAIN_MAP)?;
        if house {
            next.house_view();
        }
        Ok(next)
    }
    pub(crate) fn house_view(&mut self) {
        self.view.top_down = true;
        self.view.sectors = true;
        self.view.zoom = 12;
    }
    pub fn blank(&mut self) -> Result<()> {
        let info = MapInfo {
            id: 0,
            name: "untitled".into(),
            x: 2048,
            y: 2048,
        };
        self.select(Map::new(info, 4096, 4096, 0)?, true);
        Ok(())
    }
    pub fn select(&mut self, mut map: Map, new: bool) {
        // Game seconds used for death records span map changes.
        if let Some(previous) = &self.map {
            map.opened = previous.opened;
        }
        self.view.shift = (0, 0);
        self.view.plot = None;
        if let Ok((inside, outside)) =
            map::lighting::map_scheme(&mut self.assets, &map.info.name, 0, 12)
        {
            self.view.indoor = inside;
            self.view.outdoor = outside;
        }
        // Editor File > Open (0040DF00 -> 0046D030) centres the camera
        // via 0041EF00. Only the game loader 0046D7C0 follows the spawn.
        (self.view.x, self.view.y) = if new || self.campaign() {
            (map.info.x, map.info.y)
        } else {
            (map.width / 2, map.height / 2)
        };
        self.view.hover = None;
        self.view.placement = None;
        self.view.terrain_preview = None;
        self.view.hidden = None;
        self.view.preview = None;
        self.view.facade = None;
        self.map = Some(map);
        self.history.reset();
        self.untitled = new;
    }
    pub fn load(&mut self, name: &str) -> Result<()> {
        let info = self
            .maps
            .iter()
            .find(|i| i.name.eq_ignore_ascii_case(name))
            .context("Unknown map")?
            .clone();
        let map = Map::open(&mut self.assets, info)?;
        self.select(map, false);
        Ok(())
    }
    pub(crate) fn delete_map(&mut self, name: &str) -> Result<()> {
        ensure!(
            !self.campaign() && map::valid_name(&self.module),
            "Campaign resources are read-only"
        );
        let current = self.map.as_ref().context("No map")?;
        let info = self
            .maps
            .iter()
            .find(|m| m.name == name)
            .context("Unknown map")?;
        ensure!(
            current.info.id != 0
                && current.info.id != info.id
                && current.info.name.to_lowercase() != name.to_lowercase(),
            "Cannot delete current map."
        );
        map::registry::delete(
            &mut self.assets,
            &self.root.join("modules").join(&self.module),
            info,
        )?;
        self.pending_pack = true;
        self.maps.retain(|m| m.name != name);
        Ok(())
    }
    pub fn campaign(&self) -> bool {
        self.module.eq_ignore_ascii_case("Arcanum")
    }
    pub fn archive_target(&self) -> Result<Option<PathBuf>> {
        if !self.pending_pack
            || self.campaign()
            || matches!(
                self.module.to_lowercase().as_str(),
                "vormantown" | "vormantown (français)"
            )
        {
            return Ok(None);
        }
        let base = self.root.join("modules");
        let archive = format!("{}.dat", self.module);
        let mut target = base.join(&archive);
        for entry in fs::read_dir(&base)? {
            let entry = entry?;
            let name = entry.file_name();
            let name = name.to_string_lossy();
            if name.eq_ignore_ascii_case(&archive) {
                target = entry.path();
            }
            if (0..10).any(|n| name.eq_ignore_ascii_case(&format!("{}.patch{n}", self.module))) {
                return Ok(None);
            }
        }
        Ok(Some(target))
    }
    pub fn save(&mut self, name: Option<&str>) -> Result<()> {
        ensure!(
            !self.campaign(),
            "Export a campaign update instead of saving the original map"
        );
        ensure!(
            !self.history.in_transaction(),
            "Commit or roll back the transaction first"
        );
        let map = self.map.as_mut().context("No map")?;
        let dir = self.root.join("modules").join(&self.module);
        ensure!(!self.untitled || name.is_some(), "Missing map name");
        let name = name.filter(|s| self.untitled || !s.eq_ignore_ascii_case(&map.info.name));
        let history = if name.is_none() && !map.is_fresh() {
            map.check_disk(&dir)?;
            Some(self.history.before_save(map, &mut self.assets)?)
        } else {
            None
        };
        let result = map.save_registered(&mut self.assets, &dir, name);
        if !map.is_fresh() {
            self.untitled = false;
        }
        result?;
        self.pending_pack = true;
        if let Some(mut history) = history {
            history.after_save(map);
            self.history = history;
        } else {
            self.history.reset();
        }
        self.maps = map::maps(&mut self.assets)?;
        Ok(())
    }
    pub(crate) fn complete_route(&mut self) -> Result<()> {
        ensure!(self.history.in_transaction(), "No active route");
        let m = self.map.as_mut().context("No active map")?;
        if !m.patrols.has_destination() {
            return self.rollback();
        }
        match m.finish_patrol(&mut self.assets) {
            Ok(true) => self.commit_transaction(),
            other => {
                self.rollback()?;
                other?;
                anyhow::bail!("Waypoints invalid. Previous route restored.")
            }
        }
    }
    pub(crate) fn saved_version(&mut self) -> Result<Map> {
        let m = self.map.as_ref().context("Open a saved map first")?;
        ensure!(
            !self.untitled && !m.is_fresh(),
            "Save the new map before comparing changes"
        );
        m.check_disk(&self.root.join("modules").join(&self.module))?;
        let info = self
            .maps
            .iter()
            .find(|i| i.name.eq_ignore_ascii_case(&m.info.name))
            .cloned()
            .unwrap_or_else(|| m.info.clone());
        Map::open(&mut self.assets, info)
    }
    pub(crate) fn changes(&mut self) -> Result<Vec<map::layers::Change>> {
        let mut before = self.saved_version()?;
        self.map
            .as_mut()
            .unwrap()
            .changes_since(&mut before, &mut self.assets)
    }
    pub fn center(&mut self, x: i32, y: i32) {
        if let Some(map) = &self.map {
            self.view.shift = (0, 0);
            self.view.x = x.clamp(0, map.width - 1);
            self.view.y = y.clamp(0, map.height - 1);
        }
    }
}
pub(crate) struct JumpDialog {
    pub choices: Vec<(u32, String)>,
    pub dest: Jump,
    pub x: String,
    pub y: String,
}

impl JumpDialog {
    pub fn new(assets: &mut Assets, dest: Option<Jump>) -> Result<Self> {
        let choices = map::registry::destinations(assets)?;
        // 005774E8 is initially <this map>, 0, 0.
        let mut dest = dest.unwrap_or(Jump {
            map: -1,
            x: 0,
            y: 0,
            flags: 0,
        });
        if !choices.iter().any(|(id, _)| *id as i32 == dest.map) {
            dest.map = -1;
        }
        Ok(Self {
            choices,
            dest,
            x: dest.x.to_string(),
            y: dest.y.to_string(),
        })
    }
    pub fn destination(&self) -> Result<Jump> {
        let number = |s: &str| -> Result<i32> {
            if s.is_empty() {
                return Ok(0);
            }
            Ok(s.parse()?)
        };
        Ok(Jump {
            x: number(&self.x)?,
            y: number(&self.y)?,
            ..self.dest
        })
    }
}
pub fn keypad(key: u16, speed: i32) -> Option<(i32, i32)> {
    let (h, v) = [(8, 4), (20, 10), (28, 14), (56, 28)][speed.clamp(0, 3) as usize];
    Some(match key {
        104 => (0, v),
        105 => (-h - 4, v + 2),
        102 => (-h, 0),
        99 => (-h - 4, -v - 2),
        98 => (0, -v),
        97 => (h + 4, -v - 2),
        100 => (h, 0),
        103 => (h + 4, v + 2),
        _ => return None,
    })
}

pub fn pan(view: &mut View, width: i32, height: i32, (dx, dy): (i32, i32)) {
    // Preserve fractional tiles as a pixel residual. Even one slow step
    // must move the viewport, and repeated opposite steps must cancel.
    let (u, v) = (view.shift.0 + dx, view.shift.1 + dy);
    let z = view.size();
    let (tx, ty, scale) = if view.top_down {
        (u, -v, z)
    } else {
        (u - 2 * v, -u - 2 * v, 80)
    };
    let clamp = |tile: i32, delta: i32, limit: i32| {
        let p = (tile * scale + delta).clamp(0, (limit - 1) * scale);
        let rounded = (p + scale / 2) / scale;
        (rounded, p - rounded * scale)
    };
    let (x, a) = clamp(view.x, tx, width);
    let (y, b) = clamp(view.y, ty, height);
    view.x = x;
    view.y = y;
    view.shift = if view.top_down {
        (a, -b)
    } else {
        ((a - b) / 2, -(a + b) / 4)
    };
    view.hover = None;
}

pub fn script_editor() -> PathBuf {
    std::env::current_exe()
        .unwrap_or_default()
        .with_file_name(format!(
            "screditor-renaissance{}",
            std::env::consts::EXE_SUFFIX
        ))
}
impl Document {
    pub fn launch_scripts(&self) -> Result<()> {
        self.launch_resource(None)
    }
    pub fn launch_resource(&self, resource: Option<(i32, bool)>) -> Result<()> {
        let mut args = vec![];
        if let Some((id, dialogue)) = resource {
            ensure!(id > 0, "Choose a resource number");
            args.push(if dialogue {
                "--dialogue".to_string()
            } else {
                "--script".to_string()
            });
            args.push(id.to_string());
        }
        let path = self.root.join("modules").join(&self.module);
        ensure!(crate::map::valid_name(&self.module), "Choose a module");
        std::process::Command::new(script_editor())
            .args(args)
            .arg("--game")
            .arg(&self.root)
            .arg("--module")
            .arg(&self.module)
            .args((!self.campaign() && path.is_dir()).then_some(path))
            .spawn()?;
        Ok(())
    }
}

pub(crate) struct Move {
    pub sel: map::drag::Selection,
    pub start: (i32, i32),
    pub copy: bool,
}
impl Move {
    pub fn new(sel: map::drag::Selection, start: (i32, i32), ctrl: bool) -> Self {
        // 0040E720 checks Ctrl only when picking an object.
        Self {
            sel,
            start,
            copy: ctrl && matches!(sel, map::drag::Selection::Object(_)),
        }
    }
    pub fn dest(&self, v: &View, px: i32, py: i32) -> ((i32, i32), (i32, i32)) {
        let (x, y) = self.sel.location();
        let (u, w) = v.origin(x, y);
        let (dx, dy) = self.sel.offset();
        let (a, b) = (
            u + 40 + dx + px - self.start.0,
            w + 20 + dy + py - self.start.1,
        );
        let info = v.pick(a, b);
        let (s, t) = v.origin(info.0, info.1);
        (info, (a - s - 40, b - t - 20))
    }
}

pub(crate) fn lighting_title(cmd: u32) -> &'static str {
    if cmd == 40158 {
        "Select global lighting scheme"
    } else {
        "Select lighting scheme for sector"
    }
}

pub(crate) fn step_hour(value: i32, forward: bool) -> i32 {
    if forward && value < 23 {
        value + 1
    } else if !forward && value > 0 {
        value - 1
    } else {
        value
    }
}

pub(crate) fn sector_choices(
    assets: &mut Assets,
    cmd: u32,
    props: map::SectorProperties,
    default: String,
) -> Result<Vec<(u32, String)>> {
    let (path, current) = match cmd {
        40159 => ("rules/townmap.mes", [props.townmap, 0]),
        40158 | 40160 => ("rules/lighting schemes.mes", [props.light, 0]),
        40161 => ("sound/schemeindex.mes", [props.music, props.ambient]),
        _ => return Ok(Vec::new()),
    };
    // Town maps and lighting use the MES label verbatim, including ID 0.
    // Sound inserts "Default" before the sorted list (00560140).
    let sound = cmd == 40161;
    let mut options = Vec::new();
    if assets.contains(path) {
        let range = if sound { 1..=65535 } else { 0..=i32::MAX };
        options.extend(
            assets
                .table(path)?
                .range(range)
                .map(|(&id, s)| (id as u32, s.clone())),
        );
    }
    options.sort_by_cached_key(|(_, s)| s.to_lowercase());
    if !options.iter().any(|o| o.0 == 0) {
        options.insert(0, (0, default));
    }
    for id in current {
        if !options.iter().any(|o| o.0 == id as u32) {
            options.push((id as u32, id.to_string()));
        }
    }
    Ok(options)
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub(crate) struct ScriptData {
    pub id: i32,
    pub flags: u32,
    pub counters: [u8; 4],
}
impl ScriptData {
    pub fn initial() -> Self {
        Self {
            id: 1,
            ..Self::default()
        }
    }

    pub fn remember(self) -> Self {
        if self.id == 0 {
            Self::initial()
        } else {
            self
        }
    }

    pub fn read(m: &mut map::Map, a: &mut Assets, x: i32, y: i32) -> Self {
        let id = m.script(a, x, y).unwrap_or_default();
        let (flags, counters) = m.script_data(a, x, y).unwrap_or_default();
        Self {
            id,
            flags,
            counters,
        }
    }
    pub fn apply(self, m: &mut map::Map, a: &mut Assets, x: i32, y: i32) -> Result<()> {
        m.set_script(a, x, y, (self.id != 0).then_some(self.id))?;
        if self.id > 0 {
            m.set_script_data(a, x, y, self.flags, self.counters)?;
        }
        Ok(())
    }
}

pub(crate) fn export_selection(
    d: &mut Document,
    selection: Option<&std::collections::BTreeSet<String>>,
) -> Result<Option<PathBuf>> {
    use rfd::{MessageButtons, MessageDialog, MessageDialogResult};

    let m = d.map.as_mut().context("No active map")?;
    ensure!(!d.untitled, "Open a campaign map first");
    let Some(folder) = rfd::FileDialog::new()
        .set_title("Export Renaissance update to a new folder")
        .save_file()
    else {
        return Ok(None);
    };
    let id = folder
        .file_name()
        .and_then(|v| v.to_str())
        .context("Use a lowercase package ID for the new folder")?;
    let parent = folder
        .parent()
        .context("Missing parent folder")?
        .canonicalize()?;
    ensure!(
        !parent.starts_with(d.root.join("modules")) && !parent.starts_with(d.root.join("data")),
        "Export outside the installed module and game data"
    );
    let u = m.campaign_update(&mut d.assets, id)?;
    let u = if let Some(keys) = selection {
        u.selected(keys)?
    } else {
        u
    };
    if MessageDialog::new()
        .set_title("Export Renaissance update")
        .set_description(format!(
            "{id} · {}\n{}\n\n{}\nThe original map remains unchanged.",
            m.info.name,
            u.summary(),
            folder.display()
        ))
        .set_buttons(MessageButtons::OkCancel)
        .show()
        == MessageDialogResult::Ok
    {
        u.export(&folder)?;
        return Ok(Some(folder));
    }
    Ok(None)
}

use map::updates::{housing::Listing, Update};
use serde_json::Value;

pub(crate) struct HouseForm {
    pub data: Listing,
    pub update: Update,
    pub(crate) catalog: Value,
    path: PathBuf,
    pub error: String,
    pub sector: [u32; 2],
}

impl HouseForm {
    pub fn open(d: &mut Document) -> Result<Option<Self>> {
        ensure!(d.campaign(), "Open the Arcanum campaign first");
        let u = d
            .map
            .as_mut()
            .context("No active map")?
            .campaign_update(&mut d.assets, "housing.draft")?;
        let sector = u.house_sector()?;
        let exe = std::env::current_exe()?;
        let cwd = std::env::current_dir()?;
        let Some(path) = exe
            .ancestors()
            .skip(1)
            .chain(cwd.ancestors())
            .chain(d.root.ancestors())
            .map(|dir| dir.join("resources/house/catalog.json"))
            .find(|path| path.is_file())
            .or_else(|| {
                rfd::FileDialog::new()
                    .set_title("Select Renaissance resources/house/catalog.json")
                    .add_filter("Catalogue", &["json"])
                    .pick_file()
            })
        else {
            return Ok(None);
        };
        let catalog = serde_json::from_slice(&std::fs::read(&path)?)?;
        let data = Listing::suggest(&catalog)?;
        Ok(Some(Self {
            data,
            update: u,
            catalog,
            path,
            error: String::new(),
            sector,
        }))
    }
    pub fn validate(&self) -> Result<()> {
        self.update.validate_house(&self.catalog, &self.data)?;
        Ok(())
    }
    pub fn export(&self, d: &Document) -> Result<Option<PathBuf>> {
        let Some(folder) = rfd::FileDialog::new()
            .set_title("Choose a new contribution folder")
            .set_file_name(&self.data.id)
            .save_file()
        else {
            return Ok(None);
        };
        ensure!(
            serde_json::from_slice::<Value>(&std::fs::read(&self.path)?)? == self.catalog,
            "Catalogue changed. Reopen this form."
        );
        let parent = folder.parent().context("Missing parent")?.canonicalize()?;
        ensure!(
            !parent.starts_with(d.root.join("modules")) && !parent.starts_with(d.root.join("data")),
            "Export outside the installed game data"
        );
        self.update
            .export_house(&folder, &self.catalog, &self.data)?;
        Ok(Some(folder))
    }
}

#[cfg(test)]
mod dialog_tests {
    use super::*;

    #[test]
    fn delete_map_preserves_live_map_ids_and_masks_archived_files() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let root = temp.path();
        let dir = root.join("modules/Fixture");
        let mut d = Document::open(root, "Fixture")?;
        for name in ["Home", "Annex", "Last"] {
            d.blank()?;
            if name == "Home" {
                d.map.as_mut().unwrap().set_start(64, 64)?;
            }
            d.save(Some(name))?;
        }
        let extra = dir.join("maps/Annex/old.dat");
        fs::write(&extra, b"old")?;
        Assets::pack_module(root, "Fixture", false)?;
        let mut d = Document::open(root, "Fixture")?;
        d.blank()?;
        assert!(d.delete_map("Annex").is_err());
        d.load("Home")?;
        assert!(d.delete_map("Home").is_err());
        assert!(d.delete_map("../Save").is_err());
        d.delete_map("Annex")?;
        assert!(d.pending_pack && !extra.exists());
        assert!(!d.assets.contains("maps/Annex/map.prp"));
        let mut d = Document::open(root, "Fixture")?;
        assert!(d.load("Annex").is_err());
        assert_eq!(d.maps[1].id, 3);
        assert!(d.assets.table(map::registry::FILE)?[&5001].contains("*** Deleted Map ***"));
        d.blank()?;
        d.save(Some("Annex"))?;
        assert_eq!(d.map.as_ref().unwrap().info.id, 2);
        Assets::pack_module(root, "Fixture", true)?;
        fs::rename(&dir, root.join("loose"))?;
        let mut d = Document::open(root, "Fixture")?;
        assert!(!d.assets.contains("maps/Annex/old.dat"));
        assert!(!d.assets.contains("maps/annex.map.del"));
        d.load("Annex")?;
        assert_eq!(d.maps.len(), 3);
        Ok(())
    }

    #[test]
    fn editor_camera_and_spawn_are_independent() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let mut d = Document::open(temp.path(), "Fixture")?;
        let info = MapInfo {
            id: 12,
            name: "Test".into(),
            x: 104,
            y: 92,
        };
        d.select(Map::new(info.clone(), 192, 256, 0)?, false);
        assert_eq!((d.view.x, d.view.y), (96, 128));
        d.center(32, 224);
        let map = d.map.as_ref().unwrap();
        assert_eq!((map.info.x, map.info.y), (104, 92));
        d.module = "Arcanum".into();
        d.select(Map::new(info, 192, 256, 0)?, false);
        assert_eq!((d.view.x, d.view.y), (104, 92));
        Ok(())
    }

    #[test]
    fn sector_tables_preserve_ids_and_use_the_game_sound_index() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let root = temp.path();
        let module = root.join("modules/Fixture");
        fs::create_dir_all(root.join("data/sound"))?;
        fs::create_dir_all(module.join("sound"))?;
        fs::create_dir_all(module.join("rules"))?;
        fs::write(
            root.join("data/sound/schemeindex.mes"),
            b"{0}{unused}{2}{Zoo}{59}{Alpha}{5}{beta}{65536}{ignored}",
        )?;
        fs::write(module.join("sound/schemeindex.mes"), b"{2}{Module}")?;
        fs::write(
            module.join("rules/townmap.mes"),
            b"{0}{<none>}{20}{Zoo}{31}{Alpha}",
        )?;
        fs::write(
            module.join("rules/lighting schemes.mes"),
            b"{0}{<map>}{1}{Day}",
        )?;
        let mut a = Assets::open(root, "Fixture")?;
        let mut rows = |cmd| sector_choices(&mut a, cmd, Default::default(), "Default".into());
        assert_eq!(
            rows(40161)?,
            [
                (0, "Default".into()),
                (59, "Alpha".into()),
                (5, "beta".into()),
                (2, "Zoo".into())
            ]
        );
        assert_eq!(
            rows(40159)?,
            [
                (0, "<none>".into()),
                (31, "Alpha".into()),
                (20, "Zoo".into())
            ]
        );
        assert_eq!(rows(40160)?, [(0, "<map>".into()), (1, "Day".into())]);
        assert_eq!(rows(40158)?, rows(40160)?);
        Ok(())
    }

    #[test]
    fn lighting_buttons_stop_at_midnight_and_23() {
        assert_eq!(step_hour(0, false), 0);
        assert_eq!(step_hour(0, true), 1);
        assert_eq!(step_hour(23, false), 22);
        assert_eq!(step_hour(23, true), 23);
    }

    #[test]
    fn script_number_edits_reload_the_header_only_on_selection() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let scr = temp.path().join("modules/Fixture/scr");
        fs::create_dir_all(scr.join("other"))?;
        let header = [3, 4, 5, 128, 255, 1, 2, 3];
        fs::write(scr.join("00123Book.SCR"), header)?;
        fs::write(scr.join("1234another.scr"), [0; 8])?;
        fs::write(scr.join("other/124book.scr"), header)?;
        fs::write(scr.join("125bad.scr"), [0; 7])?;
        let mut a = Assets::open(temp.path(), "Fixture")?;
        assert_eq!(a.script_defaults(123), Some(header));
        for id in [0, 12, 124, 125] {
            assert_eq!(a.script_defaults(id), None);
        }
        let mut s = ScriptData::initial();
        assert_eq!(s.assign(&mut a, 123), None);
        assert_eq!(s.flags, 0x80050403);
        assert_eq!(s.counters, [255, 1, 2, 3]);
        s.counters[3] = 43;
        s.assign(&mut a, 123);
        assert_eq!(s.counters[3], 3);
        assert!(s.assign(&mut a, 125).is_some());
        assert_eq!((s.flags, s.counters), (0, [0; 4]));
        s.assign(&mut a, 0);
        assert_eq!(s.remember(), ScriptData::initial());
        Ok(())
    }
    #[test]
    fn original_eight_directions_and_repeat() {
        let keys = [0x68, 0x69, 0x66, 0x63, 0x62, 0x61, 0x64, 0x67];
        let shifts = [
            (0, 28),
            (-60, 30),
            (-56, 0),
            (-60, -30),
            (0, -28),
            (60, -30),
            (56, 0),
            (60, 30),
        ];
        for top_down in [true, false] {
            for (i, key) in keys.iter().enumerate() {
                assert_eq!(keypad(*key, 3), Some(shifts[i]));
                for speed in 0..4 {
                    let mut view = View {
                        x: 512,
                        y: 512,
                        width: 800,
                        height: 600,
                        top_down,
                        ..Default::default()
                    };
                    let start = view.origin(512, 512);
                    let step = keypad(*key, speed).unwrap();
                    for t in 1..=31 {
                        pan(&mut view, 1024, 1024, step);
                        assert_eq!(
                            view.origin(512, 512),
                            (start.0 + t * step.0, start.1 + t * step.1)
                        );
                    }
                    for _ in 1..=31 {
                        pan(
                            &mut view,
                            1024,
                            1024,
                            keypad(keys[(i + 4) % 8], speed).unwrap(),
                        );
                    }
                    assert_eq!((view.x, view.y, view.shift), (512, 512, (0, 0)));
                }
            }
        }
        for key in [0x65, 0x24, 0x23, 0x21, 0x22, 0x38] {
            assert!(keypad(key, 3).is_none());
        }
    }
    #[test]
    fn slow_step_keeps_fraction_and_clamps_at_edges() {
        let mut v = View {
            x: 1,
            y: 1,
            ..Default::default()
        };
        for _ in 0..12 {
            pan(&mut v, 64, 64, keypad(0x68, 0).unwrap());
        }
        assert_eq!((v.x, v.y, v.shift), (0, 0, (0, 0)));
        pan(&mut v, 64, 64, keypad(0x62, 0).unwrap());
        assert_eq!(v.shift, (0, -4));
    }
}
