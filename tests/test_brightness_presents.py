#!/usr/bin/env python3
"""Every engine frame gets the brightness immediately before it is presented."""
from pathlib import Path
import re

source = Path(__file__).resolve().parents[1] / "source"
files = [p for folder in ("src", "first_party/tig/src") for p in sorted((source / folder).rglob("*"))
         if p.suffix in (".c", ".inc", ".h")]

# The two builds of the game view share the call above their `#ifdef`.
FLIP = """
    tig_video_apply_gamma(tig_video_state.renderer);

    BENCH_END(parent);
#ifdef ARC_HD_SLICE
    if (!hd_current(&next) || !BENCH_PRESENT(BENCH_PATH_TIG, SDL_RenderPresent(tig_video_state.renderer))) {
"""
FLIP_CLASSIC = """
#else
    BENCH_PRESENT(BENCH_PATH_TIG, SDL_RenderPresent(tig_video_state.renderer));
#endif
"""
# The HD windows present in one function, which each caller brightens first.
WINDOW = """
static void hd_present(void)
{
    BENCH_PRESENT(BENCH_PATH_MAP, BENCH_F1_ALTERNATE(SDL_RenderPresent(renderer)));
}
"""

presents = 0
gains = 0
for path in files:
    text = path.read_text(encoding="utf-8", errors="replace")
    name = path.relative_to(source).as_posix()
    if name == "first_party/tig/src/video.c":
        flip = text.split("\nint tig_video_flip(void)\n{\n", 1)[1].split("\n}\n", 1)[0]
        assert flip.count(FLIP) == 1 and flip.count(FLIP_CLASSIC) == 1, f"{name}: the game view changed"
        text = text.replace(FLIP, "\n", 1).replace(FLIP_CLASSIC, "\n", 1)
        presents += 1
        gains += 1
    if name == "src/ui/modern_map_startup.inc":
        assert text.count(WINDOW) == 1, f"{name}: the HD window present changed"
        text = text.replace(WINDOW, "\n", 1).replace("hd_present();", "SDL_RenderPresent(renderer);")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    # The definition and declaration start with `void`; comments quote nothing callable.
    gains += sum(bool(re.search(r"\btig_video_apply_gamma\(", line)) and not line.startswith(("void ", "//", "*"))
                 for line in lines)
    for index, line in enumerate(lines):
        match = re.search(r"\bSDL_RenderPresent\s*\(([^()]*)\)", line)
        if match is None or line.startswith(("//", "*")):
            continue
        presents += 1
        call = f"tig_video_apply_gamma({match[1]})"
        # Inside a condition the call must let the present after it run.
        want = {"&&": f"&& ({call}, true)", "||": f"|| ({call}, false)"}.get(line[:2], f"{call};")
        assert lines[index - 1] == want, f"{name}: `{line}` needs `{want}` right before it"
assert presents == 6, f"{presents} presents found: check that the new one shows the brightness"
assert gains == presents, f"{gains} brightness calls for {presents} presents"
print("Brightness is applied before every present")
