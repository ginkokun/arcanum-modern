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

## Integrated probe (route4, cloud-only, not a package)

The options are independent and both OFF by default. Route alone still writes
the route3 inventory described above. Ambient alone runs the pixel oracle
described in [the HD test README](../../tests/hd_slice/README.md).
Enabling both selects an **aggregate-only** diagnostic. Do not deploy it.

```sh
cmake -S source -B build/probe -DARC_HD_SLICE=ON -DARC_BENCH=ON -DARC_HD_ROUTE=ON -DARC_HD_AMBIENT_POC=ON -DSDL_WAYLAND=OFF -DSDL_OPENGL=OFF
cmake --build build/probe --target arcanum-ce check-hd-group
python3 -B tests/hd_slice/ambient_route_test.py build/probe/first_party/tig/check-hd-group
```

No game, GPU, assets or saves. The test owns a temporary procedural v1 store.
Exit 0 and `event=ambient_route_pass` mean the independent full RGB readbacks
from the actual SDL software window matched the expected pixel arrays and the
observer agreed with the successful TIG returns. On failure inspect stderr,
verify both switches and rebuild in a clean directory. Controls include
nearest-only data after a full overwrite despite earlier samples, an override
before the first supported draw, an override or blend after both, and three
post-preflight palette failures. Unsupported flags and failed palette provenance
still invalidate the whole candidate **before** clipping. This may leave a
real route entirely Classic even with a compatible pack.

**Observer.** Keep traces and markers private, even for this keyless variant.
For an independently authorized, calibrated pan capture, the normal command is
`python3 -B tools/bench/route_coverage.py "$ROUTE" "$RUN" "$GAME"` with matching
route4 trace and sidecar, no `--private-keys`. There is no assembly inventory.
The route4 sidecar contains counters and timestamps only; it records successful
publication batches rather than identifying individual draws. The parser
requires the same clock bridge, every in-window TIG return in trace order,
a sealed stream and internally consistent counters. Only route4 additionally
cross-checks each return against the last upload dimensions (1× Classic or
2× HD), pitch, XRGB8888 format, zero errors and a single base payload. A
texture failure followed by another upload can be a real Classic recovery;
the trace aggregates bytes, so this ambiguous case invalidates the diagnostic.
Reset/held are not successful publication reasons. A batch includes work
since the last successful TIG return, including work begun before a marker.

- `what_if` remains a no-store Classic projection. It never credits samples.
- `aggregate.static` and `aggregate.actor` count eligible candidates, draws
  with at least one sampled nontransparent HD texel, and the subset actually
  multiplied by a non-white ambient tint. Samples can be overwritten or lost.
- `aggregate.batches.hd_surface` counts successful physical-base submissions
  returned by SDL, not scanout. `hd_surface_with_detail` additionally checks the
  corresponding submitted CPU backing for RGB variation within a logical
  pixel's 2×2 block, ignoring the unused X byte. No pixels are exported.
  `detail_with_samples` and `detail_with_tinted_samples` require both base detail
  and the respective samples **in the same batch**. This does not prove which
  object survived occlusion, or what was visible after overlays. For example,
  a tinted tree could be erased and an untinted actor supply all the detail.
  For this diagnostic only, exit 0 requires the latter co-occurrence. Exit 1 with
  `capture_valid=true` means no such batch; otherwise repair the capture.
  `classic_after_samples` counts sampled batches that still presented Classic;
  `classic_fallback` excludes deliberately selected Classic (`reason=classic`).
  See `publications` for fallback reasons.

The aggregate check can scan the entire base and validate whole palettes;
never use these traces for timing. No on-device or real-pack claim. A future
device experiment requires separate approval, a verified local HD v1 pack
covering the route, isolated input and rollback, and a final-image reference.
Rebuild without probes and repeat Classic A/A before measured A/B. The normal
build and bench/route package scripts explicitly reset the experimental option;
the Linux packager also rejects experimental caches and stale proof binaries.

### Optional one-cue framebuffer evidence

The ambient route diagnostic may take a single native-size final readback
when the disposable driver sets `ARC_HD_ROUTE_CAPTURE` to an absolute,
private 0700 output directory. With the game focused and independently
observed at the frozen `1:east` origin, the driver arms the readback by
running `python3 -B tools/bench/route4_observe.py REPORT ORIGINS_LOG WINDOW_ID`.
The observer checks camera and focus, publishes a locked `frame.request`
and continues observing without sending input. It cancels the request on
exit. If the observer dies, the lock expires even when the file remains.
The engine reads after overlays and publishes the image and link only
while the lock is live, following a successful TIG present with a new
bench return. The link carries the SHA-256 of the exact BMP bytes written
by SDL. A failed attempt requires a new process.

The observer writes `frame-cue.json` with the last eligible sample
before the readback and the first after the matching return, using the
trace clock bridge. The observer rejects focus loss, camera drift and
gaps in the camera samples. `python3 -B tools/bench/route4_frame.py PRIVATE_REPORT_DIR`
uses this file, `frame.bmp`, `frame.link`, `trace.csv` and `route.csv` to
cross-check the image digest, upload, cue and both complete trace seals.
The linked return must be the first presentation after the framebuffer
readback began, even if an intervening presentation has no route4 row. For the Deck
experiment the required final image size is 3440×1440. A successful link
does not establish which object's pixels survived; inspect the local
control mask and matching RGB blocks separately. Leave capture off for
timings. Keep all image and trace files private.

Run `python3 -IB tests/hd_slice/route4_observer_test.py` for the
observer, exact link and fallback checks with synthetic input. The
ambient oracle also checks the BMP and matching bench return from
an actual one-shot SDL readback.
