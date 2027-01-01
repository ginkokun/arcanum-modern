# WorldEd projects from start to finish

Choose the result you want before opening a project. The same building can
belong to a new adventure, a campaign update or a property sold by Edwin Harrow.
Each has a different delivery format.

| Goal | Start in | Deliver |
| --- | --- | --- |
| [Create a standalone adventure](#create-a-standalone-adventure) | **+ New module** | A module with a registered start map |
| [Create a campaign mod](#create-a-campaign-mod) | **Arcanum campaign** | A checked world update package |
| [Build a house for sale](#build-a-house-for-sale) | **Edwin Harrow** | A house scene and a catalog change |
| [Give a reward once](#give-a-reward-once) | An editable module and ScrEditor | A compiled script and an attachment |
| [Connect two maps](#connect-two-maps) | An editable module | Two saved maps with reciprocal travel |
| [Review a proposed change](#review-a-proposed-change) | An open shared map | A private proposal the author can inspect |

See the [workspace guide](workspace.md) for controls. Use a test installation
and disposable saves. Run the package commands with Python 3 from the extracted
Windows editor folder or the repository root. Create an `OUT` folder beside
`tools/`. Replace `TEST_GAME` with the path to your test installation.

## Create a standalone adventure

Start a new character on a small map with a trail leading to a chest.

1. Choose **+ New module** in **Open project**. Enter an unused name such as
   `WillowTrail`, leave multiplayer off and choose **Create module**. The game
   installation must include its module template.
2. Choose **File → New map…**. Make a 128 × 128 tile map with grass as its
   base terrain. This gives you four 64 × 64 sectors.
3. Go to tile `24, 24` with **Ctrl+G**. Set it as the start location. In
   **Terrain**, select dirt and draw a line from there to `38, 24`. Choose
   **Tools → Environment → Container**. Select **All** in the library, search
   for `3044`, check the chest preview and place it at `39, 24`.
4. Save the map as `Landing`. Reopen it from **File → Open map…**. Check
   that the start is walkable and the chest is beside the end of the trail.
5. Press **F7** and review **Activity → Problems**. Start a test with **F5**
   near the trail. Walk to the chest, open it and stop the test with **Shift+F5**.
   Also start a new character in the module to check the actual spawn point.
6. Save the map. Choose **File → Pack saved module** when available or switch
   modules and accept the packing prompt. Test `modules/WillowTrail.dat` in a clean
   installation. Loose files take precedence and can hide missing content.
   Keep the source project separately. Exclude saves, players and caches.

Follow [custom module distribution](distribution.md#custom-module) to export a verified DAT.

## Create a campaign mod

Add a cache to the existing campaign and distribute it as a Renaissance
world update. This example and the house lesson use the same site. Try them
separately. For publication, choose a site, name and ID unique to your project.

1. Open **Arcanum campaign**. Use the [atlas](atlas.md) to find a landmark,
   or press **Ctrl+G** and enter `62808, 64024` for this example.
2. Inspect the tile and its surroundings. Choose a free tile away from doors,
   jump points, paths and scripted ground. Choose **Tools → Environment → Container**.
   Select **All** in the library, search for `3044` and place one wooden chest.
3. Press **Ctrl+S** to review **Activity → Changes**. Compare the saved and
   edited views. Expect one added object at the chosen tile. If you see a
   terrain change or the removal of an existing object, investigate before export.
4. Select only the intended change. Choose **Export selected…** and name a
   new directory `OUT/willow.cache`. Keep `manifest.json`, `runtime.rwp` and
   `objects/` together. Export leaves the editing session open.
5. Run the package checker below. Read the operation list and resolve errors
   before sharing the folder. To test it, close the game and use the installer
   with a separate Renaissance installation.

```sh
python tools/world-updates/package.py check OUT/willow.cache
python tools/world-updates/package.py install OUT/willow.cache "TEST_GAME"
```

Verify the site with a new character and an existing test save. Visit the
sector, take an item from the chest if you stocked it, save, reload and return.
Look for duplicates and check that the chest retains its inventory. Review
`Save/WorldUpdates/updates.log` for conflicts. An unvisited sector can stay
pending until the player reaches it.

A save can depend on an installed package. Removing its files will not undo
changes already recorded in the save. Keep the original test save and package
versions available. See the [runtime and recovery guide](../../../../docs/world-updates.md)
before publishing a revision. The editor exports a first revision. Keep a
published package immutable.

To share the finished update, follow [Create a mod ZIP or contribution](distribution.md#campaign-change).

## Build a house for sale

Build Willow Lodge, a one-room property with a front door and
a storage chest. Test the purchase and prepare the files for a contributor review.

1. Open **Edwin Harrow**. Go to tile `62810, 64024` with **Ctrl+G**.
   Under **Choose a plot**, select **Use 981, 1000** and click **Fit plot**. Its tile
   bounds are `62784–62847` and `64000–64063`. Inspect the ground first.
2. In **Build**, select a village style. Drag from `62804, 64020` to
   `62816, 64032`. Corners snap outward. Check all four walls, the roof and
   the terrain around the foundation against the gold plot boundary. Press
   **Enter** to build. **Release** lifts the plot restriction and keeps the edits.
3. Put a door in the straight wall at `62810, 64018` and a chest at
   `62808, 64024`. Leave a path to the tile beside the chest. Add furniture
   and, optionally, a new NPC to serve as a guard.
4. In **Activity → Access**, test from `62810, 64016` to `62808, 64023`.
   Check the floor plan with the roof hidden. A path through an open door
   does not verify that the buyer receives the correct key.
5. Open **Price, keys and guards…** and select
   [the housing catalog](../../../../resources/house/catalog.json) if prompted.
   Use `willow_lodge` for the scene ID and set a positive price. Check the
   suggested slot, key and both global variables against other projects.
   Complete every text field in each catalog column. Select only NPCs
   you added as guards. Doors and chests use the property key.
6. Under **Test purchase**, choose a language. WorldEd uses Python 3 and a playable
   Renaissance installation to start a private game on the plot. Edwin Harrow
   appears beside a character who can afford the property. Check the price,
   buy the house and use the key on the door and chest. Check the guard’s
   response and return after leaving the area.
7. Choose **Export for review…** and select a fresh folder. Inspect the new
   `resources/house/willow_lodge/` scene and the added entry in
   `resources/house/catalog.json`. Merge the entry into the current catalog
   in a development checkout. Preserve other contributors’ entries.

For a proposed pull request, include the scene, catalog change, location,
price, access checks and purchase results. Run the following in the checkout
containing the proposed files. See [housing validation](../../../../docs/housing.md#test-before-distribution)
for the remaining in-game checks. Export does not submit a pull request.

```sh
python tools/house/build-content.py --output build/house-content
python tests/test_house_catalog.py
```

**Common failures.** A property needs at least one new object. Changes may
include new objects, ground, roofs and blocking. Keep original objects intact.
If a stroke crosses a sector edge, undo it and move the footprint inward.
If a guard disappears from the candidate list, reopen the listing and
check the NPC’s current GUID.

## Give a reward once

Use the [ScrEditor walkthrough](../../../screditor-renaissance/docs/users/language.md)
to compile the example chest. Copy the compiled SCR into the test module’s
`scr/` folder after checking that ID `49000` is free. Reopen the module.
Attach it to **Use** on a new unlocked chest and initialize counter 0 to zero.

Playtest the chest twice. The first use should grant 50 coins and open the
chest. The second should only open it. Check the script trace and the counter
before saving the map. Resetting locals during a test can grant the reward again.

## Connect two maps

Create and save a second module map named `Cellar`. Choose walkable arrival tiles away from the return jumps
to avoid sending the player straight back.

1. In `Landing`, place a jump near the end of the trail. Choose `Cellar` as
   the destination and an empty tile beside its stairs. Save the map.
2. In `Cellar`, add a separate jump back to a walkable tile in `Landing`.
   Save and check both maps with **F7**.
3. Walk both ways in a test. Confirm the player can step off each arrival
   tile and reach the return jump.

## Review a proposed change

1. Open the map you want to share. In **Project → Agent proposals…**,
   choose **Share this map**. Give the session ID to the local agent.
2. Keep the tab open. The proposal starts from your current edits and layer
   locks. Changing either can make an outstanding proposal stale.
3. In **Activity → Agents**, compare the proposed version with your map.
   Click a changed location to check nearby objects, doors and paths.
4. Choose **Apply** to accept the proposal as one undoable edit or **Decline**
   to keep your current map. Review accepted changes before saving or exporting.
5. Choose **Stop sharing** when finished. Switching maps also ends sharing.
