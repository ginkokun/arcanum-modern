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

For a single diagnostic pass add `--runs 1`. If the welcome dialog appears,
the check sends Escape **once** after 2 seconds, only when both the active
window and raw X input focus match the game and pinned SDL telemetry is usable.
The 25-second menu deadline is unchanged. Each run's `welcome` receipt records
X IDs, the send and return boundaries (Linux CLOCK_MONOTONIC_RAW nanoseconds),
command success, SDL focus ID,
matching SDL timestamps when present, and whether the invite flag cleared.

- `received_dismissed`: SDL queued a non-repeat Escape for the focused window
  after the send and the invite cleared. Only a visually confirmed menu
  permits navigation.
- `received_not_dismissed`: that event was logged but the invite remained
  at timeout and fresh SDL activity after the send command returned was logged.
  This does not identify which handler consumed the key.
- `no_confirmed_receipt`: invite remained and a same-window SDL event was
  logged with a timestamp after the send command returned, without a matching
  Escape. A graphics row alone has no such timestamp. This is not proof of
  a transport fault.
- `inconclusive`: e.g. focus mismatch, a partial log, ambiguous window,
  unavailable evidence, or no fresh SDL activity while the dialog remains.
  If SDL focus, clock or logging is unverified before the send, no Escape is sent.
  `not_shown` skips dismissal; `not_observed` means no menu verdict.

The check enables `SDL_EVENT_LOGGING=1` in the container only. Keep the
event stream and game data private. For pinned SDL 3.4.8/X11 the observer
requires unique `SDL_EventLoggingVerbosity` and `tick_start` symbols from the
bench build to verify logging and align SDL ticks with the send boundary.
A log offset alone cannot reject buffered input.
No attribution to a specific keyboard or guarantee of UI handling is implied.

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
