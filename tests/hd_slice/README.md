# Classic oracle (PLAN-001 #01)

After configuring the Linux engine build, run `cmake --build build/linux-x64 --target check-classic-ref`, then `python3 tests/hd_slice/classic_ref.py build/linux-x64/check-classic-ref`. This offline test uses the engine's pinned SDL software renderer, not a game installation.

The runner compiles the checked-out Classic world-dispatch, art dispatch and indexed CPU blit, hit-mask and screen-to-object picker, animation-step, window-composition and flip functions. Only the scene inputs, in-memory actor and two generated tiles, object fields, clock and pointer are synthetic. W is the logical world; D0 is the actual padded XRGB upload after the second window; F is the 2× renderer readback immediately before present, after the fade and cursor. Only RGB is saved. P records the handle returned by the real picker, including empty and roof-covered screen points; E records a fixed update index, resulting frame, action flags and whether the action continues. A records each rising action marker, its tick, target and bit ID.

The checked-in transcript comes from unmodified engine functions at fork commit `f6caaf727b6016905e36f5c076b61574b503a1a5`. For an audit, redirect the executable's stdout to a **new temporary file** and diff it; never automatically bless output from candidate code. Independent hand-computed samples guard the golden itself. Tiny geometry and a synthetic object table are not a full scene replay, hardware/compositor capture, or Deck sign-off.

## World publication log (S1)

For an HD-enabled build set `SDL_LOGGING=app=verbose` before launch. Filter SDL output for
`Graphics generation=` and `world_requested=`. The first present and the final totals
(when more than one present succeeded) also appear at info level. Ignore `summary=1`
when counting individual presents. Take differences of snapshots within a generation;
do not sum cumulative counts. A mode change, logical resize or shutdown ends a generation.

Each successful TIG present with HD requested adds one to `world_requested` and one
to `world_shown` (HD world) or a Classic fallback: `world_incomplete`, `world_rejected`,
`world_output`, `world_texture`, `world_pack` or `world_memory` (target pool byte, slot
or allocation exhaustion). Held or reset attempts do not present. Classic-only runs
have no world counters. Other layers can report alongside these fields. This is not
proof that a pack object was sampled. The HD Classic oracle above checks the SDL log.

## HD world presentation (S2, S4)

Run the Classic oracle above with `-DARC_HD_SLICE=ON`. The output is SDL's existing
letterbox. Sampling is nearest for exact positive integer multiples of the **HD texture**
(2× the logical frame), linear otherwise. This is a presentation rule, not a new
visual option. It does not change zoom, logical coordinates, overlays or Classic.

In the HD build the oracle runs the checked-out `world_zoom_sync` on six SDL
software outputs, with a stub world resize and no window. Each fresh run prints
one `S4 world` line per output on stderr: output size, start-up zoom, logical
size, reason and numeric publication code. All six must report `reason=HD`.
The oracle exits nonzero on any fallback or byte mismatch. Restoring the old
`hd_fits` requirement that the output rect equal the HD backing rejects 1920×1080.

The no-window fixture compares the 3440×1440 output bytes with the original nearest
upload at logical 1720×720. At logical 1280×720 on 1920×1080 (zoom 1.5) it checks
HD against a linear reference. Each case tests a stale filter on a reused texture,
all four edge picks and a byte-identical return to Classic. Smaller controls cover
a half-pixel margin and 1.5× magnification of the HD texture. No Deck claim.

## Bounded trace (#02)

Configure with `-DARC_BENCH=ON`, then build `check-bench-trace` and run the executable in a new empty directory. To capture a segment, launch the instrumented game with `ARC_BENCH=1 ARC_BENCH_FILE=/new/path.csv` (parent must exist; default: `arc-bench.csv`). Existing files are never overwritten. Normal builds have no recorder.
Each main-thread loop entry has its own ID, including early continues. TIG present returns have independent attempt IDs; loop ID 0 means outside the loop. Success is -1/0/1 for loop/failure/success. Compare only files with both `valid=1` and a final `# end`. Failure, overflow, clock reversal or truncation invalidates the segment. Main-thread storage is bounded; a writer drains asynchronously. One segment per video lifetime: the writer finishes at 30 minutes even if the game stays open. Later events are ignored, not counted as drops. Output is capped at 64 MiB.

## Work counters (#03)

CSV v2 keeps loop rows sparse. Present paths: 1 = TIG, caller unknown; 2 = main display; 3 = map preparation (not gameplay map travel); 4/5 = movie frame/end. A direct present does not imply a world draw or a TIG upload. Uninstrumented work is unknown, not zero.
Each present row covers the previous return (or capture start) through this return. The stage columns are **exclusive main-thread wall ns**, including a residual `other_ns`; scopes survive nested presents. `entry_ns` is a timestamp, not a duration. `final_ns` includes the ordered overlay submissions; `present_ns` is SDL entry-to-return, not scanout or GPU time. Loop rows partition no work. `ticks` counts simulation calls; `last_tick_ms` is meaningful only when nonzero calls were observed.
World/window counts and summed clipped areas measure submitted rects, not unique pixels. TIG's full XRGB update records attempted and successful payload (width × height × 4), actual SDL format and row stride, **not** stride × height or measured bus traffic. Zero attempts means the row has no TIG upload geometry; direct YUV uploads are not measured. Run `python3 tests/hd_slice/work_trace.py <check-classic-ref>` with the bench build for padded, clean, failing, tight 1720×720 and 3440×1440 fixtures. No hardware baseline is implied.

## Physical targets (#09)

With `-DARC_HD_SLICE=ON`, the Classic oracle also exercises the optional main-thread target pool on a transparent window with a scratch surface. It checks ordered tracking and invalidation, not HD rendering. The pool starts disabled; configuring a byte budget and backend axis limit enables lazy allocation. A missing physical write keeps the target invalid until a complete overwrite. Shutdown, successful resize or unsafe allocation discards the pool. No physical samples are presented. The game sizes the pool by the screen (`hd_targets_budget`), because zooming out enlarges the world picture; a resize keeps the open set and its decoded images.

## Ordinary scenery (#13)

Linux HD builds: set `ARC_HD_STATIC=1` before selecting HD with an active `ARC_HD_STORE`.
Ground, walls, portals, scenery, items on the ground, containers, roofs, facades and eye candy qualify, with any number of frames, a verified effective palette and an unscaled draw. An item in the inventory does not.
With `ARC_HD_AMBIENT=1` a draw may also be lit by one colour, by corners or by columns, stippled (a see-through wall, a fading roof), or added to the picture below. Its light and its checkerboard are those of the stock blitter; `ambient.py` checks each mode on each kind of art.
Queue preflight verifies the group before dispatch. Unsupported raw operations retain the whole-frame fallback.
Run `group.py` and `classic_ref.py` with their respective probes. The diagonal join is synthetic; a tile takes the static group path.
No hardware, private pack or visual sign-off is implied.

## One actor action (#14)

Set `ARC_HD_ACTOR=1` independently of `ARC_HD_STATIC=1` before selecting HD on Linux.
Only the ordered primary draw of a critter, monster or unique NPC using a verified
ordinary unscaled palette qualifies. Up to 64 object pins retain complete v1 sequences
through ART eviction; changing the action or palette selects a new sequence.
Run `group.py` for actual ART/PNG dispatch and `classic_ref.py` for the injected
actor's picker, action marker, synthetic NPC turn debit and final presentation.

## F8: sequence fallback, not a graphics-mode fault

A missing or unreadable palette sequence or a budget/pin miss uses the original
for that sequence. Verified neighbors retain their HD pixels and draw order.
The same ART+palette is logged at most once per pack generation, including
after ART cache eviction; diagnostics are bounded independently of rendering.
A pack/manifest failure, changed source, or a mismatch between a verified pin
and paint still prevents HD publication. The 256 MiB live group cap and 64
actor pin slots do not grow; nothing is persisted. The second stage evicts only
the oldest complete groups with no actor pin or other live reference, and only
when their space can satisfy the requested group. Under pressure the selected
PNGs must pass the existing capped decoder before any eviction; validation
does not retain decoded pixels. A draw batch holds the groups it prepared
until dispatch ends. The verified source can reload an evicted group;
temporary capacity refusals can be retried by a new action. An original-only
actor does not reauthenticate the same unselected ART or spend newly free
residency on it. If that path still backs a verified pin, its provenance is
still checked. Scenery waiting on source metadata retries only when enough
eligible room is actually available. A separate bounded original-only action record keeps the
choice across ART cache eviction and pressure relief until an action/palette
change or owner release. If those records saturate, active HD actor pins and
scenery remain usable; untracked actor actions stay original until reset,
without authenticating or reserving a different source. A held same-action
pin retains its exact verified source; a changed shared winner still fails
closed.

`group.py` also drives software TIG presents for two healthy palettes, a
missing second palette, a truncated second-palette PNG, and a 65th owner of
an otherwise verified sequence. It samples both the original and HD
rectangles, reverses scenery draw order after an ART flush, and verifies that
a later healthy-only frame needs no mode reset. Separate group checks cover a
one-sequence resident budget and a source that changes under a pin before a
staging-budget refusal. Actor frames cover slot release, a real Classic
placeholder between frames of the same action, action boundaries,
owner reuse and saturation/reset. The real live-budget fixture visits ten
16 MiB decoded groups across ten software presents under a 128 MiB
limit (the game uses 256 MiB). It checks LRU order, adjacent replacements, live actor and external pins,
original-only owner stability after a pin slot frees, and Classic fallback when
a pinned source changes. Mixed queued tests cover corrupt and disappearing
images, an insufficient reclaimable total, and later admission of a different
actor without switching the first action. A one-byte-headroom fixture checks
sound and corrupt PNGs, an ART change after validation, and no repeated
raw ART hashes at a persistent metadata limit. The same original-only actor
cannot displace warm art when capacity returns, a new actor may admit, and
scenery retries after sufficient capacity reappears. Under saturated tracking,
asset-free tests also confirm that an untracked owner does not load a distinct
cold ART or displace existing work even after release, and that unchanged
positive pins and changed-source detection still work. This is not
device or full-game acceptance.

## Live-store smoke (synthetic only, Linux x64)

Run from a disposable checkout, with the Linux build prerequisites and Python 3.10+.
No installation, external assets, settings or window server are needed. Do not mount
the player installation, saves, or a real pack. The two build trees must be distinct.

```sh
cmake -S source -B build/engine -DARC_HD_SLICE=ON -DSDL_WAYLAND=OFF -DSDL_OPENGL=OFF
cmake --build build/engine --target check-hd-group
cmake -S tools/worlded -B build/source-plan -DBUILD_TESTING=OFF
cmake --build build/source-plan --target arc-hd
python3 -B tests/hd_slice/store_smoke.py build/source-plan/arc-hd.py build/engine/first_party/tig/check-hd-group
```

The runner writes original test ART and uses the stock editor recipe to build,
verify and activate a private v1 store. Only the probe process gets its path in
`ARC_HD_STORE`. It draws a brown 32×24 scenery marker, switches to a 64×48
cyan/magenta diagonal pattern, then returns to Classic. A separate copy with a
corrupt PNG must draw the original sequence without disabling HD publication.
Two further cases compare the same two draws with and without a palette override.
The runner checks these frames via the real TIG window, flip and pre-present SDL
software readback, not a mode bit. A further control takes a save thumbnail
and a BMP through the registered F12 handler, verifies both Classic reads and
expects the next frame to retain the replacement samples without a new reject.

The Classic reference runner also drives F7 recovery through the real game
draw boundary with deterministic synthetic draws. It compares all output
pixels after a rejected write, checks that the next supported world frame is
HD without a pack reload (including under a tactical-mode test double), and
checks 600 persistent unsupported frames for Classic parity and bounded
rebuilds. It does not launch a game, use a physical display or measure timing.

Expect exit 0 and one stdout JSON object with `event=synthetic_store_pass`,
a version, both `valid` and `pair` equal to `["classic","detail","classic"]`,
`override=["classic","override-fallback","classic"]` and
`corrupt=["classic","original-sequence","classic"]`, and
`reads=["classic","detail","reads-preserve-detail","classic"]`. For nonzero exit inspect
stderr, including the failing probe condition. Append `--out NEW_DIRECTORY`
outside installations to retain the generated fixture (use a fresh directory
after a failed run); otherwise it is discarded. Do **not** activate this store
in the game. It matches only the generated source, not a map, and says nothing
about device performance, actual route coverage or visual acceptance.

## Set of parts (synthetic only, Linux x64)

`ARC_HD_STORE` may name a v1 version or a set: the folder that `active` names
holds either `manifest.json` or `set.json`. The game reads the pointer and the
index once, when the video starts, in Classic too. It lists `parts/` then and
after every map load for play. It opens a part when something of it is drawn. A
start decides: a pointer that changes during play is followed at the next start.

With the two build trees from above and `check-hd-read` and `check-hd-manifest`
built as well:

```sh
tig=build/engine/first_party/tig
for t in part quarantine live set_scale; do
  python3 -B tests/hd_slice/$t.py $tig/check-hd-read $tig/check-hd-group
done
python3 -B tests/hd_slice/built_set.py $tig/check-hd-read $tig/check-hd-group \
  build/source-plan/arc-hd.py $tig/check-hd-manifest tools/arc-hd/plan_prepared_shards.py
python3 -B tests/hd_slice/packed_set.py build/source-plan/arc-hd.py
```

| Driver | What it shows |
|---|---|
| `part.py` | First use, eviction, budget and leases of part tables; same pictures as v1 |
| `quarantine.py` | Damage and shortage of one part, the marker for the installer |
| `live.py` | Start, mode switch, resize, map load, pointer change and refusal through the real video module |
| `set_scale.py` | Time and memory of an index as large as the planned catalogue; 80 parts of 4,096 images in the budget |
| `built_set.py` | Parts made by the offline builder and an index made by `tools/arc-hd/make_set.py`, read by the game |
| `packed_set.py` | The same kind of parts as transfer files of `tools/arc-hd/pack_parts.py`, laid out again and equal to the store |

`set_scale.py` prints times and judges only sizes. The limit of 100 ms to open an
index is for the Deck, with an optimised build and the index of the full build.

### F5 / MRV-779: palette override after a replacement

**It no longer sends the frame to Classic.** In `pair` and `override`, the first
draw leaves cyan and magenta pixels in a valid HD target. The second draw is in
a disjoint rectangle on the same window. With the original palette both
replacements reach the output. With an explicit palette and the ambient switch
off, the second marker is the original sprite in its override colour (blue),
repeated 2x2, and the first keeps its HD detail. With the ambient switch on, an
override that is the original palette times one colour tints the HD sprite
instead; `ambient.py` covers that.

Source trail at `3e22e4b` (paths under `source/`):

- [src/game/object.c](../../source/src/game/object.c#L4486-L4518) recomputes render
  flags from [src/game/light.c](../../source/src/game/light.c#L1062-L1286)
  (`sub_4DC210`). One color sets `ORF_20000000`; two select an array instead.
  [sub_442D90](../../source/src/game/object.c#L4537-L4598) sets
  `TIG_ART_BLT_PALETTE_OVERRIDE` for `OF_STONED` grayscale or software
  single-color tint and modifies a per-object palette. The accelerated tint
  branch uses constant color instead. Don't-light suppresses the tint selector;
  [add/subtract/multiply](../../source/src/game/object.c#L4420-L4438) clear the
  override on recompute. This is distinct from a changed ambient palette.
- [object_setup_blit](../../source/src/game/object.c#L4741-L4788) copies the
  ordinary world object's flags and palette pointer; special blends can replace
  those flags. The [queue](../../source/src/game/object.c#L4831-L4884) adds
  scratch, sorts and calls [tig_window_blit_art](../../source/first_party/tig/src/window.c#L834-L855).
  Other explicit setters under `src/ui/`: `charedit_ui.c:2603`,
  `inven_ui.c:3484,3722`, `schematic_ui.c:1382`. Counts alone do not identify
  which setter ran.
- Under `first_party/tig/src/`, the override bit (0x8) excludes both the cached
  [blit](../../source/first_party/tig/src/art.c#L2940-L2945) and
  [HD pairing](../../source/first_party/tig/src/hd_static.inc#L26-L30).
  The indexed path (`art.c:3122,3226–3228`) locks and applies the supplied palette.
  [Legacy writes](../../source/first_party/tig/src/video.c#L602-L623) to the
  tracked destination [latch rejection and invalidate all targets](../../source/first_party/tig/src/hd_target.c#L176-L208);
  [publication](../../source/first_party/tig/src/hd_publish.inc#L153-L179)
  uses the logical frame.

**Real scene still unverified.** The [December 14 snapshot](https://github.com/ginkokun/arcanum-renaissance-research/blob/main/wiki/verification.md#evidence-snapshot-2026-12-14)
counts 38/177 static and 46/112 actor overrides **without** a pack; with the pack
no replacement was sampled. The fixture injects the flags, not a game scene.
To settle the real-scene fork, correlate a sampled replacement, a subsequent
override on that target and the present reason within one frame. Do not infer
their order or change the plan from these aggregate counts.

### F1 / MRV-778: independently switched outdoor tint (Linux HD slice)

Use the regular HD slice, not a special PoC or route build. No game files or GPU
are needed for the synthetic test:

```sh
cmake -S source -B build/ambient -DARC_HD_SLICE=ON -DSDL_WAYLAND=OFF -DSDL_OPENGL=OFF
cmake --build build/ambient --target arcanum-ce check-hd-group
python3 -B tests/hd_slice/ambient.py build/ambient/first_party/tig/check-hd-group
```

Exit 0 and `ambient_synthetic_pass` mean the temporary v1 store was exercised
through TIG, a window and software presentation. A test callback replaces the
game hook. The fixture checks masked animation and scenery, changing light,
ORIGINAL, white, early and late overrides, blend, damaged/stale/untrusted
palettes and recovery. With HD enabled, absent, off, off again and malformed
settings must match byte for byte; the on result differs only inside the two
sprites. A Classic round trip bypasses the setting without losing it.

The mixed-cache case fills the actor slots with one verified synthetic action
and latches another owner to Original. After the outdoor tint changes and a
slot is freed, a fresh owner can sample while the latched owner remains
Original. Compare actual presented pixels, preserve alpha and steady source
hash counts and residency, and require the repeated OFF frame to match
byte for byte. This is still a dummy/software-renderer fixture, not a
lit scene or a Vulkan check.

Only `ARC_HD_AMBIENT=1` opts in at a full HD mode boundary. The existing active
store, static/actor switches, verified source and sequence pins still apply.
The outdoor callback stamps the effective palette at creation/refresh;
generation and all 256 entries are checked before pinning and drawing. Apply
Classic's integer `floor(channel * tint / 255)` to straight sRGB samples before
compositing. Never tint alpha, ORIGINAL or adjusted indexed foreground twice.
No inferred light, palette-override support, remaps or new pack fields.

#### Physical F1 evidence is separately gated

The old multi-launch Deck development recipe is retired. See the current
[offline F1 evidence contract](../../tools/bench/F1-EVIDENCE.md). The physical
check, if separately authorized, is one bounded stationary M13 OFF→ON
comparison in an isolated F1 slot, with no movement, input, saves, or display
changes. It requires a separately reviewed wrapper and evidence that all
architect admission gates are met. This port and its synthetic CI provide
neither admission nor runtime authorization, and do not advance S5.

The optional ambient diagnostics describe tint sampling, rejection reasons,
and frame publication. A sample is not proof of an HD frame reaching the
display; the physical evidence gate is separate.

### A3a: two prepared roots and private-store recovery (Linux, no game)

Deck CI runs this after building `arc-hd`, `check-hd-group`, and `check-hd-manifest`:

```sh
python3 -B tests/hd_slice/a3a.py build/source-plan/arc-hd.py \
  build/linux-x64/first_party/tig/check-hd-group \
  build/linux-x64/first_party/tig/check-hd-manifest tools/arc-hd/plan_prepared_shards.py
```

The test builds two independently planned `prepared-deflate` parts from generated ART and PNG data. An explicit two-root configuration of the real native loader samples both parts in one generation, in both root orders. The test refuses duplicate ART before a build and verifies that replacing either root with a second copy of the other cannot satisfy sampling.

A separate disposable store starts with a valid active version. The test stops its own worker after verifying the first part, then stops the second build after two images. Hashes, modification times, and inode identities prove the active version and the verified part were not rewritten; the resumed bytes match a clean build. Activating an incomplete candidate is refused; successful activation and rollback change only the pointer. The native store reader must open the expected version directory (device and inode), not merely find the same ART key.

The explicit roots are a **test interface**, not a production multi-part index. This small fixture does not test the near-limit 64 MiB resident case or admit any real assets.

### Oversized prepared singleton (authored fixture)

```sh
python3 -B tests/hd_slice/oversize_admission.py \
  build/source-plan/arc-hd.py build/linux-x64/first_party/tig/check-hd-manifest \
  build/linux-x64/first_party/tig/check-hd-group tools/arc-hd/plan_prepared_shards.py
```

This isolated fixture authors a complete three-palette ART with one-palette
resident charge exactly 64 MiB (including source and group metadata). It
checks the P2 singleton plan, the native H8 prepared build/verify/reuse,
canonical complete palette manifest, independent RGBA digests, two held
palette groups and actual Original pixels for a third actor refused by
occupied resident capacity (specific budget diagnostic, no HD fault). The
original-only action stays stable after releasing a pin; a fresh action
reloads and draws HD. No active pointer is written.
A one-pixel geometry increase exceeds the share and must refuse before
opening the prepared inputs/store. The metadata-only planner tests check
the one-byte policy boundary, family exclusion/ambiguity, stable ordinary
plan bytes and all other original limits. These are authored native checks,
not real-art, Deck or measured installation evidence.

#### Ground near a local light (MRV-942)

`lit_ground.inc` draws ground with the flags `tile_draw_iso` uses near a local
light (`COLOR_CONST` or `COLOR_LERP`, plus `PALETTE_ORIGINAL`). It checks
that the redraw stays HD for 601 published frames, that the lock and the unlock
of the world surface reject nothing, that plain ground is HD at once after the
light leaves, and that recovery over lit ground works after a raw write to the
locked surface. Only published frames count: each must advance the publication serial by
one. `effect_exact.inc` draws one synthetic tile at every kind of clip, flip and
quadrant, and requires the texels that the stock blitter wrote, found by drawing
over two backgrounds, as exact 2x2 blocks in the HD copy with every other pixel
untouched. The same holds for objects and walls in local light and for a stippled draw. Without
HD art, shadows, rings, transparency and scaled draws also depend on the pixel below: each of
the four planes of the HD copy must equal one stock draw on that plane alone. A
clip rectangle, an unfinished copy and a failed draw must still reject HD. In a scene with
ground alone, each published HD frame equals the Classic frame byte for byte.
This includes a mirrored tile without a light, which takes the same locked path.
With HD art and `ARC_HD_AMBIENT=1`, `ambient_probe.inc` requires each HD pixel of
lit art to be the HD sample times the light of its original texel. The light
is what the stock blitter draws for all-white art. An
adjusted palette tints the sample first. Without HD art the original is doubled.
The fixtures are synthetic and do not measure speed or show how the game looks.
