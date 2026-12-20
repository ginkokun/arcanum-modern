# Before HD: one Classic A/A cell

For a targeted single-window follow-up, see the [Steam Deck scheduler diagnostic](deck-scheduler.md).
**Deck baseline pending.** No FPS target, GPU escalation or hardware claim follows from synthetic data. This is a manual cue/observation driver, not deterministic game replay: it sends no input or simulation ticks. Use an observer on a second terminal without taking game focus; all actions use the game's normal keyboard/mouse/main-loop/scroll path.

1. On AC in KDE/Xwayland, fix 3440×1440 external output, viewport/zoom, input, overlays and thermal starting band. Record the actual renderer, binary, settings, display/VRR and fixture hashes privately. Use `null` for unverified/variable refresh. Don't force clocks. Prepass the route; settle in scene ≥30 s before measuring each fresh process.
2. `python3 tools/bench/compare.py cues SCENE` prints neutral cues. Calibrate a private route JSON with `scene`, `logical`, `entry`, `fixed_hz`, `settings_sha256` (digest of a private configuration record), `tolerance_ms` (predeclare ≤2000), and `expected` mapping **every printed cue ID** to its expected state string. Use actual applied camera origins, neutral cursor/dialogue node, roof crossing and picks, or turn/AP/target/outcome; never just echo the requested input. Declare a private starting map/save, camera, time and UI layout in the settings record. No calibration values or game text belong in git.
3. Cover the 15 cells in actions.json. Pan in a dense town street; actually verify east→diagonal→starting origin per sweep. Hold dialogue motionless; perform six roof crossings/hover cycles and state-gated combat. For map travel mark one process-cold and five warm entries per process, restoring the private fixture outside measurements; use `entry: cold` or `warm-1`…`warm-5` separately, `short` otherwise. Start 5 s before activation; wait for real transition events and capture ≥10 s after interaction. Don't use map-preparation path 3 as proof of travel.
4. In a new private directory per process, launch the instrumented game with `ARC_BENCH=1 ARC_BENCH_FILE=/absolute/new/trace.csv`. On the **same host**, run `python3 tools/bench/compare.py record route.json /path/to/tested/binary settings.json run/markers.json`; enter the actual state at each cue. This records observer acknowledgment time, not engine input or actual scanout. Use a separate markers file for each transition window and reference the same process trace via local symlinks. Preserve failed captures and rerun on missed timing, wrong state, changed focus, mode or divergent RNG; never pool manual and automated inputs.
   After a clean exit, check **one** window: `python3 tools/bench/compare.py preflight route.json run`.
   Use the directory containing `markers.json` and `trace.csv` (for travel, one entry at a time after the process exits).
   Exit 0 and JSON `valid: true` mean only that the shared capture checks passed, with both endpoints of each counted
   main interval inside gameplay loops and ≥57 s of those intervals for non-transition scenes. A rejected capture exits 1 with a redacted
   `stage` and `reason`; fix it before collecting more. This does not test cross-run identity, independence,
   noise or hardware/HD acceptance. Keep the original data private.
   If the Deck driver visually confirms the “Welcome to the island” dialog, run `python3 -B tools/bench/deck_welcome.py "$WINDOW_ID"` to send the dialog's Later shortcut. The helper requires the identified test window to have focus. Wait for the dialog to clear and the main menu to render before navigating. Skip the helper when the dialog is absent. Stop at the existing setup deadline if the menu stays unavailable.

   For an automated Deck pan, run `python3 -B tools/bench/deck_center_pointer.py "$WINDOW_ID"` after the test save loads. It moves the pointer without clicking and requires the test window to have focus. Verify that the game sees the pointer inside the viewport, outside the edge-scroll margin, and that scrolling has stopped. Then use normal camera controls to establish the calibrated starting origin before starting the 30-second quiet period. At the end of that period, confirm that the origin still matches exactly before driving the first cue at its original time.

   For an automated Deck dialogue launch, use `python3 tools/bench/retry_setup.py RUN DRIVER [ARGS...]`. The driver receives a fresh private directory as its last argument. It copies in a fresh test-save working copy and owns the game process and its cleanup. Return 75 only for a setup mismatch such as a missing dialogue target or mismatched camera before starting `record`. The runner keeps failed attempts separate, tries up to three launches and moves a successful attempt to `RUN`. Once recording starts, any failure must terminate the series so that a capture is never silently replaced. The driver runs the same `record` and `preflight` checks as above.

5. Collect five matched pairs for each cell before interpreting it. Alternate collection order (AB, BA, …); pass folders in paired A,B order: `python3 tools/bench/compare.py aa route.json A1 B1 A2 B2 A3 B3 A4 B4 A5 B5 > redacted.json`. Only share the table and hashes, never paths, settings, traces, saves or capture images. A clock-bridged v2 recorder is required; an old/incomplete/overflowed capture is not comparable. Never pass disjoint windows from the same process as independent repeats.
6. Return quantiles (nearest rank), FPS, exclusive stage walls, payload/interval and misses proxy use adjacent successful returns of the selected path within each window: main=2 by default, `--path 1` for TIG/unknown (not necessarily gameplay). Only complete homogeneous intervals enter quantiles. The measured window must be bracketed by successful returns; a boundary gap with >50 ms **inside** the window invalidates the cell rather than hiding a stall. Report the longest clipped edge, all-path gap and time not covered by selected intervals; time outside never enters metrics. Duplicate process clock anchors are rejected even if traces are reserialized. Discontinuities re-prime; map `all_paths_longest_gap_ms` includes other present paths. Output includes per-run metrics, both five-run median/ranges and max absolute paired noise, not pooled samples. `null` = NA; ≥10% of intervals below half a refresh period suppresses the misses proxy (conservative bunching heuristic). Queued returns are not scanout.
7. Run a separate 30-minute primary-mode warm soak, preserving local first/last five-minute pacing, memory, temperature, swap and supported sensor observations; do not mix soak/sensor logs with short runs. The recorder seals at 30 minutes from launch: use contiguous externally recorded rootless telemetry for the full soak and label any untraced portion NA. On Deck verify Classic parity, focus, expected hits/camera, saves/rollback and stage attribution. Missing hardware, unstable checkpoints or noisy A/A: stop at **baseline pending**, not a GPU go decision.

## One-command, no-input Deck check (MRV-796)

After exact-head review and CI, use an isolated test installation and the
approved copied save. Build both Linux flags (`ARC_BENCH`, `ARC_HD_SLICE`)
with the existing bench-package command. From the invoking local Deck
desktop session, with local Unix `DISPLAY` and private `XAUTHORITY`, use
the same reviewed, clean checkout for `ard`, the action plan, and the engine:

```sh
CHECKOUT/tools/deck/ard deck-check --scenario-only --engine CHECKOUT --sha FULL_SHA \
    --fixture APPROVED_SAVE --store VERIFIED_PACK --out NEW_PRIVATE_DIR --preflight-only
```

All three HD modes (S5, alignment evidence, and fixture authoring) require
`--store`. Supply the verified local HD pack directory, not an empty
directory or a placeholder. Preflight rejects a missing, non-directory or
empty store (including one containing only directories/zero-byte files)
before creating output or reserving an attempt. The store is mounted
read-only. Compare its initial metadata fingerprint after the slow preflight
checks, immediately before reservation/container creation, and after the
run. A change after reservation still blocks creation but does not restore
the spent attempt.

Preflight creates no game/container. Use a **different** new private output
directory without `--preflight-only` for the one approved attempt. The attempt
plans exactly two runs; it stops at the first invalid record and does not
retry. The terminal engine receipt and zero attach exit must both be
observed within the same monotonic time budget. The legacy
screenshot/keyboard/mouse/Alt+F4 runner is not an option. Use the ordinary
session user, never sudo; local Podman must confirm rootless mode at
preflight and before each container creation. Only the conservative, independently owned container cleanup is used after a
failure. A normal scenario exit is not a player's quit.

The driver renders version 1 of `deck_check_actions.json` into one bounded
scenario (`load`, `still 3`, `align 244272 -3487068`, `still 10`, the
four declared actions, `end`) and
checks the engine's exact checkout SHA and scenario SHA-256. The receipt
also binds `ard`, driver modules, and action plan to the same exact Git tree
and records their SHA-256 values. It copies the verified save for each run, uses the test installation only as a Podman
overlay, records `modern-ui/tutorial/dismissed-v1` as fixture state, and
rechecks the original install and fixture before the next run. The verified
bench ZIP is snapshotted privately. The only display connection inputs are
those of the invoking local SDL session; the container has no network and
mounts only the selected X socket and auth file. No `kscreen-doctor`,
window search, screen capture, synthetic input, remote-control permission,
or X11 Event logging is used. The engine's own window and mode receipt is
the evidence.

Menu counts are separate from gameplay. Each gameplay action reconciles
the eight S1 reason counters, returns nonzero HD presents and no memory
fallbacks, and remains in one new gameplay generation at 1720×720 / zoom
2.0 relative to 3440×1440. A still checks origin and stopped scrolling;
a pan checks calibrated target and stopped scrolling. Every raw outcome,
tally, and both actual display readings are retained in the private run
directory. The actual loaded origin is separate from the calibrated reference:
it must match the second load, not the reference. The engine must reach the
reference and stop before settling. Observation, alignment and settling are
not measured actions. Repetition compares the four named actions, loaded and
measured origins, resolution, zoom, observed nonzero reason buckets, and
normalized generated save evidence. Absolute present totals vary with
timing; the report retains both totals and does not compare timing.
Exact pack lookups and sampled draws are explicitly N/A: the native S5
receipt reports presents by reason, not per-asset telemetry.

`matched_repeat` exits 0; `valid_observation_mismatch` exits 3; invalid
conditions exit 1. `preflight_only` exits 0 and is not an observation.
Unexpected input, a bad identity/boundary, a failed load, stale/shifting
sensor evidence, unverified cleanup, or a mutated fixture fails closed.
Keep raw logs, the copied save and ZIP local; ingest the receipt through
a research PR before cleanup. There is no S6 frame-time claim or acceptance
of F1/S5/S6 from a tool build.

### One-launch alignment evidence (not S5)

This mode reuses the locally owned no-input harness, fixture and setup gates.
The script is fixed to `load` → `still 3` → `align 244272 -3487068` → `end`
and its SHA-256 must match the engine identity. It takes neither
`--scenario-only` nor `--runs`, keeps measured steps empty, and cannot produce
a matched repeat or any F1/S6 or visual/performance acceptance.

Complete the three pre-launch checks from the architecture brief: the
receipted install's graphics configuration, the historical calibration
evidence, and the production planner prediction. From the exact reviewed
checkout, `python3 -B tests/bench_scenario/check.py` checks the four-line engine
script and prints the planner's route/table under the stated centred-anchor
hypothesis; preserve that report. A disagreement blocks the launch. This
fixture never starts the game and does not establish a Deck result.

Use the same exact-reviewed build and successful package/fixture, power,
display and rootless preflight as above:

```sh
CHECKOUT/tools/deck/ard deck-check --align-evidence-only --engine CHECKOUT --sha FULL_SHA \
    --fixture APPROVED_SAVE --store VERIFIED_PACK --out NEW_PREFLIGHT_OUTPUT --preflight-only
```

For the authorized diagnostic only, omit `--preflight-only` and use a
different new private output. This mode alone uses the OS account's canonical
`~/Games/Arcanum-dev/state/heavy.lock`, with owned, non-symlink components. A
custom `ARD_STATE`, `HOME` or `--lock` cannot move its reservation. Under that
same pinned heavy lock, a non-preflight call reserves the full build SHA after argument and
preflight validation and after creating its new output, but before any
launch preparation. The marker is retained in the private ard state alongside
the lock, even on an interrupted or failed attempt. Preflight never consumes
it. A further attempt at the same SHA is refused even with a different output
directory. Do not remove the marker to retry.

Output is stdout and `alignment-report.json`, with scope separate from S5.
Use the mode-specific exit codes:

- **4 / align_reached:** exact reference, stopped scrolling and verified end.
- **5 / align_stopped:** a known native alignment failure in the active
  alignment phase, received before the stop request with zero counted input;
  `align_wrong_step` requires the complete payload. A stop after alignment,
  even an engine-detected camera drift, is not an alignment observation.
  Keep the primary engine reason; no measurements.
- **6 / invalid:** missing or untrusted receipt, another stop reason, counted
  input, bad identity/geometry, copy or cleanup failure, or another gate.
  A late scan cannot prove a diagnostic outcome. Stop without retry.
- **7 / preflight_only:** no game or container started; not an observation.
  Syntactically invalid command lines are rejected by argparse as usual.

Keep the exact loaded origin, accepted alignment boundary, engine terminal
record and separately checked cleanup and copied tree. Copy or cleanup
failure invalidates the diagnostic without replacing an earlier engine
blocker. Record the SHA-256 of alignment-report.json. Preserve private
evidence for sanitized Research ingestion;
do not infer Deck acceptance from the outcomes.

### Read-only retained-copy receipt (check 10)

Use the same reviewed checkout and verified isolated test install. With
independently observed start/end Unix seconds for the retained attempt and
the original bench ZIP digest from its receipt, run:

```sh
CHECKOUT/tools/deck/ard deck-check --verify-retained-copy --engine CHECKOUT --sha FULL_SHA \
    --fixture APPROVED_SAVE --retained-copy RETAINED_RUN_DIRECTORY \
    --artifact RETAINED_CANDIDATE_ZIP --artifact-sha256 ORIGINAL_ZIP_SHA256 \
    --started OBSERVED_START_EPOCH_S --finished OBSERVED_END_EPOCH_S
```

This mode only reads under the shared lock. It opens no display, starts no
game or container, and writes no receipt file. Output contains sanitized counts,
verdicts and a timestamp-independent digest, not paths or save data. Exit 0
verifies the supplied copy only, not S5. Missing independent archive/attempt
evidence, or a ZIP-only or mismatching installation resource, is a blocker.
Do not use the generated backup's own name or log to set the time bounds.
A pristine copy does not establish this historical receipt. An unchanged copy
can still be valid for a live run with no generated outputs.

The exact four original files and their copied versions must still match.
Generated outputs may only be one bounded backup under the canonical
`modules/<module>/WorldUpdates` root with exactly one sibling update log.
Derive the package inventory from the protected isolated install's registry,
authoring manifests, and exact matching runtime package; match every archive
resource to those bytes. The ZIP overlays no unverifiable WorldUpdates file.
The four backup slot files must match the four independent input hashes.
README and its required log are bound to the exact slot, backup, and attempt interval;
unexplained files, linked/special files, unknown/duplicate operations and
failed/conflicting outcomes are invalid. No observed file count is an allowance.

The scenario records the first observed blocker without replacing it with
a later cleanup or copy failure; those receipts are separate. A terminal
event first read after a driver stop request never proves a user action.
Only an invalid `align_wrong_step` engine exit may include an `align_mismatch`
object: 1-based route step, native direction (0–7), predicted/requested/observed
origin deltas, native branch, effective distance and two axis-limit flags.
A missing native request is null. The diagnostic includes no actor identity
or position, and does not change alignment or make a failed run valid. The driver
only retains it from the validated active phase before requesting a stop. A
fallback terminal scan records status and counters, but omits the diagnostic
because it cannot verify that phase or engine identity.

`--welcome-probe-only` is a distinct, permanently blocked launch path in
this driver. With `--preflight-only` it can inspect the existing Escape
probe ABI using read-only Git and nm, but returns exit 1 and
`launch_allowed: false`. It never uses the display, injects a key or runs a
game. The preexisting standalone MRV-736 tool is not used by either S5 mode.

### Local S5 fixture candidate authoring (not S5)

The previous two physical candidate attempts are exhausted. Keep both
`.s5-fixture-option-a-attempt-1` and `.s5-fixture-option-a-attempt-2`
unchanged. `ard s5-fixture-build` retains its existing read-only
`--preflight-only` path (exit 11, no reservation/game/container); physical
launch is disabled even when preflight passes. This PR does not provide an
alternate fixture build command, a re-arm or a third attempt. A qualifying
route-probe outcome below is evidence for the separate exact reviewed
decision about one final fixture build, not a new authorization or pin.

The native build accepts only `load / still 3 / walk 90228 84144 / still 3 /
save / end`, uses the ordinary tile movement API, and refuses an active goal,
wrong tile, unsafe state or arrival at/after 60 seconds. The Boolean native
preview alone gates one order; the native short return is 1–8 directions,
not a full route. The stop receipt distinguishes preview not found, order
refused, arrival timeout and inactive goal at a wrong tile or offset. No real/synthetic input
or camera override is sent. The save waits for one fixed-size token from
the driver on a private read-only mount. The driver sends it atomically only
after the pre-save source/copy inventory and exact WorldUpdates derivatives
pass verification. The game then rechecks its state and checks the new slot
does not exist before calling the native save path. A synchronous or queued
autosave request is refused and latched as an invalid fixture attempt before
it can write; this does not change player settings or either S5 mode.

After cleanup the driver requires the original save, backup and package
members to remain unchanged, exactly four newly generated native slot files,
and the exact existing WorldUpdates log prefix plus only one in-interval
native `save-published` record for this source and destination slot. This
normal save side effect is not permitted in either S5 verifier. The unchanged
isolated install is also checked with a local before/after content digest.
Unverified cleanup, new input, malformed/partial saves and extra files block
candidate promotion. Rollback or publication to a player's save does not exist.

`fixture-build-report.json` and stdout: 8/`fixture_built` for a verified private
`candidate/` with four files and a new `SHA256SUMS`; 9/`fixture_stopped` for a
verified pre-save stop; 10/`invalid`; 11/`preflight_only`. The candidate is
explicitly unapproved. Keep all private outputs on the device, with only
sanitized receipt information in Research. An independent reload, camera/render
comparisons and any permanent fixture pin are separately reviewed gates.


### Local S5 route probe (one observation, no save, not S5)

Diagnostic stop reasons name the first blocked ready term (for example
`route_probe_dialog` or `route_probe_follow_camera`) rather than combining
them as an unsafe stop. A locally started dialog emits one `dialog_started`
record: numeric script number, PC tile, NPC tile and elapsed milliseconds
since scenario start. Dialogue text, object handles and script paths are
never included in that record. A `teardown` record precedes cleanup; it
does not by itself prove a clean exit.

The corrected native ARC_BENCH probe runs only the fixed `load / still 3 /
probe / end` plan in the owned fixture copy. It records four read-only
ordinary previews in the declared order: `90228 84144`, `90228 84141`,
`90227 84145`, `90228 84145`. Blocking, occupancy and bounded native trace
(reason, full/pre-clamp count where available, expanded grid and elapsed
time) are evidence only. The native movement trace describes the last
actual `path_make` invocation for this actor, not a replan count; it may be
`not_run` when no invocation occurred. The first true native preview
authorizes exactly one ordinary Move goal to its original final tile. The normal animation graph
owns short-segment replanning; the probe does not replay, reissue or add
waypoints. If all previews return false, no order is issued. If the one order
is accepted, the probe observes for at most 60 seconds and proves arrival
only at the target tile with zero offsets, no active goal and all original
ownership, gameplay-HD and safety checks still valid. A false native Move
return is a verified refusal only after a fresh safe, stationary observation
of the live actor and world; otherwise the attempt is invalid. The observation never
saves, allows autosave, injects input, compares timings or enters S5.

After independent exact-head review, green Deck CI and an exact merged-SHA
bench package, preflight using the verified seed fixture, test installation,
HD store from the successful last HD-playing receipt, normal AC/display
configuration and canonical heavy lock:

```sh
CHECKOUT/tools/deck/ard s5-route-probe --engine CHECKOUT --sha FULL_MERGED_BUILD_SHA \
  --fixture APPROVED_ORIGINAL_S5_FIXTURE --store VERIFIED_PACK \
  --out NEW_PRIVATE_PREFLIGHT_DIR --preflight-only
```

Compare `identity.pack_store_metadata_sha256` with that reviewed past HD
receipt. Preflight opens no game/container and consumes no attempt.
Only after clearing the physical gate, omit `--preflight-only` and use a
different new private output directory. The independently keyed
`.s5-route-probe-attempt-1` reservation is created atomically under the
canonical heavy lock, across all SHAs and output directories, after
validating both historical fixture reservations. It is never reset,
including for a refused order, failed setup or incomplete attempt. No
arbitrary target, alternate path, second run, candidate output or input option
is provided; `--runs`, `--scenario-only` and the other mode switches are
not part of this command.

Stdout and `route-probe-report.json`: 12/`route_probe_arrived` for exact
safe arrival, 13/`route_probe_stopped` for verified no-preview/refused/
wrong-arrival/timeout, 14/`invalid` for incomplete/unsafe execution, and
15/`preflight_only`. The receipt requires the exact verified private
copy-tree, install, store and owned cleanup; the first blocker is preserved
and later cleanup and provenance failures remain separate. Reports and raw
materials stay on the Deck. Neither a verified preview nor probe arrival is
an S5, F1 or S6 acceptance result, or a new fixture pin.

### Route probe: crash evidence (not a launch authorization)

The spent route-probe marker is unchanged. This diagnostic instrumentation
does not authorize a retry, a fixture build, or a measured S5. Do not edit or
remove the marker. It still takes a separate verdict to admit another,
reviewed instrumented run.

The private engine log retains a flushed pre-teardown breadcrumb if the game
leaves its main loop; it is not a terminal record and cannot prove arrival,
a safe exit, or final input counters. The first 64 tile changes after the
one Move can emit a flushed progress row: tile, offsets, elapsed time,
subsequent path-search count, last trace and cumulative HD counters in this
order: requested, shown, incomplete, rejected, output, texture, pack, memory.
No progress record is a movement order. Logs written by the path search (at
most the active and rotated file) use a dedicated writable directory in the
private attempt; the game install and HD store bindings are unchanged.

The Linux bench route replaces default fatal-signal handling only for this
validated bench scenario. SIGSEGV, SIGBUS, SIGILL and SIGFPE emit one raw
signal/address/IP/SP/FP line, then preserve the native signal exit. The
alternate stack is installed for the route's main thread. This is a safe
single-frame observation, not an unwinder or a conclusive call stack. Raw
addresses and path logs stay local and are not in the JSON receipt. The
driver classifies a naturally observed attach status of 128 plus a signal
as `native_crash` (exit 16, never acceptance), independently of any failure
to discard the copy. A matching raw signal line strengthens identification;
without it the status remains an attach observation. The report includes host
start-request/order-seen/exit-seen wall times and, when available, Podman's
container start/finish times. A discard failure includes errno and a relative
path when available. Only the verified, isolated attempt copy is eligible for
discard; no originals, retained historical copy or device settings are touched.
