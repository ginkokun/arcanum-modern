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
