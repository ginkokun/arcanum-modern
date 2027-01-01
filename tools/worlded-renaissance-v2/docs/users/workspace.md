# WorldEd workspace guide

Open a map and keep the **Library** on one side and the **Inspector** on
the other. The library chooses what you place. The inspector shows the
active tool, tile and selection. **Activity** below the map shows what
changed and what needs attention.

- [Navigate and search](#navigate-and-search)
- [Choose a tool](#choose-a-tool)
- [Edit groups and inventories](#edit-groups-and-inventories)
- [Paint a shoreline](#paint-a-shoreline)
- [Build and reuse a room](#build-and-reuse-a-room)
- [Set up a guard](#set-up-a-guard)
- [Edit scripts and sector settings](#edit-scripts-and-sector-settings)
- [Check and recover work](#check-and-recover-work)

See [project setup](../../README.md), [complete scenarios](scenarios.md),
and [the tool reference](../../README.md#tool-reference).

## Navigate and search

**Ctrl+N** starts a map. **Ctrl+O** opens the map picker. Use **+ Open map**
to bring another map into the workspace. Each tab has its own camera,
history and pending changes. Check the tab before using **Ctrl+S**.
In a module it saves a map. In the campaign it opens the change review.

**View → Workspace** controls the library, inspector, activity panel,
side-panel positions, UI scale, keyboard layout, pan speed and edge speed.
Set edge speed to zero to disable edge scrolling. On a small display,
switch between **Library** and **Inspector** in the footer. Press **Tab**
to hide or restore the panels. The **Overview** can expand into a larger
map. Use **View** to select a theme.

| Goal | Control |
| --- | --- |
| Pan without changing tools | Middle drag or **Space** and left drag |
| Pan with keys | Numeric keypad, **WASD** or **ZQSD**. Hold **Shift** to speed up or **Alt** to slow down. |
| Inspect detail | Scroll over the target to zoom. **Ctrl+0** resets zoom. |
| Locate a tile | **Ctrl+G**, enter X and Y, then **Enter**. **F** centers on the selection or current location. |
| Visit a settlement | In the campaign use **Ctrl+M** and the [atlas](atlas.md). |
| Keep a viewpoint | **Ctrl+1** through **Ctrl+9** stores a bookmark. Tap the digit to return. Manage slots under **View → Bookmarks**. |
| Revisit views | **Alt+Left** or **Alt+Right** with no object selected. With a selection the same keys nudge the objects. |
| Find content | **Ctrl+P** searches the project. Try a map name, prototype, script number, coordinates or `global(41)`. |
| Find an action | **Ctrl+Shift+P** opens commands. Try **Switch projection**, **Toggle grid**, **Toggle roofs** or a tool name. |

Finish typing in a field before using map shortcuts. Holding a number can
pan the view even when tapping the same key recalls a bookmark. Map tiles
use absolute X and Y. Sector coordinates are the integer parts of X/64 and
Y/64. A pixel offset affects drawing within a tile. It does not identify a
different tile.

## Choose a tool

The **Tools** menu groups tools by task. **Select** and **Erase** are
available in every group. To inspect overlapping sprites, use **Alt+click**.
Hover over a row to highlight its object. Depending on the tile, you can
also reach its script, light, jump point or ground from the list.

| Group | Tool | What to do |
| --- | --- | --- |
| Edit | Script | Click a tile to edit the ground script. Use an object’s event list for object scripts. |
| Edit | Jump | Choose a destination map and arrival tile. Verify the return trip. |
| Edit | Block | Mark tiles that movement must avoid. Confirm the result with collision display and an access check. |
| Build | Structure | Choose a style and drag a room or draw one wall. |
| Build | Door, Window, Arch | Aim at a straight wall. Inspect the opening preview before placing it. |
| Build | Damage | Target a wall, opening or object. Check the resulting breach and any dropped contents. |
| Environment | Ground | Choose a material and brush shape. The preview includes neighboring transitions. |
| Environment | Scenery | Place individual props or use **Scatter** to distribute scenery along a path. |
| Environment | Container | Place a chest or other storage object, then inspect its inventory and lock. |
| Environment | Trap | Place the trap on its tile and test the trigger in game. |
| Environment | Facade | Choose a facade by its available art and check how it covers the underlying scene. |
| Environment | Light | Choose a light shape and color. Review it at night and check its position. |
| Items | Generic, Weapon, Armor, Food, Written, Scroll, Ammo, Gold, Key | Choose a prototype and variant. For gold set the amount before placing. Check equipment, text or key properties as appropriate. |
| Critters | NPC | Place a character and edit its instance, equipment, events and route. |

**Find a prototype.** Filter by category, name or ID. Enable **All types**
if a category hides a match. Try unassigned groups when browsing. The **…**
menu can load additional names from another game folder. **Use this edition
only** clears the extra names. The current module supplies the art. Use
**Variants** to review available appearances.

**Keep a palette.** Right-click a thumbnail to toggle a favorite. Under
**Collections**, create or choose a group. **Shift+click** thumbnails to
change membership. Leave the collection with **×**. Remove an empty
collection from its menu.

**Place and sample.** Select a thumbnail, point at the map, then click once
per copy. **R** rotates the preview, **Shift+R** reverses the direction.
Hold **I** and click to sample an object with its instance settings or a
ground material. Check the sample before placing copies. **Esc** returns to
selection and cancels an active stroke. If placement warns that the tile is
blocked, inspect the cause. **Alt** overrides that warning for intentional
placement. Check access afterward.

If a thumbnail shows **?**, hover over it to read the resource error.
Check the selected module, its archives and the requested art ID. A missing
graphic does not mean the underlying object is absent. Inspect the tile
before placing another copy.

## Edit groups and inventories

1. **Select** an object, **Shift+click** to extend the selection or drag a
   rectangle. Double-click an object for its full sheet. Right-click for
   contextual actions. Inspect the object ID when two copies look alike.
2. Drag to move or hold **Ctrl** while dragging to copy. Disable **Snap to
   tile centre** for free positioning in isometric view. Use arrow keys for
   single-tile movement and **Alt+Arrow** for one-pixel offsets.
3. Use **R** or **Shift+R** to rotate, **Ctrl+D** to duplicate and **Delete**
   to remove. **Ctrl+C**, **Ctrl+X** and **Ctrl+V** copy, cut and paste.
   Point at the destination before pasting.
4. In **Properties**, filter for a common field. **≠** means the selection
   contains different values. The last selected value is shown. Editing a
   common field affects the whole group. **Reset** restores each object’s
   inherited value. **Last object's properties…** opens just that instance.

**Prototype changes have wider effects.** Choose **Edit prototype** only
when changing defaults across the module. Review inherited fields and the
affected maps and inventories. Explicit instance overrides survive. Writing
a prototype takes effect immediately and sits outside map undo. In the
campaign, use **View prototype** to inspect defaults.

To stock a chest, drag one item onto the container. To equip an NPC, hold
**Shift** when dropping a compatible item on the character. Check the
inventory and any displaced equipment. Confirm both the inventory window
and its parent sheet. A destroyed container may leave items or a pile on
the ground. Inspect the tile before clearing it.

## Paint a shoreline

Use **Environment → Ground** for individual tiles. Use **Tools → Sector
terrain** for the base landscape of unbuilt module sectors. A sector is
64 × 64 tiles. The sector brush leaves authored sectors intact. See
[sector terrain and map files](../../README.md#sector-terrain-and-map-files).

Start on an editable test map with a grassy sector. Choose **Ground** and
select deep water. Drag a small brush through the grass. Check the preview
on both banks and leave room for automatic transitions. Use **Ctrl+wheel**
to change the width from 1 to 64 tiles.

| Shape or setting | Use |
| --- | --- |
| Brush | Paint a continuous stroke. |
| Line, Rectangle, Circle | Drag between the defining points and review the outline. |
| Polygon | Click successive corners, double-click to finish or press **Esc** to cancel. |
| Flood fill | Fill connected tiles of the starting material. Check the boundary first. |
| Replace in rectangle | Change matching material from the first tile within the dragged rectangle. |
| Capture stamp, Place stamp | Drag over a pattern to copy its ground, then switch to placement. |
| Manual edges | Limit the stroke to the target cells. Hold **Ctrl** to skip neighboring transitions for a stroke. |
| Repair edges | Drag over an area to rebuild transitions. Compare the result before saving. |

Press **F7** after crossing a sector boundary. For a flagged seam, choose
**Preview repair** in **Problems**. Each proposed corner must agree with the
three neighboring tiles. Choose **Apply repair** for the single tile or
**Cancel** to preserve an intentional edge. Review both sides of the border.

### Scatter scenery

Choose a scenery collection, enable **Scatter**, then adjust radius,
density, spacing and rotation. **Shuffle** changes the seed. Compare the
result, especially near entrances. Use the same seed and brush
settings to repeat a layout on an unchanged map. The brush skips occupied
tiles, blockers, jumps and scripted ground. Check paths after each stroke.

## Build and reuse a room

1. Select **Structure** and a building style. Drag diagonally across the
   intended room. Hold **Shift** or choose **Single wall** for a wall.
2. Inspect the snapped bounds. Adjust **Width** and **Depth** and use
   **Hide roofs temporarily** to see inside. Keep **Clear contents** off
   to preserve furnishings and characters. Press **Enter** to build or
   choose **Cancel**.
3. Select **Door**, **Window** or **Arch** and point at a straight wall.
   Click to insert the opening. Click again to cycle supported variants.
   Check the wall joints and walkable space on both sides.
4. Furnish the room. To reuse the objects, select them and press **Ctrl+C**.
   To include terrain, draw a rectangle and choose **Edit → Clipboard and
   prefabs → Copy area including terrain**.
5. Choose **Save prefab…** and pick a new `.weprefab` file. In another
   location choose **Load prefab…**, point at the destination and press
   **Ctrl+V**. Verify doors, lights, inventories, scripts and access on
   the pasted copy. Prefab files must be at most 32 MiB to load.

## Set up a guard

Choose **NPC**, place the guard, then open the instance sheet.
Configure the level scheme before manual adjustments. Confirming **Level…**
can recalculate statistics, skills, spells and damage even at the same level.
Use **Cancel** when only inspecting it.

| Sheet | Check |
| --- | --- |
| Basic Stats, Derived Stats, Hit Points | Review base values, effective values and existing damage. |
| Skills, Spells | Check attributes and training requirements. Changing a spell may change earlier or later spells in its school. |
| Inventory | Check equipment slots, ammunition and carried weight. |
| Generator | Set activity period, frequency, simultaneous count and optional lifetime limit. |
| Scripts | Select an event for each behavior. A dialogue and a use interaction are distinct events. |

For a patrol, place waypoints on walkable tiles and check each segment.
Right-click to finish. An invalid route restores the previous waypoints.
Choose **Clear waypoints** on the NPC to remove the route. Playtest both
schedules. To make this NPC a property guard, also select it in the
[Edwin Harrow listing](scenarios.md#build-a-house-for-sale).

## Edit scripts and sector settings

- **Tile.** Inspect the tile and choose **Attach script…** or its existing
  script number. Select by name or ID. Check the description and preview.
- **Object.** Open the object sheet, choose **Scripts** and an event.
  A number in brackets shows the script attached to that event.
  **Open in ScrEditor** opens that script. **Create in ScrEditor** starts
  a resource for an unused number. **Dialogue…** opens its matching dialogue.
- **Sector.** Right-click a free tile to inspect the sector script, ambience,
  music, lighting, aptitude, town map and world travel settings. Confirm the
  parent sheet after editing nested controls.

With **Select**, click a tile script to inspect it or drag it to move it.
To reuse it, switch to **Scripts → Tile script** and click an empty tile.
Hold **Shift** to replace an existing attachment. Review the flags and
counters, then click **Apply**. **Cancel** preserves the original tile.

**Reset locals** copies initial flags and counters from the SCR header.
**Detach** removes the attachment. Check **Find uses** in ScrEditor before
replacing shared behavior. See [scripts and dialogues](../../../screditor-renaissance/docs/users/language.md).

## Check and recover work

**Inspector → Layers** separates visibility, focus and protection. **Show**
controls drawing. **Focus** isolates a layer and **Dim others** keeps visual
context. **Lock** protects a layer during editing. **Unlock all** removes
locks. If a composite edit touches a locked layer it fails as a unit.

| Activity tab | When to use it |
| --- | --- |
| History | Review the operations on this tab. **Ctrl+Z** undoes a gesture. **Ctrl+Y** or **Ctrl+Shift+Z** redoes it. |
| Changes | Click **Compare** and switch between **Original**, **Edited** and **Highlight differences**. Click coordinates to visit a change. **Esc** leaves the read-only preview. |
| Scripts | Open ScrEditor and inspect script connections. |
| Problems | Run **F7**, advance with **F8** and inspect the reported tile or script. |
| Access | Select a tile, choose **Set start**, select a destination and click **Find path to tile**. Repeat with **Closed doors**. **Clear** removes the overlay. |
| Script trace | Inspect conditions, counters and variables while testing. Resume the trace after pausing. |
| Agents | Review local proposals and accept or decline each one. |

For a campaign export, select entries under **Changes**. Use **All** or
**None** to start a selection, then **Preview selection** to see only the
checked changes over the original. **Export selected…** writes a new package.
**Revert selected** removes the checked edits from the working map and can
be undone. Follow the [campaign scenario](scenarios.md#create-a-campaign-mod)
before distribution.

### Test a change in game

Choose a character and hour under **Project → Test settings**. Save a newly
created map once so it has a registered ID. Press **F5** to start at the
view center or **Ctrl+F5** to start under the pointer. The test uses a
temporary installation and separate saves with the active map’s current
edits. Sector deletions represented by `.sec.del` cannot be tested this way.
Stop with **Shift+F5** and use the reported player position to revisit a site.

### Recover a draft

After an interruption, reopen the same module. **Restore** opens the draft
as unsaved work. Review it before saving. **Later** keeps the draft for a
future session, which is useful when another editor is running. **Discard
copy** deletes the recovery copy. If the original map changed, the editor
keeps the recovery copy and refuses to apply it over a different baseline.
