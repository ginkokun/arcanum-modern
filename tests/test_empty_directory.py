#!/usr/bin/env python3
"""A folder with one or two real entries is not empty: a crash leaves only `maps` in Save/Current."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1] / "source"
source = (root / "first_party/tig/src/file.c").read_text(encoding="utf-8")
start = source.index("bool tig_file_is_empty_directory_native(const char* path)\n{")
function = source[start:source.index("\n}", start) + 3]
gamelib = (root / "src/game/gamelib.c").read_text(encoding="utf-8")
assert 'if (!tig_file_is_empty_directory("Save\\\\Current")) {\n            if (!tig_file_empty_directory("Save\\\\Current"))' in gamelib

code = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#define TIG_MAX_PATH 260
typedef struct { char path[TIG_MAX_PATH]; } TigFileInfo;
typedef struct { unsigned int count; TigFileInfo* entries; } TigFileList;
static TigFileInfo entries[4];
static unsigned int count, freed;
static bool directory = true;
static bool tig_file_is_directory_native(const char* path) { assert(!strcmp(path, "Save/Current")); return directory; }
static void compat_join_path(char* out, size_t size, const char* a, const char* b) { snprintf(out, size, "%s/%s", a, b); }
static void tig_file_list_create_native(TigFileList* list, const char* pattern)
{
    assert(!strcmp(pattern, "Save/Current/*.*"));
    list->count = count;
    list->entries = count ? entries : NULL;
}
static void tig_file_list_destroy(TigFileList* list) { (void)list; freed++; }
""" + function + r"""
static bool empty(unsigned int n, const char* a, const char* b, const char* c)
{
    const char* names[] = { a, b, c };
    count = n;
    for (unsigned int i = 0; i < n; i++) strcpy(entries[i].path, names[i]);
    return tig_file_is_empty_directory_native("Save/Current");
}
int main(void)
{
    assert(empty(0, 0, 0, 0) && empty(2, ".", "..", 0) && empty(1, ".", 0, 0));
    assert(!empty(1, "maps", 0, 0) && !empty(2, "maps", "data.sav", 0));
    assert(!empty(3, ".", "..", "maps") && !empty(3, "maps", ".", "..") && !empty(1, ".hidden", 0, 0));
    assert(freed == 8);
    directory = false;
    assert(!empty(0, 0, 0, 0) && freed == 8);
    puts("PASS: empty folders with and without dot entries, and folders with one or two real entries");
}
"""
with tempfile.TemporaryDirectory(prefix="arcanum-empty-directory-") as folder:
    path = Path(folder)
    (path / "test.c").write_text(code, encoding="utf-8")
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra", "-Werror",
                    str(path / "test.c"), "-o", str(path / "test")], check=True)
    subprocess.run([str(path / "test")], check=True)
