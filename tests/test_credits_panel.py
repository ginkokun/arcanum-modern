#!/usr/bin/env python3
"""Fill the credits panel with the printed background of a trimmed page."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile


root = Path(__file__).resolve().parents[1]
source = (root / "source/src/ui/modern_credits.inc").read_text(encoding="utf-8")
start = source.index("static SDL_FRect credit_fill_panel(")
function = source[start:source.index("\n}", start) + 2]

harness = r"""
#include <assert.h>
#include <math.h>
#include <stdbool.h>

typedef struct { float x, y, w, h; } SDL_FRect;
typedef struct { float x, y; } SDL_FPoint;
#define SDL_clamp(x, a, b) ((x) < (a) ? (a) : (x) > (b) ? (b) : (x))
""" + function + r"""

int main(void)
{
    const SDL_FPoint size = { 800, 600 };
    // The aspect of the panel's inside on screens from 4:3 to 21:9.
    const float canvas[][2] = { { 1200, 900 }, { 1440, 900 }, { 1600, 900 }, { 2100, 900 } };
    int filled = 0;

    for (int screen = 0; screen < 4; screen++) {
        float width = canvas[screen][0], height = canvas[screen][1], panel_h = height - 196;
        for (int left = 0; left < 800; left += 40) {
            for (int top = 0; top < 600; top += 40) {
                for (int w = 40; left + w <= 800; w += 40) {
                    for (int h = 40; top + h <= 600; h += 40) {
                        SDL_FRect crop = { left, top, w, h };
                        float panel_w = fminf(width - 32, fmaxf(height * .69f,
                            fminf(height * 1.12f, panel_h * crop.w / crop.h + 30)));
                        float aspect = (panel_w - 36) / (panel_h - 36);
                        SDL_FRect page = credit_fill_panel(crop, size, aspect);

                        // All text stays, and nothing is read outside the picture.
                        assert(page.x <= crop.x + .01f && page.y <= crop.y + .01f);
                        assert(page.x + page.w >= crop.x + crop.w - .01f);
                        assert(page.y + page.h >= crop.y + crop.h - .01f);
                        assert(page.x >= 0 && page.y >= 0);
                        assert(page.x + page.w <= 800.01f && page.y + page.h <= 600.01f);

                        // The text keeps its size.
                        float before = fminf((panel_w - 36) / crop.w, (panel_h - 36) / crop.h);
                        float after = fminf((panel_w - 36) / page.w, (panel_h - 36) / page.h);
                        assert(fabsf(before - after) < .01f * before);

                        // The background reaches all four sides unless the picture ends first.
                        bool full = fabsf(page.w - page.h * aspect) < .1f;
                        assert(full || page.w > 799.9f || page.h > 599.9f);
                        filled += full;
                    }
                }
            }
        }
    }
    assert(filled > 0);

    // A complete picture is shown as before.
    SDL_FRect whole = credit_fill_panel((SDL_FRect) { 0, 0, 800, 600 }, size, .9f);
    assert(whole.x == 0 && whole.y == 0 && whole.w == 800 && whole.h == 600);
    return 0;
}
"""

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp, "credits_panel.c")
    binary = Path(tmp, "credits_panel")
    path.write_text(harness, encoding="utf-8")
    subprocess.run([
        *shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Wall", "-Wextra", "-Werror", "-O1", "-g",
        "-fsanitize=address,undefined", "-fno-sanitize-recover=all", path, "-lm", "-o", binary,
    ], check=True)
    subprocess.run([binary], check=True)

print("Trimmed credits pages fill the panel")
