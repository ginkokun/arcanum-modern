#!/usr/bin/env python3
"""Exercise the actual find-file implementation with an allocation-tracked SDL stub."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "source/first_party/tig/src/find_file.c").read_text()
# Compile the complete implementation after its project includes, like the
# other native extraction tests. The stub models SDL's caller-owned glob list.
implementation = source[source.index("typedef struct TigFindFileDataPriv"):]
code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { TIG_MAX_PATH = 260, SDL_GLOB_CASEINSENSITIVE = 1 };
#define PATH_SEPARATOR '/'
typedef struct { int type; } SDL_PathInfo;
typedef struct {
    char name[TIG_MAX_PATH];
    SDL_PathInfo path_info;
    intptr_t handle;
} TigFindFileData;
bool tig_find_next_file(TigFindFileData* data);

enum { EMPTY_ALLOCATED, EMPTY_NULL, TWO_FILES, PATH_FAILURE };
static int scenario, glob_frees, priv_frees;
static void *glob_allocation, *priv_allocation;
static void compat_windows_path_to_native(char* path)
{
    for (; *path; ++path) if (*path == '\\') *path = '/';
}
static void compat_resolve_path(char* path) { (void)path; }
static void compat_join_path(char* out, size_t size, const char* dir, const char* file)
{
    assert(snprintf(out, size, "%s/%s", dir, file) > 0);
}
static char** SDL_GlobDirectory(const char* dir, const char* pattern, int flags, int* count)
{
    assert(!strcmp(dir, ".") && !strcmp(pattern, "*.art"));
    assert(flags == SDL_GLOB_CASEINSENSITIVE && !glob_allocation);
    *count = (scenario == TWO_FILES || scenario == PATH_FAILURE) ? 2 : 0;
    if (scenario == EMPTY_NULL) return NULL;
    char** entries = malloc(((size_t)*count + 1) * sizeof(*entries));
    assert(entries);
    if (*count) {
        entries[0] = "one.art";
        entries[1] = "two.art";
    }
    entries[*count] = NULL;
    glob_allocation = entries;
    return entries;
}
static void SDL_free(void* value)
{
    if (!value) return;
    assert(value == glob_allocation);
    ++glob_frees;
    free(value);
    glob_allocation = NULL;
}
static void* allocate_private(size_t size)
{
    assert(!priv_allocation);
    priv_allocation = malloc(size);
    assert(priv_allocation);
    return priv_allocation;
}
static void free_private(void* value)
{
    assert(value && value == priv_allocation);
    ++priv_frees;
    free(value);
    priv_allocation = NULL;
}
#define MALLOC allocate_private
#define FREE free_private
static bool SDL_GetPathInfo(const char* path, SDL_PathInfo* info)
{
    assert(!strcmp(path, "./one.art") || !strcmp(path, "./two.art"));
    info->type = 1;
    return scenario != PATH_FAILURE;
}
''' + implementation + r'''
static void check_empty(int mode, int expected_frees)
{
    TigFindFileData data;
    memset(&data, 0xA5, sizeof(data));
    scenario = mode;
    int before = glob_frees;
    assert(!tig_find_first_file("*.art", &data));
    assert(data.handle == 0 && data.name[0] == 0);
    assert(glob_frees == before + expected_frees && !glob_allocation);
    assert(!priv_allocation && !tig_find_next_file(&data) && !tig_find_close(&data));
}

int main(void)
{
    check_empty(EMPTY_ALLOCATED, 1);
    check_empty(EMPTY_NULL, 0);

    TigFindFileData data;
    scenario = TWO_FILES;
    int glob_before = glob_frees, priv_before = priv_frees;
    assert(tig_find_first_file("*.art", &data));
    assert(!strcmp(data.name, "one.art"));
    assert(tig_find_next_file(&data) && !strcmp(data.name, "two.art"));
    assert(!tig_find_next_file(&data));
    assert(glob_allocation && priv_allocation);
    assert(tig_find_close(&data));
    assert(data.name[0] == 0 && data.handle == 0);
    assert(!glob_allocation && !priv_allocation);
    assert(glob_frees == glob_before + 1 && priv_frees == priv_before + 1);
    assert(!tig_find_close(&data));

    scenario = PATH_FAILURE;
    glob_before = glob_frees;
    priv_before = priv_frees;
    assert(!tig_find_first_file("*.art", &data));
    assert(data.handle == 0 && data.name[0] == 0);
    assert(!glob_allocation && !priv_allocation);
    assert(glob_frees == glob_before + 1 && priv_frees == priv_before + 1);
    assert(!tig_find_close(&data));
    puts("PASS: allocated empty glob freed, null result safe, normal iteration and path failure unchanged");
}
'''

with tempfile.TemporaryDirectory(prefix="arcanum-find-file-") as directory:
    path = Path(directory)
    (path / "test.c").write_text(code)
    compiler = shlex.split(os.environ.get("CC", "cc"))
    subprocess.run([*compiler, "-std=c17", "-Wall", "-Wextra", "-Werror",
                    str(path / "test.c"), "-o", str(path / "test")], check=True)
    subprocess.run([str(path / "test")], check=True)
