//! Read-only TIG virtual filesystem and indexed ART frames.
//! Disk layouts follow TIG database.c, art.c and the game's a_name.c / name.c.
use anyhow::{bail, ensure, Context, Result};
use encoding_rs::WINDOWS_1252;
use flate2::read::ZlibDecoder;
use std::collections::{BTreeMap, HashMap};
use std::fs::{self, File};
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};

pub const MAP_REGISTRY: &str = "rules/maplist.mes";
const MAX_FILE: usize = 128 << 20;
type Messages = BTreeMap<i32, String>;

pub fn mes(data: &[u8]) -> Messages {
    let text = WINDOWS_1252.decode(data).0;
    let mut rest = text.as_ref();
    let mut result = BTreeMap::new();
    while let Some((_, entry)) = rest.split_once('{') {
        let Some((key, tail)) = entry.split_once('}') else {
            break;
        };
        rest = tail;
        let Ok(id) = key.trim().parse() else { continue };
        let Some((_, value)) = rest.split_once('{') else {
            break;
        };
        let Some((value, tail)) = value.split_once('}') else {
            break;
        };
        result.insert(id, value.to_owned());
        rest = tail;
    }
    result
}

fn key(path: &str) -> String {
    path.replace('\\', "/")
        .trim_start_matches("./")
        .to_lowercase()
}

fn word(data: &[u8], at: usize) -> Result<u32> {
    let bytes = data.get(at..at + 4).context("truncated word")?;
    Ok(u32::from_le_bytes(bytes.try_into()?))
}

enum Source {
    Loose(PathBuf),
    Packed {
        archive: usize,
        offset: u64,
        size: usize,
        compressed: Option<u32>,
    },
}

#[path = "archive.rs"]
mod archive;

#[derive(Default)]
pub struct Assets {
    pub(crate) module_dir: Option<PathBuf>,
    archives: Vec<File>,
    // Immutable prototype records from mounted archives are shared by all
    // instances. Loose overrides always bypass this bounded cache.
    packed_prototypes: HashMap<String, Vec<u8>>,
    // Only the archive writer needs to round-trip original DAT path spelling.
    archive_names: Option<HashMap<String, String>>,
    files: BTreeMap<String, Source>,
    tables: HashMap<&'static str, Messages>,
    // Adjacent facade tiles are separate frames of one compressed ART file.
    facade: Option<(u32, Vec<u8>)>,
}

impl Assets {
    pub fn open(root: &Path, module: &str) -> Result<Self> {
        let mut assets = Self {
            module_dir: (!module.is_empty()).then(|| root.join("modules").join(module)),
            ..Default::default()
        };
        let directory = |path: &Path| -> Result<_> {
            let mut entries = BTreeMap::new();
            if path.try_exists()? {
                for entry in fs::read_dir(path)? {
                    let entry = entry?;
                    entries.insert(
                        entry.file_name().to_string_lossy().to_lowercase(),
                        entry.path(),
                    );
                }
            }
            Ok(entries)
        };
        let base = directory(root)?;
        let archives = base.iter().filter_map(|(name, path)| {
            (name.starts_with("arcanum") && name.ends_with(".dat")).then_some(path)
        });
        for path in base.get("tig.dat").into_iter().chain(archives) {
            assets
                .mount(path)
                .with_context(|| path.display().to_string())?;
        }
        if let Some(path) = base.get("data") {
            assets.loose(path, "")?;
        }
        if !module.is_empty() {
            // 0049F560 and 004A6A90 run at startup. These tables, like the
            // sound scheme index, are already open when a module mounts.
            // 004A6BE0 reloads gameeffect.mes for each module instead.
            for path in [
                "sound/schemeindex.mes",
                "rules/xp_level.mes",
                "rules/gamelevel.mes",
                "rules/userlevel.mes",
                "mes/gamelevelname.mes",
                "mes/userlevelname.mes",
                "mes/level.mes",
                "rules/effect.mes",
            ] {
                if assets.contains(path) {
                    assets.table(path)?;
                }
            }
            if let Some(folder) = base.get("modules") {
                let entries = directory(folder)?;
                let module = module.to_lowercase();
                for suffix in
                    std::iter::once("dat".to_owned()).chain((0..10).map(|i| format!("patch{i}")))
                {
                    if let Some(path) = entries.get(&format!("{module}.{suffix}")) {
                        assets
                            .mount(path)
                            .with_context(|| path.display().to_string())?;
                    }
                }
                if let Some(path) = entries.get(&module) {
                    assets.module_files(path)?;
                }
            }
        }
        Ok(assets)
    }

    // FUN_00485af0 copies the effective template, including archive patches.
    pub fn create_module(&mut self, dest: &Path, multiplayer: Option<&str>) -> Result<()> {
        const PREFIX: &str = "module template/";
        ensure!(
            !dest.try_exists()? && !dest.is_symlink(),
            "Module already exists"
        );
        let parent = dest.parent().context("Missing modules folder")?;
        ensure!(!parent.is_symlink(), "Linked modules directory");
        fs::create_dir_all(parent)?;
        let temp = parent.join(format!(".new-module-{}", std::process::id()));
        ensure!(temp != dest, "Reserved module name");
        fs::create_dir(&temp)?;
        let result = (|| -> Result<()> {
            let entries = self.list(PREFIX);
            ensure!(!entries.is_empty(), "Missing module template");
            for path in entries {
                let relative = &path[PREFIX.len()..];
                ensure!(
                    relative.split('/').all(|s| !s.is_empty()
                        && !s.ends_with(['.', ' '])
                        && !s.contains([':', '\\'])),
                    "Invalid module template path"
                );
                if matches!(
                    relative.split('/').next(),
                    Some("save" | "players" | "tigcache")
                ) {
                    continue;
                }
                let target = temp.join(relative);
                fs::create_dir_all(target.parent().context("Missing folder")?)?;
                fs::write(target, self.read(&path)?)?;
            }
            if let Some(tag) = multiplayer {
                fs::write(temp.join("mp.txt"), tag.as_bytes())?;
            }
            fs::rename(&temp, dest)?;
            Ok(())
        })();
        if result.is_err() {
            let _ = fs::remove_dir_all(&temp);
        }
        result
    }

    pub(crate) fn forget_map(&mut self, name: &str) {
        let prefix = format!("maps/{}/", name.to_lowercase());
        self.files.retain(|p, _| !p.starts_with(&prefix));
    }

    // Apply directory tombstones before loose files. A new map with
    // the same name must not inherit sectors from the archived one.
    fn module_files(&mut self, root: &Path) -> Result<()> {
        let maps = root.join("maps");
        if maps.is_dir() && !maps.is_symlink() {
            for entry in fs::read_dir(maps)? {
                let entry = entry?;
                if let Some(name) =
                    key(&entry.file_name().to_string_lossy()).strip_suffix(".map.del")
                {
                    if entry.file_type()?.is_file() && crate::map::valid_name(name) {
                        self.forget_map(name);
                    }
                }
            }
        }
        // A regenerated plan is sparse. Empty tiles have no BMP and
        // must not fall through to a previous version in the DAT.
        let plans = root.join("townmap");
        if plans.is_dir() && !plans.is_symlink() {
            let replaced = root.join(".worlded-townmaps-replaced").is_file();
            let mut complete = std::collections::HashSet::new();
            for entry in fs::read_dir(plans)? {
                let entry = entry?;
                if !entry.file_type()?.is_dir() {
                    continue;
                }
                let name = entry.file_name().to_string_lossy().into_owned();
                if entry.path().join(format!("{name}.tmi")).is_file()
                    && entry.path().join(format!("{name}000000.bmp")).is_file()
                {
                    complete.insert(name.to_lowercase());
                }
            }
            self.files.retain(|key, _| {
                let Some((name, file)) = key
                    .strip_prefix("townmap/")
                    .and_then(|path| path.split_once('/'))
                else {
                    return true;
                };
                !(replaced || complete.contains(name))
                    || !crate::map::townmaps::generated(name, file)
            });
        }
        self.loose(root, "")
    }

    fn loose(&mut self, root: &Path, prefix: &str) -> Result<()> {
        for entry in fs::read_dir(root)? {
            let entry = entry?;
            let name = key(&entry.file_name().to_string_lossy());
            if prefix.is_empty() && matches!(name.as_str(), "save" | "players" | "tigcache") {
                continue;
            }
            let kind = entry.file_type()?;
            if kind.is_file()
                && ((prefix == "maps/" && name.ends_with(".map.del"))
                    || (prefix.is_empty() && name == ".worlded-townmaps-replaced"))
            {
                continue;
            }
            if kind.is_dir() {
                self.loose(&entry.path(), &format!("{prefix}{name}/"))?;
            } else if kind.is_file() {
                self.files
                    .insert(format!("{prefix}{name}"), Source::Loose(entry.path()));
            }
        }
        Ok(())
    }

    fn mount(&mut self, path: &Path) -> Result<()> {
        let mut file = File::open(path)?;
        let length = file.seek(SeekFrom::End(-12))? + 12;
        let mut footer = [0; 12];
        file.read_exact(&mut footer)?;
        let tail = match &footer[..4] {
            b"1TAD" => 28,
            b" TAD" => 12,
            _ => bail!("invalid DAT signature"),
        };
        let index_len = word(&footer, 8)? as usize;
        ensure!(
            (tail + 4..=MAX_FILE).contains(&index_len),
            "invalid index length"
        );
        let start = file.seek(SeekFrom::End(-4 - index_len as i64))?;
        let mut field = [0; 4];
        file.read_exact(&mut field)?;
        let payload = u32::from_le_bytes(field) as u64;
        let base = (length - index_len as u64)
            .checked_sub(payload)
            .context("invalid DAT base")?;
        let mut index = vec![0; index_len - tail];
        file.read_exact(&mut index)?;
        let mut at = 4;
        for _ in 0..word(&index, 0)? {
            let n = word(&index, at)? as usize;
            ensure!((1..=4096).contains(&n), "invalid DAT path length");
            let name = index
                .get(at + 4..at + 4 + n)
                .context("truncated DAT path")?;
            at += 4 + n;
            let flags = word(&index, at + 4)?;
            let size = word(&index, at + 8)? as usize;
            let packed = word(&index, at + 12)?;
            let offset = base + word(&index, at + 16)? as u64;
            at += 20;
            if flags & 0x400 != 0 {
                continue;
            }
            let compressed = (flags & 2 != 0).then_some(packed);
            let stored = compressed.map_or(size as u64, u64::from);
            ensure!(offset + stored <= start, "entry beyond DAT payload");
            let path = WINDOWS_1252.decode(name).0;
            let original = path.trim_end_matches('\0').replace('\\', "/");
            let normalized = key(&original);
            if let Some(names) = &mut self.archive_names {
                ensure!(
                    names.insert(normalized.clone(), original).is_none(),
                    "Duplicate DAT path"
                );
            }
            self.files.insert(
                normalized,
                Source::Packed {
                    archive: self.archives.len(),
                    offset,
                    size,
                    compressed,
                },
            );
        }
        self.archives.push(file);
        Ok(())
    }

    // 0050EFD0 / 004E9AB0. The number is the decimal prefix of a SCR
    // filename, independent of its descriptive suffix and zero padding.
    pub fn script_path(&self, id: i32) -> Option<String> {
        self.numbered_resource("scr/", ".scr", id)
    }
    pub fn dialogue_path(&self, id: i32) -> Option<String> {
        self.numbered_resource("dlg/", ".dlg", id)
    }
    fn numbered_resource(&self, dir: &str, ext: &str, id: i32) -> Option<String> {
        if id <= 0 {
            return None;
        }
        let path = self
            .files
            .range(String::from(dir)..)
            .map(|(name, _)| name)
            .take_while(|name| name.starts_with(dir))
            .filter(|name| {
                let base = &name[dir.len()..];
                if !base.ends_with(ext) || base.contains('/') {
                    return false;
                }
                let digits = base.bytes().take_while(u8::is_ascii_digit).count();
                base[..digits].parse::<i32>().ok() == Some(id)
            })
            .last()?
            .clone();
        Some(path)
    }
    pub(crate) fn script_defaults(&mut self, id: i32) -> Option<[u8; 8]> {
        let path = self.script_path(id)?;
        self.read(&path).ok()?.get(..8)?.try_into().ok()
    }

    pub fn list(&self, prefix: &str) -> Vec<String> {
        let prefix = key(prefix);
        self.files
            .range(prefix.clone()..)
            .map(|(name, _)| name)
            .take_while(|name| name.starts_with(&prefix))
            .filter(|name| !self.deleted_sector(name))
            .cloned()
            .collect()
    }

    // Out-of-bounds sectors may originate in a DAT. A loose .sec.del
    // masks only that sector until the module is re-packed.
    fn deleted_sector(&self, path: &str) -> bool {
        path.starts_with("maps/")
            && path.ends_with(".sec")
            && self.files.contains_key(&format!("{path}.del"))
    }

    pub fn contains(&self, path: &str) -> bool {
        let name = key(path);
        self.files.contains_key(&name) && !self.deleted_sector(&name)
    }

    pub(crate) fn refresh_scripts(&mut self, root: &Path, module: &str) -> Result<()> {
        let path = root.join("modules").join(module);
        if path.is_dir() {
            for e in fs::read_dir(path)? {
                let e = e?;
                let name = key(&e.file_name().to_string_lossy());
                if matches!(name.as_str(), "scr" | "dlg") && e.file_type()?.is_dir() {
                    self.loose(&e.path(), &format!("{name}/"))?;
                }
            }
        }
        Ok(())
    }
    pub fn loose_path(&self, path: &str) -> Option<&Path> {
        match self.files.get(&key(path))? {
            Source::Loose(p) => Some(p),
            _ => None,
        }
    }

    pub fn is_loose(&self, path: &str) -> bool {
        let name = key(path);
        matches!(self.files.get(&name), Some(Source::Loose(_))) && !self.deleted_sector(&name)
    }

    pub fn index_registry(&mut self, path: PathBuf) {
        let file = MAP_REGISTRY;
        self.files.insert(file.into(), Source::Loose(path));
        self.tables.remove(file);
    }

    pub fn index_map(&mut self, module_dir: &Path, name: &str) -> Result<()> {
        ensure!(
            Path::new(name).file_name().and_then(|s| s.to_str()) == Some(name),
            "invalid map name"
        );
        // A newly painted sector supersedes a previous .sec.del. Drop
        // stale loose SEC entries before indexing the saved map again.
        let prefix = key(&format!("maps/{name}/"));
        let stale: Vec<_> = self
            .files
            .range(prefix.clone()..)
            .take_while(|(path, _)| path.starts_with(&prefix))
            .filter(|(path, src)| {
                (path.ends_with(".del") || path.ends_with(".sec") || path.ends_with(".mob"))
                    && matches!(src, Source::Loose(_))
            })
            .map(|(path, _)| path.clone())
            .collect();
        for path in stale {
            self.files.remove(&path);
        }
        self.loose(&module_dir.join("maps").join(name), &prefix)
    }

    pub fn tile_blocks(&mut self, id: u32) -> bool {
        if id >> 28 == 11 {
            return id & 1 == 0;
        }
        if id >> 28 != 0 {
            return false;
        }
        let (index, _) = tile_indices(id);
        self.table("art/tile/tilename.mes")
            .ok()
            .and_then(|table| table.get(&index))
            .and_then(|s| s.split_once('/'))
            .is_some_and(|(_, flags)| {
                flags
                    .split(' ')
                    .next()
                    .is_some_and(|f| f.contains(['b', 'f']))
            })
    }

    pub fn read(&mut self, path: &str) -> Result<Vec<u8>> {
        let name = key(path);
        ensure!(!self.deleted_sector(&name), "deleted sector {path}");
        let source = self
            .files
            .get(&name)
            .with_context(|| format!("missing {path}"))?;
        let mut out = Vec::new();
        match *source {
            Source::Loose(ref file) => {
                File::open(file)?
                    .take(MAX_FILE as u64 + 1)
                    .read_to_end(&mut out)?;
                ensure!(out.len() <= MAX_FILE, "oversize file {path}");
            }
            Source::Packed {
                archive,
                offset,
                size,
                compressed,
            } => {
                ensure!(size <= MAX_FILE, "oversize file {path}");
                let prototype =
                    size <= 8192 && name.starts_with("proto/") && name.ends_with(".pro");
                if prototype {
                    if let Some(bytes) = self.packed_prototypes.get(&name) {
                        return Ok(bytes.clone());
                    }
                }
                out.reserve(size);
                let file = &mut self.archives[archive];
                file.seek(SeekFrom::Start(offset))?;
                if let Some(n) = compressed {
                    ZlibDecoder::new(file.take(n as u64))
                        .take(size as u64 + 1)
                        .read_to_end(&mut out)?;
                } else {
                    file.take(size as u64).read_to_end(&mut out)?;
                }
                ensure!(out.len() == size, "invalid size for {path}");
                if prototype && self.packed_prototypes.len() < 4096 {
                    self.packed_prototypes.insert(name, out.clone());
                }
            }
        }
        Ok(out)
    }

    pub fn table(&mut self, path: &'static str) -> Result<&Messages> {
        if !self.tables.contains_key(path) {
            let bytes = self.read(path)?;
            self.tables.insert(path, mes(&bytes));
        }
        Ok(&self.tables[path])
    }

    fn name(&mut self, path: &'static str, index: u32) -> Result<&str> {
        self.table(path)?
            .get(&(index as i32))
            .map(|s| s.trim())
            .with_context(|| format!("missing {path} entry {index}"))
    }

    pub fn tile(&mut self, id: u32) -> Result<Sprite> {
        if id >> 28 == 11 {
            let index = facade_index(id);
            if let Some((cached, bytes)) = &self.facade {
                if *cached == index {
                    return decode(bytes, id);
                }
            }
            let path = format!(
                "art/facade/{}.art",
                self.name("art/facade/facadename.mes", index)?
            );
            let bytes = self.read(&path)?;
            let result = decode(&bytes, id);
            self.facade = Some((index, bytes));
            return result.with_context(|| path);
        }
        ensure!(id >> 28 == 0, "invalid tile id");
        let path = tile_path(self.table("art/tile/tilename.mes")?, id)?;
        decode(&self.read(&path)?, id).with_context(|| path)
    }

    pub fn index_prototype(&mut self, path: PathBuf) {
        if let Some(name) = path.file_name().and_then(|s| s.to_str()) {
            self.files
                .insert(key(&format!("proto/{name}")), Source::Loose(path));
        }
    }
    pub fn palette_available(&mut self, id: u32) -> bool {
        self.sprite_path(id)
            .and_then(|p| self.read(&p))
            .and_then(|bytes| word(&bytes, 12 + 4 * (id as usize >> 4 & 3)))
            .is_ok_and(|v| v != 0)
    }
    pub fn frame_count(&mut self, id: u32) -> Result<u32> {
        let path = self.sprite_path(id)?;
        word(&self.read(&path)?, 32)
    }
    pub fn sprite_path(&mut self, id: u32) -> Result<String> {
        let number = id >> 19 & 511;
        let kind = (id >> 6 & 31) * 1000 + number;
        let path = match id >> 28 {
            0 | 11 => bail!("Not an object"),
            1 => wall_path(self.name("art/wall/structure.mes", id >> 20 & 255)?, id)?,
            2 | 12 | 13 => {
                let path = self.critter_path(id)?;
                // Some NPCs have no unarmed idle, only the combat stance.
                if id & 0x7cf == 0 && !self.contains(&path) {
                    self.critter_path(id | 1)?
                } else {
                    path
                }
            }
            3 => {
                let index = number + if id & 1024 == 0 { 1001 } else { 0 };
                let mut file = self
                    .name("art/portal/portal.mes", index)?
                    .split_whitespace()
                    .next()
                    .context("portal")?
                    .to_owned();
                if id & 512 != 0 {
                    ensure!(file.is_ascii() && file.len() >= 6, "invalid portal name");
                    file.replace_range(file.len() - 6..file.len() - 5, "D");
                }
                format!("art/portal/{file}")
            }
            4 => format!(
                "art/scenery/{}",
                self.name("art/scenery/scenery.mes", kind)?
            ),
            5 => format!(
                "art/interface/{}",
                self.name("art/interface/interface.mes", id >> 16 & 4095)?
            ),
            6 => {
                let ty = id & 15;
                let coverage = id >> 14 & 7;
                let mut index = (id >> 17 & 2047) + 20 * (id >> 6 & 15) + 1000 * ty;
                if ty == 2 && coverage != 0 {
                    index += 100 * coverage + 200;
                }
                let table = [
                    "art/item/item_ground.mes",
                    "art/item/item_inven.mes",
                    "art/item/item_paper.mes",
                    "art/item/item_schematic.mes",
                ][(id >> 12 & 3) as usize];
                let path = format!("art/item/{}", self.name(table, index)?);
                // Both distributions omit an 'i' in the archived file name.
                // Always honour the MES path if a module supplies it.
                if path.eq_ignore_ascii_case("art/item/i_elixir_of_hypnotic_suggestion.art")
                    && !self.contains(&path)
                    && self.contains("art/item/i_elixr_of_hypnotic_suggestion.art")
                {
                    "art/item/i_elixr_of_hypnotic_suggestion.art".to_owned()
                } else {
                    path
                }
            }
            7 => format!(
                "art/container/{}",
                self.name("art/container/container.mes", kind)?
            ),
            8 => {
                let name = [
                    "mouse",
                    "button",
                    "up",
                    "down",
                    "cancel",
                    "lens",
                    "x",
                    "plus",
                    "minus",
                    "blank",
                    "morph15font",
                ]
                .get(number as usize)
                .context("system art")?;
                format!("art/{name}.art")
            }
            9 => {
                let name = self.name("art/light/light.mes", number)?;
                if id & 1 == 0 {
                    format!("art/light/{name}.art")
                } else {
                    format!("art/light/{name}_s{}.art", id >> 7 & 3)
                }
            }
            10 => format!(
                "art/roof/{}.art",
                self.name("art/roof/roofname.mes", number)?
            ),
            14 => {
                let code = ['f', 'b', 'u']
                    .get((id >> 6 & 3) as usize)
                    .context("eye candy type")?;
                format!(
                    "art/eye_candy/{}_{code}.art",
                    self.name("art/eye_candy/eye_candy.mes", number)?
                )
            }
            _ => bail!("unsupported art {id:08x}"),
        };
        Ok(path)
    }
    // Some original dwarf, halfling and half-ogre prototypes point to
    // absent idle sets. Only substitute at display time. Keep the module's
    // AID, variant catalogue and missing-resource checks authoritative.
    pub(crate) fn display_art(&mut self, id: u32) -> u32 {
        if matches!(id >> 24, 0x21..=0x23)
            && id & 0x7cf == 0
            && self.sprite_path(id).is_ok_and(|p| !self.contains(&p))
        {
            let alternative = id | 0x08000000;
            if self
                .sprite_path(alternative)
                .is_ok_and(|p| self.contains(&p))
            {
                return alternative;
            }
        }
        id
    }
    pub fn sprite(&mut self, id: u32) -> Result<Sprite> {
        self.sprite_with_mask(id, None)
    }
    pub(crate) fn sprite_with_mask(
        &mut self,
        id: u32,
        mask: Option<&mut Vec<u64>>,
    ) -> Result<Sprite> {
        if matches!(id >> 28, 0 | 11) {
            return self.tile(id);
        }
        let id = self.display_art(id);
        let path = self.sprite_path(id)?;
        decode_with_mask(&self.read(&path)?, id, mask).with_context(|| path)
    }

    fn critter_path(&mut self, id: u32) -> Result<String> {
        let ty = id >> 28;
        let animation = (id >> 6 & 31) as u8;
        let armor = id >> 20 & if ty == 12 { 7 } else { 15 };
        let protection = match (ty, animation) {
            (13, _) => "",
            (_, 24) => "xx",
            _ => *["uw", "v1", "la", "cm", "pm", "rb", "pc", "bn", "cd"]
                .get(armor as usize)
                .context("armor")?,
        };
        let (folder, base) = match ty {
            2 => {
                let plate = matches!(armor, 4 | 6);
                let male = id & 0x8000000 != 0;
                let body = match id >> 24 & 7 {
                    4 if !male || plate => "hm",
                    2 if plate => "df",
                    index => *["hm", "df", "gh", "hg", "ef"]
                        .get(index as usize)
                        .context("body")?,
                };
                let gender = if plate || animation == 24 {
                    'x'
                } else if male {
                    'm'
                } else {
                    'f'
                };
                ("critter", format!("{body}{gender}"))
            }
            12 => (
                "monster",
                self.name("art/monster/monster.mes", id >> 23 & 31)?
                    .to_owned(),
            ),
            _ => (
                "unique_npc",
                self.name("art/unique_npc/unique_npc.mes", id >> 20 & 255)?
                    .to_owned(),
            ),
        };
        let shield = if id & 0x80000 != 0 && !matches!(animation, 1 | 6..=19 | 23 | 24) {
            's'
        } else {
            'x'
        };
        let weapon = match animation {
            23 => 1,
            6..=19 | 24 => 0,
            3 | 5 if id & 15 == 1 => 0,
            _ if id & 15 == 7 && shield == 's' => 3,
            _ => id & 15,
        };
        let letter = *b"abcdefghijkxynz".get(weapon as usize).context("weapon")? as char;
        Ok(format!(
            "art/{folder}/{base}/{base}{protection}{shield}{letter}{}.art",
            (b'a' + animation) as char
        ))
    }
}

pub(crate) fn facade_index(id: u32) -> u32 {
    (id >> 17 & 255) | (id >> 19 & 256)
}

pub fn tile_indices(id: u32) -> (i32, i32) {
    let group = if id & 256 == 0 { 200 } else { 0 };
    let a = group + if id & 128 == 0 { 100 } else { 0 } + (id >> 22 & 63) as i32;
    let b = group + if id & 64 == 0 { 100 } else { 0 } + (id >> 16 & 63) as i32;
    (a, b)
}

pub fn tile_path(table: &Messages, id: u32) -> Result<String> {
    let (a, b) = tile_indices(id);
    let tile = |index| {
        table
            .get(&index)
            .and_then(|s| s.get(..3))
            .context("tile name")
    };
    let (first, second) = (tile(a)?, tile(b)?);
    let edge = (id >> 12 & 15) as usize;
    let (left, right, mask) =
        if edge == 15 || first.eq_ignore_ascii_case(second) || (a >= 200 && edge != 0) {
            (first, "bse", edge)
        } else if edge == 0 {
            (second, "bse", 0)
        } else if a < b {
            (first, second, edge)
        } else {
            (second, first, 15 - edge)
        };
    let shape = b"06b489237ea5dc10"[mask] as char;
    let variant = (b'a' + (id >> 9 & 7) as u8) as char;
    Ok(format!("art/tile/{left}{right}{shape}{variant}.art"))
}

fn wall_path(structure: &str, id: u32) -> Result<String> {
    const PIECES: [&str; 46] = [
        "bse", "lfc", "bse", "bcl", "bcr", "tcl", "tcr", "uec", "lec", "w3l", "w3a", "w3r", "w4l",
        "w4a", "w4b", "w4r", "w5l", "w5a", "w5b", "w5c", "w5r", "d3l", "d3a", "d3r", "d4l", "d4a",
        "d4b", "d4r", "d6l", "d6a", "d6b", "d6c", "d6d", "d6r", "p3l", "p3a", "p3r", "p4l", "p4a",
        "p4b", "p4r", "p5l", "p5a", "p5b", "p5c", "p5r",
    ];
    let rotation = id >> 11 & 7;
    let side = usize::from((2..=5).contains(&rotation));
    let prefix = structure
        .split_whitespace()
        .nth(side)
        .and_then(|s| s.get(..3))
        .context("wall structure")?;
    let mut piece = (id >> 14 & 63) as usize;
    let (mut left, mut right) = (id & 1024 != 0, id & 128 != 0);
    if rotation & 2 != 0 {
        std::mem::swap(&mut left, &mut right);
    }
    let damage = if left {
        if piece == 7 {
            piece = 0
        }
        'l'
    } else if right {
        if piece == 8 {
            piece = 0
        }
        if (2..=6).contains(&piece) {
            'l'
        } else {
            'r'
        }
    } else {
        'u'
    };
    let part = PIECES.get(piece).context("wall piece")?;
    Ok(format!(
        "art/wall/{prefix}{part}{damage}{}.art",
        id >> 8 & 3
    ))
}

pub struct Sprite {
    pub width: usize,
    pub height: usize,
    pub center_x: i32,
    pub center_y: i32,
    pub pixels: Vec<u32>,
}

fn decode(bytes: &[u8], id: u32) -> Result<Sprite> {
    decode_with_mask(bytes, id, None)
}

fn decode_with_mask(bytes: &[u8], id: u32, mask: Option<&mut Vec<u64>>) -> Result<Sprite> {
    let ty = id >> 28;
    let rotations = if word(bytes, 0)? & 1 == 0 { 8 } else { 1 };
    let frames = word(bytes, 32)? as usize;
    ensure!((1..=4096).contains(&frames), "invalid frame count");
    let mut rotation = match ty {
        0 | 5 | 6 | 8 | 10 | 11 => 0,
        9 | 14 => id >> 9 & 7,
        _ => id >> 11 & 7,
    } as usize;
    let mirrored = matches!(ty, 2 | 12 | 13) && (1..=3).contains(&rotation);
    if mirrored {
        rotation = 8 - rotation
    }
    let frame = match ty {
        0 | 1 | 6 => 0,
        5 | 8 => id >> 8 & 255,
        9 | 14 => id >> 12 & 127,
        11 => id >> 1 & 1023,
        _ => id >> 14 & 31,
    } as usize;
    let index = (rotation % rotations) * frames + if frame < frames { frame } else { 0 };
    let mut at = 132;
    let mut palette = None;
    for slot in 0..4 {
        if word(bytes, 12 + 4 * slot)? != 0 {
            if palette.is_none() || (!matches!(ty, 9 | 11) && slot == (id >> 4 & 3) as usize) {
                palette = bytes.get(at..at + 1024);
            }
            at += 1024;
        }
    }
    let colors = palette.context("missing ART palette")?;
    let mut rgb = [0; 256];
    for (i, color) in rgb.iter_mut().enumerate().skip(1) {
        *color = word(colors, 4 * i)? | 0xff000000;
    }
    let header = at + index * 28;
    let width = word(bytes, header)? as usize;
    let height = word(bytes, header + 4)? as usize;
    let length = word(bytes, header + 8)? as usize;
    let mut center_x = word(bytes, header + 12)? as i32;
    let mut center_y = word(bytes, header + 16)? as i32;
    ensure!(
        width > 0
            && height > 0
            && width <= 16384
            && height <= 16384
            && width * height <= 16_777_216,
        "invalid dimensions"
    );
    ensure!(
        center_x.unsigned_abs() <= 65536 && center_y.unsigned_abs() <= 65536,
        "invalid ART hotspot"
    );
    let mut offset = at + rotations * frames * 28;
    for i in 0..index {
        offset += word(bytes, at + i * 28 + 8)? as usize;
        ensure!(offset <= bytes.len(), "invalid frame offset");
    }
    let source = bytes
        .get(offset..)
        .and_then(|tail| tail.get(..length))
        .context("truncated ART frame")?;
    let count = width * height;
    let mut expanded;
    let indices = if length == count {
        source
    } else {
        expanded = Vec::with_capacity(count);
        let mut stream = source;
        while let Some((&run, rest)) = stream.split_first() {
            let n = (run & 127) as usize;
            ensure!(n != 0 && expanded.len() + n <= count, "invalid ART run");
            if run & 128 != 0 {
                let literal = rest.get(..n).context("truncated ART literal")?;
                expanded.extend_from_slice(literal);
                stream = &rest[n..];
            } else {
                let (&color, tail) = rest.split_first().context("truncated ART run")?;
                expanded.resize(expanded.len() + n, color);
                stream = tail;
            }
        }
        ensure!(expanded.len() == count, "short ART frame");
        expanded.as_slice()
    };
    // 0051BDD0 samples the source palette index. Indices 0 and 1 let
    // clicks through. Only mirrored critter rotations reverse the test.
    if let Some(bits) = mask {
        bits.clear();
        bits.resize(count.div_ceil(64), 0);
        for (i, &index) in indices.iter().enumerate() {
            if index >= 2 {
                let j = if mirrored {
                    i / width * width + (width - 1 - i % width)
                } else {
                    i
                };
                bits[j / 64] |= 1 << (j % 64);
            }
        }
    }
    let mut pixels = indices.iter().map(|&i| rgb[i as usize]).collect::<Vec<_>>();
    if matches!(ty, 1 | 3) && !(2..=5).contains(&rotation) {
        center_x -= 40;
        center_y += 20;
    }
    let flip = id & 1 != 0
        && match ty {
            0 => id & 192 == 192,
            1 | 3 => true,
            10 => frame < 4,
            _ => false,
        };
    if flip || mirrored {
        for line in pixels.chunks_exact_mut(width) {
            line.reverse();
        }
        if ty != 0 {
            center_x = if ty == 10 {
                0
            } else {
                width as i32 - center_x - if mirrored { 1 } else { 2 }
            };
        }
    }
    Ok(Sprite {
        width,
        height,
        center_x,
        center_y,
        pixels,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn missing_idle_art_uses_a_display_only_sibling_and_respects_overrides() -> Result<()> {
        let root = tempfile::tempdir()?;
        let file = |body: &str| {
            let folder = root.path().join("data/art/critter").join(body);
            fs::create_dir_all(&folder).unwrap();
            fs::write(folder.join(format!("{body}uwxaa.art")), []).unwrap();
        };
        file("dfm");
        let mut a = Assets::open(root.path(), "")?;
        assert_eq!(a.display_art(0x21002000), 0x29002000);
        assert_eq!(a.display_art(0x21001810), 0x29001810);
        assert_eq!(a.display_art(0x22002000), 0x22002000);
        assert_eq!(a.display_art(0x21002040), 0x21002040);
        let path = a.sprite_path(0x21002000)?;
        assert!(!a.contains(&path));
        file("dff");
        let mut a = Assets::open(root.path(), "")?;
        assert_eq!(a.display_art(0x21002000), 0x21002000);
        Ok(())
    }

    #[test]
    fn level_and_effect_tables_have_distinct_mount_times() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let root = temp.path();
        let global = [
            "rules/effect.mes",
            "rules/userlevel.mes",
            "rules/gamelevel.mes",
            "rules/xp_level.mes",
            "mes/gamelevelname.mes",
            "mes/userlevelname.mes",
            "mes/level.mes",
        ];
        for (dir, data) in [("data", "{1}{base}"), ("modules/Test", "{1}{module}")] {
            for file in global.into_iter().chain(["rules/gameeffect.mes"]) {
                let path = root.join(dir).join(file);
                fs::create_dir_all(path.parent().unwrap())?;
                fs::write(path, data)?;
            }
        }
        let mut assets = Assets::open(root, "Test")?;
        for file in global {
            assert_eq!(assets.table(file)?[&1], "base", "{file}");
            assert_eq!(assets.read(file)?, b"{1}{module}");
        }
        assert_eq!(assets.table("rules/gameeffect.mes")?[&1], "module");
        Ok(())
    }

    #[test]
    fn archive_order_and_loose_overrides() -> Result<()> {
        use flate2::{write::ZlibEncoder, Compression};
        use std::io::Write;
        // A single, compressed, named entry with the legacy DAT trailer.
        fn archive(path: &Path, text: &[u8]) -> Result<()> {
            let mut writer = ZlibEncoder::new(Vec::new(), Compression::fast());
            writer.write_all(text)?;
            let mut bytes = writer.finish()?;
            let size = bytes.len() as u32;
            bytes.extend((size + 4).to_le_bytes());
            let index = bytes.len();
            let name = b"Rules\\test.mes\0";
            bytes.extend(1u32.to_le_bytes());
            bytes.extend((name.len() as u32).to_le_bytes());
            bytes.extend(name);
            for value in [0, 2, text.len() as u32, size, 0] {
                bytes.extend(value.to_le_bytes());
            }
            bytes.extend(b" TAD");
            bytes.extend((name.len() as u32).to_le_bytes());
            bytes.extend(((bytes.len() + 4 - index) as u32).to_le_bytes());
            fs::write(path, bytes)?;
            Ok(())
        }
        let root = std::env::temp_dir().join(format!("worlded-assets-{}", std::process::id()));
        fs::create_dir(&root)?;
        let modules = root.join("modules");
        fs::create_dir(&modules)?;
        let result = (|| -> Result<()> {
            archive(&root.join("Arcanum1.dat"), b"base")?;
            archive(&modules.join("custom.dat"), b"module")?;
            archive(&modules.join("custom.patch0"), b"first")?;
            archive(&modules.join("CUSTOM.PATCH9"), b"last")?;
            let mut assets = Assets::open(&root, "Custom")?;
            assert!(!assets.is_loose("rules/test.mes"));
            assert_eq!(assets.list("RULES/"), ["rules/test.mes"]);
            assert_eq!(assets.read("rules/test.mes")?, b"last");
            let folder = modules.join("Custom/rules");
            fs::create_dir_all(&folder)?;
            fs::write(folder.join("test.mes"), b"override")?;
            let mut updated = Assets::open(&root, "custom")?;
            assert!(updated.is_loose("rules/test.mes"));
            assert_eq!(updated.read("Rules\\TEST.mes")?, b"override");
            let module = modules.join("Custom");
            let map = module.join("maps/Example");
            fs::create_dir_all(&map)?;
            fs::write(map.join("map.prp"), b"retained")?;
            updated.index_map(&module, "Example")?;
            assert_eq!(updated.read("maps/example/map.prp")?, b"retained");
            assert!(updated.index_map(&module, "..").is_err());
            Ok(())
        })();
        fs::remove_dir_all(&root)?;
        result
    }

    #[test]
    fn tile_edges_are_canonical_when_terrain_order_changes() -> Result<()> {
        let names = mes(b"{0}{abc/b 0}\n{1}{def}\n{2}{\xe9}");
        assert_eq!(names[&2], "é");
        assert_eq!(tile_path(&names, 0x000111c0)?, "art/tile/abcdef6a.art");
        assert_eq!(tile_path(&names, 0x0040e1c0)?, "art/tile/abcdef6a.art");
        assert_eq!(tile_path(&names, 0x0040f1c0)?, "art/tile/defbse0a.art");
        Ok(())
    }

    #[test]
    fn art_runs_preserve_transparency_and_mirror_each_row() -> Result<()> {
        let mut bytes = vec![0; 132 + 1024 + 28];
        bytes[0] = 1;
        bytes[12] = 1;
        bytes[32] = 1;
        bytes[136] = 0x42;
        bytes[1156] = 4;
        bytes[1160] = 2;
        bytes[1164] = 7;
        bytes.extend([4, 1, 132, 0, 1, 0, 0]);
        let blue = 0xff000042;
        assert_eq!(
            decode(&bytes, 0xc1)?.pixels,
            [blue, blue, blue, blue, 0, 0, blue, 0]
        );
        // Index one is visible but never picks. Wall rendering flips
        // the frame, while the pick mask keeps the original ART order.
        bytes[140] = 0x73;
        bytes[1188] = 2;
        let mut bits = Vec::new();
        let wall = decode_with_mask(&bytes, 0x10000001, Some(&mut bits))?;
        assert_eq!(wall.pixels[6], 0xff000073);
        assert_eq!(bits, [1 << 5]);
        let actor = decode_with_mask(&bytes, 0x20000800, Some(&mut bits))?;
        assert_eq!(actor.pixels[6], 0xff000073);
        assert_eq!(bits, [1 << 6]);
        bytes[1184] = 5;
        assert!(decode(&bytes, 0).is_err());
        bytes.pop();
        assert!(decode(&bytes, 0).is_err());
        Ok(())
    }

    #[test]
    #[ignore = "requires local Arcanum game data"]
    fn installed_archives() -> Result<()> {
        let root = std::env::var("WORLDED_GAME")?;
        let mut assets = Assets::open(Path::new(&root), "Arcanum")?;
        assert!(assets.contains(r"ART\TILE\TILENAME.MES"));
        assert!(!assets.list("maps/").is_empty());
        assert!(assets.tile_blocks((13 << 22) | 0xf1c0));
        assert!(!assets.tile_blocks(0xf1c0));
        for id in [
            0x0000f1c0,
            0x000111c0,
            0x10000000,
            0x20000800,
            0x24801820,
            0x30000400,
            0x40000000,
            0x60000040,
            0x70000000,
            0x90000000,
            0xa0000000,
            0xb6260030,
            0xb6260032,
            0xc0000000,
            0xd0000000,
            0xd1402010,
            0x50000000 | (614 << 16),
            0x50000000 | (475 << 16),
        ] {
            let frame = assets.sprite(id).with_context(|| format!("{id:08x}"))?;
            assert!(frame.pixels.iter().any(|&p| p != 0));
            eprintln!(
                "{id:08x} {}x{} @ {},{}",
                frame.width, frame.height, frame.center_x, frame.center_y
            );
        }
        Ok(())
    }
}
