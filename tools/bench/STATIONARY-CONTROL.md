# S5 stationary diagnostic boundary

The stationary game command remains blocked; this is not S5. The separate
asset-free fixture validates isolation without a game, saves, input or replay.

- Build identity must be the final actual M12 merge of the exact reviewed head onto the merged M11 cleanup #119, including #93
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
  permits valid WorldUpdates generated backups/logs for other runs. Only
  after the strict comparison finds a change may the standalone classifier
  distinguish a verified backup from an unverified change. Only numbers,
  fixed identifiers and outcomes leave the device.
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
- The provider uses the reviewed bounded private log reader, ownership-checked stop,
  durable canonical ledger, tracked bundle provenance, exact approved scope,
  and strict pre/post manifests. The argv pins owned upper/work directories,
  read-only rootfs and bounded tmpfs. The tracked no-game verification must
  demonstrate this topology on the actual device before admission. Generic
  `:O` alone does not establish copy isolation.

Tests: from repo tools/bench, run
python3 -B -m unittest -v test_s5_stationary test_s5_stationary_wire test_s5_stationary_boundary

## M12 local admission and one attempt

Report the full read-only M4/M7 survey to the architect before the
single attempt. The tracked launch command runs only from the exact clean
merged M12 checkout on the Deck. It takes no scope, path, SHA, approval, timing, or force switch:

```sh
python3 -B tools/bench/s5_stationary_cli.py --launch
```

Without a complete, verified local provider it prints a numeric refusal. The
read-only `--show-plan` is separate and is not an approval or a test result.

The independent operator writes a **private** mode-0400, single-link JSON
`.s5-stationary-m12-approval.json` in the canonical state directory next to
`heavy.lock`, only after personally checking every fact. Do not copy it to Git
or chat. This uses the existing same-UID local operator trust boundary: the
receipt is not a signature, and cannot prove review independence to another
party. Do not generate it from the launch command or from user-supplied flags.

Required exact JSON keys:

| Fields | Evidence recorded privately |
| --- | --- |
| `m12`, `reviewed_head`, `tree` | Full Git SHA, full independently approved PR head, exact reviewed tree. The first parent must be exact merged M11 cleanup #119 (`ff836de0b817cddb3260fcd64b94faaf12b8ac41`); the approved head and its reviewed tree must match the second parent and merge tree. The #119-to-M12 changes are confined to tools/bench. |
| `checks`, `review`, `review_model` | Object with exactly `linux`, `hd-sanitizers`, `changed-format` keys, each a positive verified CI run ID. Review is the independent receipt identifier (ASCII alphanumeric, hyphen or underscore). Model is `Astra 6.3 High` or permitted fallback `Astra 6.2 High`. |
| `no_game` | Verified tracked fixture on the Deck with exact `sha` = M12, `positive`, `negative`, `cleanup` all true, and nonnegative numeric `tmp_entries`. Confirm both flushed stdout records, exact SHA, exit zero and no retained fixture. |
| `fixture`, `install`, `store`, `live`, `protected` | Canonical device-only absolute paths. `protected` must include the approved live save directory and protected original installation source. |
| `prior_elapsed_ms`, `seed_map`, `tile`, `origin`, `refresh` | Approved private spent-run elapsed value or null only if unavailable (existing 60-second phase limit); exact approved seed map, two integer coordinates each, and approved refresh for 3440×1440. |
| `image_id`, `compiler`, `cache_sha256`, `binary_sha256`, `zip_sha256` | SDK image ID including `sha256:`, CMake C compiler ID and version (e.g. `GNU 11.4.0`), and SHA-256 of CMakeCache.txt, the exact executable, and exact bench ZIP. |
| `local_dependencies`, `default_cache_absent` | For M12 this must be the empty object and `true`. No local overrides or default dependency cache. Any nonempty `FETCHCONTENT_SOURCE_DIR_*` value for the four pinned dependencies in the CMake cache refuses admission. |
| `store_sha256`, `pack_manifest_sha256` | Existing Deck store metadata fingerprint and the SHA-256 of the approved active HD manifest. |

Exact build: from a fresh clean M12 checkout on the Deck, use the unmodified
`tools/deck/bench-package.sh` in the approved pinned Deck SDK, not a kept CI
artifact. Verify the default dependency cache is absent inside the SDK and no
dependency source override is set. Use only the approved Rust/Cargo/std 1.85.1
build toolchain, mounted read-only from its separate pinned location, with
build-local `CARGO_HOME`; record the exact SDK command and image ID, compiler
and build flags, toolchain versions and pinned archive hashes, configure
encoder on Deck and exact-head CI (same encoder family), and `verify_zip`
success and binary/ZIP hashes in private evidence. The driver validates CMake
Bench and HD both ON, fixed configuration, no dependency source overrides,
packaged inventory and executable, and exact SDK image. Missing private
evidence, wrong encoder or missing exact-head CI is not admission. The
operator still verifies these gates before writing the private receipt.

Under the existing exclusive lock the command verifies receipt and true
checkout, approved inputs, path separation, local AC/display/idle state,
stages the exact copy, and proves same-owner kernel mount isolation on the
fully initialized (not running) owned container. Only then it reserves via
the exclusive durable marker `.s5-stationary-m8.once` shared by M8, M9, M10, M11 and M12.
An existing entry of any kind forbids M12 before staging and reservation.
M9 or M10 admission and private evidence are not reused.
M12 creates the shared marker once, with its own exact SHA and plan hash; the
unchanged M8, M9 and M10 providers also refuse an existing marker. It does not modify
any existing marker. After reservation it checks the exact new marker again
before attach, and performs only checks:
no restaging, rebuilding or replacement. The same full ID/label, PID and
start time, mounts, effective ZIP/plan bind identities, binary and ZIP
hashes, prior inputs and settings must still match. Any post-reservation
failure consumes the attempt without permitting a retry, even if the game
never started. Before staging and again after the owned transport checks
immediately before attach, the provider checks the already verified local
X11 session with read-only `/usr/bin/xrandr --query --current`. The current
X screen and its sole active output must be 3440×1440, with exactly one
current mode at the approved refresh as displayed to 0.01 Hz. The native
SDL receipt still checks the full approved value. An absent, changed or
ambiguous display is a hard refusal, not a settings change. A refusal with uncertain ownership retains private scratch;
never repair permissions or delete such a directory by hand based on absence
alone. Only after confirmed owned-container removal does strict copy comparison
run. An unchanged copy follows the existing removal path. A changed copy is
quarantined unless the tracked standalone classifier verifies the exact
WorldUpdates backup using the approved original, pinned install/package, and
that attempt’s recorded time window. A verified backup is not equality:
`copy_same` is false and `copy_outcome` names the classification. Preserve
the local mode-0600 manifest (paths, sizes, SHA-256) under the separately
created private state directory `.s5-stationary-m12-private` before using the
existing removal path. A classifier, local evidence write or recheck failure
does not permit removal. Only counts, a normalized digest and its comparison
with M4 may leave the device; comparison is not a gate. Source/live-save
checks still apply independently.

A stop for active goal requires the typed diagnostic and records
`goal_type`, `fidget` and `stop_elapsed_ms`; a missing record is a protocol
failure. The load seed remains strict: no counted goal. During the hold
only, the bounded stationary scan permits a goal if every counted run is
unambiguously fidget at both root and current stack step. No animation is
disabled. A mixed, unreadable or non-fidget goal still stops, and offsets,
position, camera, world, and ready checks are unchanged. Teardown reports
`fidget_onsets` and `first_fidget_elapsed_ms` from observed safe frames (two
new qualifying slots are two onsets; the same observed run does not count
again). A missing or malformed summary cannot certify a completed hold.
The numeric result and first stop remain separate from process evidence: `attach_attempted` says
the attach subprocess was attempted; `launch` is true only after verified
running, false when no attach was attempted, or null when attach was attempted
but the same owned running process could not be confirmed.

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
attempt or prove a real game launch is available. The game command stays blocked without the independent local M12 admission and all live checks.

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

### Private cleanup failure and retained-case inspection

A live removal failure still gives result 9. The provider attempts one
mode-0600 `cleanup-failure.json` in the existing private attempt state, beside
the copy manifest if present. It records only the exception class, errno,
case-relative path, entry kind, whether the owner matches, and the work count.
Unavailable facts are null. A failed record write does not trigger a retry or
replace the original failure. The ordinary driver report contains no path.

On the Deck only, name one actual quarantined case explicitly (the previously
recorded M4 or M7 generation and its `positive` case):
`python3 -B tools/bench/s5_stationary_cleanup_diagnostics.py GENERATION/positive`.
The command uses the fixed Deck test root and existing strict survey without
repairing mode bits, reading file contents, or deleting anything. It reports the
first refusal. Counts are only a bounded observed prefix on refusal and exclude
children of any mode-000 work directory. Its stdout is private; report only
numeric counts, fixed kinds, owner match and verdict outside the device. This
command is not a removal entry or evidence of game/route acceptance.

### Classify names immediately under a retained game-upper

This separate diagnostics checkout does not rebind the stationary launch.
Use one explicitly recorded M4, M7, or retained M8 case and the exact approved
overlay lower install from that run's private admission. Independently confirm
its device and inode locally; do not substitute the protected player install
or a different copy. Supply its canonical, no-symlink path and identity:

```sh
python3 -B tools/bench/s5_stationary_cleanup_diagnostics.py GENERATION/positive \
  --classify-game-upper --approved-install-root APPROVED_LOWER_INSTALL \
  --install-identity DEV:INO
```

The classifier opens only directories, lists `game-upper` once without
descent, and reads no-follow metadata for each immediate entry. For a rejected
name only, it also checks the identical immediate name under the pinned lower
install (a symlink there counts as present; its target is not followed).
The JSON contains counts, fixed classes, and a set of individual ASCII
punctuation characters from the fixed rejected class. A name can contribute to
multiple character classes. It contains no names, name fragments, hashes,
individual sizes, or numeric owners. No cleanup or launch is performed.

### Full read-only survey with the narrow approved copy-up rule

For the explicitly recorded M4 and M7 cases, use the same pinned lower
install as before and the approved protected source root from that run:

```sh
python3 -B tools/bench/s5_stationary_cleanup_diagnostics.py GENERATION/positive \
  --survey-approved-spaces --approved-install-root APPROVED_LOWER_INSTALL \
  --install-identity DEV:INO --protected-source-root APPROVED_PROTECTED_SOURCE
```

The full survey shares the live cleanup rule. Only a space-containing ASCII
name of a regular file below `game-upper` can be admitted, and only if a
regular file exists at the identical case-sensitive relative path under
the no-follow lower install descriptor. No game files are opened: only the
existing install receipt is read. An invalid receipt or install identity
leaves the strict name rule in place. The report carries the observed counts,
admitted count, work directory state, and fixed metadata for the next refusal,
if any; no leaf names are printed. It leaves hidden mode-zero work untouched
and never attempts removal. A passing result does not authorize removal of
a kept copy.

### Classify only the first refused file and its immediate parent

Use this read-only diagnostic only for the two explicitly recorded M4 and M7
positive cases, one case per invocation. Use the same approved lower install
receipt and identity as the full survey. Take both UTC Unix-nanosecond bounds
from the verified original container start/stop record for that exact case,
not from the time of this inspection or from file times:

```sh
python3 -B tools/bench/s5_stationary_cleanup_diagnostics.py GENERATION/positive \
  --classify-first-refused-file --approved-install-root APPROVED_LOWER_INSTALL \
  --install-identity DEV:INO --protected-source-root APPROVED_PROTECTED_SOURCE \
  --container-start-ns VERIFIED_START_NS --container-stop-ns VERIFIED_STOP_NS
```

The existing ordered survey must still refuse an owned, same-device regular
file under `game-upper` with `EINVAL`. The classifier does not skip an earlier
refusal of a different kind. It adds metadata for that one file and counts
only the entries of its immediate parent, without recursion. Install matching
requires exact spelling and never follows symlinks. The first install bit
means an exact-relative directory entry exists (possibly a link); the second
means an identical regular filename exists in the immediate `proto` directory
of another revision of the same installed package. The time comparison is
inclusive and the size buckets are zero, 1–1,024, 1,025–16,384, 16,385–65,536,
and greater than 65,536 bytes.

Apart from the existing lower-install receipt, only directory and no-follow
stat operations are used. The output is limited to fixed fields, numeric
counts, booleans and size buckets; failures give only a fixed status and errno.
It never opens the file, changes permissions, removes or launches anything,
or decides which names a future cleanup may accept. Keep both cases
quarantined.

### Survey the approved fixture's Current scratch directory

For §10.1, use only the two explicitly recorded M4 and M7 positive cases, one
at a time. Take the approved fixture root and lower-install details from the
verified private admission for that exact run:

```sh
python3 -B tools/bench/s5_stationary_cleanup_diagnostics.py GENERATION/positive \
  --survey-approved-current --approved-fixture-root APPROVED_ORIGINAL_FIXTURE \
  --approved-install-root APPROVED_LOWER_INSTALL --install-identity DEV:INO \
  --protected-source-root APPROVED_PROTECTED_SOURCE
```

This mode requires the existing lower-install receipt and the digest-pinned
original `SHA256SUMS`. It reads only those receipts, not any fixture member,
and takes the module from the authenticated manifest. Normal §7.1 matching
still applies independently. The new exception applies only to a regular
file directly inside the case-exact
`game-upper/modules/<approved module>/Save/Current/` directory, with a leaf
in the existing ASCII space-name class. It does not admit any directory
with a space or any deeper file with a space. Existing no-follow, device,
owner, mode, depth and entry limits are unchanged.

The report adds the number of admitted direct Current files with spaces,
never a module, path or file name. A hidden work subtree still leaves
counts incomplete. This mode is read-only and never authorizes removal.
Only the reserved M12 provider may use the same direct-file exception for
its own fresh run, after verifying the pinned fixture manifest, exact
install receipt and live container removal receipt. Leave M4 and M7
quarantined pending a separate historical removal verdict.

The reserved M12 control also permits exactly one same-owner, same-device
OverlayFS whiteout of the approved shape directly inside the pinned
`game-work/work` directory. A missing entry is ordinary empty-work cleanup;
any other nonempty shape refuses. The whiteout is never opened or chmodded.

Before launch, the provider sets only the fresh copied `modules` directory and its
descendant directories to `0700` using owned, same-device, no-follow descriptors.
It does not change file modes or the approved source. The existing manifest
compares directory names and file paths, sizes and digests, not directory modes;
a separate metadata check verifies the intended mode difference and unchanged
file modes. Cleanup plans all required permission changes before the first unlink.

### Historical M4/M7 cleanup (§11.2)

The historical driver is separate from the M10 stationary attempt. Its CLI
defaults to a read-only preflight. The original #118 executed the §11.2
driver on the M10 first parent. The reviewed continuation uses the #118
first parent and the original witness, never a new game attempt:

```sh
python3 -B tools/bench/s5_stationary_history.py   --m4-case M4_POSITIVE --m7-case M7_POSITIVE --witness PRIVATE_WITNESS   --sha REVIEWED_MERGE --reviewed-tree REVIEWED_TREE
```

Name both original positives exactly, in M4 then M7 roles. Do not copy
runtime payloads or export private evidence. Prepare the input files locally
under the canonical state boundary from the verified original admissions,
historical manifests and a read-only query of each known original journal
window. Never infer a container identity from its spelling. The driver
expects these private JSON objects (no extra keys):

- Witness, same-owner mode 0400: `m10` and `cases` with M4 then M7.
  Each case contains `attempt`, `case`, `generation_identity`,
  `case_identity`, `visible_entries`, `visible_depth`, `space_entries`,
  `current_space_files`; and `private_manifest`,
  `private_manifest_identity`, `private_manifest_sha256`,
  `lifecycle_receipt`, `lifecycle_receipt_identity`,
  `lifecycle_receipt_sha256`. Identities are `[device, inode]` from no-follow
  metadata. Paths are absolute and canonical. Witness only the exact current
  M10 survey; use the original manifest as-is.
- Lifecycle receipt, same-owner mode 0400: `version` (1), `attempt`,
  `case`, `source_merge`, `container_id`, `label_token`, `container_name`,
  `image`, `events_ns`, `query_begin_epoch`, `query_end_epoch`,
  `fixture_root`, `install_root`, `install_identity`, `protected_roots`.
  Collect the ordered create/init/start/attach/died/cleanup/remove timestamps
  (UTC Unix nanoseconds) from that one exact same-image, same-name, same-ID,
  same-owner-label journal group; query bounds are UTC Unix seconds. Take the
  roots and install pin from the corresponding original local admission.
  No individual identity or label is passed as a CLI assertion or exported.

The driver checks the live local journal, container and label absence,
canonical heavy lock, rootless Podman and no SDK image container. The M7
original provider wrote its mode-0600 manifest in the canonical mode-0700
state subdirectory only after verifying the backup and stable copy state.
The receipt's saved time window is checked independently. The unique backup
epoch from the pinned original private manifest must fall within start–died
in whole seconds. The exact case, upper and kernel work inodes must satisfy
the approved statx birth-time ordering, with upper-to-create at most 30 s
and no fallback. Every visible entry, including the mode-zero work inode but not its
unreadable descendants, has mtime no later than died + 1 s. The approved survey is 635 visible entries, depth 8, three admitted space names (two direct
Current, one exact lower match). The manifest comparison checks exact retained modules
paths, kinds and sizes against the original sealed receipt; game payloads
are not reopened or hashed. These are all preconditions, not substitutes for
one another.

In the combined M11 driver, mutation requires both explicit
`--continue-m4` and `--execute` after confirming the read-only result and
exact merge. `--execute` alone is rejected before resolving paths or taking
the lock; the old #118 mutation mode is not exposed. The continuation
repeats all preconditions for both cases under the same lock before any
mutation and exclusively creates one durable mode-0600 private report.
Before each case it rechecks the full journal group, inodes and survey,
container absence and preserved receipts. The anchored cleanup compares
its own initial visible-entry metadata snapshot to the verified snapshot
before any permission repair or unlink; a new name or changed entry
fails closed. It compares all previously visible entries again after
repair (substituting only the verified healed work inode), and rechecks
each file or link immediately before its descriptor-relative unlink.
These checks do not make stat and unlink one atomic operation. M7 begins only after M4 and its
empty generation have been removed cleanly. The unchanged M10 cleanup is
the only writer to the copy and may adjust only the verified owned
`game-work/work` permissions. The report records fixed status, visible and
per-rule space counts, work count and errno/scope; it never includes paths,
container IDs or tokens. The existing report forbids another attempt.
A refusal or partial result stops immediately. The M10 game binding,
provider and one-shot launch reservation are unchanged.

### Continue the exact stopped #118 cleanup (§11.4)

Use the same historical entry, exact original paths and v1 witness, with
`--continue-m4`. Start in preflight mode; add `--execute` only after review,
CI and the physical preflight succeed. The exact combined reviewed merge
must have #118 as first parent. The original #118 driver and cleanup blobs
are pinned separately and the original report is opened no-follow from the
locked canonical state, mode 0600, same owner/device and one link.

Continuation accepts the byte-exact two-line #118 stop with M4 only,
EINVAL, the recorded work scope and null work count. Scope alone is not
proof. The #118 code completed both preflights before exclusively creating
its report; the pinned M4 work inode's ctime must be strictly after the old
report's statx birth time and strictly before its final write time. M4 has
its original generation/case identity, birth-time interval and upper gap,
exact owned mode-0700 work and the single verified whiteout. M7 must still
have mode-0000 work. These six checks are emitted as accepted substitute
evidence, not as historical fields the original driver did not save.

The original report, manifests, witness and lifecycle receipts are retained
unchanged. A distinct private continuation report is exclusively created
only after prevalidating both cases. The full current anchored snapshot,
including M4's admitted work whiteout, must agree before cleanup. M4 pins
its already repaired work inode and does not chmod. M7 follows only a
clean M4 and records its own work inode before/after the one repair, and
whether that repair succeeded. An error stops without a retry. There is
no effect on the game launch or the shared game reservation.

### Finish only the witnessed residual M4 and defer M7 (§§11.6–11.7)

On the exact reviewed M12 merge, run the historical entry with the two
original paths and witness, and select `--resume-leftovers`. The default
with this flag is still read-only; it checks both identities and the M4
remainder but does not inspect M7's full contents. Only this residual lane
accepts `--execute` in M12. The earlier `--continue-m4` lane is read-only.

The adapter requires the untouched exact #118 and M11 stopped records and
the original manifest, case and generation identities. M4 must contain
exactly the old manifest's modules plus their root and the original staged
scenario. Both copy directories permitted for repair must still be mode
0500, with same-mode proof from pinned original fixture directories and
the approved ctime limit. The only other entry is the bounded original
scenario. When present, its exact historical reservation ledger binds the
plan hash; an invalid ledger is not treated as absent. An absent ledger
uses only the explicitly approved case-birth to container-create time test.

Both case identities and receipts are pinned before the one-shot private
residual report is exclusively created. M4 is fully verified and cleaned
with the exact owned permission plan. Only after clean M4 does M7 receive
its original §11.2 journal and complete survey checks, its independent
scenario proof and exact plan of two approved copied directories plus the
pinned zero-mode work directory. The sole additional staged entry is the
direct `engine.private.log`: owned regular same-device mode 0600, one link,
at most 64 MiB, case birth ≤ log birth ≤ verified container create and
mtime ≤ verified container death plus one second. Its birth is checked by
no-follow metadata descriptor only; no payload is opened. Its private plan
records only class and size before changes; stdout reports neither. The
anchored cleanup rechecks the log metadata at unlink. An unapproved entry
or failed proof blocks M7 before any of its permission changes or unlinks.
M4 must not contain a log; its disappearance is recorded as “reason not
recorded”. No game reservation, source fixture, historical receipt or older
report is changed; refusals stop.
