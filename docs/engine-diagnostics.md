# Native engine diagnostics

Build the `check-campaign` CMake target and use a disposable game installation
containing `.renaissance-campaign-test` with exactly `1` followed by LF.
Never add this marker to a player's installation. Loading can write `Current`
and world-update backups even when a probe does not explicitly save.

Public reproduction fixtures are available from upstream issues
[#66](https://github.com/alexbatalov/arcanum-ce/issues/66),
[#68](https://github.com/alexbatalov/arcanum-ce/issues/68), and
[#128](https://github.com/alexbatalov/arcanum-ce/issues/128).
Inspect archive members before extracting into separate staging directories;
slot names can collide with existing saves. Keep downloaded fixtures outside Git.

For animation checks, see [follower diagnostics](follower-diagnostics.md).
For campaign and script checks, see [campaign compatibility](campaign-compatibility.md).

## Native area diagnostics

Run `check-campaign <marked-disposable-game> <SlotXXXX> --ce-isle-area`
on a main-world-map save. `CE_ISLE` reports the origin in tile coordinates,
its townmap ID, and the area returned by the production dialogue lookup.
The probe changes the PC location field only in memory, restores it, and does
not save the diagnostic state. Loading still writes the disposable Current
directory and can create world-update backups: never run it on a personal installation.

`--ce-inspect` loads a fixture and prints `CE_FIXTURE`, `CE_AREA` and
`CE_TOWNMAP` metadata. Redirect stdout/stderr to a local investigation log.
Area coordinates are tiles; townmap width/height describe map-image metadata.
A passing area probe is not proof that all island dialogues were played.

## Native shield diagnostic

`check-campaign <marked-disposable-game> Slot0106 --ce-shield` loads the
public elemental fixture separately for each of three scenarios: no spell,
Shield of Protection (definition 30), and Body of Fire (23). It creates two
unequipped wolves in memory, casts through the native invocation API, executes
the queued spell's BEGIN action, verifies its active flag, and resolves 12
forced melee hits with 10 normal damage each. The helper does not save.

`CE_SHIELD` records the requested definition, resolved shield definition,
actual attacker/target HP loss and target spell flags. Spell application and
damage resolution use the installed game resources. A separate control reloads
the fixture and activates the native critical-miss fate on the PC: the wolf's
attack is redirected to itself and the PC loses no HP. `CE_FUMBLE` reports the
measured losses and flags. This validates the retargeting path, not the natural
frequency of critical misses. Casting animation timing, equipment, autonomous
AI and other shield types are outside this probe.
`UNRESISTABLE` must not be used to simplify the fixture: the native
lifecycle also ends maintained spells with that flag. The test retains normal
resistance handling and fails if the protective effect was not applied.

## Public combat-state inspection

`check-campaign <marked-disposable-game> <SlotXXXX> --ce-combat-state` loads a
fixture and emits `CE_COMBAT`, `CE_ACTOR` and `CE_SPELL` records without advancing
the AI or saving. Loading still writes the disposable Current directory.
`CE_ACTOR` covers the engine's vicinity query, not every actor on the world map.
It includes prototype, tile distance from the PC, current HP/fatigue, activity,
death/unconsciousness, combat mode, danger/focus, animation slot/goal and the
raw object/critter/NPC/spell flags. Danger values are 0 none, 1 combat focus,
2 fleeing, 3 surrendered. The diagnostic derives these from the same stored
flags/handles used by the native danger query; it does not select a new target.
`CE_SPELL` lists active runtime slots, definition IDs, action, flags, caster and
target handles. It distinguishes an active definition from an orphaned flag.

## Rendering diagnostics

`ArcanumModern/light-sectors.log` records `stale_entries` when a light being
freed was still listed in sectors other than its own, with the runtime light
handle and the number of entries removed. These entries were the source of
use-after-free crashes after teleports. `off_map_anchor` means the light grid
started from a screen corner outside the map, typically when zoomed out near a
map edge; it is limited to one record per second. The log holds at most 20
records per second.

`ArcanumModern/art-blit.log` records `stretch_clamped` when a zoomed, clipped
sprite blit had to drop destination pixels to stay inside its source frame. It
gives the art ID, requested and kept span, and the scale ratios in thousandths,
at most once per second. Occasional records during zoom are expected.

Both logs contain no names or positions and rotate at 1 MiB to a `.previous.log`
segment. `tests/test_light_sector_lists.py` and `tests/test_art_stretch_bounds.py`
check the records, rate limits and rotation.

## World map diagnostics

`ArcanumModern/world-map.log` records `tiles` when the world map view size or
its drawn tile range changes, with `covered=0` if the range stops short of the
view's edge inside the map (seen as a black band while scrolling). `labels`
summarizes travel-label placement at the current zoom: visible, placed, moved to
another row, put on the marker's other side, and hidden for lack of space. Both
are recorded on change at most once per second, the log holds at most 20
records per second, contains no names or positions, and rotates at 1 MiB.
`tests/test_world_map_tile_columns.py` and `tests/test_world_map_label_offsets.py`
check the records and limits.

## Campaign repair diagnostics

`ArcanumModern/campaign-repairs.log` records `guard_script_moved` when map
loading moves the Black Root guard's death-counter script out of its examine
slot, and `blackroot_guards` each time the mayor's "all the guards are dead"
reply is evaluated: reply line, the native counter, dead and total scripted
guards, and whether the reply is offered. It holds at most 20 records per
second, no names or positions, and rotates at 1 MiB. See
[campaign compatibility](campaign-compatibility.md).

## Subtitle diagnostics

`ArcanumModern/subtitles.log` records each cinematic or ending slide that
looks for subtitles: `loaded` with the media file name, audio track, `source`
(`pack` for the selected language pack, `base` for the campaign's own file,
`bundled` for the English set in `modern-ui/subtitles/en`), cue count and
skipped malformed blocks; `missing` when no file exists; `unusable` when a file
is too large, not UTF-8 or has no valid cue; and `font_unavailable`. It holds
no subtitle text, at most 20 records per second, and rotates at 1 MiB.
`tests/test_subtitles.py` checks the parser, lookup and records.
