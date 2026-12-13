# MRV-741 · One upper HUD background

[ADR-002](https://github.com/ginkokun/arcanum-renaissance-research/blob/f065b72f0e7ae0c943a6f8904b7d6e21af12825a/research/architecture/ADR-002-visual-presentation.md)
PoC only. Stock is the original Renaissance panel, not a reconstruction.
The Linux HD build reuses bounded local reads and PNG decoding, **not** world
pack selection. The stock game build contains no skin loader. No saves, options
files, controls, gameplay, character state, F9 link or pack v1 fields change.

## Agent check (no game or display)

Use the regular Linux engine build dependencies, Ninja, Git, Python 3 and
libpng development headers. CMake needs the normal dependency cache or network
for the initial configure. From a clean checkout:

```sh
cmake -G Ninja -S source -B build/panel -DARC_HD_SLICE=ON -DCMAKE_BUILD_TYPE=Release
tools/check-visual-panel --fixture synthetic --cases all --json
cmake --build build/panel --target arcanum-ce
```

The check builds both native probes, writes diagnostics to stderr and emits
one JSON record on stdout. Exit 0 = synthetic pass; 1 = comparison failed;
2 = invalid setup or unavailable. Use `--build-dir DIR` for another build.
Report fields include checkout HEAD/dirty flag, binary and input digests,
per-case preparation reason, observed layer, pixel/action hashes and upper
bounds (not measured process RSS or driver overhead). The probe renders
the production top bar into SDL software with synthetic game data; it
extracts the actual hit and mouse/F9 dispatch branches, not a whole game
loop. It checks nonzero changes only in two protected-margin gutters,
stock alpha cutout, button order, enabled/disabled, edges, overlap, HUD off,
repeat, deliberate trace perturbations and fallbacks. Reset and failed flip
inject the publication reason; failed draw and scratch exhaustion inject
backend faults. Neither this nor Deck CI proves physical acceptance.

## Opt in / roll back

Append `--write-theme "$PWD/build/panel/themes"` to the check to generate
a synthetic brass directory (refuses overwrite). For an **approved isolated**
local run, pass these environment values through the normal launcher:

```sh
export ARC_PANEL_ROOT="$PWD/build/panel/themes" ARC_PANEL_THEME=brass
```

Select once per UI initialization; no live jobs, polling, file reload or
queued requests. Restart with `ARC_PANEL_THEME=stock`, with
`ARC_PANEL_BYPASS=1` (presence wins), or unset all three variables. Remove
the optional directory after exit. The original texture stays alive; a
failed draw or observed held/reset publication retires the alternative
for that UI lifetime. TIG retains its reset/reinitialization policy.
“Prepared” is not a successful flip.

The root must be separate from the HD pack. One lower-case ID directory
(`[a-z][a-z0-9-]{0,31}`, except `stock`) holds only the required inputs:
`theme.json` (≤4096 bytes, exactly version 1, same id, slot
`hud.top.background`, lowercase SHA-256 of `background.png`), and a
1370×92 non-interlaced RGBA8 PNG (≤1 MiB, sRGB, only IHDR/sRGB/IDAT+/IEND).
No links or ambiguous spelling. Only RGB at x=[432,523) or [887,986),
y=[10,82) is substituted. One 504,160-byte payload; encoded bytes and
decoder scratch capped at 1 MiB each and released before texture upload.

Do not expand until independent review, a real isolated Deck comparison
(including hotkeys, live graphics, combat/dialogue, normalized game and
save/reload state, reset/recovery and rollback), and owner readability
approval. No performance, gameplay equivalence or physical claim here.
