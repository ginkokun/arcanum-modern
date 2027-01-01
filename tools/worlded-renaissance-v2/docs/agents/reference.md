# WorldEd command reference

The editor exposes 77 operations. See [session setup](README.md),
[worked examples](scenarios.md) and [editing rules](editing.md).

Use the operation name as `op` in JSONL or as the MCP tool name.
For example, `{"op":"status"}` returns the state of the current session.
The argument lists below describe types. Send standard JSON with quoted keys.

A question mark marks an optional field. An equals sign gives a schema default.
`uint` types are unsigned. `[T, …]` means an array and `[T × N]` has exactly N entries.
Every operation also accepts `if_revision`, the last nonnegative map revision.
On a mismatch, inspect the map again before retrying. Use `--schema` for machine-readable details.

- [Projects and navigation](#projects-and-navigation)
- [Inspection and rendering](#inspection-and-rendering)
- [Transactions and proposals](#transactions-and-proposals)
- [Terrain and structures](#terrain-and-structures)
- [Objects and prefabs](#objects-and-prefabs)
- [Scripts and dialogue](#scripts-and-dialogue)
- [Campaign and housing](#campaign-and-housing)
- [Playtesting](#playtesting)

## Projects and navigation

### `list_modules`

Discover installed campaigns and modules in the selected game folder.

No operation-specific arguments.

### `create_module`

Create the selected --module from the game's module template. Requires --write and an unused module name.

This writes the template immediately. Start without a map, before opening a transaction.

- `multiplayer?: boolean`

### `export_module`

Write a verified DAT for a saved custom module under --output-root. Existing archives are preserved.

No operation-specific arguments.

### `list_maps`

List maps in the active module and their spawn coordinates.

No operation-specific arguments.

### `new_map`

Begin an untitled map in memory. Width and height are tile counts, positive multiples of 64. Terrain defaults to index 0.

- `height: int32`
- `terrain?: uint32`
- `width: int32`

### `open_map`

Load a map by name. Refuses to discard unsaved work.

- `name: string`

### `set_start`

Set the active map and tile as the module starting position in memory.

- `x: int32`
- `y: int32`

### `save_map_as`

Register the active map under a new name. Requires --write.

Choose an unused map name. Check the assigned ID with `list_maps`.

- `name: string`

### `save_map`

Save a module map. Campaign maps are always read-only.

No operation-specific arguments.

### `list_landmarks`

Find Arcanum world map markers by local name, description or coordinates. West and south are in sectors. X and Y are map tiles.

Use `results[].id` with `go_landmark`. A description can match even when the name differs.

- `limit?: uint`
- `offset?: uint`
- `query?: string`

### `go_landmark`

Centre the session on a campaign marker from list_landmarks. Preserves edits on the main map.

- `id: int32`

### `search_project`

Search maps, loaded objects, prototypes, scripts, dialogues, coordinates or SCR operands such as global(12) and flag(3).

- `limit?: uint`
- `offset?: uint`
- `query: string`

### `status`

Show active map, revision, undo history, transaction and pending map files.

Check `map`, `revision`, `in_transaction`, `locked` and `pending_files` before editing.

No operation-specific arguments.

## Inspection and rendering

### `inspect_region`

Read tiles, script variables, lights, jump points, collision and objects. Up to 4096 tiles.

Defaults to one tile. Results include `tiles` and `sectors` keyed by sector coordinates.

- `height?: uint32`
- `width?: uint32`
- `x: int32`
- `y: int32`

### `search_objects`

Find objects in a region or across all populated sectors. Use returned x, y, proto and index for targeting.

After moving or removing an object, refresh the tile index before a second edit.

- `from?: [int32, int32]`
- `kind?: uint32`
- `limit?: uint`
- `offset?: uint`
- `proto?: uint32`
- `query?: string`
- `to?: [int32, int32]`

### `inspect_object`

Inspect properties, flags, character sheet, inventory, scripts and GUID of a placed object.

- `index?: uint`
- `proto?: uint32`
- `x: int32`
- `y: int32`

### `search_prototypes`

Find prototypes by name, category, number or kind. Pagination starts at zero.

- `kind?: uint32`
- `limit?: uint`
- `offset?: uint`
- `query?: string`

### `list_materials`

List terrain brushes, wall styles, lights and facade art IDs.

No operation-specific arguments.

### `get_sprite`

Render a thumbnail for an ART identifier or report the missing resource.

Size is 8–1024 pixels and defaults to 152. Check for an error before decoding the PNG. A substitute sprite is identified by `display_art`.

- `art: uint32`
- `size?: uint`

### `render_region`

Render a PNG in memory at tile center. Width and height are pixels. Hour is 0 through 23.

Defaults to 1024 × 768 with roofs visible. Each dimension accepts 1–4096 pixels.

- `center: [int32, int32]`
- `grid?: boolean`
- `height?: uint`
- `hour?: int32`
- `roofs?: boolean`
- `show_collision?: boolean`
- `top_down?: boolean`
- `width?: uint`

### `render_difference`

Compare the rendered map with its saved version. Unchanged pixels are dimmed, changed pixels are highlighted.

Requires a saved baseline or an attached snapshot. The reply includes `changed_pixels`.

- `center: [int32, int32]`
- `grid?: boolean`
- `height?: uint`
- `hour?: int32`
- `roofs?: boolean`
- `show_collision?: boolean`
- `top_down?: boolean`
- `width?: uint`

### `check_accessibility`

Find a cardinal path through ground, walls and static obstacles. Padding defaults to 16. Doors default to passable. Keys and scripts require a playtest.

- `doors_open?: boolean`
- `from: [int32, int32]`
- `padding?: int32`
- `to: [int32, int32]`

### `validate_map`

Check loaded resources, destinations, object identities, routes, terrain and campaign export compatibility. Set edited=true for modified sectors only.

A successful call can still report map problems. Inspect the report before saving.

- `edited?: boolean`

## Transactions and proposals

### `begin_transaction`

Group following edits into one undo step. No files are published.

- `label?: string`

### `commit_transaction`

Finish a transaction in memory. Use save_map or export_patch to publish.

No operation-specific arguments.

### `rollback`

Discard every edit since begin_transaction.

No operation-specific arguments.

### `undo`

Undo one operation or transaction.

No operation-specific arguments.

### `redo`

Restore the exact previous result including generated IDs.

No operation-specific arguments.

### `list_changes`

Compare the working map with its saved version, grouped by layer and file.

No operation-specific arguments.

### `lock_layers`

Replace the protected layer set. A composite edit touching any locked layer fails atomically.

An empty array unlocks all layers. An attached session inherits the author's locks.

- `layers: ["terrain" / "walls" / "portals" / "roofs" / "scenery" / "objects" / "critters" / "lights" / "scripts" / "jumps" / "collision" / "sectors", …]`

### `propose_changes`

Submit the private copy to a connected editor. Only the user in WorldEd can accept the proposal.

- `title: string`

### `refresh_attachment`

Discard this session's local work and reload the latest shared map.

Send `discard: true` only after deciding to abandon the current private edits.

- `discard: boolean`

## Terrain and structures

### `inspect_terrain`

Inspect a sector's template terrain, independently of individual ground tiles.

- `sx: int32`
- `sy: int32`

### `paint_terrain`

Paint template terrain by sector in a module. Explicit sectors are protected.

- `sx: int32`
- `sy: int32`
- `terrain: uint32`

### `paint_ground`

Paint a shape with an original terrain brush. Use list_materials for exact type names. Radius 0 paints a single tile.

Choose a radius of 0–64 or a diameter of 1–64. A polygon needs 2–255 vertices after the first.

- `diameter?: uint8`
- `manual?: boolean`
- `points?: [[int32, int32], …]`
- `radius?: uint32`
- `shape?: "brush" / "line" / "rectangle" / "circle" / "polygon" / "fill"`
- `to?: [int32, int32]`
- `type: string`
- `x: int32`
- `y: int32`

### `repair_ground`

Preview a unanimous terrain correction. Supply the returned [before,after] as apply to commit that exact repair.

- `apply?: [uint32, uint32]`
- `x: int32`
- `y: int32`

### `set_tile`

Set a tile using an exact ground art identifier without affecting its neighbours.

- `art: uint32`
- `x: int32`
- `y: int32`

### `set_blocked`

Set or clear a movement blocker.

- `blocked: boolean`
- `x: int32`
- `y: int32`

### `set_light`

Set a light. Color is 0xRRGGBB expressed as an integer.

Each pixel offset is between −32767 and 32767. Copy light art from `list_materials`.

- `art: uint32`
- `color: uint32`
- `flags?: uint32`
- `offset?: [int32, int32]`
- `x: int32`
- `y: int32`

### `remove_light`

Remove the light from a tile.

- `x: int32`
- `y: int32`

### `set_jump`

Set a jump destination or omit destination to clear it.

- `destination?: {flags: uint32, map: int32, x: int32, y: int32}`
- `x: int32`
- `y: int32`

### `set_sector`

Set a sector's complete properties as returned by inspect_region.

- `properties: {ambient: int32, aptitude: int32, blocked_on_world_map: boolean, counters: [uint8 × 4], flags: uint32, light: int32, music: int32, script: int32, townmap: int32}`
- `x: int32`
- `y: int32`

### `build_room`

Create a room from two corners using a structure art ID. Corners snap outwards.

- `clear_contents?: boolean`
- `from: [int32, int32]`
- `style: uint32`
- `to: [int32, int32]`

### `place_opening`

Insert or extend a door, window or arch on a wall.

- `index?: uint`
- `kind: "door" / "window" / "arch"`
- `x: int32`
- `y: int32`

### `place_facade`

Place a facade from list_materials.

- `art: uint32`
- `x: int32`
- `y: int32`

## Objects and prefabs

### `place_object`

Place an object by prototype ID. Offset is a pixel pair.

- `appearance?: uint32`
- `offset?: [int32, int32]`
- `proto: uint32`
- `quantity?: int32`
- `x: int32`
- `y: int32`

### `move_object`

Move or duplicate one object. Specify index if several objects occupy the tile.

- `copy?: boolean`
- `index?: uint`
- `offset?: [int32, int32]`
- `proto?: uint32`
- `to: [int32, int32]`
- `x: int32`
- `y: int32`

### `rotate_object`

Rotate an object clockwise. Negative steps rotate the other way.

- `index?: uint`
- `proto?: uint32`
- `steps?: int32`
- `x: int32`
- `y: int32`

### `delete_object`

Remove an object and apply its normal inventory and building rules.

- `index?: uint`
- `proto?: uint32`
- `x: int32`
- `y: int32`

### `damage_object`

Apply damage to an object or wall.

- `index?: uint`
- `proto?: uint32`
- `x: int32`
- `y: int32`

### `set_properties`

Set scalars (null restores defaults), flags and character sheet entries. Use inspect_object for names and IDs.

The field ID comes from the object inspection. A null value restores inheritance.

- `fields?: [{field: uint, value?: int32}, …]`
- `index?: uint`
- `proto?: uint32`
- `sheet?: {attributes?: {name: int32, …} = {}, flags?: [{enabled: boolean, id: int32}, …], skills?: [{control: "points" / "training", delta: int32, name: string}, …], spells?: {name: int32, …} = {}}`
- `x: int32`
- `y: int32`

### `set_inventory`

Edit owner inventory. Keep existing items by index or add new items by prototype.

Pass the complete list. Each row needs exactly one of `existing` or `proto`. Omitted items are removed.

- `index?: uint`
- `items: [{existing?: uint, proto?: uint32, slot?: int32}, …]`
- `proto?: uint32`
- `x: int32`
- `y: int32`

### `set_waypoints`

Set a critter's patrol route. Use an empty points list to clear it.

- `index?: uint`
- `night?: boolean`
- `points: [[int32, int32], …]`
- `proto?: uint32`
- `x: int32`
- `y: int32`

### `edit_prototype`

Read prototype fields and preview module-wide changes. Pass the same fields and returned confirmation with --write to persist. Independent of map undo.

- `confirmation?: string`
- `fields?: [{field: uint, value?: int32}, …]`
- `proto: uint32`

### `scatter_scenery`

Paint a reproducible stroke using scenery IDs and a path of [x,y] tiles. Skips occupied tiles, blockers, jumps and scripted ground.

Choose 1–256 scenery prototypes and 1–512 path points. One stroke places up to 2048 objects.

- `brush?: {density?: uint8 = 30, radius?: uint8 = 3, rotate?: boolean = false, seed?: uint32 = 1, spacing?: uint8 = 2}`
- `path: [[int32, int32], …]`
- `prototypes: [uint32, …]`

### `capture_prefab`

Capture a rectangle, inventory, roofs, scripts and lights for reuse. Optionally omit terrain.

- `from: [int32, int32]`
- `terrain?: boolean`
- `to: [int32, int32]`

### `paste_prefab`

Paste a captured prefab at a new origin. Entity IDs and internal links are remapped.

- `prefab: string`
- `x: int32`
- `y: int32`

## Scripts and dialogue

### `search_scripts`

Find scripts by filename or number, including shadowed resources.

- `limit?: uint`
- `offset?: uint`
- `query?: string`

### `read_script`

Read native SCR instructions, local defaults, provenance and warnings.

- `id: int32`
- `limit?: uint`
- `offset?: uint`

### `read_dialogue`

Return native DLG bytes, parser warnings and WDLG source (null for incomplete records).

Preserve the base64 `dlg` bytes. If `source` is null, review `warnings` and inspect the original in ScrEditor.

- `id: int32`

### `script_references`

Locate tile, sector and object scripts. Searches all maps unless all is false.

- `all?: boolean`
- `id: int32`

### `compile_script`

Compile Renaissance source. Optional id inherits header defaults. Export requires --output-root.

The reply includes base64 `scr`, `labels`, source line mappings and warnings. Export needs a positive ID.

- `export?: boolean`
- `id?: int32`
- `source: string`

### `compile_dialogue`

Compile WDLG source using optional labels returned by compile_script. Export requires --output-root.

Pass WDLG as a string and use the label map from the matching script build. Check `warnings` and `dlg`.

- `export?: boolean`
- `id?: int32`
- `labels?: {name: uint, …}`
- `source: string`

### `set_script`

Attach a script to a tile or to an object event. Zero detaches. Preserve instance counters unless reset is true.

Use the [event index](../../../screditor-renaissance/docs/agents/operations.jsonl) for objects. Omit it for a tile.

- `counters?: [uint8 × 4]`
- `event?: uint`
- `flags?: uint32`
- `id: int32`
- `index?: uint`
- `proto?: uint32`
- `reset?: boolean`
- `x: int32`
- `y: int32`

## Campaign and housing

### `validate_patch`

Validate campaign update compatibility and show operation counts.

Build a selection from the returned `revision` and the `key` of each chosen row.

- `id: string`
- `selection?: {keys: [string, …], revision: uint64}`

### `revert_patch`

Discard selected campaign changes in memory as one undoable edit. Use keys and revision from validate_patch.

- `selection: {keys: [string, …], revision: uint64}`

### `export_patch`

Write a Renaissance campaign patch in a new directory under the output root.

Finish the transaction first. Use a new package ID under an existing `--output-root`.

- `id: string`
- `selection?: {keys: [string, …], revision: uint64}`

### `set_house_plot`

Limit changes to a 64 by 64 campaign sector. Pass null to release the plot.

- `sector?: [uint32 × 2]`

### `suggest_house`

Prepare a listing and list available guards for the current house.

The reply contains a draft listing, guard candidates and sector. See the [house example](scenarios.md#build-a-house-for-sale).

No operation-specific arguments.

### `validate_house`

Check a draft listing against the catalogue and current scene without exporting.

- `listing: {globals: [uint32 × 2], guards: [string, …], id: string, key: uint32, price: uint32, slot: uint32, text: [[string × 5] × 2]}`

### `test_purchase`

Launch an isolated purchase with Edwin next to the player. Set automatic to buy and check the receipt without user input. Requires --allow-playtest and --catalog.

- `automatic?: boolean`
- `language?: "en" / "fr"`
- `listing: {globals: [uint32 × 2], guards: [string, …], id: string, key: uint32, price: uint32, slot: uint32, text: [[string × 5] × 2]}`

### `export_house`

Write a house and its catalogue for review in a new output directory.

Use the same listing that passed validation. The new directory contains a catalog and scene under `resources/house/`.

- `listing: {globals: [uint32 × 2], guards: [string, …], id: string, key: uint32, price: uint32, slot: uint32, text: [[string × 5] × 2]}`

## Playtesting

### `start_playtest`

Launch the installed engine in an independent temporary tree. Requires --allow-playtest.

The default is character 1 at noon at the view center. Choose character 1–8 and hour 0–23.

- `at?: [int32, int32]`
- `character?: uint8`
- `hour?: uint8`

### `playtest_status`

Read preparation progress and the player's last map and tile.

No operation-specific arguments.

### `script_trace`

Latest 96 evaluated script branches with local counters, global variables and packed global flags.

No operation-specific arguments.

### `reload_script`

Queue a compiled resource or compile source for this test alone. Trace reports the last accepted ID or its negative on rejection.

- `id: int32`
- `source?: string`

### `stop_playtest`

Stop this session's game and remove its temporary installation.

No operation-specific arguments.
