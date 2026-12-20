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

## M4 local admission and one attempt

The tracked launch command runs only from the exact clean merged M4 checkout
on the Deck. It takes no scope, path, SHA, approval, timing, or force switch:

```sh
python3 -B tools/bench/s5_stationary_cli.py --launch
```

Without a complete, verified local provider it prints a numeric refusal. The
read-only `--show-plan` is separate and is not an approval or a test result.

The independent operator writes a **private** mode-0400, single-link JSON
`.s5-stationary-m4-approval.json` in the canonical state directory next to
`heavy.lock`, only after personally checking every fact. Do not copy it to Git
or chat. This uses the existing same-UID local operator trust boundary: the
receipt is not a signature, and cannot prove review independence to another
party. Do not generate it from the launch command or from user-supplied flags.

Required exact JSON keys:

| Fields | Evidence recorded privately |
| --- | --- |
| `m4`, `reviewed_head`, `tree` | Full Git SHA, full independently approved PR head, exact reviewed tree. Head must be the second parent of the two-parent M4 merge. |
| `checks`, `review`, `review_model` | Object with exactly `linux`, `hd-sanitizers`, `changed-format` keys, each a positive verified CI run ID. Review is the independent receipt identifier (ASCII alphanumeric, hyphen or underscore). Model is `Astra 6.3 High` or permitted fallback `Astra 6.2 High`. |
| `no_game` | Verified tracked fixture on the Deck with exact `sha` = M4, `positive`, `negative`, `cleanup` all true, and nonnegative numeric `tmp_entries`. Confirm both flushed stdout records, exact SHA, exit zero and no retained fixture. |
| `fixture`, `install`, `store`, `live`, `protected` | Canonical device-only absolute paths. `protected` must include the approved live save directory and protected original installation source. |
| `prior_elapsed_ms`, `seed_map`, `tile`, `origin`, `refresh` | Approved private spent-run elapsed value or null only if unavailable (existing 60-second phase limit); exact approved seed map, two integer coordinates each, and approved refresh for 3440×1440. |
| `image_id`, `compiler`, `cache_sha256`, `binary_sha256`, `zip_sha256` | SDK image ID including `sha256:`, CMake C compiler ID and version (e.g. `GNU 11.4.0`), and SHA-256 of CMakeCache.txt, the exact executable, and exact bench ZIP. |
| `local_dependencies`, `default_cache_absent` | With unset override and absent default SDK cache, record empty object and true. Otherwise record each used local override as `FPATTERN`, `SDL3`, `SDL3_MIXER`, or `ZLIB` → object with canonical `path` and approved pinned `sha`. Checkout must match pinned tag and be clean. The boolean records the actual observed SDK default-cache state. |
| `store_sha256`, `pack_manifest_sha256` | Existing Deck store metadata fingerprint and the SHA-256 of the approved active HD manifest. |

Exact build: use `tools/deck/bench-package.sh` in the existing Deck SDK, not a
kept CI artifact. Check default dependency-cache absence in the build
container, or verify each used local pin there. Capture the compiler, flags,
and both SHA-256 digests. The driver validates CMake Bench and HD both ON,
fixed configuration, packaged file inventory and executable, and exact
SDK image; the operator remains responsible for confirming the build took
place in that SDK and that CI on the exact head passed.

Under the existing exclusive lock the command verifies receipt and true
checkout, approved inputs, path separation, local AC/display/idle state,
stages the exact copy, and proves same-owner kernel mount isolation on the
fully initialized (not running) owned container. Only then it reserves via
an exclusive durable marker. After reservation it performs only checks:
no restaging, rebuilding or replacement. The same full ID/label, PID and
start time, mounts, effective ZIP/plan bind identities, binary and ZIP
hashes, prior inputs and settings must still match. Any post-reservation
failure consumes the attempt without permitting a retry, even if the game
never started. A refusal with uncertain ownership retains private scratch;
never repair permissions or delete such a directory by hand based on absence
alone. A changed copy also remains local and quarantined.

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
  test_s5_mount_fixture_cleanup test_s5_mount_fixture_history test_s5_stationary_provider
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
criterion based on that count. From the clean M4 checkout after independent
review and green checks, the tracked no-game verification entry point is:

```sh
python3 -B tools/bench/s5_stationary_mount_fixture.py \
  --scratch-parent <owned-Deck-test-directory> --sha <M4> --reviewed-tree <tree>
```

The scratch parent must be the pinned, owned Deck test directory on the
expected external ext4 mount. Other directories and SD/MMC storage are refused
before staging. It uses only freshly authored data and a fixed harmless command.
Success requires
a verified overlay, an upper-only write with the synthetic lower unchanged, and
refusal of the wrong-upper case before attach. It does not reserve a game
attempt or prove a real game launch is available. The game command stays blocked without the independent local M4 admission and all live checks.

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
