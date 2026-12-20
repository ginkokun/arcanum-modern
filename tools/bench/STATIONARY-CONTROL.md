# S5 stationary diagnostic boundary

The stationary game command remains blocked; this is not S5. The separate
asset-free fixture validates isolation without a game, saves, input or replay.

- Build identity must be the final actual M3 merge descended from M2 and #92, including #93
  1aa0eb12ee3fff633dab828b7ce6b41288c3d11d ancestry, with tree byte-identical to
  the reviewed-and-green head. Commit these helpers into that tree before its
  final review/merge, because the existing engine driver's driver_receipt()
  accepts only tracked bytes from the checked-out engine identity.
- Existing lock: deck_check.canonical_run_lock() and one exclusive flock, held
  across preflight, reserve, process cleanup and post manifests. Reservation is
  a distinct O_EXCL|O_NOFOLLOW marker in that already-open canonical state,
  bound to the exact merge and plan hash; fsync file and directory. No reads,
  resets or reuse of the historical attempt ledgers. Stage copy and verify all
  inputs before reserve; consume the attempt before native launch.
- Only native grammar is load, one/two still phases, end. Numeric prior duration
  rounds up to the nearest second; unknown uses two 30 s phases (the existing
  60 s cap). Timing validation is from load throughout native teardown; the
  outer deadline stays deck_check.BUDGET. The native 120 s total deadline stays
  unchanged. A measured first frame slightly after the planned 60 s is
  valid (for example 60,016 ms), not permission for a longer requested hold. No historical log is read by this
  driver. Driver cannot lengthen a phase or increase the total budget.
- Strict path/size/hash comparisons, before and after, for the verified
  stationary seed, private copy and approved live-save roots. Never reuse
  deck_copy_tree.verify() as the stationary equality check: it intentionally
  permits valid WorldUpdates generated backups/logs for other runs. Device-local
  path/size differences can be retained as permitted. Only numbers, fixed
  identifiers and outcomes leave device.
- Bind runner opts to established deck_check.container_options(); only add the
  distinct stationary mode and positive approved seed map. At actual wiring,
  insist on exact build/package rehash immediately before launch, identical
  settings/pack/store/power/display, verified idle and path/isolation guards.
- Verify native source latches focus loss (even if restored within drain) and
  checks final actual owned focus before teardown. Stop at first false
  term, including dialog, focus, autosave, drift or timeout. Unknown native
  stop codes fail closed numerically. A fatal signal and failed cleanup
  are separate facts. On an unexpected or unsafe transition ask only
  ownership-scoped abort; never ask for normal quit through key injection.
- Actual backend still required: reviewed, bounded line streaming, native
  timeout/fatal parser, ownership-checked stop only, durable canonical-ledger
  integration, bundle provenance including tool receipt, approved exact
  fixture/report targets and live-save roots, full pre-/post-manifests and
  verified copy cleanup. The stationary-only argv pins :O upper/work below
  the owned run, read-only rootfs and bounded tmpfs. Real Deck support and
  write topology have not yet been validated. No future approval or gates are inferred here.
  PoC has no backend that can open a game. Validate write isolation under the
  chosen Podman overlay storage as a prerequisite; the old :O alone does not
  prove copied game writes stay in the owned host run directory.

Tests: from repo tools/bench, run
python3 -B -m unittest -v test_s5_stationary test_s5_stationary_wire test_s5_stationary_boundary

## Source integration and hard stop

The lifecycle now has a transport-independent owned backend, a bounded private
byte-stream decoder, and an existing OwnedContainer adapter. All are exercised
with authored fakes, not by opening a game or invoking Podman. The staging
command can report the numeric plan and hash, but --launch deliberately returns
blocked. Enabling it requires connecting an independently validated local
provider to the existing runner, not removing that block.

In particular, after separate authorization and before any game or attempt
consumption, use one disposable, authored no-game rootless overlay fixture on
the actual Deck to prove that Podman can positively report the exact owned
game-upper and game-work, image root is read-only, extra mounts are absent,
base read-only content remains unchanged, and the sole writable save bind is the
owned copy. If the local Podman inspect contract omits those semantics, a future
provider must verify them through a supported connection before attach; no
generic :O or old route fallback. Also pin the local source seed/live-save root
manifests, current-signed scope and exact merged binary and CI receipt, and
validate the owned cleanup path before enabling. No code here signs off any
physical result or consumes the one-time launch.

No pathfinding log is available or expected in this no-order control:
the read-only root intentionally has no writable `/private/route-diagnostics`
mount. The ordinary route probe and its diagnostics keep their existing mounts.
The authored launcher tests inspect exact declared tmpfs options; this is not
proof of effective runtime mounts.

Tests from `tools/bench` (authored fixtures, no Podman or game):

```sh
python3 -B -m unittest -v test_s5_stationary test_s5_stationary_wire \
  test_s5_stationary_boundary test_s5_stationary_backend test_s5_stationary_podman \
  test_s5_stationary_mountinfo test_s5_stationary_mount_fixture \
  test_s5_mount_fixture_cleanup test_s5_mount_fixture_history
```

Deck Linux CI also runs the isolation and fixture mocks through its existing
bench verification entry point.

## Declared and effective tmpfs evidence

An asset-free rootless Podman 6.0.2 fixture on Deck showed no `/tmp` row in
`Mounts`. Its `HostConfig.Tmpfs["/tmp"]` declaration reported the five required
options `rw,noexec,nosuid,nodev,size=16m` and the defaults `rprivate,tmpcopyup`.
The driver requires that single HostConfig destination and all five options,
and permits either of those two additional options only there, without
duplicates. If a separate `Mounts` row reports `/tmp`, it must be a unique
tmpfs row with exactly the five required options.

The effective kernel mount in the fixture was `tmpfs` rooted at `/`, with
`rw,nosuid,nodev,noexec,relatime` mount options, no propagation tag, and
`rw,size=16384k,uid=1000,gid=1000,inode64,huge=advise` superblock options.
The kernel check admits only that closed option set (the four required VFS
flags are mandatory), and verifies exactly 16 MiB independent of size unit
spelling. Acceptance requires both the declaration and effective checks.

These were prerequisite observations, not a successful no-game fixture run
of a reviewed M2 driver. Such a fixture must also record the number of
entries in `/tmp` at command start as an observation, without a new launch
criterion based on that count. From the clean M3 checkout after independent
review and green checks, the tracked no-game verification entry point is:

```sh
python3 -B tools/bench/s5_stationary_mount_fixture.py \
  --scratch-parent <owned-Deck-test-directory> --sha <M3> --reviewed-tree <tree>
```

The scratch parent must be the pinned, owned Deck test directory on the
expected external ext4 mount. Other directories and SD/MMC storage are refused
before staging. It uses only freshly authored data and a fixed harmless command.
Success requires
a verified overlay, an upper-only write with the synthetic lower unchanged, and
refusal of the wrong-upper case before attach. It does not reserve a game
attempt or prove a real game launch is available. The tracked game provider is
still unwired and `--launch` remains blocked.

## Fixture evidence and cleanup

The M2 Deck fixture stopped in backing cleanup: the kernel had left an owned
`game-work/work` directory with mode `000` in each synthetic case. M2 did not
produce a complete fixture receipt. M3 flushes the two scenario outcomes and
the `/tmp` entry count before backing removal, then reports cleanup separately.
Only passing scenarios together with completed cleanup give exit status zero.

After exact owned-container removal is confirmed, the cleanup may restore
owner read, write and search only for that one non-symlink directory, on the
same device and under verified directory handles. Other mode-zero entries,
ownership or device mismatches, and uncertain container removal fail closed.
It records the direct work entry count after opening the restored directory;
a cleanup error records numeric errno and the affected relative path. The
cleanup does not use a user namespace or affect an installation or saves.

For the two explicitly approved M2 fixture leftovers only, the cleanup entry
point is separate and requires the bounded local event history:

```sh
python3 -B tools/bench/s5_mount_fixture_history.py \
  --positive <exact-positive-case> --negative <exact-negative-case> \
  --event-end-epoch <exclusive-local-event-window-end> \
  --sha <M3> --reviewed-tree <tree>
```

This checks the two authored case layouts, chronology, full IDs and labels,
removal records, current absence and exact tracked driver on the approved
external test disk before using the same scoped cleanup. It does not create
a container, start a scenario, or replace a fresh M3 fixture run.
