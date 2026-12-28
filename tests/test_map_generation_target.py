"""Verify that a local HD request cannot become a batch or select another module."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "source/src/ui/modern_map_generator.c").read_text(encoding="utf-8")


def function(signature):
    start = source.index(signature)
    return source[start:source.index("\n}", start) + 2]


code = r"""
#include <assert.h>
#include <limits.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

typedef struct { const char* module; int id; } MapGenTask;
static int launches;
static int mapgen_generate(const char* root, int limit, int town_id, const char* module)
{
    assert(!strcmp(root, "game") && !limit && town_id == 18 && !strcmp(module, "Other"));
    launches++;
    return 0;
}
""" + function("int modern_map_generate_local(") + "\n" + function("static bool mapgen_task_range(") + r"""
int main(void)
{
    const char* invalid[] = {NULL, "", "0", "-1", " 18", "18x", "2147483648", "999999999999999999999"};
    for (size_t i = 0; i < sizeof(invalid)/sizeof(*invalid); ++i)
        assert(modern_map_generate_local("game", "Other", invalid[i]) != 0);
    assert(modern_map_generate_local("game", "", "18") != 0 && !launches);
    assert(modern_map_generate_local("game", "Other", "18") == 0 && launches == 1);

    MapGenTask tasks[] = {{"Arcanum",18}, {"Other",1}, {"Other",18}, {"Other",145}};
    size_t first, end;
    assert(mapgen_task_range(tasks, 4, "Other", 18, &first, &end) && first == 2 && end == 3);
    assert(!mapgen_task_range(tasks, 4, "Missing", 18, &first, &end));
    assert(!mapgen_task_range(tasks, 4, "Other", 9, &first, &end));
    assert(!mapgen_task_range(tasks, 4, "Other", 0, &first, &end));
    assert(mapgen_task_range(tasks, 4, NULL, 18, &first, &end) && first == 0 && end == 1);
    assert(mapgen_task_range(tasks, 4, NULL, 0, &first, &end) && first == 0 && end == 4);
}
"""
with tempfile.TemporaryDirectory(prefix="arcanum-map-target-") as folder:
    path = Path(folder)
    (path / "test.c").write_text(code, encoding="utf-8")
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra", "-Werror",
                    str(path / "test.c"), "-o", str(path / "test")], check=True)
    subprocess.run([str(path / "test")], check=True)
print("PASS: local HD map targeting, invalid requests, WorldED and batch selection")
