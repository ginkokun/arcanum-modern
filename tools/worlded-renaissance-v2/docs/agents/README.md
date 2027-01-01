# WorldEd for LLM agents

Use the local executable over CLI, JSON Lines or MCP. Start with `--schema`
to discover the installed build’s operations and input types.

| Need | Reference |
| --- | --- |
| Connect a client | [JSONL](#keep-a-session-open) or [MCP handshake](scenarios.md#connect-an-mcp-client) |
| Look up a tool and its fields | [Command reference](reference.md) |
| Inspect terrain, objects and layer locks | [Editing rules](editing.md) |
| Resolve a campaign location | [Landmarks](atlas.md) |
| Create a module, mod, house or proposal | [Workflows](scenarios.md) |
| Compile scripts or resolve dialogue labels | [ScrEditor for agents](../../../screditor-renaissance/docs/agents/README.md) |

Use a private session for previews. Begin a transaction for related edits.
Check the revision and inspect the diff before committing in memory. Persist
only the intended files. For an attached session, submit a proposal instead.

## Explore a map

The PowerShell examples assume a release build in the repository. Set
`GAME_DIR` to the directory containing the game archives. Use the actual
module name from `modules list`. Display names depend on the loaded
resources. A numeric prototype ID works across translations.

```powershell
$we = "./target/release/worlded-renaissance-v2.exe"
$game = "GAME_DIR"
$project = @("--game", $game, "--module", "Vormantown")
$scene = $project + @("--map", "Multiplayer-Map")
& $we --schema
& $we --game $game modules list
& $we @project maps list
& $we @scene inspect --x 1916 --y 134
& $we @scene prototypes search --name "Wood Chest"
& $we @scene objects search --name "3044"
& $we @scene script references --id 1248
& $we @scene validate --json
```

On Linux and macOS, use the executable without the extension. For example,
`./target/release/worlded-renaissance-v2 --game GAME_DIR --campaign landmarks`
lists campaign destinations. `--names-from DIR` adds prototype names from
another installation.

Map coordinates are absolute **tiles**. One sector contains 64 × 64 tiles.
Use the `x`, `y`, `proto` and `index` returned by `search_objects` to address an
instance. Inspect the tile again after moving or removing an object because
the order can change.

## Preview a change

Save this UTF-8 JSON array as `edits.json`.

```json
[
  {"op":"paint_ground","type":"grass","x":1916,"y":134,"radius":2},
  {"op":"place_object","proto":3044,"x":1916,"y":134}
]
```

Each invocation starts from disk. A batch applies its operations as a single
in-memory transaction. A failed operation stops execution before saving.

```powershell
& $we @scene batch --input edits.json
& $we @scene render difference --input edits.json --center "[1916,134]" --output difference.png
& $we @scene validate --input edits.json --edited
```

Inspect the report and PNG. To persist a batch on a working copy of a
module, add `--write --save` to the batch command. The `--write` permission
alone does not save the map.

For a prototype, call `edit_prototype` with `proto` to read its properties.
Add `fields` to preview changes across the module. To write the prototype,
repeat the same call with the returned `impact.confirmation` value in
`confirmation` in a standalone session started with `--write`. This writes
immediately, independently of map undo. Campaigns and attached sessions
cannot write prototypes.

## Keep a session open

Launch `& $we @scene --jsonl`. Each input line produces one JSON reply.
The session retains edits until it exits. This example places a chest,
inspects the result and rolls back.

```jsonl
{"op":"status"}
{"op":"begin_transaction","label":"Dock test"}
{"op":"place_object","proto":3044,"x":1916,"y":134}
{"op":"inspect_region","x":1916,"y":134}
{"op":"list_changes"}
{"op":"rollback"}
{"op":"list_changes"}
```

Check `ok` before using `result`. On failure read `error` and roll back any
open transaction. To keep the batch in memory, use `commit_transaction`
instead of `rollback`. Use `undo` or `redo` on the committed batch.
In a session started with `--write`, `save_map` explicitly saves the current
module map.

Send the previous response's `revision` as `if_revision` to guard an edit.
If the revision changed, inspect again. `render_region`, `render_difference`
and `get_sprite` return base64 PNG bytes in `data`. An optional `display_art`
identifies an alternate sprite used for display. If no sprite can be
rendered, `get_sprite` returns an error with the requested art ID.

For **MCP**, configure the executable as the server program. Pass the same
arguments with `--mcp` in place of `--jsonl`. Use `tools/list` for discovery
and `tools/call` for requests. The tool name replaces the JSON Lines `op`
field. The session runs locally without a network connection or desktop
automation.

## Create a standalone module

Choose an unused module name. Start the session with
`& $we --game $game --module ExampleHarbor --write --jsonl`. These commands
**write a new module and map**. Run them on a working installation.

```jsonl
{"op":"create_module","multiplayer":false}
{"op":"list_materials"}
{"op":"new_map","width":256,"height":256,"terrain":0}
{"op":"inspect_terrain","sx":1,"sy":1}
{"op":"set_start","x":96,"y":96}
{"op":"save_map_as","name":"Landing"}
```

Check the materials returned before selecting a terrain index. Dimensions
are positive multiples of 64 tiles. `paint_terrain` edits the base terrain
by sector and protects authored sectors. Use `paint_ground` to edit tiles.
`save_map_as` requires a new map name. Reopen the result with
`--module ExampleHarbor --map Landing` to verify its registration.

To package a custom module, save all edits and finish the transaction.
Run `& $we --game $game --module ExampleHarbor --output-root $out export module`
with an existing output directory outside game data. In JSONL or MCP use
`export_module` with no arguments. The command merges the installed archive
and loose module files, applies deletion markers, excludes saves, players
and caches, and verifies the new DAT. It returns `path` and `bytes`.
Existing files are never replaced. Reopen the DAT in a clean test installation
without a loose copy of the module to check its maps.

## Edit an object or character

Use `inspect_object` at a tile. Supply the prototype or object index to
disambiguate a stack. The response includes scalar `properties`, scripts,
inventory, and a `sheet` with flag IDs, labels and states. For characters,
the sheet also gives attribute names, stored, base and effective values,
skill points, scores, training and spell ranks.

Send only the changes to `set_properties`. For example, on a fresh module
map with prototype 17087 available, try the following in a private session.

```jsonl
{"op":"begin_transaction","label":"Review guard"}
{"op":"place_object","x":1916,"y":134,"proto":17087}
{"op":"inspect_object","x":1916,"y":134,"proto":17087}
{"op":"set_properties","x":1916,"y":134,"proto":17087,"sheet":{"attributes":{"dx":18},"skills":[{"name":"bow","control":"points","delta":1}]}}
{"op":"inspect_object","x":1916,"y":134,"proto":17087}
{"op":"rollback"}
```

- A scalar entry in `fields` uses `field` and `value`. A null value restores
  inheritance. A `sheet.flags` entry uses `id` and boolean `enabled`.
- `sheet.attributes` takes stored values from 0 to 1000 keyed by attribute
  name. `sheet.spells` takes college names and ranks from 0 to 5. Confirming
  spells turns off automatic leveling and can raise prerequisite stats.
- `sheet.skills` applies the named `points` or `training` controls in order.
  A signed `delta` repeats a step one to five times. Reduce training first
  if its minimum score prevents removing points.

The editor applies scalars, flags, attributes, spells and skills in that
order. A rejected step cancels the entire command. Read the object again
to verify the resulting effective values.

## Work with scripts and dialogues

- `read_script` returns the script instructions and defaults. Each row has
  a read-only `structured` rendering alongside the native `parts`. Use
  `script_references` to find attachments across maps. For native file edits
  that relocate callers, use [ScrEditor](../../../screditor-renaissance/docs/agents/README.md#edit-an-existing-scr).
- `compile_script` accepts a WScript source string. Pass an existing `id`
  to inherit its header. The reply includes `labels` and base64 `scr` bytes.
- `read_dialogue` returns the original base64 `dlg` bytes and a WDLG
  `source` string. Incomplete legacy records produce `warnings` and a null
  `source` to prevent data loss. The `lines` count includes recovered records.
  Review the original in ScrEditor. For a clean dialogue, pass the edited
  source and the script's `labels`
  to `compile_dialogue` to resolve symbolic targets. Preserve the original
  bytes if the exact formatting or comments matter.
- To export either compiled resource, supply a positive `id`, set `export`
  to true and launch with `--output-root DIR`. Use a separate output
  directory outside game data. Existing files are protected.

## Propose changes to an open map

Use the [shared map workflow](scenarios.md#submit-a-change-for-review).
An attached session inherits the shared snapshot and its layer locks.
It cannot write project files, export packages or launch the game.
If the snapshot is stale, review local work before discarding it with
`{"op":"refresh_attachment","discard":true}`.

## Campaign, housing and playtests

For a campaign example, save this array as `campaign.json`. Check the
destination on your map before using it in a real project.

```json
[{"op":"place_object","proto":3044,"x":62243,"y":65668}]
```

```powershell
& $we --game $game --campaign validate patch --id tarant.docks --input campaign.json
& $we --game $game --campaign export patch --input campaign.json --output tarant.docks
```

The new directory name becomes the package ID. To export a subset in a
session, run `validate_patch` and pass `selection` to `export_patch` with
the report's `revision` and the selected row `keys`. `revert_patch` accepts the
same selection for an in-memory reversal. Session exports require
`--output-root DIR`. After export, run
`python tools/world-updates/package.py prepare tarant.docks ready` to build
both [distribution formats](scenarios.md#create-a-campaign-mod).

For an Edwin Harrow property, start with `--house` and
`--catalog resources/house/catalog.json`. Set the sector with
`set_house_plot`. After building and furnishing, run `suggest_house`,
complete the listing and use `validate_house` and `export_house`.
`test_purchase` with `automatic` set to true checks a purchase in a temporary
game. Preparing the sale requires Python 3.

Add `--allow-playtest` to a standalone session to enable game tests.
`start_playtest` launches Renaissance. `playtest_status` reports preparation
and player position. During the test, use `script_trace` to inspect events
and `reload_script` to reload a script. Finish with `stop_playtest`.
