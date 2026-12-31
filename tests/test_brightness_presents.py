#!/usr/bin/env python3
"""Every engine frame gets the brightness immediately before it is presented."""
from pathlib import Path
import re

source = Path(__file__).resolve().parents[1] / "source"
files = [p for folder in ("src", "first_party/tig/src") for p in sorted((source / folder).rglob("*"))
         if p.suffix in (".c", ".inc", ".h")]
presents = 0
gains = 0
for path in files:
    lines = [line.strip() for line in path.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip()]
    gains += sum(line.startswith("tig_video_apply_gamma(") for line in lines)
    for index, line in enumerate(lines):
        match = re.search(r"\bSDL_RenderPresent\s*\(([^()]*)\)", line)
        if match is None or line.startswith(("//", "*")):
            continue
        presents += 1
        want = f"tig_video_apply_gamma({match[1]});"
        assert lines[index - 1] == want, f"{path.relative_to(source)}: `{line}` needs `{want}` right before it"
# HD startup and manual file dialogs share the direct-present helper. Count
# its two call sites as distinct logical paths, not as two raw SDL calls.
hd_source = (source / "src/ui/modern_map_startup.inc").read_text(encoding="utf-8")
hd_calls = re.findall(r"^\s*hd_present\(([^()]+)\);\s*$", hd_source, re.MULTILINE)
assert sorted(hd_calls) == ["d->manual", "manual_cursor"], "Check HD dialog and wait brightness paths"
assert presents - 1 + len(hd_calls) == 7, (
    f"{presents} raw presents plus shared HD paths: check every logical presentation"
)
assert gains == presents, f"{gains} brightness calls for {presents} presents"
print("Brightness is applied before every present")
