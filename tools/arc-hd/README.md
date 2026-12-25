# arc-hd: offline source planning
Build with `cmake -S tools/worlded -B build/source-plan && cmake --build build/source-plan --target arc-hd`.
No game, GUI, network or new library is needed. The tool reads explicit family members in place through
WorldEd; it never extracts files, writes to an install, creates images or changes game settings.

`arc-hd scan ROOT MODULE FAMILY ART [ART...]` prints **unverified** metadata only.
`arc-hd plan ROOT MODULE FAMILY ART SHA256@ORIGIN [ART SHA256@ORIGIN...]` requires an independent observation
of each canonical path: exact uncompressed byte hash and winning archive or loose file (install-relative,
case-preserving). Ambiguous sibling names or redirected components refuse the family.
Do not use the scanner's own output as its witness. A missing witness, disagreement or malformed member
rejects the entire family with no output. No automatic alternate-source lookup. The cross-machine
identity is the canonical path plus the bytes' SHA-256, not an absolute filename.
Both commands return one JSON object. The stored frame table applies to every listed palette slot;
no mirrored directions, interpolated frames, palette colours or pixels are emitted. This is a local
plan, not a v1 pack manifest. Limit: 64 selected members, 32768 stored frames and 64 Mi indexed samples
per invocation. `tests/hd_slice/source_scan.py` creates all of its own assets; its TIG probe runs
only inside the generated fixture. Never use that test mount harness on a player's installation.

## Offline 2× pilot (Linux/macOS build tree, Python 3.10+)
`python3 build/source-plan/arc-hd.py build STORE ROOT MODULE nearest SPEC --owned-local`
requires local-use rights and a new private STORE outside ROOT. SPEC: `[["strip",[["art/a.art","<sha256>@art/a.art"]]]]`.
Use independent target witnesses, one group per complete action or static strip left-to-right. `corners` uses compatible
equal-height, matched-palette neighbours; `chart` is synthetic only. One worker, 8 groups, 4096 images, 16 MiB each, 64 MiB total.
Build resumes groups and prints VERSION. Substitute verify or activate to check exact bytes and current winners.
Activate swaps STORE/active [current, previous?] without editing settings. Use rollback with the prior recipe/spec.
For private transfer, copy VERSION/ and VERSION.json (receipt) to a store with empty .arc-hd-store marker, not active;
verify on target. `python3 build/source-plan/arc-hd.py uninstall STORE VERSION` removes only that managed version.
Removing the current version returns to Classic. Keep all data outside git and release packages.

### Working-file export of one ART (build tree)

For model comparison and later pack recipes, export every stored rotation, frame and palette
of one locally owned ART as working files. The output is not a pack and never enters Git or a release.

```sh
python3 build/source-plan/arc-hd-export.py export OUT ROOT MODULE art/PATH.art [SHA256@ORIGIN] --owned-local
python3 build/source-plan/arc-hd-export.py clean OUT
```

OUT must not exist and must be outside ROOT. The ART is read in place through the same scanner and
reader as `build`; with a witness the export is `runtime_verified`. OUT receives `index/rD/NNNN.png`
(8-bit grey, raw palette indices), `rgba/pP/rD/NNNN.png` (straight RGBA8, index 0 transparent) and
`export.json`: the scanner's sizes, anchors, offsets, FPS, action frame and palette slots, `frame_ms`,
the source hash, and the SHA-256 of every image. RGBA images = rotations × frames × palettes; index
images = rotations × frames. Per-rotation folders keep frame order for sequence models.
`export.json` lists every file before the first image is written and is replaced atomically
(`.export.json.pending`, then rename), so an interrupted export keeps a usable receipt and stays cleanable.
`clean` first validates the whole folder: a regular, non-link marker and receipt owned by the user, a file
list equal to the one derived from the receipt's frame table, and no linked image or folder. Any mismatch
refuses before the first change. It then removes only those images, the pending file, its own folders,
the receipt and the marker; any other entry stays and `clean` exits nonzero. Synthetic check:
`python3 tests/hd_slice/export.py build/source-plan/arc-hd-export.py build/source-plan/arc-hd`.

### Pack one complete group of prepared 2× images

For bounded catalogue planning without building or activation, see
[prepared shard planning](PREPARED-SHARDS.md).

Use the separate `prepared` recipe when the 2× images already exist. SPEC has the
same witness syntax as above, but must describe **one family**. For each canonical
ART path in SPEC, place only that ART's prepared `rgba` tree below the same path
in FRAMES. For example, rotation 7, frame 1, palette slot 2 of `art/walk.art` is
`FRAMES/art/walk.art/rgba/p2/r7/0001.png`. Rotation, frame and palette numbers
are zero-based; use the actual native palette slots and four-digit frame names.
Use the working-file export/model layout for the `rgba` tree, but leave index
images, reports and other files outside FRAMES. ROOT, FRAMES and STORE must be
separate. No source or prepared working file is modified.

```sh
python3 build/source-plan/arc-hd.py build    "$STORE" "$ROOT" Arcanum prepared "$SPEC" "$FRAMES" --owned-local
python3 build/source-plan/arc-hd.py verify   "$STORE" "$ROOT" Arcanum prepared "$SPEC" "$FRAMES" --owned-local
python3 build/source-plan/arc-hd.py activate "$STORE" "$ROOT" Arcanum prepared "$SPEC" "$FRAMES" --owned-local
```

Every witnessed rotation × frame × palette must exist exactly once. Use single
non-interlaced RGBA8 PNGs, straight alpha, exactly twice each original frame's
width and height. Supply sRGB or untagged sRGB pixels in the simple PNG layout
of the working-file tools: IHDR, optional sRGB, IDAT and IEND only. Export
a copy without metadata if your encoder adds other chunks. The builder
validates the full raster, preserves pixel values, writes the normal
sRGB pack PNG, and copies
the sizes, anchors, offsets and timing from the witnessed ART. Missing,
unexpected, duplicated or invalid input exits nonzero with a diagnostic on
stderr **before** creating a version or changing the active pointer.
Pilot limits remain (4,096 images and 64 MiB total decoded RGBA); this does
not build the catalogue. V1 pack format, loader and `editor` are unchanged.

A successful `build` verifies the version it prints without activating it.
An unchanged, complete group is checked against the current ordered scanlines,
the journal and the exact stored PNG bytes without encoding or writing it again.
An interrupted or corrupt **inactive** group is rebuilt as a whole; the active
and previous versions are never repaired in place. Equivalent input compression
doesn't change the prepared build key; the builder revision remains part of it.

`verify` checks the same inputs and stored bytes without writing.
`activate` rechecks inputs and the stored bytes before switching; `rollback`
takes the same arguments for the previous version. To test with **authored synthetic inputs only**,
run `python3 -B tests/hd_slice/prepared.py build/source-plan/arc-hd.py
build/linux-x64/first_party/tig/check-hd-group`.

#### Smaller store with the same pixels (opt-in)

`prepared-deflate` takes the same arguments and applies the same checks as
`prepared`. It keeps each input's validated DEFLATE stream instead of writing
uncompressed blocks. The result is still an ordinary v1 pack for the unchanged
loader. A stream padded beyond its uncompressed form is refused. Because the
stream is kept byte for byte, `verify` is exact and the output does not depend
on the local zlib version, but re-encoding an input does create a new version.
For this recipe only, `attest` runs the full existing `verify` check under the
same store lock and writes a deterministic, version-scoped verification receipt:

```sh
python3 build/source-plan/arc-hd.py attest "$STORE" "$ROOT" Arcanum prepared-deflate "$SPEC" "$FRAMES" --owned-local
```

Success prints the version as usual, and atomically stages
`STORE/VERSION.verified.json`: canonical sorted-key compact JSON with exactly
`schema: 1`, `check: "h8-verify-1"`, `recipe: "prepared-deflate-1"`, `version`,
`part_id` (SHA-256 of the checked manifest bytes), `manifest_bytes` and `images`
(the count of checked image entries). No timestamp, location or tool commit is
stored in the receipt. Before checking the resolved version, `attest` removes
its old receipt after reserved-name preflight; a failed check leaves no receipt
for that version. The existing version key still includes the builder revision: use the same
builder for `build` and `attest`. Planning must resolve the version first; if
that fails or reserved-name preflight refuses, the store is unchanged. Changed inputs may
resolve a different version and do not invalidate another version's receipt.
`verify` remains read-only. Inactive `build` invalidates its receipt before
writing (including a reuse-only build); `uninstall` removes it with the managed
version. Neither `attest` nor its receipt activates or publishes a part or set.
The focused synthetic test entry point is
`python3 -B tests/hd_slice/prepared.py --attest build/source-plan/arc-hd.py`.

Images are written to `images/u<unit>/`, one folder per ART and palette. The
v1 loader lists an image's folder on every open, so short folders load faster.
The default `prepared` recipe still writes the same PNG bytes. Its version ID,
image names and manifest change with every builder revision, as before, so a
rebuild with a new revision is a new version. Loading trades extra decode time
for less reading and hashing; measure it on the Deck before choosing it.

### Index over several versions (`set.json`)

The game can read many `prepared-deflate` versions as one set. Build each with
SPEC and FRAMES of its own, run `attest` on each, then name the versions and the
starter parts:

```sh
echo '["'$FIRST'", "'$SECOND'"]' > versions.json
echo '{"schema": 1, "starter": []}' > starter.json
python3 tools/arc-hd/make_set.py "$STORE" versions.json starter.json "$DEST"
```

This writes `DEST/<set version>/set.json`, schema 1. The same versions and list
give the same bytes, in any order: sorted keys, no spaces, one line feed.

A version without a valid `VERSION.verified.json` refuses the whole set; no flag
skips this. The receipt must match the version name and the present manifest.
Every image is also read again and compared with its hash, but not decoded: that
is what `attest` did. Do not build into STORE while this runs.

`starter` holds Part IDs, the `part_id` of the receipts, ascending. They mark the
parts an installer needs before it switches to the set. The tool only checks the
list: an ID that is not in the set is refused, and there is no default. While no
starter set is chosen, write the empty list.

`set.receipt.json` beside the set holds counts, the size of the starter parts
(manifests and images) and the SHA-256 of the exact list file, to compare with
an approved list. The same set with another list file is refused, not replaced.

STORE is only read, no part is copied and nothing is activated or published. An
ART path in two parts is refused. To test the form, run
`python3 -B tests/hd_slice/make_set.py`.

`files` and `bytes` of a part describe its folder, `manifest.json` included. An
installer reads them before it downloads anything. The game ignores them.

### Transfer files of a set

```sh
python3 tools/arc-hd/pack_parts.py "$STORE" versions.json "$DEST/$SET/set.json" "$PACKED"
```

PACKED is a new folder outside STORE. It gets one file per part, named by the
Part ID, `set.json` unchanged, and `manifest.json`: the format 1 list of these
files with their sizes and SHA-256. A publishing tool checks the files against
this list and never writes another. The same input gives the same bytes.

A transfer file is, without compression or padding:

| Bytes | Content |
|---|---|
| 8 | `ARCPART1`: the mark, whose last character is the version of the form |
| `manifest_bytes` of the part in `set.json` | `manifest.json` |
| 4 for each image | its size, unsigned, little-endian |
| the rest | the images |

Images follow `resources[]` and in each its `frames[]`. There is no count and no
name outside the manifest. The size of the file is therefore
`8 + 4 * (files - 1) + bytes`. The form may still change until the first
publication, under another version.

The tool checks each receipt and each image again. It refuses a set that
`make_set.py` would not write for exactly these versions, and an image path that
Windows cannot hold (`nul.png`). PACKED appears only when it is complete. Nothing is
signed, uploaded or activated.

### ART Editor bridge (build tree only)

For one witnessed, locally owned static item (one stored rotation, one frame,
only palette 0), the ART Editor backend accepts a 2× RGBA8 PNG. Untagged input
is treated as sRGB. It sends tightly packed straight RGBA8 rows on stdin to
the existing builder's `editor` recipe. The same bytes must be supplied for
verification. Export builds a version only; it never activates it. No UI yet.

For a short animation use the build-tree editor on Linux/macOS (Qt 6.4+,
`python3` 3.10+ on PATH). The command runs without opening a window. Supply
one witnessed ART in the Arcanum module, one stored rotation, only palette 0
and 2–32 frames. Put each frame's 2× straight RGBA8 PNG in FRAMES: `0.png`,
`1.png`, …, `N-1.png` (decimal, no padding, no symlinks). The ART determines N,
order, individual dimensions, signed anchors/offsets, FPS and action frame.
Only these N filenames are read. Limit: 16 MiB decoded RGBA in total.

```sh
cmake -S tools/worlded -B build/source-plan -DWORLDED_BUILD_GUI=ON
cmake --build build/source-plan --target art-editor-check
build/source-plan/art-editor --hd-sequence "$STORE" "$ROOT" art/loop.art \
  "$SHA256@$ORIGIN" "$FRAMES" --owned-local
```

As above, use an independent witness and a private STORE outside ROOT.
Success prints one version hash; inspect `STORE/VERSION/manifest.json`.
A missing or invalid PNG exits nonzero with its frame index on stderr before
staging. Nothing is activated. To test with **synthetic inputs only**, run
`ctest --test-dir build/source-plan -R '^art_editor_hd$' -V`. On Linux set
`ARC_HD_MANIFEST_PROBE` to an absolute path to the engine's `check-hd-manifest`
to check both the static and animated exports with the v1 reader.
