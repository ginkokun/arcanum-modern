//! Operations shared by interactive tools and headless sessions. No dialogs,
//! synthetic input or implicit saves. Coordinates are always map tiles.
use crate::{
    assets::Assets,
    document::{Document, ScriptData},
    map::{
        self, building, drag::Selection, ground::Ground, lighting, updates::housing::Listing, Map,
        Object,
    },
    palette::{self, Proto},
    preview,
    render::{Renderer, View},
};
use anyhow::{bail, ensure, Context, Result};
use base64::{engine::general_purpose::STANDARD, Engine as _};
use schemars::JsonSchema;
use serde::Deserialize;
use serde_json::{json, Value};
use std::path::PathBuf;

pub(crate) mod live;
pub(crate) mod paint;
mod scatter;
pub(crate) mod sheet;
pub use scatter::Scatter;
mod transport;
pub use paint::Shape;
pub use transport::run;
type Tile = (i32, i32);

#[derive(Deserialize, JsonSchema)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Command {
    /// Capture a rectangle, inventory, roofs, scripts and lights for reuse. Optionally omit terrain.
    CapturePrefab {
        from: Tile,
        to: Tile,
        terrain: Option<bool>,
    },
    /// Paste a captured prefab at a new origin. Entity IDs and internal links are remapped.
    PastePrefab { x: i32, y: i32, prefab: String },
    /// Set scalars (null restores defaults), flags and character sheet entries. Use inspect_object for names and IDs.
    SetProperties {
        x: i32,
        y: i32,
        proto: Option<u32>,
        index: Option<usize>,
        #[serde(default)]
        fields: Vec<FieldValue>,
        #[serde(default)]
        sheet: Box<sheet::Sheet>,
    },
    /// Edit owner inventory. Keep existing items by index or add new items by prototype.
    SetInventory {
        x: i32,
        y: i32,
        proto: Option<u32>,
        index: Option<usize>,
        items: Vec<InventoryRow>,
    },
    /// List maps in the active module and their spawn coordinates.
    ListMaps {},
    /// Discover installed campaigns and modules in the selected game folder.
    ListModules {},
    /// Create the selected --module from the game's module template. Requires --write and an unused module name.
    CreateModule { multiplayer: Option<bool> },
    /// Write a verified DAT for a saved custom module under --output-root. Existing archives are preserved.
    ExportModule {},
    /// Begin an untitled map in memory. Width and height are tile counts, positive multiples of 64. Terrain defaults to index 0.
    NewMap {
        width: i32,
        height: i32,
        terrain: Option<u32>,
    },
    /// Register the active map under a new name. Requires --write.
    SaveMapAs { name: String },
    /// Set the active map and tile as the module starting position in memory.
    SetStart { x: i32, y: i32 },
    /// Inspect a sector's template terrain, independently of individual ground tiles.
    InspectTerrain { sx: i32, sy: i32 },
    /// Paint template terrain by sector in a module. Explicit sectors are protected.
    PaintTerrain { sx: i32, sy: i32, terrain: u32 },
    /// Return native DLG bytes, parser warnings and WDLG source (null for incomplete records).
    ReadDialogue { id: i32 },
    /// Compile WDLG source using optional labels returned by compile_script. Export requires --output-root.
    CompileDialogue {
        source: String,
        id: Option<i32>,
        labels: Option<std::collections::BTreeMap<String, usize>>,
        export: Option<bool>,
    },
    /// Find Arcanum world map markers by local name, description or coordinates. West and south are in sectors. X and Y are map tiles.
    ListLandmarks {
        query: Option<String>,
        offset: Option<usize>,
        limit: Option<usize>,
    },
    /// Centre the session on a campaign marker from list_landmarks. Preserves edits on the main map.
    GoLandmark { id: i32 },
    /// Search maps, loaded objects, prototypes, scripts, dialogues, coordinates or SCR operands such as global(12) and flag(3).
    SearchProject {
        query: String,
        offset: Option<usize>,
        limit: Option<usize>,
    },
    /// Load a map by name. Refuses to discard unsaved work.
    OpenMap { name: String },
    /// Show active map, revision, undo history, transaction and pending map files.
    Status {},
    /// Submit the private copy to a connected editor. Only the user in WorldEd can accept the proposal.
    ProposeChanges { title: String },
    /// Discard this session's local work and reload the latest shared map.
    RefreshAttachment { discard: bool },
    /// Compare the working map with its saved version, grouped by layer and file.
    ListChanges {},
    /// Check loaded resources, destinations, object identities, routes, terrain and campaign export compatibility. Set edited=true for modified sectors only.
    ValidateMap { edited: Option<bool> },
    /// Launch the installed engine in an independent temporary tree. Requires --allow-playtest.
    StartPlaytest {
        at: Option<Tile>,
        character: Option<u8>,
        hour: Option<u8>,
    },
    /// Read preparation progress and the player's last map and tile.
    PlaytestStatus {},
    /// Latest 96 evaluated script branches with local counters, global variables and packed global flags.
    ScriptTrace {},
    /// Queue a compiled resource or compile source for this test alone. Trace reports the last accepted ID or its negative on rejection.
    ReloadScript { id: i32, source: Option<String> },
    /// Stop this session's game and remove its temporary installation.
    StopPlaytest {},
    /// Find a cardinal path through ground, walls and static obstacles. Padding defaults to 16. Doors default to passable. Keys and scripts require a playtest.
    CheckAccessibility {
        from: Tile,
        to: Tile,
        padding: Option<i32>,
        doors_open: Option<bool>,
    },
    /// Replace the protected layer set. A composite edit touching any locked layer fails atomically.
    LockLayers { layers: Vec<map::layers::Layer> },
    /// Compare the rendered map with its saved version. Unchanged pixels are dimmed, changed pixels are highlighted.
    RenderDifference {
        center: Tile,
        width: Option<usize>,
        height: Option<usize>,
        roofs: Option<bool>,
        hour: Option<i32>,
        top_down: Option<bool>,
        show_collision: Option<bool>,
        grid: Option<bool>,
    },
    /// Find scripts by filename or number, including shadowed resources.
    SearchScripts {
        query: Option<String>,
        offset: Option<usize>,
        limit: Option<usize>,
    },
    /// Read native SCR instructions, local defaults, provenance and warnings.
    ReadScript {
        id: i32,
        offset: Option<usize>,
        limit: Option<usize>,
    },
    /// Locate tile, sector and object scripts. Searches all maps unless all is false.
    ScriptReferences { id: i32, all: Option<bool> },
    /// Compile Renaissance source. Optional id inherits header defaults. Export requires --output-root.
    CompileScript {
        source: String,
        id: Option<i32>,
        export: Option<bool>,
    },
    /// List terrain brushes, wall styles, lights and facade art IDs.
    ListMaterials {},
    /// Read prototype fields and preview module-wide changes. Pass the same fields and returned confirmation with --write to persist. Independent of map undo.
    EditPrototype {
        proto: u32,
        fields: Option<Vec<FieldValue>>,
        confirmation: Option<String>,
    },
    /// Find prototypes by name, category, number or kind. Pagination starts at zero.
    SearchPrototypes {
        query: Option<String>,
        kind: Option<u32>,
        offset: Option<usize>,
        limit: Option<usize>,
    },
    /// Read tiles, script variables, lights, jump points, collision and objects. Up to 4096 tiles.
    InspectRegion {
        x: i32,
        y: i32,
        width: Option<u32>,
        height: Option<u32>,
    },
    /// Find objects in a region or across all populated sectors. Use returned x, y, proto and index for targeting.
    SearchObjects {
        query: Option<String>,
        proto: Option<u32>,
        kind: Option<u32>,
        from: Option<Tile>,
        to: Option<Tile>,
        offset: Option<usize>,
        limit: Option<usize>,
    },
    /// Inspect properties, flags, character sheet, inventory, scripts and GUID of a placed object.
    InspectObject {
        x: i32,
        y: i32,
        proto: Option<u32>,
        index: Option<usize>,
    },
    /// Render a PNG in memory at tile center. Width and height are pixels. Hour is 0 through 23.
    RenderRegion {
        center: Tile,
        width: Option<usize>,
        height: Option<usize>,
        roofs: Option<bool>,
        hour: Option<i32>,
        top_down: Option<bool>,
        show_collision: Option<bool>,
        grid: Option<bool>,
    },
    /// Render a thumbnail for an ART identifier or report the missing resource.
    GetSprite { art: u32, size: Option<usize> },
    /// Group following edits into one undo step. No files are published.
    BeginTransaction { label: Option<String> },
    /// Finish a transaction in memory. Use save_map or export_patch to publish.
    CommitTransaction {},
    /// Discard every edit since begin_transaction.
    Rollback {},
    /// Undo one operation or transaction.
    Undo {},
    /// Restore the exact previous result including generated IDs.
    Redo {},
    /// Save a module map. Campaign maps are always read-only.
    SaveMap {},
    /// Validate campaign update compatibility and show operation counts.
    ValidatePatch {
        id: String,
        selection: Option<PatchSelection>,
    },
    /// Discard selected campaign changes in memory as one undoable edit. Use keys and revision from validate_patch.
    RevertPatch { selection: PatchSelection },
    /// Write a Renaissance campaign patch in a new directory under the output root.
    ExportPatch {
        id: String,
        selection: Option<PatchSelection>,
    },
    /// Limit changes to a 64 by 64 campaign sector. Pass null to release the plot.
    SetHousePlot { sector: Option<[u32; 2]> },
    /// Launch an isolated purchase with Edwin next to the player. Set automatic to buy and check the receipt without user input. Requires --allow-playtest and --catalog.
    TestPurchase {
        listing: Box<Listing>,
        automatic: Option<bool>,
        language: Option<crate::playtest::Language>,
    },
    /// Check a draft listing against the catalogue and current scene without exporting.
    ValidateHouse { listing: Box<Listing> },
    /// Prepare a listing and list available guards for the current house.
    SuggestHouse {},
    /// Write a house and its catalogue for review in a new output directory.
    ExportHouse { listing: Box<Listing> },
    /// Paint a shape with an original terrain brush. Use list_materials for exact type names. Radius 0 paints a single tile.
    PaintGround {
        x: i32,
        y: i32,
        #[serde(rename = "type")]
        material: String,
        shape: Option<Shape>,
        to: Option<Tile>,
        points: Option<Vec<Tile>>,
        radius: Option<u32>,
        diameter: Option<u8>,
        manual: Option<bool>,
    },
    /// Preview a unanimous terrain correction. Supply the returned [before,after] as apply to commit that exact repair.
    RepairGround {
        x: i32,
        y: i32,
        apply: Option<(u32, u32)>,
    },
    /// Set a tile using an exact ground art identifier without affecting its neighbours.
    SetTile { x: i32, y: i32, art: u32 },
    /// Set or clear a movement blocker.
    SetBlocked { x: i32, y: i32, blocked: bool },
    /// Set a light. Color is 0xRRGGBB expressed as an integer.
    SetLight {
        x: i32,
        y: i32,
        art: u32,
        color: u32,
        flags: Option<u32>,
        offset: Option<Tile>,
    },
    /// Remove the light from a tile.
    RemoveLight { x: i32, y: i32 },
    /// Set a jump destination or omit destination to clear it.
    SetJump {
        x: i32,
        y: i32,
        destination: Option<map::Jump>,
    },
    /// Set a sector's complete properties as returned by inspect_region.
    SetSector {
        x: i32,
        y: i32,
        properties: map::SectorProperties,
    },
    /// Attach a script to a tile or to an object event. Zero detaches. Preserve instance counters unless reset is true.
    SetScript {
        x: i32,
        y: i32,
        id: i32,
        event: Option<usize>,
        proto: Option<u32>,
        index: Option<usize>,
        reset: Option<bool>,
        flags: Option<u32>,
        counters: Option<[u8; 4]>,
    },
    /// Paint a reproducible stroke using scenery IDs and a path of [x,y] tiles. Skips occupied tiles, blockers, jumps and scripted ground.
    ScatterScenery {
        path: Vec<Tile>,
        prototypes: Vec<u32>,
        brush: Option<Scatter>,
    },
    /// Place an object by prototype ID. Offset is a pixel pair.
    PlaceObject {
        x: i32,
        y: i32,
        proto: u32,
        appearance: Option<u32>,
        quantity: Option<i32>,
        offset: Option<Tile>,
    },
    /// Move or duplicate one object. Specify index if several objects occupy the tile.
    MoveObject {
        x: i32,
        y: i32,
        proto: Option<u32>,
        index: Option<usize>,
        to: Tile,
        offset: Option<Tile>,
        copy: Option<bool>,
    },
    /// Rotate an object clockwise. Negative steps rotate the other way.
    RotateObject {
        x: i32,
        y: i32,
        proto: Option<u32>,
        index: Option<usize>,
        steps: Option<i32>,
    },
    /// Remove an object and apply its normal inventory and building rules.
    DeleteObject {
        x: i32,
        y: i32,
        proto: Option<u32>,
        index: Option<usize>,
    },
    /// Apply damage to an object or wall.
    DamageObject {
        x: i32,
        y: i32,
        proto: Option<u32>,
        index: Option<usize>,
    },
    /// Set a critter's patrol route. Use an empty points list to clear it.
    SetWaypoints {
        x: i32,
        y: i32,
        proto: Option<u32>,
        index: Option<usize>,
        points: Vec<Tile>,
        night: Option<bool>,
    },
    /// Create a room from two corners using a structure art ID. Corners snap outwards.
    BuildRoom {
        from: Tile,
        to: Tile,
        style: u32,
        clear_contents: Option<bool>,
    },
    /// Insert or extend a door, window or arch on a wall.
    PlaceOpening {
        x: i32,
        y: i32,
        kind: Opening,
        index: Option<usize>,
    },
    /// Place a facade from list_materials.
    PlaceFacade { x: i32, y: i32, art: u32 },
}

#[derive(Deserialize, JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum Opening {
    Door,
    Window,
    Arch,
}

#[derive(Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct FieldValue {
    field: usize,
    value: Option<i32>,
}
#[derive(Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct InventoryRow {
    existing: Option<usize>,
    proto: Option<u32>,
    slot: Option<i32>,
}

#[derive(Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct PatchSelection {
    pub revision: u64,
    pub keys: std::collections::BTreeSet<String>,
}
#[derive(Default)]
pub struct Session {
    prototypes: Option<Vec<Proto>>,
    attachment: Option<live::Client>,
    pub output: Option<PathBuf>,
    pub catalog: Option<PathBuf>,
    pub allow_save: bool,
    pub allow_playtest: bool,
    pub player: crate::playtest::Player,
}

fn image(rgb: &[u32], width: usize, height: usize) -> Result<Value> {
    use image::{codecs::png::PngEncoder, ExtendedColorType, ImageEncoder};
    let raw: Vec<u8> = rgb
        .iter()
        .flat_map(|&p| [(p >> 16) as u8, (p >> 8) as u8, p as u8])
        .collect();
    let mut png = Vec::new();
    PngEncoder::new(&mut png).write_image(
        &raw,
        width as u32,
        height as u32,
        ExtendedColorType::Rgb8,
    )?;
    Ok(json!({"mimeType":"image/png","width":width,"height":height,"data":STANDARD.encode(png)}))
}

fn check(m: &Map, (x, y): Tile) -> Result<()> {
    ensure!(m.inside(x, y), "Outside map at ({x}, {y})");
    Ok(())
}
pub(crate) fn target(
    m: &mut Map,
    a: &mut Assets,
    (x, y): Tile,
    proto: Option<u32>,
    index: Option<usize>,
) -> Result<Object> {
    check(m, (x, y))?;
    let mut found = m
        .checked_objects(a, x >> 6, y >> 6)?
        .iter()
        .enumerate()
        .filter(|(_, o)| (o.x, o.y) == (x, y))
        .enumerate()
        .filter(|(i, (_, o))| index.is_none_or(|n| n == *i) && proto.is_none_or(|p| o.proto == p));
    let (_, (slot, &o)) = found.next().context("No matching object")?;
    ensure!(
        found.next().is_none(),
        "Multiple objects. Pass the tile index from inspect_region"
    );
    m.selected_slot = Some(slot);
    Ok(o)
}

impl Session {
    fn prototypes(&mut self, a: &mut Assets) -> &[Proto] {
        self.prototypes.get_or_insert_with(|| palette::objects(a))
    }
    fn output_path(&self, d: &Document, id: &str) -> Result<PathBuf> {
        ensure!(map::valid_name(id), "Invalid output name");
        let parent = self
            .output
            .as_ref()
            .context("Pass --output-root DIR to enable exports")?
            .canonicalize()?;
        ensure!(parent.is_dir(), "Expected an output directory");
        let root = d.root.canonicalize()?;
        for sub in ["modules", "data"] {
            let path = root.join(sub);
            if path.exists() {
                ensure!(
                    !parent.starts_with(path.canonicalize()?),
                    "Export outside game data"
                );
            }
        }
        let dest = parent.join(id);
        ensure!(
            !dest.try_exists()? && !dest.is_symlink(),
            "Output already exists"
        );
        Ok(dest)
    }

    fn export_resource(
        &self,
        d: &Document,
        id: Option<i32>,
        ext: &str,
        bytes: &[u8],
    ) -> Result<PathBuf> {
        use std::io::Write;
        let dest = self.output_path(
            d,
            &format!("{:05}.{ext}", id.context("Export requires an id")?),
        )?;
        let mut file = tempfile::NamedTempFile::new_in(dest.parent().unwrap())?;
        file.write_all(bytes)?;
        file.persist_noclobber(&dest)?;
        Ok(dest)
    }

    pub fn execute(&mut self, d: &mut Document, command: Command) -> Result<Value> {
        use Command::*;
        let difference = matches!(command, RenderDifference { .. });
        if self.attachment.is_some() {
            ensure!(
                !matches!(
                    command,
                    SaveMap {}
                        | OpenMap { .. }
                        | NewMap { .. }
                        | CreateModule { .. }
                        | ExportModule {}
                        | SaveMapAs { .. }
                        | SetStart { .. }
                        | CompileDialogue {
                            export: Some(true),
                            ..
                        }
                        | ExportHouse { .. }
                        | ExportPatch { .. }
                        | StartPlaytest { .. }
                        | TestPurchase { .. }
                        | SetHousePlot { .. }
                        | LockLayers { .. }
                        | CompileScript {
                            export: Some(true),
                            ..
                        }
                ),
                "Attached sessions only edit a private copy and submit proposals"
            );
        }
        match command {
            SearchProject {
                query,
                offset,
                limit,
            } => {
                let protos = self.prototypes(&mut d.assets);
                let hits = crate::project_search::search(
                    &query,
                    &d.maps,
                    d.map.as_mut(),
                    &mut d.assets,
                    protos,
                )?;
                return page(hits, offset, limit);
            }
            CheckAccessibility {
                from,
                to,
                padding,
                doors_open,
            } => {
                let m = d.map.as_mut().context("Open a map")?;
                return Ok(serde_json::to_value(m.accessibility(
                    &mut d.assets,
                    from,
                    to,
                    padding.unwrap_or(16),
                    doors_open.unwrap_or(true),
                )?)?);
            }
            StartPlaytest {
                at,
                character,
                hour,
            } => {
                ensure!(
                    self.allow_playtest,
                    "Start a session with --allow-playtest first"
                );
                self.player.start(
                    d,
                    at.unwrap_or((d.view.x, d.view.y)),
                    character.unwrap_or(1),
                    hour.unwrap_or(12),
                )?;
                return Ok(json!(self.player.status()));
            }
            ScriptTrace {} => return Ok(serde_json::to_value(self.player.trace()?.as_deref())?),
            ReloadScript { id, source } => {
                self.player.reload(d, id, source.as_deref())?;
                return Ok(json!({"queued":id}));
            }
            PlaytestStatus {} => return Ok(json!(self.player.status())),
            StopPlaytest {} => {
                self.player.stop();
                return Ok(json!(self.player.status()));
            }
            EditPrototype {
                proto,
                fields,
                confirmation,
            } => {
                let mut edit = map::instances::Instance::prototype(&mut d.assets, proto)?;
                let properties=edit.properties().into_iter().map(|(field,name,value,_,_)|json!({"field":field,"name":name,"value":value})).collect::<Vec<_>>();
                let Some(fields) = fields else {
                    ensure!(confirmation.is_none(), "Missing prototype fields");
                    return Ok(
                        json!({"prototype":edit.obj,"properties":properties,"read_only":d.campaign()}),
                    );
                };
                ensure!(!d.campaign(), "Campaign prototypes are read-only");
                ensure!(!fields.is_empty(), "Expected field values");
                for v in fields {
                    edit.set_property(v.field, v.value)?;
                }
                let open = d.map.iter().map(Map::checkpoint).collect();
                let impact = edit.impact(&mut d.assets, &d.maps, open, || false)?;
                if let Some(key) = confirmation {
                    ensure!(
                        self.allow_save && self.attachment.is_none(),
                        "Only a standalone session with --write can edit prototypes"
                    );
                    ensure!(
                        !impact.changes.is_empty() && impact.errors.is_empty(),
                        "Expected a complete preview with changes"
                    );
                    ensure!(
                        key == impact.confirmation,
                        "Prototype or impact changed. Preview again."
                    );
                    d.write_prototype(edit)?;
                    self.prototypes = None;
                    return Ok(json!({"saved":true,"impact":impact}));
                }
                return Ok(json!({"saved":false,"impact":impact}));
            }
            RepairGround { x, y, apply } => {
                if let Some(pair) = apply {
                    d.repair_ground((x, y), pair)?;
                } else {
                    let m = d.map.as_mut().context("Open a map")?;
                    let pair = crate::map::ground::repair(m, &mut d.assets, (x, y))
                        .context("No unambiguous terrain repair at this tile")?;
                    return Ok(json!({"x":x,"y":y,"apply":pair,"revision":d.history.revision()}));
                }
            }
            ValidateMap { edited } => {
                let campaign = d.campaign();
                let mut m = d.map.as_ref().context("Open a map")?.checkpoint();
                let report =
                    m.validate(&mut d.assets, &d.maps, edited.unwrap_or(false), campaign)?;
                return Ok(serde_json::to_value(report)?);
            }
            ProposeChanges { title } => {
                return self
                    .attachment
                    .as_mut()
                    .context("Start with --attach SESSION")?
                    .propose(d, title)
            }
            RefreshAttachment { discard } => {
                ensure!(
                    discard && !d.history.in_transaction(),
                    "Finish any transaction and pass discard=true to replace the private copy"
                );
                let client = self
                    .attachment
                    .as_ref()
                    .context("Start with --attach SESSION")?;
                self.attachment = Some(client.refresh(d)?);
                return self.execute(d, Status {});
            }
            ListChanges {} => {
                let changes = if let Some(c) = &mut self.attachment {
                    d.map
                        .as_mut()
                        .context("No active map")?
                        .changes_since(&mut c.before, &mut d.assets)?
                } else {
                    d.changes()?
                };
                return Ok(serde_json::to_value(changes)?);
            }
            SetHousePlot { sector } => {
                d.set_house_plot(sector)?;
                return Ok(json!({"plot":d.view.plot}));
            }
            LockLayers { layers } => {
                ensure!(
                    !d.history.in_transaction(),
                    "Finish the transaction before changing locks"
                );
                d.view.locks = Default::default();
                for layer in layers {
                    d.view.locks.set(layer, true);
                }
                return Ok(json!({"locked":d.view.locks.list().collect::<Vec<_>>()}));
            }
            Status {} => {
                return Ok(
                    json!({"module":d.module,"map":d.map.as_ref().map(|m|&m.info),
                "attachment":self.attachment.as_ref().map(live::Client::status),"center":[d.view.x,d.view.y],"plot":d.view.plot,"revision":d.history.revision(),"in_transaction":d.history.in_transaction(), "locked":d.view.locks.list().collect::<Vec<_>>(),
                "history":d.history.actions().map(|(label,_)|label).collect::<Vec<_>>(),
                "redo":d.history.next_redo(),"pending_files":d.map.as_ref().map(Map::pending_files),
                "size":d.map.as_ref().map(|m|[m.width,m.height]),"pending_pack":d.pending_pack}),
                )
            }
            SearchScripts {
                query,
                offset,
                limit,
            } => {
                let q = query.unwrap_or_default().to_lowercase();
                let rows = crate::scripts::catalog(&d.assets)
                    .into_iter()
                    .filter(|s| s.path.contains(&q) || s.id.to_string() == q)
                    .collect();
                return page(rows, offset, limit);
            }
            ReadScript { id, offset, limit } => {
                return crate::scripts::preview(
                    &mut d.assets,
                    id,
                    offset.unwrap_or(0),
                    limit.unwrap_or(50),
                )
            }
            ScriptReferences { id, all } => {
                return Ok(serde_json::to_value(crate::scripts::references(
                    d,
                    id,
                    all.unwrap_or(true),
                )?)?)
            }
            CompileScript { source, id, export } => {
                ensure!(
                    id.is_none_or(|n| n > 0),
                    "Expected a positive script number"
                );
                let header = id
                    .and_then(|n| d.assets.script_path(n))
                    .map(|p| d.assets.read(&p))
                    .transpose()?
                    .unwrap_or_default();
                if !header.is_empty() {
                    crate::native::inspect_script(&header)?;
                }
                let built = crate::compiler::compile(&source, &header)?;
                let warnings = crate::native::script_warnings(&built.bytes)?;
                let mut path = None;
                if export == Some(true) {
                    path = Some(self.export_resource(d, id, "scr", &built.bytes)?);
                }
                return Ok(
                    json!({"lines":built.source_lines,"labels":built.labels,"warnings":warnings,"path":path,"scr":STANDARD.encode(&built.bytes)}),
                );
            }
            CapturePrefab { from, to, terrain } => {
                let m = d.map.as_mut().context("Select a map")?;
                let group =
                    map::prefab::Prefab::area(m, &mut d.assets, from, to, terrain.unwrap_or(true))?;
                return Ok(json!({"objects":group.count(),"prefab":group.encode()?}));
            }
            ListMaps {} => return Ok(json!({"maps":d.maps})),
            ListLandmarks {
                query,
                offset,
                limit,
            } => {
                ensure!(d.campaign(), "Use --campaign to browse landmarks");
                let q = query.unwrap_or_default();
                let mut results = crate::landmarks::list(&mut d.assets)?;
                results.retain(|p| p.matches(&q));
                let mut result = page(results, offset, limit)?;
                result["map"] = json!(crate::landmarks::MAIN_MAP);
                return Ok(result);
            }
            GoLandmark { id } => {
                ensure!(d.campaign(), "Use --campaign to browse landmarks");
                let place = crate::landmarks::list(&mut d.assets)?
                    .into_iter()
                    .find(|p| p.id == id)
                    .context("Unknown landmark")?;
                if !d
                    .map
                    .as_ref()
                    .is_some_and(|m| m.info.name.eq_ignore_ascii_case(crate::landmarks::MAIN_MAP))
                {
                    ensure!(
                        self.attachment.is_none(),
                        "Cannot switch maps while attached"
                    );
                    self.execute(
                        d,
                        OpenMap {
                            name: crate::landmarks::MAIN_MAP.to_owned(),
                        },
                    )?;
                }
                d.center(place.x, place.y);
                return Ok(
                    json!({"map":crate::landmarks::MAIN_MAP,"landmark":place,"center":[d.view.x,d.view.y]}),
                );
            }
            ListModules {} => return Ok(json!({"modules":crate::portable::modules(&d.root)?})),
            CreateModule { multiplayer } => {
                ensure!(
                    self.allow_save && !d.campaign() && map::valid_name(&d.module),
                    "Pass --write and use --module with a new module name"
                );
                ensure!(
                    d.map.is_none() && !d.history.in_transaction() && !d.pending_pack,
                    "Create the module before opening a map"
                );
                let dir = d.root.join("modules");
                if dir.exists() {
                    ensure!(
                        !crate::portable::modules(&d.root)?
                            .iter()
                            .any(|n| n.eq_ignore_ascii_case(&d.module)),
                        "Module already exists"
                    );
                }
                Assets::open(&d.root, "")?.create_module(
                    &dir.join(&d.module),
                    multiplayer.unwrap_or(false).then_some("Boo!"),
                )?;
                let mut next = Document::open(&d.root, &d.module)?;
                std::mem::swap(&mut next.history, &mut d.history);
                next.history.reset();
                *d = next;
                self.prototypes = None;
            }
            NewMap {
                width,
                height,
                terrain,
            } => {
                ensure!(
                    !d.campaign() && map::valid_name(&d.module),
                    "Choose an editable module"
                );
                ensure!(
                    !d.history.in_transaction() && !d.map.as_ref().is_some_and(Map::has_edits),
                    "Unsaved changes"
                );
                let terrain = terrain.unwrap_or(0);
                ensure!(
                    terrain < 32
                        && d.assets
                            .table("terrain/terrain.mes")?
                            .contains_key(&(terrain as i32)),
                    "Unknown base terrain"
                );
                d.select(
                    Map::new(
                        map::MapInfo {
                            id: 0,
                            name: "untitled".into(),
                            x: width / 2,
                            y: height / 2,
                        },
                        width,
                        height,
                        terrain,
                    )?,
                    true,
                );
            }
            SaveMapAs { name } => {
                ensure!(
                    self.allow_save && map::valid_name(&d.module),
                    "Start with --write to allow saving the module"
                );
                ensure!(
                    map::valid_name(&name)
                        && !d.maps.iter().any(|m| m.name.eq_ignore_ascii_case(&name)),
                    "Expected a new map name"
                );
                d.save(Some(&name))?;
            }
            SetStart { x, y } => {
                ensure!(!d.campaign(), "Cannot change the campaign start");
                d.edit_map("Set start location", |m, _, _| m.set_start(x, y))?;
            }
            InspectTerrain { sx, sy } => {
                let m = d.map.as_ref().context("Open a map")?;
                let cell = m.terrain(sx, sy).context("Sector outside map")?;
                return Ok(
                    json!({"sx":sx,"sy":sy,"raw":cell,"primary":cell>>11,"secondary":(cell>>6)&31,
                    "corners":(cell>>2)&15,"variant":cell&3,"explicit":m.has_sector(sx,sy)}),
                );
            }
            PaintTerrain { sx, sy, terrain } => {
                ensure!(!d.campaign(), "Use paint_ground for campaign patches");
                d.edit_map("Paint base terrain", |m, a, _| {
                    ensure!(m.terrain(sx, sy).is_some(), "Sector outside map");
                    ensure!(
                        !m.has_sector(sx, sy),
                        "An authored sector already occupies this cell"
                    );
                    ensure!(
                        terrain < 32
                            && a.table("terrain/terrain.mes")?
                                .contains_key(&(terrain as i32)),
                        "Unknown base terrain"
                    );
                    m.paint_terrain(a, sx, sy, terrain);
                    Ok(())
                })?;
            }
            ReadDialogue { id } => {
                ensure!(id > 0, "Expected a positive dialogue number");
                let path = d.assets.dialogue_path(id).context("Dialogue not found")?;
                let bytes = d.assets.read(&path)?;
                let doc = crate::native::NativeDialogue::parse(&bytes)?;
                // Never offer a lossy editable projection of a partial record.
                let source = if doc.warnings.is_empty() {
                    Some(String::from_utf8(crate::native::dialogue_source(
                        &doc.lines,
                    )?)?)
                } else {
                    None
                };
                return Ok(json!({
                    "id":id, "path":path, "loose":d.assets.is_loose(&path),
                    "source":source, "lines":doc.lines.len(), "warnings":doc.warnings,
                    "dlg":STANDARD.encode(&bytes)
                }));
            }
            CompileDialogue {
                id,
                source,
                labels,
                export,
            } => {
                ensure!(
                    id.is_none_or(|n| n > 0),
                    "Expected a positive dialogue number"
                );
                let bytes = crate::native::compile_dialogue(
                    source.as_bytes(),
                    &labels.unwrap_or_default(),
                )?;
                let lines = crate::native::parse_dialogue(&bytes)?;
                let warnings = crate::native::validate_dialogue(&lines)?;
                let path = if export == Some(true) {
                    Some(self.export_resource(d, id, "dlg", &bytes)?)
                } else {
                    None
                };
                return Ok(
                    json!({"lines":lines.len(),"warnings":warnings,"path":path,"dlg":STANDARD.encode(bytes)}),
                );
            }
            OpenMap { name } => {
                ensure!(
                    !d.history.in_transaction() && !d.map.as_ref().is_some_and(Map::has_edits),
                    "Unsaved changes"
                );
                d.load(&name)?;
            }
            ListMaterials {} => {
                let terrain = d.assets.table("terrain/terrain.mes").ok().cloned();
                return Ok(json!({"terrain":terrain,"ground":d.ground.choices,
                "structures":palette::art_choices(&mut d.assets,4),
                "lights":palette::art_choices(&mut d.assets,6),
                "facades":palette::art_choices(&mut d.assets,12)}));
            }
            SearchPrototypes {
                query,
                kind,
                offset,
                limit,
            } => {
                let q = crate::landmarks::fold(&query.unwrap_or_default());
                let rows: Vec<_> = self
                    .prototypes(&mut d.assets)
                    .iter()
                    .filter(|p| kind.is_none_or(|k| k == p.kind) && matches_query(p, &q))
                    .collect();
                return page(rows, offset, limit);
            }
            BeginTransaction { label } => {
                d.begin_transaction(label.unwrap_or_else(|| "Batch".to_owned()))?
            }
            CommitTransaction {} => d.commit_transaction()?,
            Rollback {} => d.rollback()?,
            Undo {} => d.undo()?,
            Redo {} => d.redo()?,
            ExportModule {} => {
                ensure!(
                    !d.campaign() && map::valid_name(&d.module),
                    "Choose a custom module"
                );
                ensure!(
                    !d.untitled
                        && !d.history.in_transaction()
                        && !d.map.as_ref().is_some_and(Map::has_edits),
                    "Save the module before exporting"
                );
                let path = self.output_path(d, &format!("{}.dat", d.module))?;
                let bytes = Assets::export_module(&d.root, &d.module, &path)?;
                return Ok(json!({"path":path,"bytes":bytes}));
            }
            SaveMap {} => {
                ensure!(
                    self.allow_save,
                    "Start with --write to allow saving the module"
                );
                ensure!(map::valid_name(&d.module), "Missing module");
                d.save(None)?;
            }
            RevertPatch { selection } => {
                ensure!(
                    d.campaign() && !d.history.in_transaction(),
                    "Review a campaign outside an active transaction"
                );
                ensure!(
                    selection.revision == d.history.revision(),
                    "Refresh campaign changes"
                );
                d.edit_map("Revert campaign changes", |m, a, _| {
                    *m = m.without_patch_rows(a, &selection.keys)?;
                    Ok(())
                })?;
            }
            ValidatePatch {
                ref id,
                ref selection,
            }
            | ExportPatch {
                ref id,
                ref selection,
            } => {
                ensure!(d.campaign(), "Open the Arcanum campaign");
                let update = d
                    .map
                    .as_mut()
                    .context("No map")?
                    .campaign_update(&mut d.assets, id)?;
                let revision = d.history.revision();
                let update = if let Some(selection) = selection {
                    ensure!(selection.revision == revision, "Refresh campaign changes");
                    update.selected(&selection.keys)?
                } else {
                    update
                };
                let dest = if matches!(command, ExportPatch { .. }) {
                    ensure!(
                        !d.history.in_transaction(),
                        "Commit the transaction before exporting"
                    );
                    let dest = self.output_path(d, id)?;
                    update.export(&dest)?;
                    Some(dest)
                } else {
                    None
                };
                return Ok(
                    json!({"summary":update.summary(),"path":dest,"manifest":update.manifest()?,"revision":revision,"rows":update.rows()}),
                );
            }
            SuggestHouse {} | ValidateHouse { .. } | TestPurchase { .. } | ExportHouse { .. } => {
                ensure!(d.campaign(), "Open the Arcanum campaign");
                let catalog: Value = serde_json::from_slice(&std::fs::read(
                    self.catalog.as_ref().context("Pass --catalog FILE")?,
                )?)?;
                if let TestPurchase {
                    listing,
                    automatic,
                    language,
                } = command
                {
                    ensure!(
                        self.allow_playtest,
                        "Start a session with --allow-playtest first"
                    );
                    let request = crate::playtest::Purchase::new(
                        d,
                        catalog,
                        *listing,
                        automatic.unwrap_or(false),
                        language,
                    )?;
                    self.player.purchase(d, request, 1, 12)?;
                    return Ok(json!(self.player.status()));
                }
                let update = d
                    .map
                    .as_mut()
                    .context("No map")?
                    .campaign_update(&mut d.assets, "housing.preview")?;
                if let ValidateHouse { listing } = command {
                    return update.validate_house(&catalog, &listing);
                }
                if let ExportHouse { listing } = command {
                    ensure!(
                        !d.history.in_transaction(),
                        "Commit the transaction before exporting"
                    );
                    let dest = self.output_path(d, &listing.id)?;
                    update.export_house(&dest, &catalog, &listing)?;
                    return Ok(json!({"path":dest}));
                }
                return Ok(
                    json!({"listing":Listing::suggest(&catalog)?,"guards":update.agents(),"sector":update.house_sector()?}),
                );
            }
            GetSprite { art, size } => {
                let size = size.unwrap_or(152);
                ensure!((8..=1024).contains(&size), "Size must be 8..1024");
                let mut pixels = vec![0; size * size];
                preview::thumbnail(&mut d.assets, art, &mut pixels, size, size)?;
                let mut out = image(&pixels, size, size)?;
                let shown = d.assets.display_art(art);
                if shown != art {
                    out["display_art"] = json!(shown);
                }
                return Ok(out);
            }
            RenderDifference {
                center,
                width,
                height,
                roofs,
                hour,
                top_down,
                show_collision,
                grid,
            }
            | RenderRegion {
                center,
                width,
                height,
                roofs,
                hour,
                top_down,
                show_collision,
                grid,
            } => {
                let saved = if !difference {
                    None
                } else if let Some(client) = &self.attachment {
                    Some(client.before.checkpoint())
                } else {
                    Some(d.saved_version()?)
                };
                let m = d.map.as_mut().context("Open a map")?;
                check(m, center)?;
                let (width, height) = (width.unwrap_or(1024), height.unwrap_or(768));
                ensure!(
                    (1..=4096).contains(&width) && (1..=4096).contains(&height),
                    "Invalid render size"
                );
                let mut v = View {
                    x: center.0,
                    y: center.1,
                    width,
                    height,
                    roofs: roofs.unwrap_or(true),
                    top_down: top_down.unwrap_or(false),
                    blockers: show_collision.unwrap_or(false),
                    grid: grid.unwrap_or(false),
                    indoor: d.view.indoor,
                    outdoor: d.view.outdoor,
                    ..Default::default()
                };
                if let Some(h) = hour {
                    ensure!((0..24).contains(&h), "Expected hour 0..23");
                    (v.indoor, v.outdoor) =
                        lighting::map_scheme(&mut d.assets, &m.info.name, 0, h)?;
                }
                let mut renderer = Renderer::default();
                if let Some(mut before) = saved {
                    let delta = renderer.difference(&mut before, m, &mut d.assets, &v);
                    let mut result = image(&delta.pixels, width, height)?;
                    result["changed_pixels"] = json!(delta.changed);
                    return Ok(result);
                }
                return image(renderer.draw(m, &mut d.assets, &v), width, height);
            }
            InspectRegion {
                x,
                y,
                width,
                height,
            } => return inspect(d, (x, y), width.unwrap_or(1), height.unwrap_or(1)),
            InspectObject { x, y, proto, index } => {
                let m = d.map.as_mut().context("No map")?;
                let o = target(m, &mut d.assets, (x, y), proto, index)?;
                m.selected = Some(o);
                let inventory = if matches!(o.kind, 2 | 16) {
                    m.inventory(&mut d.assets, x, y).map(|list| {
                        json!(list
                            .iter()
                            .enumerate()
                            .map(|(i, f)| json!({"index":i,"proto":f.proto,"slot":f.slot}))
                            .collect::<Vec<_>>())
                    })
                } else {
                    Ok(Value::Null)
                };
                let edit = m.instance(&mut d.assets, x, y);
                m.selected_slot = None;
                m.selected = None;
                let edit = edit?;
                let properties=edit.properties().into_iter().map(|(field,name,value,default,explicit)|json!({"field":field,"name":name,"value":value,"default":default,"explicit":explicit})).collect::<Vec<_>>();
                let rows = edit.array(32)?;
                let scripts:Vec<_>=rows.iter().map(|(event,_)|json!({"event":event,"data":ScriptData::attachment(&rows,*event)})).collect();
                return Ok(
                    json!({"object":o,"properties":properties,"sheet":sheet::inspect(&edit,&mut d.assets)?,"inventory":inventory?,"id":edit.id_label(),"scripts":scripts,"waypoints":if o.kind==16{edit.waypoints(false)?}else{vec![]}}),
                );
            }
            SearchObjects {
                query,
                proto,
                kind,
                from,
                to,
                offset,
                limit,
            } => {
                let m = d.map.as_mut().context("Open a map")?;
                let a = &mut d.assets;
                let start = from.unwrap_or((0, 0));
                let end = to.unwrap_or((m.width - 1, m.height - 1));
                check(m, start)?;
                check(m, end)?;
                ensure!(
                    start.0 <= end.0 && start.1 <= end.1,
                    "Invalid search bounds"
                );
                let ids = query.map(|q| {
                    let q = crate::landmarks::fold(&q);
                    self.prototypes(a)
                        .iter()
                        .filter(|p| matches_query(p, &q))
                        .map(|p| p.id)
                        .collect::<std::collections::HashSet<_>>()
                });
                let mut results = Vec::new();
                for (sx, sy) in m.populated_sectors() {
                    if sx < start.0 >> 6 || sx > end.0 >> 6 || sy < start.1 >> 6 || sy > end.1 >> 6
                    {
                        continue;
                    }
                    let mut counts = std::collections::HashMap::new();
                    for o in m.checked_objects(a, sx, sy)? {
                        let count = counts.entry((o.x, o.y)).or_insert(0usize);
                        let index = *count;
                        *count += 1;
                        if (start.0..=end.0).contains(&o.x)
                            && (start.1..=end.1).contains(&o.y)
                            && proto.is_none_or(|p| p == o.proto)
                            && kind.is_none_or(|k| k == o.kind)
                            && ids.as_ref().is_none_or(|ids| ids.contains(&o.proto))
                        {
                            results.push((index, *o));
                        }
                    }
                }
                return page(results, offset, limit);
            }
            edit => {
                let label = edit.label();
                d.edit_map(label, |m, a, g| self.edit(m, a, g, edit))?;
            }
        }
        self.execute(d, Status {})
    }

    fn edit(&mut self, m: &mut Map, a: &mut Assets, g: &mut Ground, cmd: Command) -> Result<()> {
        use Command::*;
        let point = match &cmd {
            PastePrefab { x, y, .. }
            | SetInventory { x, y, .. }
            | SetProperties { x, y, .. }
            | PaintGround { x, y, .. }
            | SetTile { x, y, .. }
            | SetBlocked { x, y, .. }
            | SetLight { x, y, .. }
            | RemoveLight { x, y }
            | SetJump { x, y, .. }
            | SetSector { x, y, .. }
            | SetScript { x, y, .. }
            | PlaceObject { x, y, .. }
            | MoveObject { x, y, .. }
            | RotateObject { x, y, .. }
            | DeleteObject { x, y, .. }
            | DamageObject { x, y, .. }
            | SetWaypoints { x, y, .. }
            | PlaceOpening { x, y, .. }
            | PlaceFacade { x, y, .. } => (*x, *y),
            ScatterScenery { path, .. } => *path.first().context("No stroke points")?,
            BuildRoom { from, .. } => *from,
            _ => bail!("Not an edit"),
        };
        check(m, point)?;
        let (x, y) = point;
        match cmd {
            PastePrefab { prefab, .. } => {
                map::prefab::Prefab::decode(&prefab)?.paste(m, a, point)?;
            }
            SetProperties {
                proto,
                index,
                fields,
                sheet,
                ..
            } => {
                let o = target(m, a, point, proto, index)?;
                m.selected = Some(o);
                let mut edit = m.instance(a, x, y)?;
                ensure!(
                    !fields.is_empty() || !sheet.is_empty(),
                    "Expected fields or sheet changes"
                );
                for v in fields {
                    edit.set_property(v.field, v.value)?;
                }
                sheet.apply(&mut edit, a)?;
                m.update_instance(a, edit)?;
            }
            SetInventory {
                proto,
                index,
                items,
                ..
            } => {
                let o = target(m, a, point, proto, index)?;
                m.selected = Some(o);
                let before = m.inventory(a, x, y)?;
                let mut after = vec![];
                for item in items {
                    let mut row = match (item.existing, item.proto) {
                        (Some(i), None) => *before.get(i).context("No such inventory item")?,
                        (None, Some(proto)) => map::instances::inventory::Item {
                            id: [0; 24],
                            slot: -1,
                            proto,
                        },
                        _ => bail!("Supply existing or proto for each item"),
                    };
                    if let Some(slot) = item.slot {
                        row.slot = slot;
                    }
                    after.push(row);
                }
                m.replace_inventory(a, x, y, &after)?;
            }
            PaintGround {
                material,
                shape,
                to,
                points,
                radius,
                diameter,
                manual,
                ..
            } => {
                let name = match material.to_ascii_lowercase().as_str() {
                    "grass" => "grs",
                    "dirt" => "drt",
                    "deep_water" => "dwr",
                    _ => &material,
                };
                let art = g
                    .choices
                    .iter()
                    .find(|(art, label)| {
                        label.eq_ignore_ascii_case(name) || art.to_string() == name
                    })
                    .with_context(|| {
                        format!("Unknown terrain brush '{material}'. Use list_materials")
                    })?
                    .0;
                let cells = paint::cells(
                    m,
                    a,
                    point,
                    shape.unwrap_or_default(),
                    to,
                    points.unwrap_or_default(),
                    radius.unwrap_or_default(),
                )?;
                ensure!(
                    diameter.is_none() || radius.is_none(),
                    "Use diameter or radius"
                );
                let cells = paint::widen(m, cells, diameter.unwrap_or(1))?;
                g.plan(
                    m,
                    a,
                    cells.into_iter().map(|pos| (pos, art)),
                    manual.unwrap_or(false),
                )?
                .apply(m, a, g)?;
            }
            SetTile { art, .. } => {
                ensure!(art >> 28 == 0, "Invalid tile art");
                m.set_tile(a, x, y, art)?;
            }
            SetBlocked { blocked, .. } => m.set_blocked(a, x, y, blocked)?,
            SetJump { destination, .. } => m.set_jump(x, y, destination)?,
            SetSector { properties, .. } => m.set_sector_properties(a, x, y, properties)?,
            SetLight {
                art,
                color,
                flags,
                offset,
                ..
            } => {
                ensure!(art >> 28 == 9 && color <= 0xffffff, "Invalid light");
                let (offset_x, offset_y) = checked_offset(offset.unwrap_or_default())?;
                m.set_light(
                    a,
                    x,
                    y,
                    Some(lighting::Light {
                        x,
                        y,
                        offset_x,
                        offset_y,
                        flags: flags.unwrap_or_default(),
                        art,
                        color,
                    }),
                )?;
            }
            RemoveLight { .. } => m.set_light(a, x, y, None)?,
            ScatterScenery {
                path,
                prototypes,
                brush,
            } => {
                let list = self.prototypes(a);
                let items = brush
                    .unwrap_or_default()
                    .plan(m, a, &path, &prototypes, list)?;
                ensure!(!items.is_empty(), "No eligible tiles in the stroke");
                Scatter::apply(m, a, items)?;
            }
            PlaceObject {
                proto,
                appearance,
                quantity,
                offset,
                ..
            } => {
                let p = self
                    .prototypes(a)
                    .iter()
                    .find(|p| p.id == proto)
                    .context("Unknown prototype")?;
                let mut brush = m.prototype_brush(a, p, appearance, quantity.unwrap_or(1))?;
                brush.position(point, checked_offset(offset.unwrap_or_default())?);
                m.commit_brush(a, brush)?;
            }
            SetScript {
                event,
                id,
                proto,
                index,
                reset,
                flags,
                counters,
                ..
            } => {
                ensure!(id >= 0, "Negative script number");
                let update = |a: &mut Assets, mut script: ScriptData| {
                    if id == 0 {
                        return ScriptData::default();
                    }
                    if reset == Some(true) || script.id == 0 {
                        script.assign(a, id);
                    }
                    script.id = id;
                    if let Some(v) = flags {
                        script.flags = v;
                    }
                    if let Some(v) = counters {
                        script.counters = v;
                    }
                    script
                };
                if let Some(event) = event {
                    ensure!(
                        event < crate::operations::ATTACHMENTS.len(),
                        "Invalid script event"
                    );
                    let o = target(m, a, point, proto, index)?;
                    m.selected = Some(o);
                    let mut edit = m.instance(a, x, y)?;
                    let script = ScriptData::attachment(&edit.array(32)?, event);
                    update(a, script).save_attachment(&mut edit, event)?;
                    m.update_instance(a, edit)?;
                } else {
                    ensure!(
                        proto.is_none() && index.is_none(),
                        "An object script needs an event number"
                    );
                    let script = ScriptData::read(m, a, x, y);
                    update(a, script).apply(m, a, x, y)?;
                }
            }
            BuildRoom {
                from,
                to,
                style,
                clear_contents,
            } => {
                check(m, to)?;
                let (x0, y0, x1, y1) = building::bounds(from, to);
                check(m, (x0, y0))?;
                check(m, (x1, y1))?;
                ensure!(
                    i64::from(x1 - x0 + 1) * i64::from(y1 - y0 + 1) <= 65536,
                    "Room too large"
                );
                ensure!(
                    palette::art_choices(a, 4)
                        .iter()
                        .any(|(id, _)| *id == style),
                    "Unknown building style"
                );
                building::plan_room(
                    m,
                    a,
                    style,
                    (x0, y0, x1, y1),
                    !clear_contents.unwrap_or(false),
                )?;
            }
            PlaceFacade { art, .. } => building::apply(m, a, 12, art, point, point, true)?,
            PlaceOpening { kind, index, .. } => {
                let walls: Vec<_> = m
                    .checked_objects(a, x >> 6, y >> 6)?
                    .iter()
                    .filter(|o| (o.x, o.y) == point)
                    .enumerate()
                    .filter(|(i, o)| o.kind == 0 && index.is_none_or(|n| n == *i))
                    .map(|(_, o)| *o)
                    .collect();
                ensure!(walls.len() == 1, "Select one wall by its tile index");
                let tool = match kind {
                    Opening::Door => 5,
                    Opening::Window => 11,
                    Opening::Arch => 14,
                };
                building::click(m, a, tool, Some(walls[0]), false)?;
            }
            MoveObject {
                proto,
                index,
                to,
                offset,
                copy,
                ..
            } => {
                let o = target(m, a, point, proto, index)?;
                check(m, to)?;
                m.selected = Some(o);
                let sel = Selection::Object(o);
                m.drag_to(
                    a,
                    sel,
                    to,
                    checked_offset(offset.unwrap_or_else(|| sel.offset()))?,
                    copy.unwrap_or(false),
                )?;
            }
            RotateObject { proto, index, .. }
            | DamageObject { proto, index, .. }
            | DeleteObject { proto, index, .. }
            | SetWaypoints { proto, index, .. } => {
                let o = target(m, a, point, proto, index)?;
                m.selected = Some(o);
                let mut edit = m.instance(a, x, y)?;
                match cmd {
                    RotateObject { steps, .. } => {
                        for _ in 0..steps.unwrap_or(1).rem_euclid(8) {
                            edit.rotate()?;
                        }
                        m.update_instance(a, edit)?;
                    }
                    DeleteObject { .. } => m.delete_from_menu(a, x, y)?,
                    DamageObject { .. } if matches!(o.kind, 0 | 1 | 16) => {
                        building::click(m, a, 7, Some(o), false)?;
                    }
                    DamageObject { .. } => m.damage_object(a, edit)?,
                    SetWaypoints { points, night, .. } => {
                        ensure!(o.kind == 16, "Expected a critter");
                        for &tile in &points {
                            check(m, tile)?;
                        }
                        ensure!(
                            map::batch::valid_route(&points),
                            "Route segments must fit 31 tiles, including the return"
                        );
                        edit.set_waypoints(night.unwrap_or(false), &points)?;
                        m.update_instance(a, edit)?;
                    }
                    _ => unreachable!(),
                }
            }
            _ => bail!("Not an edit"),
        }
        m.selected_slot = None;
        m.selected = None;
        Ok(())
    }
}

impl Command {
    fn label(&self) -> &'static str {
        use Command::*;
        match self {
            SetProperties { .. } => "Edit properties",
            SetInventory { .. } => "Edit inventory",
            PastePrefab { .. } => "Paste prefab",
            PaintGround { .. } => "Paint ground",
            SetTile { .. } => "Set tile",
            SetBlocked { .. } => "Edit collision",
            SetJump { .. } => "Set jump",
            SetSector { .. } => "Edit sector",
            SetLight { .. } => "Set light",
            RemoveLight { .. } => "Remove light",
            SetScript { .. } => "Attach script",
            BuildRoom { .. } => "Build room",
            PlaceOpening { .. } => "Place opening",
            PlaceFacade { .. } => "Place facade",
            ScatterScenery { .. } => "Paint scenery",
            PlaceObject { .. } => "Place object",
            MoveObject {
                copy: Some(true), ..
            } => "Duplicate object",
            MoveObject { .. } => "Move object",
            RotateObject { .. } => "Rotate object",
            DeleteObject { .. } => "Delete object",
            DamageObject { .. } => "Damage object",
            SetWaypoints { .. } => "Edit route",
            _ => "Command",
        }
    }
}

fn checked_offset(p: Tile) -> Result<Tile> {
    ensure!(
        p.0.unsigned_abs() <= 32767 && p.1.unsigned_abs() <= 32767,
        "Invalid pixel offset"
    );
    Ok(p)
}

fn page<T: serde::Serialize>(
    rows: Vec<T>,
    offset: Option<usize>,
    limit: Option<usize>,
) -> Result<Value> {
    let offset = offset.unwrap_or(0);
    let limit = limit.unwrap_or(100);
    ensure!(
        (1..=1000).contains(&limit),
        "Expected a page size between 1 and 1000"
    );
    let end = offset.saturating_add(limit).min(rows.len());
    Ok(
        json!({"total":rows.len(),"next":(end<rows.len()).then_some(end),"results":&rows[offset.min(end)..end]}),
    )
}
fn matches_query(p: &Proto, q: &str) -> bool {
    p.matches(q)
}

fn inspect(d: &mut Document, (x, y): Tile, w: u32, h: u32) -> Result<Value> {
    let m = d.map.as_mut().context("Open a map")?;
    let a = &mut d.assets;
    ensure!(
        w > 0 && h > 0 && u64::from(w) * u64::from(h) <= 4096,
        "Expected 1..4096 tiles"
    );
    check(m, (x, y))?;
    ensure!(
        w as i32 <= m.width - x && h as i32 <= m.height - y,
        "Region extends outside map"
    );
    let mut tiles = Vec::new();
    let mut sectors = std::collections::BTreeMap::new();
    for y in y..y + h as i32 {
        for x in x..x + w as i32 {
            let key = format!("{},{}", x >> 6, y >> 6);
            if let std::collections::btree_map::Entry::Vacant(e) = sectors.entry(key) {
                e.insert(m.sector_properties(a, x, y)?);
            }
            let objects: Vec<_> = m
                .checked_objects(a, x >> 6, y >> 6)?
                .iter()
                .filter(|o| (o.x, o.y) == (x, y))
                .copied()
                .collect();
            let tile = m.tile(a, x, y).context("Failed to load terrain")?;
            tiles.push(json!({"x":x,"y":y,"art":tile,"roof":m.roof(a,x,y),"blocked":m.blocked(a,x,y),
                "script":ScriptData::read(m,a,x,y),"light":m.light(a,x,y),"jump":m.jump(x,y),"objects":objects}));
        }
    }
    Ok(json!({"tiles":tiles,"sectors":sectors}))
}
