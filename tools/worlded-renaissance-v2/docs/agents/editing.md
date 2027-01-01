# WorldEd editing rules for LLM agents

Read [session setup](README.md) for permissions and transports. Consult the
[command reference](reference.md) for required fields. Inspect the active
map, target and protected layers before editing.

## Coordinates and discovery

Map positions are absolute tiles. A sector is 64 × 64 tiles. Divide X and Y
by 64 and round down to get the sector coordinates. A pixel offset changes
the sprite position within a tile.

Use `list_maps` and `open_map`, then `status` to verify the map
and size. `search_project` includes maps, loaded objects, resources and script
operands. To search populated sectors use `search_objects`. For paged results,
send `next` back as `offset` until it is null. A standard page holds 100
entries, with a configurable limit of 1–1000.

`list_materials` returns terrain templates, ground brushes,
structures, lights and facades. `search_prototypes` finds object definitions.
Use `get_sprite` with the object's graphics identifier. If
`display_art` is present, the editor substituted a preview image. Keep the
original art ID when preserving the resource.

Use `lock_layers` to replace the entire protected set.
Finish the transaction before changing locks. A composite edit touching a
locked layer fails as a unit.

## Target objects and inventories

Use `inspect_region` to read up to 4096 tiles at a time. Each tile has an
ordered `objects` array. Use the zero-based position within that tile, or
the `index` returned by `search_objects`, along with `x`, `y` and `proto`.
Reinspect after a move, deletion or inventory transfer.

- `inspect_object` reveals instance fields, attachments and identity.
  `set_properties` takes field IDs with integer values. Use an explicit
  `null` value to restore inheritance.
- `set_inventory` replaces the full list. Include every item you want to
  keep. Use `{"existing":0}` to keep the first item, or supply `proto` to
  create a new item. Each row accepts one of those sources and an optional
  `slot`. An empty array empties the inventory.
- `place_object` accepts appearance, quantity and pixel offsets.
  `move_object` takes a destination tile and can copy with `copy: true`.
  `rotate_object` accepts signed steps. Inspect the area after
  `damage_object` or `delete_object`.
- For `edit_prototype`, first inspect the prototype, then supply fields
  and review `impact`. Only a standalone writable session can apply the
  same fields with the matching confirmation. See [agent permissions](README.md#preview-a-change).

## Paint ground and repair transitions

Open a saved test map at least 128 × 128 tiles across, such as the
[Landing map](scenarios.md#create-a-standalone-adventure). The difference
renderer needs a saved baseline. Start a session with
`worlded-renaissance-v2 --game GAME --module WillowTrail --map Landing --jsonl`.
This example crosses the sector boundary at X = 64. Look at the PNG before
sending the last line.

```jsonl
{"op":"begin_transaction","label":"Practice pond"}
{"op":"paint_ground","type":"deep_water","shape":"circle","x":64,"y":32,"radius":4}
{"op":"render_difference","center":[64,32],"width":800,"height":480,"grid":true}
{"op":"validate_map","edited":true}
{"op":"rollback"}
```

`paint_ground` takes a brush from `list_materials` or the aliases `grass`,
`dirt` and `deep_water`. Use either `radius` or `diameter`. Lines and rectangles
need `to`. A polygon starts at `x,y` with 2–255 additional vertices in
`points`. A fill starts at `x,y`. Split large operations into smaller strokes
if the footprint exceeds 65,536 cells. `set_tile` applies exact art without
updating neighbors. To fix a seam, call `repair_ground` for the tile, then
return the exact `apply` pair to confirm. If the tile changed, preview again.

Base terrain is a separate sector setting. `inspect_terrain` takes sector
indexes `sx,sy`. If `explicit` is true, the sector already contains authored
data. `paint_terrain` only changes unauthored module sectors. Pick a valid
template index below 32. For a campaign site, paint individual ground tiles.

## Scatter scenery

A stable path, seed, prototype list and
starting scene let you repeat the layout with `scatter_scenery`.

Supply 1–512 path points, a radius of 0–16 tiles, density of 1–100 percent
and spacing of 1–16 tiles. Occupied tiles, blockers, jumps and scripted
ground are skipped. A stroke can travel up to 2048 tiles and cover up to
16,384 tiles. Use shorter strokes near paths and check access afterward.

## Build and copy rooms

Use `build_room` with a structure art ID. Inspect the snapped
walls before calling `place_opening`. `place_facade` takes a facade art ID.
For a reusable area, send opposite tile corners to `capture_prefab` and
keep the returned `prefab` string intact. Pass it to `paste_prefab` with the
new origin. Internal object IDs and links are remapped. Verify external
references and any resources that differ between modules.

## Patrols

Use `set_waypoints` with an ordered `points` list. Specify `night`
for the night route. Send an empty list to clear that route. Check day and night routes separately.

## Attachments, sectors and lighting

With `set_script`, omit `event` for a tile. For an object supply the
[event index](../../../screditor-renaissance/docs/agents/operations.jsonl) and
target the instance. ID 0 detaches. Set `reset: true` to load header defaults
before explicit flags or counters. To edit a sector, copy its full entry
from `inspect_region` under `sectors["sx,sy"]`, change only intended values
and pass the complete `properties` to `set_sector` with a tile in that sector.

Use `set_light` with light art and an integer RGB color. For warm orange,
`16752640` corresponds to `0xFFA000`. Use `remove_light` to remove the source.
`set_blocked` changes tile collision. `set_jump` sets or clears travel.
Reinspect after each change and render the site at several hours.

## Validate in game

Launch a standalone session with `--allow-playtest`. Call
`start_playtest` with an optional tile, character 1–8 and hour 0–23. Poll
`playtest_status` before interacting. Use `script_trace` for recent branches
and `reload_script` for a script change. Stop with `stop_playtest`.
`check_accessibility` is a static path test. A successful route still needs
a playtest for keys, scripts and other runtime conditions.
