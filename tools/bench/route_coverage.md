# World draw inventory (diagnostic only)

Use a fresh dedicated Linux worktree and the [isolated SDK workflow](../../docs/deck-workflow.md#isolated-hd--bench-package).
No mounts of player data, personal saves, protected paths or SD card. Preflight checks path
readability (not contents); stop if metadata checks are disallowed. Use the existing authorized disposable
test layer, its working test save and the calibrated pan route. Stop if unavailable. No asset scan.

```sh
tools/deck/ard preflight
tools/deck/ard route-package "$PWD"  # build/linux-x64-route; verify logged package and engine hashes
sha256sum "dist/route/$(git rev-parse HEAD)/ArcanumModern-linux-x64.zip"
```

As for bench-package, stage only in the disposable layer; do not use deploy-test. Set PRIVATE to a
healthy, absolute, private scratch directory outside installations. GAME is the verified diagnostic
executable inside the layer. Start with Classic in the layer's settings. From the layer's working
directory, pass these variables to the **game process only**, via the established isolated driver:

```sh
umask 077
RUN=$(mktemp -d "$PRIVATE/route.XXXXXX")
env -u ARC_HD_STORE ARC_HD_STATIC=0 ARC_HD_ACTOR=0 ARC_BENCH=1 \
    ARC_BENCH_FILE="$RUN/trace.csv" ARC_HD_ROUTE_FILE="$RUN/route.csv" "$GAME"
```

During that process, repeat the [observer protocol](README.md) (unchanged focus; 30 s settled,
same applied camera states at all 16 cues). From the checkout, using the same RUN, GAME, ROUTE
and SETTINGS as the driver:

```sh
python3 tools/bench/compare.py record "$ROUTE" "$GAME" "$SETTINGS" "$RUN/markers.json"
# After clean game exit, before discarding the layer:
python3 -B tools/bench/route_coverage.py "$ROUTE" "$RUN" "$GAME"
(umask 077; set -C; python3 -B tools/bench/route_coverage.py "$ROUTE" "$RUN" "$GAME" --private-keys > "$RUN/private.json")
```

Only the first **coverage** command's totals, reasons and hashes may leave the machine. Keep paths,
keys, sidecars, traces, settings and all game data private. Restore the layer and verify rollback.
Exit 1: no usable candidate list. If `capture_valid` is false, fix the capture problem.
If true, the capture succeeded but had no eligible draws. Check per-family `attempts`
and `rejections`: zero attempts means no observed sorted dispatches, not a bad pack.
Older route1 sidecars lack rejection counters (null, never inferred). A changed winner stamp, unstable
source, write failure, 2,048-source overflow or 1,048,576-row limit can leave route.csv unsealed.
Use one fresh short process. Exit 0: a diagnostic inventory, **not** HD acceptance.

- In route2 and route3, count noneligible attempts by first failed check for each family at the next
  successful TIG return within the window; successful eligible draws use their own completion time.
  Counts near a boundary may differ by one presentation batch. Failed logical blits take precedence.
  `palette_changed` means the cached palette differed bytewise from the source palette, even with
  original-palette flags. Lighting can cause it. This is different from an explicit override,
  a color blend, a missing palette or an unsupported shape. Never change lighting to force eligibility.
  The Classic prepass requires no store; family flags control replacement, not observation.
- Route3 adds a **what-if** breakdown of existing `palette_changed` rejections. Use only a
  Classic prepass **without a pack**. Older captures report `what_if: null`; never infer
  provenance from their counts. `static` and `actor` each separate:
  - `source_only`: ORIGINAL selects the raw palette. Applying ambient tint would be incorrect;
    this may include deliberately unlit objects.
  - `ambient`: the registered outdoor callback produced a tint-only operation at cache load
    or refresh, the family and callback generation still match, and all 256 cached colors
    match Classic's integer multiply. Matching colors alone cannot identify a tint.
  - `unclassified`: the remaining palette mismatches, including stale, untrusted or modified
    palettes, or runs with a pack configured. Overrides, blends, special flags and missing
    palettes stay separate early rejections. Do not infer emissive or special material semantics.
  - `shape_pass` means only that remaining ordinary no-pack geometry, sequence, owner and
    path checks passed. Other counters identify the next failed check. No candidate, source
    verification, action pin, visibility, sample, publication, timing or acceptance credit.
    A nonzero hypothetical number alone still exits 1 with `valid=false`.
  - `batches` counts publications with at least one such ambient pass, and intersections with
    other target rejections or other ART types. It cannot infer draw order or actual fallback.
    In the synthetic mixed control a disjoint palette override after a sampled replacement
    rejects the same target: the whole readback matches Classic. A real route may differ.
- Count successful sorted-world blits with a nonempty geometric intersection under the plain 2×
  palette/flag/size constraints. Scenery must be single-frame; actors need owner context. Count
  repeat draws, not distinct objects. Group by actual cached canonical ART path and effective palette;
  keys use stored facing after mirror normalization and frame. Not all stored frames need appear.
- For a separately authorized valid pack, repeat in a new layer with HD settings, ARC_HD_STORE
  pointing at that private store and both family flags 1. `pack_loaded` counts publications with
  a configured manifest. `sampled_draws` counts draws blending at least one nonzero-alpha
  replacement sample after masks. Publication reasons count successful TIG returns independently:
  `hd` vs `classic` and fallback reasons. Absent counters are zero. Neither proves final pixel
  visibility, lack of occlusion, or enough coverage. Do not generate visible.json from these counts.
- This is a shortlist, **not** an [arc-hd witness](../arc-hd/README.md). File identity stamps stay
  in memory; no ART reread, source SHA-256, origin or image extraction by this observer. A separate
  authorized independent SHA256@ORIGIN and complete local group verification are required. The
  planner and builder read source data; stop without explicit permission. No synthetic substitutes.
- ARC_HD_ROUTE requires ARC_HD_SLICE and ARC_BENCH. It is off in regular builds. Never measure its
  instrumented binary: timing readers reject diagnostic traces. Use the unchanged baseline only
  with its original receipt and matched conditions. For a changed measurement binary, repeat the
  smoke, route checks and all five Classic/Classic pairs before any Classic/HD comparison.
