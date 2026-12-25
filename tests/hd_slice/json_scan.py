"""Who may call the JSON library, and who may touch its allocator. Reads sources only."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
TIG = "source/first_party/tig/src/"
GUARD = TIG + "hd_json.c"
CALLERS = {GUARD, *(TIG + n for n in ("hd_json.h", "hd_manifest.c", "hd_manifest.h", "hd_group.c", "hd_group.h", "hd_set.c", "hd_part.c")),
           "source/src/ui/modern_panel.c"}
PARSERS = {GUARD, "source/src/ui/modern_panel.c"}  # the panel is still unguarded, a task of its own
ALLOCATOR_TESTS = {"tests/hd_slice/set_probe.c", "tests/hd_slice/read_probe.c"}  # they check the guard itself
SUFFIXES = {".c", ".h", ".inc", ".cc", ".cpp", ".cxx", ".hpp", ".m", ".mm"}
NOISE = re.compile(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'', re.S)
SETTER = re.compile(r"\bjson_set_alloc_funcs2?\b")
PARSER = re.compile(r"\bjson_load\w*")
LIBRARY = re.compile(r"\bjsonp?_[a-z]\w*|\bjansson\w*\.h\b")


def faults(name, text):
    includes = "\n".join(re.findall(r"^\s*#\s*include[^\n]*", text, re.M))
    code = NOISE.sub(" ", text)
    test = name.startswith("tests/")
    if SETTER.search(code) and name != GUARD and name not in ALLOCATOR_TESTS:
        yield f"{name}: sets the JSON allocator outside {GUARD}"
    if not test and name in CALLERS - PARSERS and PARSER.search(code):
        yield f"{name}: parses JSON outside {GUARD}"
    if not test and name not in CALLERS and (LIBRARY.search(code) or LIBRARY.search(includes)):
        yield f"{name}: uses the JSON library but is not on the list in {Path(__file__).name}"


# The scan itself: each line must be found or left alone.
other, listed = "source/src/ui/other.c", TIG + "hd_set.c"
for name, text, wanted in [
        (other, "json_t *d = json_loadb(b, n, 0, 0);", 1), (other, "#include <jansson.h>", 1),
        (other, "json_set_alloc_funcs(m, f);", 2), (listed, "json_set_alloc_funcs2 (m, r, f);", 1),
        (listed, "void (*f)() = json_set_alloc_funcs;", 1), (GUARD, "json_set_alloc_funcs2(m, r, f);", 0),
        ("tests/x.c", "json_set_alloc_funcs(m, f);", 1), ("tests/x.c", "json_loadb(b, n, 0, 0);", 0),
        (other, '/* json_loadb( */ // json_decref(\nputs("json_loadb(");', 0), (listed, "json_decref(d);", 0),
        (listed, "json_loadb(b, n, 0, 0);", 1), ("source/src/ui/modern_panel.c", "json_loadb(b, n, 0, 0);", 0)]:
    assert len(list(faults(name, text))) == wanted, (name, text)

files = [p for top in ("source", "shared", "tests") for p in sorted((ROOT / top).rglob("*"))
         if p.suffix in SUFFIXES and p.is_file()]
names = {p.relative_to(ROOT).as_posix() for p in files}
assert CALLERS | ALLOCATOR_TESTS <= names, sorted((CALLERS | ALLOCATOR_TESTS) - names)
found = [f for p in files for f in faults(p.relative_to(ROOT).as_posix(), p.read_text("utf-8", "replace"))]
assert not found, "\n".join(found)
print(f"PASS: JSON library use in {len(files)} source files")
