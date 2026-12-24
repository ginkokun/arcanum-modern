# CTest inventory

From the repository root on Linux, use CMake 3.20+, C/C++ compilers, Python 3,
Bash and Node. Listing the inventory does not configure or install the game.

```sh
cmake -S tests -B build/ctest
python3 tests/check_ctest_registry.py build/ctest
ctest --test-dir build/ctest --output-on-failure --no-tests=error -R '^tests/test_ctest_registry[.]py$'
cmake --build build/ctest
ctest --test-dir build/ctest -N
```

Deck CI runs the first three commands. The checker compares top-level
`tests/test_*` files with enabled entries in CTest's JSON listing. Exit 0 means
the inventory matches, 1 means missing/stale entries or an empty source set,
2 means CTest could not be queried. For a new file, register its exact
repository-relative path in [CMakeLists.txt](CMakeLists.txt). The regression
test adds an unregistered file in a temporary project and requires exit 1.

Run `ctest --test-dir build/ctest --output-on-failure` for the whole suite, or
append `-L '^standalone$'` for scripts without prebuilt inputs. Registration is
not a passing result. Missing prerequisites fail the corresponding tests.
Use an ordinary source checkout including repository-owned fixtures, not a
player installation. The existing per-platform CI jobs remain independent.

| Label | Inputs (override paths at configure time with `-DNAME=/absolute/path`) |
| --- | --- |
| engine | `ENGINE_DIR` (build/linux-x64): check-gamepad, check-save-directory, check-name-input, check-classic-ref, check-ui-icon-cache (pinned SDL3), check-hd-files and renaissance-launcher-ui; `HD_MEDIA_HELPER` (target/release/hd-media-helper) |
| hd | `HD_DIR` (build/hd, ARC_HD_SLICE=ON): check-classic-ref, check-hd-source, check-hd-manifest, check-hd-provenance, check-hd-group, check-ui-icon-cache (ASan/UBSan in `sanitize.sh`); `PLAN_DIR` (build/source-plan): WorldED arc-hd target including arc-hd.py and arc-hd-export.py. The synthetic visual-panel check builds its probes. |
| bench | `BENCH_DIR` (build/bench, ARC_BENCH=ON): check-classic-ref, check-bench-trace and first_party/tig/check-bench-x11 |
| hd-bench | `HD_BENCH_DIR` (build/linux-x64-bench, both options ON): first_party/tig/check-hd-group |
| worlded | `WORLDED_DIR` (build/worlded): WorldED with GUI and BUILD_TESTING enabled. Use its build directory containing the CLI and Qt test executables and arc-hd.py (HD case on Unix). |
| package | `LINUX_ZIP` (dist/ArcanumModern-linux-x64.zip) with `LAUNCHER_TESTS` (build/launcher/launcher-tests-linux) and matching `LINUX_SOURCES_ZIP` (dist/ArcanumModern-dependency-sources-linux-x64.zip); `WINDOWS_ZIP` (dist/ArcanumModern-windows-x64.zip): portable package without game data, not the installer |
| rust | Local Cargo and the locked workspace; optional real installation and download inputs unset |

`ctest --test-dir build/ctest -V -R '^linux_launcher_archive$'` runs both Rust
archive checks against the existing trusted Linux ZIP, not a local launcher.
Missing inputs, skipped checks and stale runners missing either test fail.
The ordinary `rust` label still runs without an archive. The legacy updater integration instead requires `UPDATE_DIST` (defaults to `dist`) with the release-validation archives and index, the pinned old revisions, and Go and Cargo.

Use the [Deck CI](../.github/workflows/deck-ci.yml) build recipes with separate
output directories for the three engine configurations. The Windows installer
test (`test-windows-setup.ps1`) is intentionally release-runner-only, never an
installation step in this suite.

## Zoom step attribution (MRV-928)

In an `ARC_BENCH` build, `ARC_BENCH=1 ARC_BENCH_ZOOM=1` prints one line per
logical world resize to stderr: `ARC_BENCH_ZOOM {json}`. Without the second
variable nothing is printed and the frame trace is the same as before.

- `end`: `presented` (the redrawn world was shown), `superseded` by the next
  resize, `failed` (the size was refused) or `unfinished` at exit. A failed
  present, or a Classic frame that the next presents retry in HD (deferred
  mount, incomplete, rejected, output, texture), does not end a step; a missing
  pack and a full HD memory budget do. Only `presented` steps are for attribution. After 4096 steps one `suppressed`
  line ends the output.
- `wheels`: accepted wheel events of that frame; 0 means another cause, such
  as the output size or a gamepad. `zoom_milli` is the zoom they asked for, times 1000.
- `*_ns` positions use the clock of the frame trace. `window_ns`, `modules_ns`
  and `redraw_ns` do not overlap. `pack_ns` (close and mount) and `load_ns`
  (source checks and group loads) are inside them: do not add them.
- `presents` counts the successful presents since the resize, `classic_presents` those
  that showed Classic; `hd` and `reason` are the last publication.
- `mounts`, `mount_failures`, `art_flushes`, `target_builds`, `source_checks`,
  `group_loads` and `decoded_bytes` count the work since the resize.

`tests/hd_slice/zoom.py` pins the counts with a synthetic pack. It does not
measure a device, and its times are not evidence for one.

## In-engine S5 scenario (MRV-839)

In an isolated **Linux ARC_BENCH + ARC_HD_SLICE** build, the driver can set
`ARC_BENCH_SCENARIO` to an LF-terminated ASCII file (maximum 2048 bytes and
16 commands). The entire file is read and hashed before the engine or window
starts. Example:

```text
load
still 4
pan -100 0
still 4
pan 0 0
end
```

The first and last commands are `load` and `end`; at least one still is
required. Each still lasts 1–30 seconds (60 seconds total); pan coordinates
are signed offsets from the first gameplay sample, confined to ±200 pixels
per axis. Pan uses the existing arrow scroll function with unchanged rates
and camera bounds, and refuses overshoot or a step left unfinished after
five seconds. The overall engine budget is 120 seconds; the supervising
driver must also enforce its external process deadline for blocking engine
operations. The mode requires only the internal launcher flag, the
receipted isolated test installation, `modern-ui/tutorial/dismissed-v1`,
an independent save copy at `/private/modules`, and the ordinary bench
fixture configuration: native UI, borderless mode, no intro/logos or map
generation, and no follow-camera. The mode does not write those settings.
No exclusive display mode is applied; transient autosaves and mouse-edge
scrolling are disabled during the diagnostic.

Lines prefixed `ARC_SCENARIO ` are JSON. Identity reports the build and
scenario hashes, SDL X11 mode, and own window in pixels. Boundaries report
index, command, generation, origin, zoom, logical size, scrolling flag, and
the cumulative S1 counters; compute each delta within its generation and
do not combine menu counts with gameplay. `scenario_exit` requires `end`
and successful ordinary teardown; it is not a player's quit. Any read
keyboard or mouse-button event invalidates the run without recording the
input payload. Leave `ARC_BENCH_X11_ESCAPE` unset and SDL event logging
off (`SDL_EVENT_LOGGING` unset or 0); the scenario refuses to start otherwise.
Other interactive events (wheel, gamepad actions, text,
touch, or close) also invalidate it. Absence of an exit record is not a pass.

```sh
python3 -B tests/bench_scenario/check.py
python3 -B tests/bench_scenario/check.py /absolute/path/to/bench/arcanum-ce
```

The second command enters only malformed/missing-fixture refusal paths.
The first exercises the actual parser and normal-menu load seam with
test doubles. Neither command starts the game or proves physical S5
replays, HD performance, KDE input, save acceptance or player quit.

## S5 passive Escape probe (MRV-837)

On Linux with SDL X11 development headers, Xvfb and xauth:

```sh
cmake -S source -B build/bench -DARC_BENCH=ON
cmake --build build/bench --target check-bench-x11
probe=build/bench/first_party/tig/check-bench-x11
"$probe"
timeout 20s xvfb-run -a -s '-screen 0 640x480x24 -nolisten tcp' "$probe" --private-xvfb
```

The first command running the probe tests filtering and dummy-video exclusion
without a display. Only run the second in private Xvfb. It creates its own
SDL window and child, rejects a mismatched fixture target, sends an Escape
pair to each separately, counts one SDL KEY_DOWN and exercises the extracted
welcome key branch and next menu tick. JSON and exit 0 mean success;
a failed assertion exits 1, bad arguments 2. This does not test the real
driver, the whole UI, a Deck, or save loading.

Only `ARC_BENCH_X11_ESCAPE=1` in a Linux X11 bench process arms the SDL
X11 hook. Leave unset to disable. The observer ABI is ten unsigned 64-bit
symbols prefixed `bench_x11_`: `window` (nonzero only while armed),
`escape_code`, `count`, `other_count`, `last_ns` (SDL ticks),
`last_window`, `last_code`, `last_state`, `last_sent` (X send_event),
`last_serial`. A different XID on that SDL connection contributes only an
aggregate Escape count. No other keys are recorded. Require a matching
window and code, both counts initially zero, and stable snapshots; reject
ambiguity or multiple hits. A hit means ingress before SDL filtering, not
enqueue or UI dispatch. Match the SDL window, KEY_DOWN, subsequent menu
heartbeat and actual invite state separately; a missing log alone proves
nothing. Do not install a second SDL X11 hook.

## HD sanitizers

On Linux with GCC, Python 3 development headers and the [Deck CI](../.github/workflows/deck-ci.yml) HD
dependencies, run `bash tests/hd_slice/sanitize.sh` from the checkout root.
It builds separate HD probes, planner and native reader in `build/hd-sanitize`,
then runs the synthetic `hd` label under AddressSanitizer and UndefinedBehaviorSanitizer.
An instrumented Python launcher keeps the builder isolated (`-I`) while using
malloc instead of pymalloc so that leak checks see individual allocations.
A build error, empty selection, failed test or sanitizer report fails the command.
The ordinary build and packaging are not reused. This is not a Deck run.

## CI coverage

At `3e22e4b`, 63 of 145 top-level test files had no workflow invocation.
Deck CI runs 50 of those via the additive `deck-extra` label. It also runs
the offline community-service handler under that label, both native
world-update checks and the synthetic visual-panel probe (in the HD build).
Use `ctest --test-dir build/ctest -N -L '^deck-extra$'` to list the selection;
drop `-N` and add `--output-on-failure --no-tests=error` to run it.
The existing platform, packaging and engine checks remain separate.

These 14 files under `tests/` are **not connected by this change**. All remain
registered and runnable; no failure is marked as a pass. S3 owns the three
zoom/startup checks in its own Deck CI step.

| File | Reason |
| --- | --- |
| `test_aid_descriptions.py` | Compares the real bilingual AID catalogue in `resources/aid/descriptions.json`, not a synthetic fixture. |
| `test_binding_drag.py` | The SDL key-event stub lacks `mod` and `SDL_KMOD_SHIFT`. |
| `test_creation_controls.py` | The extracted character editor lacks `modern_charedit_editable` and the top-bar include. |
| `test_critical_ui.py` | The extracted party rows need `bottom_bar_rect` and `party_row_height` stubs. |
| `test_display_config.py` | S3 pairs display sizing with its start-up zoom regression. |
| `test_hud_transitions.py` | S3 updates the incomplete tick harness (missing `modern_map_route_tick`) for first-frame activation. |
| `test_maintained_spells.py` | The fixture's `MagicTechRunInfo` has no `parent_obj`. |
| `test_menu_feedback.py` | The extracted button handler calls the unstubbed `modern_pad_menu_pulse`. |
| `test_play_qol.py` | The fixture omits `map_label_target`, required by the extracted code. |
| `test_quickslot_hints.py` | The extracted hints now call `tr` without a translation stub. |
| `test_tutorial_content.py` | Builds the real tutorial pack from sector and script inputs under `resources/tutorial`, not synthetic data. |
| `test_uap_startup.py` | Reads the absent source file `source/src/ui/modern_uap_startup.c`. |
| `test_world_zoom.py` | S3 keeps six-display startup zoom; S7 exercises synthetic 1280×720 round trips and wheel zoom in both builds. |
| `test_written_books.py` | The extracted book UI needs the missing `text_line_height` helper. |

## Changed-line formatting

Install clang-format-14 (or set `CLANG_FORMAT` to its executable). From the repository
root, check committed changes with:

```sh
python3 tools/check-changed-format.py "$(git merge-base origin/deck/workflow HEAD)"
python3 tests/test_changed_format.py
```

The checker compares `BASE [HEAD]` commit blobs, never edits the checkout and uses
the head's `source/.clang-format` across C, C++, Objective-C, headers and `.inc` files.
It prints JSON with a checked-line count and 1-based line numbers per file.
Exit 0 means clean, 1 means format the reported lines, 2 means the check failed.
Deck CI uses the PR merge base, the push's previous SHA, or the first parent on
manual dispatch. Deletions and untouched context do not need reformatting.

For upstream syncs preserve merge history (no squash). In a full checkout, use
the same fixed public source as CI, never a URL or revision from the PR:

```sh
git fetch --no-tags --no-recurse-submodules https://github.com/adraenor/arcanum-modern.git \
  +refs/heads/main:refs/i4/upstream-main &&
python3 tools/check-changed-format.py "$(git merge-base origin/deck/workflow HEAD)" \
  --upstream refs/i4/upstream-main
```

Check JSON `mode`, `upstream_base` (U, the unique common ancestor of HEAD and
fetched main) and `exempt_lines`. Reviewers match U to the intended sync SHA.
In `sync` mode only same-path upstream lines aligned at the same head positions
are exempt. New resolutions, later edits, copies and moves still count; ambiguous
duplicate alignments and crossed lines may conservatively require formatting.
The move guard matches ordered occurrences within intervals bounded by
unambiguous common anchors in BASE, HEAD and U. Repeated lines cannot borrow
a match from across an anchor. Where a same-path alignment is ambiguous, keep
the BASE additions in the check.
Multiple best ancestors are an error (exit 2). With no common history, or U
already in BASE, the check is `ordinary`. If fetch fails, omit `--upstream` as
CI does: all changed lines are checked even if a stale ref exists.


## Replacement media preflight (MRV-830)

Run the synthetic native Linux checks with the normal engine build:

```sh
cmake --build build/linux-x64 --target check-replacement-media check-replacement-stills check-replacement-movie
python3 -B tests/replacement_media/check.py build/linux-x64/check-replacement-media
python3 -B tests/replacement_media/stills_check.py build/linux-x64/check-replacement-stills
python3 -B tests/replacement_media/check_movie.py build/linux-x64/check-replacement-movie
```

The movie cases use generated Bink inputs and dummy audio/video, not game files.
The selected replacement has a two-second monotonic preflight budget for its
path lookup, one open, structure and first decode. Its first video frame is
uploaded before the visual transition, without rewind or reopen. A timed-out
file operation can occupy the one worker slot until it returns, so while it
drains another request uses the original immediately (`preflight_busy`). This
is neither a filename blacklist nor a wait on the abandoned operation.

The test holds a real pipe read across the deadline, starts the original while
the worker is still blocked, verifies repeated calls do not spawn more work,
then releases it and plays the same replacement. A separate case delays the
calling thread and holds cleanup of its expired ready result. Measurements are
subject to OS scheduling, and do not bound GPU calls or stock-file reads.
