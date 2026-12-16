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

## One-command Deck check (MRV-796)

```sh
tools/deck/ard deck-check --engine CHECKOUT --sha FULL_SHA --fixture APPROVED_SAVE \
    --references PRIVATE_REFERENCES --store VERIFIED_PACK --out NEW_PRIVATE_DIR
```

It loads the benchmark save in a container (no network, test install layered
read-only), runs `deck_check_actions.json` twice and prints the engine SHA, display
mode, live zoom and the world reason counts of each action. `CHECKOUT` must be
clean and hold a `bench-package.sh` build. `--preflight-only` starts no game.
`Classic` counts HD requests that were presented as Classic; the engine logs no
world line for plain Classic mode. Pack lookups and sampled draws are not in this
log and are reported as N/A. The menu positions assume a 3440x1440 output.
The output directory holds game-derived data: keep it local. A failed run is not
retried. The check makes no performance or acceptance claim.

For a single diagnostic pass add `--runs 1`. Run `--preflight-only` first;
the bench binary must expose unique `tig_ping_timestamp`, `tick_start` and
`SDL_EventLoggingVerbosity` symbols. Both X focus checks and SDL's single
shown, focused window must agree with the test. After 2 seconds of welcome,
require two distinct, advancing TIG readings in the last 500 ms, on the
verified SDL clock. Send **one** Escape or stop. No manual input or retry.
The menu deadline remains 25 seconds. The command, Escape, invite clearance
and visual menu confirmation must all be inside that monotonic-raw deadline;
post-deadline key or observer data cannot qualify.

Each run's `welcome` records X and SDL window IDs, command status, send and
return times (CLOCK_MONOTONIC_RAW ns), matching SDL key timestamps (ns since
`tick_start`) and first observed invite clearance (raw ns). The observer reads
TIG's existing pre-pump timestamp (truncated SDL ms), not the event queue.
The receipt gives the last pre-send ping, count and first distinct reading
strictly after command return, last reading, maximum sampled jump (ms) and
end freshness (<500 ms). These are samples, not an iteration count.

- `received_dismissed`: SDL logged a matching non-repeat Escape after send,
  the invite cleared and the rendered menu matched before timeout. Only
  this outcome allows the diagnostic to proceed.
- `received_not_dismissed`: the invite stayed up until timeout despite a
  matching key and two distinct TIG values strictly after the event.
  This does not identify a handler or directly observe dispatch.
- `no_confirmed_receipt`: no key lines in the suffix, invite still up at
  timeout, two distinct TIG values strictly after command return. Neither
  a silent log nor a moving loop proves a specific transport failure.
- `loop_not_alive`: insufficient advances after that boundary or stale
  final TIG stamp at timeout with fresh observer samples. Optional last
  main-thread state and syscall number (no arguments) are clues, not cause.
- `inconclusive`: inconsistent telemetry, missing observations, unexpected
  keys, focus transitions, or no verified event before dismissal.
  `not_shown` blocks a diagnostic; a normal replay can skip an absent
  welcome. `not_observed` means no menu verdict.

The check enables `SDL_EVENT_LOGGING=1` inside the container only. Keep the
log, detailed observer stream and game data private. For pinned SDL 3.4.8/X11,
a log offset alone cannot reject buffered input. Verify the SDL timestamps
and the entire sampled interval; no keyboard attribution is implied.

The one-run diagnostic has a separate pre-action gate. After loading, it gives
the game up to three seconds for a fresh no-menu sample at zoom 2.0 with a
1720×720 logical surface and a new graphics generation, distinct from the one
observed before leaving the menu. It requires positive cumulative deltas for
`world_requested` and `world_shown` in complete per-present log entries after
`[Beginning Game]`, and zero `world_memory` in that generation. Summary lines,
menu counts and the post-quit aggregate do not qualify. `world_entry` records
the gate outcome, observed zoom and counts. Stop without camera input or timed
actions if the gate fails. The normal two-run replay has no such HD gate.

Constraints, all checked before anything is written:

- `--out` is new, its parent exists, no symlink leads to it, it is not on SD/MMC
  storage, and it overlaps no input, the lock, the tool's checkout or a protected
  path. An existing report is never overwritten.
- `ard` pins `--lock` and `--install` and adds `ARD_GAME`, `ARD_BACKUPS` and
  `ARD_PROTECTED` as `--protected`. Inputs and the lock overlap none of them; the
  install overlaps no other input. No mounted path holds `:` or `,`.
- The install has the receipt written by `ard test-install`, naming a protected
  source. The fixture's `SHA256SUMS` is the approved one and lists exactly the
  regular files under `modules/`; links are refused.
- Only the container this run created is stopped or removed, by full ID after its
  random label is verified, and its removal is verified.

Every Podman call uses `--remote=false`, without `CONTAINER_HOST`,
`CONTAINER_CONNECTION` or `CONTAINER_SSHKEY`. The game window must be exactly
3440x1440 before each capture and input; capture runs in its own process. Every
engine sample from the first action to the last must carry one zoom that matches
the window and logical size. In each world count, `requested` must equal the sum
of the outcomes.

A run is invalid if any of this fails, a world window is empty, the game does not
quit with status 0, cleanup cannot be verified, the install changes or anything
else fails. `report.json` then lists the cause under `blocker` or `problems` and
keeps the steps that were seen. Its `outcome` and the exit status are:

| `outcome` | Meaning | Exit |
| --- | --- | --- |
| `matched_repeat` | two valid runs that agree; only this sets `success` | 0 |
| `invalid` | see above | 1 |
| `valid_observation_mismatch` | two valid runs that differ | 3 |
| `incomplete_one_run` | one valid run (`--runs 1`), nothing replayed | 4 |
| `preflight_only` | checks passed, nothing observed | 0 |

`observation_valid` is true for the three outcomes with a valid device observation.

## Welcome-only X11 diagnostic (S5)

This checkpoint has no device launcher or input sender. The preflight
requires the existing `deck-check` arguments, adds
`--welcome-probe-only --preflight-only`, and inspects the exact checkout
and the bench executable's ten eight-byte probe symbols. A symbol pass
means only that the ABI is present, not that the binary is an authorized
device artifact. It returns exit 1 and JSON `launch_allowed: false`
whether symbols are present or not. Without preflight, the same mode stops
before touching the display, starting a game, or creating a container.
There is nothing to stop or clean up; this is not a normal game quit.
The existing S5 replay path is unchanged.

`python3 -B tests/test_deck_ingress.py` tests the observer ABI and receipt
classifier with synthetic rows, without a display or Podman. The private
Xvfb fixture in `tests/bench_x11` exercises real SDL on windows it creates
itself and is tested separately by Deck CI. It is not KDE/Xwayland or game
evidence. The classifier distinguishes addressed input not observed at
ingress, observed ingress without confirmed SDL enqueue, enqueue without
dismissal, and verified dismissal. An independent post-event heartbeat
does not by itself prove a particular queued event reached the UI handler.
Ambiguous windows, stale evidence, lost focus or an unverified owned target
cannot qualify.

Before any actual welcome-only run, a separate reviewed path must prove
the window and display belong to the isolated test process independently
of XID, active-window and focus metadata. It must not depend on global
input or on changing session permissions. After the one Escape pair,
stop at the welcome boundary and clean up only the owned container;
do not navigate to the save picker or call the replay driver's quit
sequence. Full S5 still needs a separately approved way through save
loading, world checks and both unchanged replays. No S5/F1/S6 acceptance
follows from this checkpoint.
