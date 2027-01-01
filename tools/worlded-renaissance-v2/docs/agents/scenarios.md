# WorldEd workflows for LLM agents

- [Create a module and export its DAT](#create-a-standalone-adventure)
- [Build a campaign mod and prepare review files](#create-a-campaign-mod)
- [Build and validate a house](#build-a-house-for-sale)
- [Attach a reward script](#give-a-reward-once)
- [Connect two maps](#connect-two-maps)
- [Propose edits to a shared map](#submit-a-change-for-review)
- [Connect over MCP](#connect-an-mcp-client)

See [session setup](README.md), [editing rules](editing.md) and the
[command reference](reference.md). The campaign and house examples use
the same location. Use separate sessions and avoid installing both examples
on the same map.

Run shell examples from the repository root with the release binaries on your
path. Replace `GAME` with your game directory and `OUT` with an existing
output directory outside the game. Use a disposable installation for lessons
that write a module or install content. Each example starts in a fresh session.

Send one JSON object per line. Wait for `ok: true` at each step. If a command
fails, read `error` and call `status`. Use `rollback` if a transaction is
open. A transaction covers edits in memory. It cannot remove a module you
created or undo a file you already exported.

## Create a standalone adventure

Check `list_modules` before choosing a name. Start a writable session without a map.

```sh
worlded-renaissance-v2 --game GAME --module WillowTrail --write --jsonl
```

```jsonl
{"op":"create_module","multiplayer":false}
{"op":"list_materials"}
{"op":"new_map","width":128,"height":128,"terrain":0}
{"op":"begin_transaction","label":"Trail and treasure"}
{"op":"set_start","x":24,"y":24}
{"op":"paint_ground","type":"dirt","shape":"line","x":24,"y":24,"to":[38,24],"diameter":3}
{"op":"place_object","proto":3044,"x":39,"y":24}
{"op":"check_accessibility","from":[24,24],"to":[38,24]}
{"op":"validate_map","edited":true}
```

Confirm the material and prototype are available in the module. Inspect
`result.reachable` and the validation report. If the result is satisfactory,
finish the transaction, register the map and verify its entry.

```jsonl
{"op":"commit_transaction"}
{"op":"save_map_as","name":"Landing"}
{"op":"list_maps"}
{"op":"status"}
```

Use `save_map` for subsequent saves. The session writes the working files.

To package the saved module, run the following in a fresh process. Confirm
the returned path and byte count. Check it in a clean installation where
loose resources cannot shadow the archive.

```sh
worlded-renaissance-v2 --game GAME --module WillowTrail --output-root OUT export module
```

## Create a campaign mod

```sh
worlded-renaissance-v2 --game GAME --campaign --output-root OUT --jsonl
```

```jsonl
{"op":"inspect_region","x":62808,"y":64024}
{"op":"begin_transaction","label":"Willow cache"}
{"op":"place_object","x":62808,"y":64024,"proto":3044}
{"op":"render_difference","center":[62808,64024],"width":640,"height":480}
{"op":"validate_patch","id":"willow.cache"}
```

Pause after inspection if the tile is occupied or blocked. Decode the PNG
in `result.data` and compare it with `result.rows` from validation. For this
example, expect one row with prototype `3044`. Commit and validate again
before exporting from the same session.

```jsonl
{"op":"commit_transaction"}
{"op":"validate_patch","id":"willow.cache"}
{"op":"export_patch","id":"willow.cache"}
```

For a partial export, build `selection` with the latest `result.revision`
and a `keys` array of the chosen row keys. Pass it to both `validate_patch`
and `export_patch`. Recalculate the selection after any edit. Object IDs
can change when replaying commands in a new process. `revert_patch` removes
selected changes from the working map and can be undone.

Check the package and prepare both formats in a new directory.

```sh
python tools/world-updates/package.py check OUT/willow.cache
python tools/world-updates/package.py prepare OUT/willow.cache OUT/ready
```

Report the ZIP at `OUT/ready/willow.cache-r1.zip` and the review tree at
`OUT/ready/contribution/resources/world-updates/willow.cache/`. Check the
manifest, declared assets and operation preconditions. Export and installation
are separate actions. Exclude runtime binaries, registries, saves and archives
from a source contribution.

## Build a house for sale

Start a fresh session. The housing catalog path is relative to the repository root.

```sh
worlded-renaissance-v2 --game GAME --house --catalog resources/house/catalog.json --output-root OUT --allow-playtest --jsonl
```

```jsonl
{"op":"list_materials"}
{"op":"inspect_region","x":62800,"y":64016,"width":20,"height":21}
{"op":"set_house_plot","sector":[981,1000]}
{"op":"begin_transaction","label":"Willow Lodge"}
{"op":"build_room","from":[62804,64020],"to":[62816,64032],"style":268435456}
{"op":"place_opening","kind":"door","x":62810,"y":64018}
{"op":"place_object","x":62808,"y":64024,"proto":3044}
{"op":"check_accessibility","from":[62810,64016],"to":[62808,64023]}
{"op":"suggest_house"}
```

Verify the style in `result.structures` and inspect the site before building.
Expect `reachable: true` and a suggested listing for sector `[981,1000]`.
Use `rollback` to end a practice run. To finish a real listing, keep the same
session and complete the following steps.

1. Copy `result.listing` from `suggest_house`. Keep the proposed identity
   fields after checking for collisions. Set `id` and `price`. Each row of
   `text` has five strings in order — name, standing, description, disclosure
   and key name. Follow the catalog’s column order. Supply all ten strings.
   Use single-line text encodable in Windows-1252 without braces.
2. Each candidate in `result.guards` is an array of GUID, prototype, X and Y.
   Put only the selected GUID strings in `listing.guards`. Leave it empty
   for an unguarded home.
3. Send `validate_house` with that complete `listing`. Resolve any errors,
   then send `commit_transaction`. Use `test_purchase` with the same listing
   and `automatic: true` for a receipt check. Poll `playtest_status` and
   call `stop_playtest` when finished.
4. Send `export_house` with the validated listing. Inspect the returned
   `path` under `OUT`. If the catalog changes before submission, check the
   identities again and regenerate the export.

**Common failures.** A property needs at least one new object. Changes may
include new objects, ground, roofs and blocking. Keep original objects intact.
If a stroke crosses a sector edge, undo it and move the footprint inward.
If a guard disappears from the candidate list, refresh the suggestions and
check the NPC’s current GUID.

Use the scene and catalog entry under `resources/house/` for review.
Validate the merged catalog and check the purchase in isolation. An
individual patch cannot add a seller listing on its own.

## Give a reward once

Build the [sample scripts](../../../screditor-renaissance/docs/agents/README.md#compile-files).
Check that ID 49000 is free before adding the compiled SCR to the test
module’s `scr/` folder. Reopen `WillowTrail` on `Landing`. Inspect the
chest before setting the Use event (index 1).

If the tile contains several objects, include the current `index` as well.

```jsonl
{"op":"inspect_object","x":39,"y":24,"proto":3044}
{"op":"set_script","x":39,"y":24,"proto":3044,"event":1,"id":49000,"reset":true}
{"op":"script_references","id":49000,"all":false}
```

Playtest the chest twice. The first use should grant 50 coins and open the
chest. The second should only open it. Check the script trace and the counter
before saving the map. Resetting locals during a test can grant the reward again.

## Connect two maps

Create and save a second module map named `Cellar`. Read the IDs of `Landing`
and `Cellar` with `list_maps`. Use different arrival and return tiles to avoid
immediate loops.

Use `open_map`, `inspect_region` and `set_jump`. Supply the source
tile as `x` and `y` and the destination as an object with `map` (numeric ID),
`x`, `y` and `flags`. Inspect existing jump flags before replacing them.
Omitting `destination` clears the jump. Save each map before switching.

## Submit a change for review

Use the author's session ID with `--attach SESSION --jsonl` on the same
machine, account, installation and module. Inspect `status` and the target
tile, edit the private snapshot, finish the transaction and inspect
`render_difference`. Then send a proposal.

```jsonl
{"op":"propose_changes","title":"Add a chest beside the trail"}
{"op":"status"}
```

Read the decision from `status`. Only the author can apply the change
and save or export it.

If the shared map changes, review the private work before using
`refresh_attachment` with `discard: true`. That replaces the private copy.
Recheck the target and submit a fresh proposal.

## Connect an MCP client

Configure the client to launch the WorldEd binary as a local stdio server.
For the standalone lesson use the arguments `--game GAME --module WillowTrail
--attach SESSION --mcp`, replacing both placeholders. Omit `--map` when
attaching. A standalone client can use `--map Landing` in place of
`--attach SESSION` to try the read-only example below.

Most clients handle initialization and discovery automatically. For a raw
stdio client, send each JSON object on one line. Wait for the initialization
reply before sending the notification. Notifications have no reply.

```jsonl
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"map-review","version":"1"}}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"tools/list"}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"status","arguments":{}}}
{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"inspect_region","arguments":{"x":39,"y":24}}}
```

Confirm the module and map in the status reply. Read the inspected tile
from `result.structuredContent.tiles[0]`. For the trail example, the object
list should contain prototype `3044`. Image tools return a PNG in
`result.content` and metadata in `result.structuredContent`. Check for a
top-level `error` and for `result.isError` on each tool call. Use the same
connection for subsequent edits and proposals.
