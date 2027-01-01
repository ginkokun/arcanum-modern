# Arcanum Renaissance World Editor

WorldEd edits Arcanum maps, objects, scripts and terrain. Start with a module
for a standalone adventure, **Arcanum campaign** for a conditional update to
the main story, or **Edwin Harrow** for a property that players can buy.

## Documentation

- **[Editor’s guide](../../worlded-renaissance-guide.html)** — open the HTML file in a browser for step-by-step projects with WorldEd and ScrEditor.
- **[User guide](docs/users/README.md)** — workspace controls, the atlas, projects and distribution.
- **[LLM agent guide](docs/agents/README.md)** — CLI, JSONL, MCP, transactions and unattended workflows.

## Build and launch

Run these commands from the repository root with Rust installed. Replace
`GAME_DIR` with the directory containing the game archives. On Windows,
append `.exe` to executable names.

```sh
cargo build --locked --release -p worlded-renaissance-v2 -p screditor-renaissance
./target/release/worlded-renaissance-v2 --game GAME_DIR
```

The editor runs natively on Windows, Linux and macOS. It looks for the
game and the original `WorldEd.exe` in parent directories. The reference
file supplies menus, property sheets and command tables. WorldEd verifies
the 1.0.7.4 file fingerprint before reading these resources. It never runs
the reference executable. Without this file, some menus and property
sheets are unavailable. Use **File → Load WorldEd resources** or pass `--reference PATH_TO_WORLDED_EXE`.

Keep ScrEditor beside WorldEd. **Open project** offers all three project
modes in one window. Use **File → Open Module** or **Choose module** to switch projects.
You can also open a specific scene directly.

```sh
./target/release/worlded-renaissance-v2 --game GAME_DIR --module Vormantown --map Multiplayer-Map
./target/release/worlded-renaissance-v2 --game GAME_DIR --campaign
./target/release/worlded-renaissance-v2 --game GAME_DIR --house
```

Use the module name from your installation. All prototype categories,
including unassigned groups, are available when launching the executable
directly. Windows, Linux and macOS share the same workspace.

## Maps and modules

Work on a copy of a module. Direct map edits can make existing saves
incompatible.

1. Choose **+ New module**, enter a name and select **Create module** to
   start from the game template. **Allow multiplayer** adds `mp.txt`.
2. **File → Open map…** loads a map. **File → New map…** lets you choose
   dimensions and base terrain. Each sector contains 64 × 64 tiles.
3. Pick a prototype from the library. Right-click a free tile to inspect
   sector properties or choose **Set as start location**.
4. **Save** writes working files to `modules/<module>/maps` and updates
   `rules/maplist.mes` when needed. **Save as…** takes a new map name.
   **Revert** reloads the saved map and discards current edits.
5. Closing or switching a saved module can offer to build its `.dat` archive
   once a start location exists. WorldEd asks before replacing an archive
   and verifies the contents entry by entry. Loose working files take
   precedence. Vormantown and modules with `.patch0` through `.patch9`
   keep changes as loose files. Archives exclude Save, Players and TIGCache.

To remove a map, close its tab and open another saved map in the module.
In **File → Open map…**, select the map to remove and choose **Delete map…**.
Check incoming jump points before confirming. Other map IDs stay unchanged.
Set a new start location if you removed the starting map.

**Tools → Generate town maps** can produce missing plans or rebuild them
all. At the replacement prompt, **No** keeps existing plans. **Yes** asks
for a final confirmation before rebuilding. Progress counts empty areas
even when they produce no BMP file.

## Workspace

The toolbar acts on the current map. Each tab keeps its own camera, pending
edits and history. Toggle **Library** and **Inspector** in the footer.
In a narrow window they share one panel. **Tab** hides the panels.
Choose **View → Light theme** to keep a light workspace even on a dark
desktop. The setting persists across launches. Property sheets keep a light
background for their fixed black text.

### Navigation

| Action | Control |
| --- | --- |
| Pan | Middle mouse or **Space** and left drag |
| Keyboard movement | Eight directions on the numeric keypad, **WASD** or **ZQSD** |
| Fast or precise movement | Hold **Shift** or **Alt** |
| Zoom around the pointer | Wheel, 25–400% subject to display limits |
| Reset zoom | **Ctrl+0** |
| Center on the selection | **F** |
| Go to a tile | **Ctrl+G** |
| Save a view | **Ctrl+1** through **Ctrl+9** |
| Recall a bookmark | Tap its number |
| Go back or forward | **Alt+Left** or **Alt+Right** |
| Search the project | **Ctrl+P** |
| Find a command | **Ctrl+Shift+P** |

Use navigation keys outside text fields. Hold a number to pan even when the
key has a bookmark. When objects are selected, **Alt+Arrow** adjusts their
pixel offsets.

In **Overview**, **Nearby** shows up to nine sectors around the camera.
The yellow outline shows the viewport. In authored sectors, roofs appear
in terracotta, walls in ivory, portals in turquoise and NPCs in orange.
**Whole map** highlights populated sectors in teal over the base terrain.
Use **Expand** for a larger view.
Click or drag to move the camera. **Alt+Left** returns to the previous view.

In the campaign, **World map** or **Ctrl+M** opens the atlas. Click a marker,
or search by name and press **Enter**. Double-click empty space to go to a
sector. Use the wheel to zoom around the pointer.

### Objects and selections

Search by name, ID, internal name or category. The library’s **…** menu
can add names from another installed edition. The command-line equivalent
is `--names-from DIR`. The current project supplies the graphics.
A **?** marks missing artwork. Hover for the art ID and resource error.
Right-click a thumbnail to toggle a favorite. Under **Collections**, pick
a collection and **Shift+click** to change its membership.

- Click a thumbnail, check the preview and click on the map for each copy.
  **R** and **Shift+R** rotate the preview. **Esc** returns to selection.
  Hold **I** and click to sample an object or ground tile.
- With **Select**, click an object, add to the selection with **Shift**, or
  drag a rectangle. **Alt+click** lists objects and markers under the
  pointer. Hover a row to highlight its sprite. Double-click an object for
  its property sheet or right-click for context actions.
- Drag to move or **Ctrl+drag** to copy. Arrow keys move by tile and
  **Alt+Arrow** moves by pixel. Use **Ctrl+D** to duplicate and **Ctrl+C**,
  **Ctrl+X**, **Ctrl+V** to copy, cut and paste. Save reusable arrangements
  as `.weprefab` files.
- **Properties** shows fields shared by the selection. **≠** marks mixed
  values. The control displays the last selected object's value. Changing
  it affects the entire group. **Reset** restores inheritance from each
  object's prototype.
- **Edit prototype** changes defaults across the module. Review inherited
  fields and the number of affected instances per map before saving.
  Explicit instance values survive. Saving writes the prototype immediately,
  independently of map undo. Campaign prototypes are read-only.

Use **Layers** to hide, isolate, dim or lock categories. **Ctrl+Z** undoes a
gesture. **Ctrl+Y** or **Ctrl+Shift+Z** redoes it. Review actions in
**Activity → History**. After an interruption, reopen the same module to
review recoverable drafts. Drafts are separate from saved maps.

### Terrain and construction

Choose a material in **Terrain**. **Ctrl+wheel** adjusts the brush from 1 to
64 tiles. The preview includes neighboring transitions. To make a shoreline,
paint deep water (`dwr`) over grass (`grs`) and leave space around the stroke.
**Manual edges** or **Ctrl** restricts painting to the targeted tiles.

The inspector offers lines, rectangles, circles, polygons and flood fill.
Double-click to finish a polygon. **Replace in rectangle** replaces the
material sampled at the first tile. **Capture stamp** and **Place stamp**
reuse a pattern. **Repair edges** rebuilds transitions within a dragged
area. **Scenery → Scatter** distributes scenery from a collection using
your density and spacing settings.

In **Build**, drag out a room or hold **Shift** for a single wall. Check
the dimensions, roof and openings before furnishing. Use **Activity →
Access** to inspect a route. Test locks and script conditions in the game.

### Scripts, validation and playtesting

Use the script field on a tile, sector or object to find a resource by name
or ID. **Open in ScrEditor** opens that script. For an unused number, choose
**Create in ScrEditor**. **Reset locals** restores flags and counters from
the file. **Detach** removes the link. In ScrEditor, **Find uses** includes
unsaved maps open in WorldEd. Click a result to return to its location.

**F7** checks the map. **F8** visits the next issue. Edited sectors also
receive background checks. Some terrain warnings offer **Preview repair**.
Compare the two tiles before using **Apply repair**. The correction affects
one tile and only changes corners where all three neighbors agree.
A visible seam may be intentional.

In **Project → Test settings**, choose the character and starting hour.
**F5** starts Renaissance at the center of the view. **Ctrl+F5** starts at
the pointer. The test runs the active map with pending edits in a temporary
game copy with separate saves. The map needs a registered ID. Sector
deletions represented by `.sec.del` cannot be tested this way.

**Activity → Script trace** shows events, conditions and variables during a
test. Save the script in ScrEditor to reload its code in the running test.
**Shift+F5** stops the test. WorldEd can return to the last player position
reported by the game.

## Campaign updates

Choose **Arcanum campaign** or pass `--campaign`. After editing, press
**Ctrl+S** to review **Activity → Changes**. Compare the original and edited
map. Check the changes you want to include, preview the selection and choose
**Export selected…**. **Revert selected** removes the checked edits from
the working map. You can undo that action with **Ctrl+Z**.

Choose a new folder with a unique lowercase identifier such as
`tarant.docks`. It receives `manifest.json`, `runtime.rwp` and any added
object files under `objects/`. The campaign files remain untouched.
Export leaves your edits in memory.

The package starts at revision one. Ground, roof and blocking changes are
conditional. Supported changes include adding objects, hiding scenery,
moving a chest or mobile scenery within its sector, and editing selected
fields. Incompatible changes prevent export. Reserve each published ID for its original package.
Follow the [distribution guide](docs/users/distribution.md#campaign-change) to
prepare a mod ZIP and a matching pull request directory.

### Edwin Harrow properties

1. Choose **Edwin Harrow** or pass `--house`. Find a location with **World
   map**, select its sector under **Choose a plot** and use **Fit plot**.
   Keep the house and terrain transitions within the gold 64 × 64 boundary.
2. Place the room, doors, chests, furniture and guards. Check routes and
   preserve existing objects. The property key operates the doors and chests.
3. Open **Price, keys and guards…**. If prompted, select
   `resources/house/catalog.json` from the extracted editor ZIP or the Renaissance repository.
   Enter the required localized text, price and scene ID. Select guards
   from the added NPCs. Check proposed IDs against scripts and other
   contributions. Choose a language under **Test purchase**. WorldEd uses
   Python 3 to start a private game with Harrow beside the buyer on the plot.
4. Choose **Export for review…** and select a new folder. Integrate the
   catalog and new scene folder under `resources/house/` in a working copy.
   Follow the [housing guide](../../docs/housing.md) before submitting a
   pull request. Export does not install or upload the property.

## Tool reference

### Camera and palette

With Num Lock on, **8**, **6**, **2** and **4** move up, right, down and
left. **7**, **9**, **3** and **1** move diagonally. Hold a key to keep
moving. Set the speed under **View → Scrolling** or adjust **Pan speed**
under **View → Workspace**. **Home** centers on (64, 64) within map bounds.

Use **Ctrl+G** to enter a tile position. For example, open **Multiplayer-Map**
in Vormantown and enter (1916, 134) for the starting district. Hover over the
overview to see tile and sector coordinates. Click to center the view.

- Choose a tool from **Tools** or the library. Select a category and click
  a thumbnail. In the inspector, **Browse** opens the current list in pages
  of ten prototypes or eighteen ground materials, light shapes or alternate
  appearances. Use **Back** and **Next** to change pages. Double-click a
  thumbnail or select one and choose **Apply**. **Cancel** keeps your brush.
- Try **Environment → Ground** with grass (`grs`), dirt (`drt`) or deep
  water (`dwr`). Drag along the shoreline to preview the transition.
  Hold **Ctrl** to leave neighboring tiles unchanged.
- Under **Environment → Container**, look for the wooden chest in **Empty
  Chest**. Other containers have their own categories or appear under
  **unassigned containers**.
- **Variants** changes the appearance for subsequent placements. For items
  it selects the inventory icon. Under **Items → Gold**, choose **Gold amount**
  to enter a quantity or adjust it by ten.
- Under **Environment → Light**, choose a shape and set **Light color**.
  Hold the left button to position the light and release to place it.
  Hold **Shift** when starting placement to darken an area.
- For **Environment → Facade** and **Build → Structure**, use **Previous**
  and **Next** in the inspector. Hold **Ctrl** to step by ten. The inspector
  shows the facade number and skips missing facades.

### Sector terrain and map files

In a module, choose **Tools → Sector terrain** to set the base landscape.
Choose a terrain type and an odd brush width from 1 to 25 sectors. Drag to
paint. Lighter sectors already contain authored data and stay protected.
Use the sliders to pan, the wheel or **+** and **−** to zoom, and right-click
to center the main map. **Esc** during a stroke cancels it. Click **Done**
and use **Ctrl+Z** to undo a complete stroke.

Use **Tools → Export terrain bitmap** for an image of the terrain.
**File → Revert** asks before reloading the saved map in the active tab.
Other tabs keep their edits and undo history. **View → Refresh view** (**U**)
redraws the map. **Shift+U** also releases cached sectors without edits.
After saving all tabs in a custom module with a start map, use **File → Pack
saved module** to create its archive when an update is pending.

### Selection, travel and scripts

- Drag an object, light, jump point or tile script with **Select**.
  Hold **Ctrl** at the start to copy an object. Drop an item onto a
  container or NPC to transfer it to their inventory. Hold **Shift** when
  dropping onto an NPC to equip it. An occupied slot sends the old equipment
  to the backpack. An invalid exchange leaves the previous equipment in place.
- Right-click an NPC and choose **Waypoints**. Its position starts the route.
  Click the next tiles, then right-click to finish. Each step, including the
  return, must fit within 31 tiles on each axis. An invalid route or **Esc**
  restores the previous route. Use **Clear waypoints** to remove it.
  **Show Waypoints** toggles numbered markers in isometric view.
- Choose **Tools → Edit → Jump** and click a tile. The first point defaults
  to (0, 0) on the current map. Subsequent points reuse the last destination.
  Right-click a destination and use **Remember for jump point** before
  changing maps. Right-click a point and choose **Edit** to change it.
  **Cancel** leaves the point intact.
- With **Select**, click a tile script to inspect it and remember its flags
  and counters. Drag to move it. **Scripts → Tile script** starts with the
  remembered values on an empty tile. On an occupied tile, hold **Shift**
  to use the remembered values. Review the attachment and click **Apply**.
  **Cancel** leaves the tile unchanged.
- For tile, sector and object scripts, select a script by name or number.
  **Open in ScrEditor** opens its source. **Reset locals** loads the initial
  flags and four counters from the SCR header. **Detach** removes the
  attachment. In the object event list, a number in brackets identifies the
  attached script. Confirm the parent sheet after editing an object's events.
- Right-click a free tile to set sector lighting, music, ambience and magical
  or technological aptitude. In **Town Map**, select a plan in isometric view
  to enable **Generate data**. In a module, **Sector → Delete** removes the
  sector's objects and restores template terrain. World map blocking stays
  unchanged. Save to apply. A working `.sec.del` marker masks archived
  sectors and stays out of the distributed module.

### Objects, inventories and characters

Right-click an object and choose **Edit** to change its instance. In the
inspector, **Edit prototype** changes the defaults shared by instances.
Confirming a prototype writes it to the module. Campaign prototypes are
read-only.

- Click an object's ID in its context menu to copy it. A mobile ID is the
  filename without `.mob`. For an unidentified static object in a module,
  choose **Assign and copy ID** and save the map to retain the new GUID.
  Opening the menu alone leaves identifiers unchanged.
- On a container, **Poop** empties the contents onto the ground. **Delete**
  drops the contents and removes the container. **Damage** destroys it and
  fills existing piles with space first. With two or more items left, the
  editor creates another pile if prototype 3043 is available. A single
  remaining item stays on the ground.
- **Inventory** edits carried items and NPC equipment. Confirm the parent
  sheet as well. On weapons, open the **Damage** table to set minimum,
  maximum and magical damage for each type. Values range from 0 to 1,000.
  Confirm with **OK**, then confirm the weapon sheet.
- **Basic Stats** accepts eight base attributes in 0–1,000. The **Level**
  row marks values altered by effects or caps in red. **Derived Stats**
  displays calculated values. **Hit Points** separates purchased points,
  adjustment and damage.
- **Level…** accepts levels 0–51. **OK** resets stats, skills, spells and
  damage, then applies the selected **Level Scheme**, even when keeping
  the current level. Choose **Cancel** to inspect without recalculating.
- **Skills…** shows effective levels. The first arrows adjust points within
  the associated attribute limit. The second adjust training rank. Ranks
  require levels 1, 9 and 18. Lower the rank first if it prevents removing
  a point.
- In **Spells…**, checking a spell teaches earlier spells in the school.
  The editor adjusts magic points and raises intelligence or willpower as
  needed. Unchecking removes later spells in the same row. Attribute gains
  remain. **OK** sets **Level Scheme** to **No Scheme** even without edits.
- In **Generator…**, click **No** to enable the generator. Check the proposed
  ID, which reuses the last one. Choose the active period, frequency and
  creature cap. Clear **Ignore Total** for a lifetime limit of 1–127.
- **Blend…** sets opacity from 0 to 255. Disabling it retains the last
  confirmed value.

### Construction and tools

In **Build**, drag the outline in **Top-down**. Return to **Isometric** and
click a wall to change its variant. At a junction, hold **Ctrl** to limit
the change to one segment.

Place a door, window or arch on a straight wall. Click a jamb to widen
the opening or its center panel to change the variant. Unsupported widths
leave the opening unchanged. Use the eraser on a jamb to narrow it or on
the center to fill it in. Right-clicking a door or window and choosing
**Delete** also fills the opening.

The damage tool can breach a wall with a ruin graphic, remove a door,
break a window or kill an NPC. Target the object in isometric view.
Right-click scenery and choose **Damage** to show its damaged variant
when available. A second hit removes ordinary scenery.

**Shift+N** and **Shift+P** find the next and previous usable scenery
object. **Shift+C** and **Shift+X** do the same for blocked containers.
Use **T**, **P**, **C**, **J**, **E**, **Y** and **B** for tiles, portals,
critters, jumps, scripts, waypoints and blockers. Hold **Ctrl+Alt** with
**R**, **S**, **W** or **I** to toggle roofs, scenery, walls or items.
In top-down view, **+** and **−** adjust tile size.

**Tools** can verify inventories and generate
town maps. Some commands write to multiple maps. Keep a working copy
before running them.

## Limitations

The main number row also controls navigation outside text fields.

Terrain, wall, lighting and minimap rendering may differ from the original.
Complex building junctions, conditional stat effects, automatic equipment
and damage consequences have partial support. Some properties use numeric
IDs. Missing prototypes can leave objects invisible. Where an NPC idle
sprite is unavailable, the library can show an alternate sprite and reports
the substitution in the tooltip. The stored art ID stays unchanged. A town
map may have fewer thumbnails than the game.

The command to revert monsters to prototypes is disabled. Its original
1.0.7.4 handler performs no action. Saving replaces files individually.
An interruption can leave a multi-file operation incomplete.

## Verification

Run the synthetic tests from the repository root.

```sh
cargo test --locked -p worlded-renaissance-v2 -p screditor-renaissance
```

Tests marked `ignored` require local game resources or platform-specific
fixtures. Read each test's requirements before running it. For installed
data tests, point `WORLDED_GAME` to a disposable game copy,
`WORLDED_REFERENCE` to the reference executable and `WORLDED_MODULE` to the
module under test. Run a specific case with
`cargo test --locked -p worlded-renaissance-v2 TEST_NAME -- --ignored`.

After changing the command schema, rebuild the release executable and run
`python tools/worlded-renaissance-v2/docs/reference.py --write`. Omit
`--write` to verify the generated references.
