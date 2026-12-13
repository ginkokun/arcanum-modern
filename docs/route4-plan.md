# Route4: one-pair plan, not a launcher

**MRV-736 #347 remains blocked for physical execution.** No tracked interface
for the existing private disposable driver was verified. This read-only CLI
checks a proposed handoff; it never creates a layer, runs the engine, mounts,
activates, copies, packages or deploys anything. It cannot grant permission.
Do not pass its output to a shell. Never use `ard deploy-test`, a normal
installation or the packaging path for this experiment. Keep both switches
off for ordinary builds. The [route4 oracle](../tools/bench/route_coverage.md#integrated-probe-route4-cloud-only-not-a-package)
is not a physical validation.

## Pins and build

Use two checkouts: this planner and a separate, clean, detached worktree
of #41 (`dc1f001bc14dad13ca4c3f8ab1a8e4cab89dcdc5`, not a merge or this
PR's head) directly under `ARD_WT`. No dirty or reused build trees. Only
after local authorization and normal [Deck safeguards](deck-workflow.md),
use the approved isolated Linux SDK with that worktree and its git metadata
read-only at matching absolute paths, only the fresh dedicated output below
writable. No install, game, save, backup or protected mounts. If this
boundary or required tools/dependencies are unavailable, stop. The build
and synthetic test need no game. From the #41 checkout:

```sh
set -eu
out=build/linux-x64-route4
cmake -S source -B "$out" -DCMAKE_BUILD_TYPE=RelWithDebInfo \
  -DCMAKE_C_FLAGS=-ftls-model=initial-exec -DSDL_WAYLAND=OFF -DSDL_OPENGL=OFF \
  -DARC_HD_SLICE=ON -DARC_BENCH=ON -DARC_HD_ROUTE=ON -DARC_HD_AMBIENT_POC=ON
cmake --build "$out" --target arcanum-ce check-hd-group --parallel 4
python3 -B tests/hd_slice/ambient_route_test.py "$out/first_party/tig/check-hd-group"
sha256sum "$out"/{CMakeCache.txt,arcanum-ce}
```

Record hashes independently and require `ambient_route_pass` (15 synthetic
SDL readbacks). Approved dependency cache paths may be passed to CMake as
in the existing SDK build. The host checks HEAD, build markers, cache and
digests, **not** a trusted compiler, binary provenance or clean source. The
local agent must verify those, runtime compatibility, storage and locks.

## Private local inputs

The local driver owner supplies a previously checked, separately hash-pinned
`receipt.json` in a fresh 0700 private directory containing an empty 0700
`scratch/`. Neither directory can be in the test root or worktrees. Never
commit or share the receipt. Exact schema (replace angle-bracket fields):

```json
{
  "scope": "MRV-736/346/route4/1:east/one-classic-hd-pair",
  "engine": "dc1f001bc14dad13ca4c3f8ab1a8e4cab89dcdc5",
  "route_sha256": "ae99801be9bb5f4f2047f5ade7b8536999f303e7417383ee59d2b30b839b2286",
  "save_sha256": "5644c3a1afe4f092f05dd1c4036e839162f360f365ecf0fbf7701d375297b768",
  "driver_sha256": "<approved local disposable driver digest>",
  "install_sha256": "<baseline isolated install manifest digest>",
  "cache_sha256": "<cache digest>",
  "binary_sha256": "<arcanum-ce digest>",
  "corners_version": "<verified inactive #346 corners version digest>",
  "worktree": "<absolute clean #41 checkout>",
  "test_root": "<absolute ARD_TEST_ROOT>",
  "reference": "<absolute #317 reference directory>",
  "store": "<absolute original inactive private store>"
}
```

All digests are lowercase SHA-256. Export trusted canonical nonempty
`ARD_GAME`, `ARD_TEST_ROOT`, `ARD_WT`, `ARD_BACKUPS` and colon-separated
`ARD_PROTECTED` independently; no config file is sourced. No symlinks,
storage aliases or nested mounts. Metadata access (including canonical
path checks) must be permitted. The checker reads build files, the private
receipt and the selected version's build journal. It checks marker and
payload presence, not payload contents, driver code, saves or game files.
The local owner must independently check the driver, baselines, original
inactive store, #346 verification and the frozen #331 route. Do not invent
a receipt or fill unknown digests just to pass.

```sh
python3 -IB tools/deck/route4-plan.py "$PRIVATE" "$RECEIPT_SHA256" "$BINARY_SHA256"
```

Exit 1: JSON `blocked`, no steps. Exit 0: deterministic JSON `plan_only`,
**always** `launch_authorized=false` and `isolation_verified=false`.
The private receipt hash binds both steps to the local pins; it is not a
signature. Direct SD/MMC and unknown sources are rejected; verify actual
backing media and all aliases externally. The planner makes no writes and
is replayable. No physical attempt until the driver interface is independently
reviewed, Ilya explicitly approves, and the driver enforces one use.

## Required local driver contract (not implemented here)

1. Recheck all pins, locks and isolation immediately before each step. Fail
   closed on a mismatch. Bind the fixed roles in the plan inside a fresh,
   network-disabled disposable layer, never as host paths. No player game,
   personal save, backup or protected mount. Use read-only isolated test
   inputs, a disposable working save and a verified temporary executable
   matching the digest at `./arcanum-modern` in the layer's install root.
   All writes, including HOME, settings, save and logs, must be disposable
   except fresh private evidence. No arbitrary commands or inherited ARC
   overrides. Use a sanitized runtime environment.
2. Resolve `{output}` to a separate fresh private absolute output per step.
   Set exactly one `graphics.mode=classic` or `graphics.mode=hd` in the layer's
   `modern-ui/settings.ini`. Classic first, no store. For HD only,
   `{temporary_store}` means an independent ephemeral active view of the
   verified #346 **corners** version only. Never activate the original
   store or regenerate assets. If an approved staging mechanism is missing,
   stop. Actor replacement stays off.
3. At the exact frozen `1:east` cue only, compare like-for-like final RGB
   readbacks privately, including the #344 target region, controls and
   occlusion. Require sealed route4 and matching actual TIG upload evidence.
   Count fallback separately. Same-batch detail and tint do not identify
   visible tinted pixels. No full pan, timing or acceptance claim; the
   full-window analyzer is not a one-cue detector.
4. Quit normally, dispose of each layer and verify unchanged install, saves,
   inputs and inactive source store before proceeding or reporting. On any
   failure stop, preserve private evidence and verify rollback. Only
   aggregate findings may be shared.

## Regression

`python3 -IB tests/test_route4_plan.py` mocks Git and mount metadata.
Pass the absolute **clean #41 checkout** as one additional argument to use
the actual compiled ELF/cache and the CLI subprocess against synthetic test
roots only (use an authorized isolated cloud scratch, never real data).
Neither test launches that executable or an actual driver.

## Deck disposable-layer smoke

Run `python3 -IB tests/test_route4_driver_smoke.py PRIVATE_SCRATCH_PARENT`
on the Deck with the local rootless SDK image available. The test passes a
plan from the synthetic planner regression to the driver as JSON on stdin.
The driver accepts only the fixed operation records. It uses a fixed synthetic
payload and mounts only an empty read-only fixture, disposable scratch and
private output. The driver claims the receipt digest once in the marked test
scope before either container starts, including for unsuccessful attempts.
The test checks container cleanup, actual mounts, no external interface or
connectivity and refusal of replay, unknown commands and unknown paths.
This path has no game entry point or real store staging.

Every Podman operation uses the local rootless CLI. The driver accepts
cleanup only after a successful create and inspection of its full container
ID with the per-attempt ownership label. Cleanup rechecks ownership and
removes by that ID. A create failure or ownership mismatch leaves other
containers untouched.
