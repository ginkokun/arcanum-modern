# Player houses

Edwin Harrow, in the office inside Tarant Town Hall, sells the Woodland House
for 10,000 coins. Asking about the property or speaking to its guard reveals its
world-map marker. The furnished house stands on the main map in sector
1346, 1024; the former owner's tame wolf stays there.

Once a property is revealed or owned, its marker can also be selected as a
destination for the Teleportation spell. Normal teleportation restrictions
still apply. The spell uses the property's sector without adding an entry to
the campaign's saved area table.
Destination selection is logged in `ArcanumModern/teleport.log`, with a
256 KiB limit and one rotated backup. It records destination coordinates,
selection results and restrictions, without character names or save contents.

Before purchase, doors, windows and storage are locked. Buying the house gives
the party its key and enables the beds. The agent replaces a lost key free of
charge. Storage uses the normal save system. English and French dialogue are
included; English is the fallback and the integrated French UAP selects French
automatically. Set `ARCANUM_HOUSE_LANGUAGE=en` or `fr` to override the selection.

The same catalogue and runtime can handle other houses. Each property supplies
its own scene, price, sector, key, persistent state and localized description.
A guard is optional and can be any NPC prototype. The house's name, location,
architecture and inhabitants belong in content, not in the exporter or engine.

## Creating a house

Follow the [Edwin Harrow walkthrough](../tools/worlded-renaissance-v2/docs/users/scenarios.md)
in WorldEd. Use your own Arcanum installation. Purchase tests require a
playable Renaissance installation and Python 3.

1. Choose **Edwin Harrow** at startup. Pick an unused sector on
   `arcanum1-024-fixed`. A property must fit in one sector on the main map.
2. Place the house, doors, furniture and storage. Keep campaign objects intact.
   A property requires at least one new object. New NPCs can serve as guards.
3. Open **Price, keys and guards…** and select `resources/house/catalog.json`
   if prompted. Enter a unique scene ID, a price and the localized listing.
   Check the slot, key and both global variables against other projects.
4. Choose **Test purchase**. In the temporary game, Edwin appears near the
   player. Buy the property, check the key and walk through each doorway
   in both directions with companions. Check guard behavior and revisit the house.
5. Choose **Export for review…** and select a fresh folder. In a source
   checkout, add the exported `resources/house/<scene_id>/` directory and
   merge the new entry into `resources/house/catalog.json`. Preserve other
   entries. Follow the [distribution guide](../tools/worlded-renaissance-v2/docs/users/distribution.md#edwin-harrow-property)
   to build and test the complete catalog.

Keep a clean copy of the authored project. Once a house has shipped, editing
its existing object GUIDs does not migrate objects already stored in saves.
Test updates against an old save as well as a fresh discovery.

### Clear trees and plants

A saved sector can contain vegetation variants that differ from the original
scene. For a custom scene maintained in the source checkout, use
`vegetation.mes` in the scene directory to mark areas that must stay clear.
It uses local ground-cell coordinates:

```text
{1300}{62}
{1301}{62}
```

The entry ID is `localY * 64 + localX`; these examples clear cells (20, 20) and
(21, 20). The value is a scenery-type mask: 30 for trees, 32 for plants, or 62
for both. Add one entry for each cell to clear. Apply it only where you intend
to remove vegetation: it also hides vegetation you placed yourself on those
cells. Furniture and inventory items are unaffected. The runtime disables the
hidden vegetation's shadows as well.

### Updates for existing saves

New exports include `update-template.json`. The content builder assigns the
catalogue slot's permanent package ID (`housing.0`, `housing.1`, and so on),
compiles `runtime.rwp`, and registers it with the shared world-update engine.
Object GUIDs, seller slots, ownership globals and key IDs stay unchanged.
The game distribution lists these packages in `bundled.mes`; it leaves the
manual installer's `index.mes` intact. An explicitly installed package takes
precedence over the bundled package with the same ID.

WorldEd's house export creates a new listing. Updating a published property
requires a migration that preserves its identifiers and prior operations.
For existing projects that use the legacy Qt `worlded-house-export` helper,
pass `--previous-update /path/to/previous-house-export`. Keep the complete
previous export, including its template and object files. The helper appends
revisions for changed cells and rejects changes to published MOBs or removal
of added objects. Build this helper separately from `tools/worlded`.

The shared engine installs new objects, changes terrain/roofs/blocking, hides
original scenery and records which operations have already run. The housing
service still handles the seller, purchase, keys, guard dialogue and object
roles. Sector environment, script attachments and independent-light removal
remain in its compatibility hook because update ABI 1 has no such operations.
They are not silently converted into general migrations.

Older custom scenes without a template continue through the legacy loader until
they are re-exported. To capture a template for an existing pack without changing
its MOBs, use the original target installation:

```sh
worlded-house-export --legacy-template /path/to/Arcanum /path/to/house-scene /path/to/house-scene/update-template.json
```

The command refuses ambiguous or missing original removal selectors. It hashes
the original source and records the original static-object ordinals. Keep that
installation as the reference for later revisions.

When adopting an already installed house, the engine preserves missing objects
that may have been consumed or removed by the player. It also preserves the
player's current terrain for the initial revision. Later revisions are separate,
guarded operations. Install packages with the world-update installer so its
registry is merged with other installed updates; see
[World updates](world-updates.md).

## Add the house to the seller

Edit [resources/house/catalog.json](../resources/house/catalog.json). Append a
property to `properties`; keep existing entries. There is no graphical catalogue
editor. The example below shows the shape of a second listing. Its sector and
IDs are illustrative: reserve values for your content after checking the
campaign and other installed mods, and use the sector recorded in your export.

```json
{
  "id": "riverside_house",
  "slot": 1,
  "price": 12000,
  "standing": "modest",
  "ownership_global": 1800,
  "discovery_global": 1801,
  "key_id": 62000,
  "sector": [1200, 1150],
  "scene": "riverside_house",
  "text": {
    "en": {
      "name": "Riverside House",
      "standing": "Modest",
      "description": "A small furnished house beside the river.",
      "disclosure": "The purchase includes the furniture and storage chests.",
      "key": "Riverside House key"
    },
    "fr": {
      "name": "Maison de la rivière",
      "standing": "Modeste",
      "description": "Une petite maison meublée au bord de la rivière.",
      "disclosure": "Le mobilier et les coffres sont compris dans la vente.",
      "key": "Clé de la maison de la rivière"
    }
  }
}
```

Keep the JSON in UTF-8; the
builder converts game dialogue to Windows-1252 and rejects unrepresentable
characters, braces and line breaks in dialogue fields.

| Field | Meaning and constraints |
| --- | --- |
| `id` | Unique author-facing property name; keep it stable |
| `slot` | Unique runtime identity, 0–99; listings are sorted by slot |
| `price` | Positive integer coin price, up to 2,147,483,647 |
| `standing` | Author-facing category; displayed wording comes from `text` |
| `ownership_global` | Unused global variable recording purchase, 0–1999 |
| `discovery_global` | A different unused global recording discovery, 0–1999 |
| `key_id` | Unique key identifier and localized description ID |
| `sector` | `[sectorX, sectorY]`, each 0–1999, matching `scene.mes` |
| `scene` | Folder under `resources/house`; lowercase letters, digits, `_` or `-`, starting with a letter, at most 63 characters |
| `text.en`, `text.fr` | Name, standing, description, disclosure and key label for each language |

Never reuse or renumber a shipped slot, ownership/discovery global, key ID or
object GUID. Reordering the JSON array is safe; changing those identities can
lose ownership or duplicate content in existing saves. Globals must be distinct
across both ownership and discovery fields. Each property needs its own sector
because guards and beds resolve ownership from their sector.

The supplied Woodland House uses slot 0, globals 1988 and 1989, and key 61003.
Shared estate resources reserve scripts 48300 (guard), 48301 (agent) and 48304
(bed), seller description 61002 and unidentified description 61005. Map labels
use description IDs `70000 + slot`. Leave these shared protocol IDs unchanged
unless you also update the native module. They are separate from any property's
content. The builder checks catalogue conflicts, but cannot prove that an ID
is unused by every installed campaign script or mod.

The catalogue's `seller` object supplies the agent's name, localized directions,
and tile position, offsets and rotation. Its `script_id` and `description_id`
record the shared protocol IDs above; they are not arbitrary per-house settings.
A new listing needs no new seller script or NPC. The builder creates three
listings per page, leaving room for navigation within the five-response limit.

## Generate and install the content pack

From the repository root:

```sh
python tools/house/build-content.py --output build/house-content
python tests/test_house_catalog.py
```

Use `python3` on Linux if `python` is unavailable. For a separate content tree:

```sh
python tools/house/build-content.py --catalog /path/to/catalog.json \
  --scenes /path/to/scene-folders --output /path/to/new-content-pack
```

`--scenes` is the parent of the scene folders, not a particular scene. Its
default stays `resources/house` even when you pass a different catalogue.
Use a fresh output directory when removing or renaming content, so files left
by a previous generation do not remain in the package.

The builder verifies required scene files, matching sectors, object identities,
NPC guard roles and shared resource conflicts before writing the pack. A scene's
`resources/scr`, `resources/dlg` and `resources/proto` files are installed at the
base resource root. Filenames need numeric IDs. Conflicting definitions with
the same resource type and ID are rejected, as are replacements for the estate
service scripts and dialogues. Keep IDs unique across your installed mods too.

The result has three folders:

```text
house-content/
  base/house/       catalogue, seller position and scene folders
  base/scr/        estate entry points and project scripts
  base/dlg/        project dialogues, when present
  base/proto/      project prototypes, when present
  en/              English dialogue and descriptions
  fr/              French dialogue and descriptions
```

Copy the **contents** of `house-content` into `ArcanumModern/house` in a disposable
Renaissance installation. The resulting path must be
`ArcanumModern/house/base/house/catalog.mes`, with `en` and `fr` beside `base`.
Close the test game before replacing resources. Keep the source installation
and saves untouched.

The regular `build.sh` generates this content for the repository's `game/`
installation, and the Windows, Linux and macOS packaging scripts include it.
The native transaction lives in `modern_house.c`. The small generated SCR files
are entry points to that code; editing them does not change the purchase logic.

## Sector settings and script state

Housing export includes changed manual blocking cells, music and ambient
schemes, the lighting scheme, and the magic/technology adjustment. Rugs and
other existing facade pieces travel with the ground cells. These features need
the matching Renaissance engine build; older engines ignore the new optional
files. They do not require replacing the original campaign sector.

Environment settings affect the whole 64 × 64 sector, including land outside
the house. Use them only when that scope fits the property. Blocking changes
apply only to the cells you edited. The engine reapplies these authored settings
when loading the sector; it does not change the world travel map.

Tile and sector scripts include their initial flags and four counters. Once an
attachment has saved state, that state takes priority: returning to the house
or loading a save must not reset a counter or revive a disabled script. This
also means changing an already used attachment in a later content pack is not
a save migration. Test new defaults with a fresh discovery.

Unchanged campaign attachments are omitted from the export. Removing one in
the project produces a zero-script record. A changed campaign object must be
duplicated and the original removed; the exporter refuses to discard its
edited properties silently. Object scripts and their SCR/DLG resources retain
the existing object export workflow.

## How the runtime applies a house

Each object is added once by persistent GUID. The original sector's static
object order stays intact, preserving saved DIF references. Re-entering the
sector does not regenerate storage. `removed.mes` hides matching original
scenery by location, art and offsets. `vegetation.mes` additionally handles
saved vegetation variants on specified cells.

All exported portals and containers get the property's key and purchase
protection. This includes windows. Before ownership, the runtime protects them
against ordinary access, unlocking and destruction. After purchase they use
normal key operation. Design and test with this rule in mind: a public unlocked
container should not be included as property storage.

The `guard` role attaches the estate dialogue until purchase, then clears that
dialogue event so ordinary greetings can resume. Beds (scenery kind 22) receive
the estate bed-use event. New property NPCs are made non-hostile and invulnerable
by the housing runtime. A house requiring hostile encounters needs additional
runtime design; changing its catalogue description is not enough.

A purchase rechecks funds and ownership, issues the key, then charges the player.
If key delivery fails, the player is not charged. Repeat purchases do not charge
again; replacement keys are free. Discovery through the listing or guard sets
the property's map marker.

For contributors working on the native interface, commands for a slot start at
`100 + slot * 10`: show, buy and replace key occupy offsets 0, 1 and 2.
Property dialogue blocks start at `3000 + slot * 100`.

### Scene file reference

| File | Records |
| --- | --- |
| `scene.mes` | Header `{0}{1 sectorX sectorY}`; entries 100 and above contain `role GUID` |
| `objects/GUID.mob` | Native version 119 object instance with the matching persistent GUID |
| `blocking.mes` | Optional changed cell records, key `y * 64 + x`, value `0` or `1` |
| `environment.mes` | Optional signed values: key `0` aptitude, `1` lighting scheme, `2` music, `3` ambient |
| `scripts.mes` | Optional `scriptID flags packedCounters`; key `0`–`4095` for cells, `4096` for the sector; script ID `0` detaches |
| `terrain.mes` | Changed ground cells: key `y * 64 + x`, value unsigned decimal tile art ID |
| `roofs.mes` | Changed roof cells: key `y * 16 + x`, value unsigned decimal roof art ID |
| `removed.mes` | Packed location, current art ID, signed pixel offset X and Y for removed baseline scenery |
| `vegetation.mes` | Optional local-cell clearance masks, described above |
| `inventory.mes` | Optional `childGUID parentGUID` records for authored inventory; contents initialize only with a new owner |
| `removed-lights.bin` | Optional 32-bit count followed by native 48-byte independent light records to disable |
| `resources/` | Optional project SCR, DLG and PRO files |

`scene.mes`, `terrain.mes`, `roofs.mes` and `removed.mes` are required even when a difference file is empty.
Object GUIDs are 36 hexadecimal characters beginning with `0200` and must be
unique across all properties. The exporter uses roles `portal`, `chest`,
`object` and explicit `guard`; lock behavior also follows the native object type.
Sector IDs in WorldED filenames are `sectorX | (sectorY << 26)`. Global ground
coordinates are `sectorX * 64 + localX` and `sectorY * 64 + localY`.

### Authored inventories and lights

Use [WorldEd’s inventory tools](../tools/worlded-renaissance-v2/docs/users/workspace.md) to give a new house container
or NPC its initial items. All owners and items load before their references are
resolved. Initial contents are installed once with the new owner. Taking,
consuming or destroying an item does not refill the container on the next
housing update. Adding stock to a container that a player already owns requires
an explicit migration; changing the initial inventory alone does not restock it.

New lights use invisible scenery objects with stable GUIDs. Original sector
lights removed in WorldED are disabled in place, so their saved record order
stays intact. Check new and removed lights after a save/reload as well as on
first discovery. An exported light's identity derives from its authored data;
changing a previously distributed light requires a migration of the old proxy.

## Test before distribution

Use copies of saves for both first discovery and a sector visited before the
house pack was installed. Use **Test purchase** to check the listing, then
test the built catalog in a disposable game copy for both cases. Keep
players’ original saves outside the test installation.

For each new house, check:

- The seller lists the right name, price and disclosure in English and French.
  Discovery shows the right map marker. The seller remains available day and night.
- Insufficient funds, the exact price and surplus funds behave correctly.
  Repeating a purchase after save/load does not charge twice. Losing the key
  permits a free replacement.
- Doors, windows and chests enforce ownership before purchase, including
  lockpicking, magic and damage attempts. Beds become usable after purchase.
- Every companion crosses the open doorway in both directions without using
  windows. Include a companion that cannot jump. Repeat after loading a save.
- Trees, plants and their shadows are absent from cleared cells on first entry
  and in a previously visited sector. Furniture and dropped items remain.
- Storage preserves stacked, unique and enchanted items after travel, several
  days, save/load and a full game restart. No objects or occupants duplicate.

The native `tools/house/check-house.c` is a regression fixture for the supplied
Woodland House. Its fixed coordinates and expected contents are test data;
it is not a general validator for a new catalogue property. The exporter tests
use multiple sectors and an unrelated NPC prototype to check generic behavior.

On Linux, build the existing-house regression against a built Renaissance engine:

```sh
python3 tools/house/build-check.py --build-dir build
build/house/check-house /path/to/copy/game Slot0001
```

The copy must contain `.renaissance-house-test`. The check writes slots 0096,
0097 and 0098 in that copy and exercises purchases, storage and save/load.
`--check-door` uses slot 0094 and requires a copied party at the house;
`--check-shadows` uses slot 0093. On Windows, build the `check-house` target in
the **engine** CMake build; Visual Studio puts it in `Release/check-house.exe`.
`--check-teleport` checks hidden, revealed and owned property destinations,
arrival accessibility, spell fatigue cost, anti-teleport restrictions and native
town destinations on a copied save, without creating a new save slot.
These regressions cover the shipped fixture. Record the manual results for your
new house separately, including the engine version, language, platform and
whether the sector had already been visited.
