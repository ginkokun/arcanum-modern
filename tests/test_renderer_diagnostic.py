#!/usr/bin/env python3
"""Exercise the actual renderer-creation diagnostic without SDL or a window."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "source/first_party/tig/src/video.c").read_text()
start = source.index("    SDL_Window* window;\n    SDL_Renderer* renderer;\n    if (!SDL_CreateWindowAndRenderer(")
end = source.index("    SDL_PropertiesID renderer_props", start)
creation = source[start:end]
assert source.count("ARC_RENDERER name=") == 1
assert "ARC_RENDERER name=" in creation

program = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
typedef struct { int unused; } SDL_Window;
typedef struct { int unused; } SDL_Renderer;
static SDL_Window actual_window;
static SDL_Renderer actual_renderer;
static bool should_create;
static const char* actual_name;
static unsigned create_calls, name_calls;
static bool SDL_CreateWindowAndRenderer(const char* name, int width, int height,
    unsigned flags, SDL_Window** window, SDL_Renderer** renderer)
{
    assert(!strcmp(name, "fixture") && width == 1280 && height == 720 && flags == 42);
    create_calls++;
    if (!should_create) return false;
    *window = &actual_window;
    *renderer = &actual_renderer;
    return true;
}
static const char* SDL_GetRendererName(SDL_Renderer* renderer)
{
    assert(should_create && renderer == &actual_renderer);
    name_calls++;
    return actual_name;
}
static bool create(void)
{
    const char* name = "fixture";
    int window_width = 1280, window_height = 720;
    unsigned flags = 42;
''' + creation + r'''
    return true;
}
int main(int argc, char** argv)
{
    assert(argc == 2);
    should_create = strcmp(argv[1], "failed") != 0;
    actual_name = !strcmp(argv[1], "null") ? NULL : argv[1];
    assert(create() == should_create);
    assert(create_calls == 1 && name_calls == (unsigned)should_create);
    return 0;
}
'''

with tempfile.TemporaryDirectory() as work:
    c = Path(work) / "probe.c"
    exe = Path(work) / ("probe.exe" if os.name == "nt" else "probe")
    c.write_text(program)
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17",
                    "-Wall", "-Wextra", "-Werror", str(c), "-o", str(exe)], check=True)
    for case, expected in (("vulkan", "ARC_RENDERER name=vulkan\n"),
                           ("software", "ARC_RENDERER name=software\n"),
                           ("opengl", "ARC_RENDERER name=opengl\n"),
                           ("null", "ARC_RENDERER name=unknown\n"),
                           ("failed", "")):
        run = subprocess.run([str(exe), case], capture_output=True, text=True, check=True)
        assert not run.stdout and run.stderr == expected, (case, run.stdout, run.stderr)

print("PASS: actual renderer diagnostic on stderr once after success, never on creation failure")
