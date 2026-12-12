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

### ART Editor bridge (build tree only)

For one witnessed, locally owned static item (one stored rotation, one frame,
only palette 0), the ART Editor backend accepts a 2× RGBA8 PNG. Untagged input
is treated as sRGB. It sends tightly packed straight RGBA8 rows on stdin to
the existing builder's `editor` recipe. The same bytes must be supplied for
verification. Export builds a version only; it never activates it. No UI yet.

With `WORLDED_BUILD_GUI=ON`, build `art-editor-check` on Linux or macOS.
Run `ctest -R '^art_editor_hd$' --output-on-failure` in the build directory.
On Linux set `ARC_HD_MANIFEST_PROBE` to an absolute path to the engine's
`check-hd-manifest` to pass the editor-produced pack to the v1 reader too.
