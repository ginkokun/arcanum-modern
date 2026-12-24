# Optional replacement media

In **Options → Graphics**, **Character portraits**, **Item icons**, **Videos**,
**Story slides** and **World map** have independent choices. **Use replacements when available** is the default:
use a replacement for that type when one is usable. **Originals only**
keeps that type of media original, including startup logos for Videos.
The Classic/HD setting affects the world only and does not change these choices.

| Replacement | Existing folder | Filename and limits |
| --- | --- | --- |
| Portraits | `modern-ui/hd-portraits/` | Match the basename of the 64-pixel portrait and use `.png`; at most 2,048 × 2,048 and 64 MiB. |
| Story slides | `modern-ui/hd-slides/` | `<module>-<original slide name>.png` in lower case, for example `arcanum-name.png`; at most 4,096 × 4,096 and 64 MiB. |
| World map | `modern-ui/hd-worldmap/` | `<module>-<tile prefix>.png` in lower case, one picture of the whole map; its exact proportions, at least its size, at most 4,096 × 4,096 and 64 MiB. |
| Inventory icons | `modern-ui/hd-icons/` | Lowercase ART basename with `.png`, adding `.pN` before the extension for a nonzero palette; at most 256 × 256 and 1 MiB. |
| Movies | `modern-ui/hd-movies/<preset>/` or `modern-ui/hd-movies/` | Match the original `.bik` filename; see [Movie sizes](#movie-sizes); at most 3,840 × 2,160 and within the active renderer’s limits. |

Missing or invalid replacements fall back to the original. Before displaying
a replacement movie, the player checks its structure, dimensions and first
decoded frame. One two-second monotonic preparation budget covers worker start,
lookup, open, checks and first decode of every size tried for that showing. On
the first main-thread check at or after the deadline, a completed result still
wins (even if main was descheduled); a still-running worker is abandoned.
The player starts from the same open input, re-decodes the retained first-picture
and selected audio packets from memory, and uploads the picture before changing
the screen or cursor. This handover and upload are not a new bounded I/O budget.
If the worker is abandoned, the original starts without waiting for it;
while the one timed-out operation drains, other requests also use the original.
If reading or decoding fails later, including a short packet count at end of
stream, the original starts from the beginning. Skipping is not a failure.
Story slides cover the slides of the endings, deaths and credits. The world map
picture replaces the terrain in the modern travel and continent views; the game
still draws routes, places and the player's position. The classic interface keeps
the original map. The default grave slide has its own artwork and no switch.
The Story slides and World map choices are saved in `modern-ui/stills.ini`, which
older builds ignore.

Only player choices are saved, atomically, in `modern-ui/media-v2.ini`.
A row the player has not changed is absent and follows the release's default.
An existing valid choice in the shared `modern-ui/media.ini` counts as a
player choice for all three rows and is copied into the new file on the first
independent change. The legacy file remains untouched: an older build reads
the previous shared choice rather than the three new ones. Existing graphics,
save and gameplay settings are not rewritten.

The **Improved graphics** master remembers these choices and, while off, uses
the original world, portrait, item icon, video, and local-map artwork. It
does not reset camera, readability, gameplay or display settings. Turning it
back on restores the selected replacements; it does not install a missing
pack or prepare local maps. **World textures: Original / HD** affects only
the world. The world shortcut displays a notice instead of changing the
remembered selection while the master is off. **Apply display settings**
only applies the window mode and resolution. The master and detailed-map
choices are saved separately in `modern-ui/visual.ini`, so older builds
can still read the compatible three media rows without resetting them.

[HD files](hd-media.md) describes the movies and pictures that can be installed
and removed separately.

## Movie sizes

One movie can be installed in several sizes. `<preset>` is a picture height:

```text
modern-ui/hd-movies/800/<original name>.bik
modern-ui/hd-movies/1080/<original name>.bik
modern-ui/hd-movies/1440/<original name>.bik
modern-ui/hd-movies/<original name>.bik        loose file, any size
```

Any subset may be present, and it may differ between movies. At each showing
the game reads the current output size in pixels and the pictures' real
dimensions, then plays the first usable file in this order:

1. the smallest preset that covers the output: letterboxed into it, the picture
   is not enlarged, so its width or its height reaches the output's;
2. otherwise the largest preset present;
3. the loose file, only when no preset is usable;
4. the original.

A damaged, oversized or unreadable file gives way to the next one in this order.
All attempts share the same two-second preparation budget. If the worker is
still running at the first main-thread check at or after the deadline, the
original starts. It also starts if the renderer rejects the chosen picture.
Presets are tried from the smallest folder up, so a preset
folder must not hold a larger picture than the next one. A failure after the
picture has appeared restarts with the original, not with another size.

Nothing is remembered between showings: connecting or removing a monitor
changes the next choice without rewriting a setting. The game does not download
or ask at this point. The log names the preset, picture and output sizes of each
replacement shown, and every file that was refused with its reason.

This does not ship or grant permission to redistribute any art,
video, or game asset.

## Asset-free verification

```sh
cmake --build build/linux-x64 --target check-replacement-media check-replacement-stills check-replacement-movie measure-movie check-measure-movie
python3 -B tests/replacement_media/check.py build/linux-x64/check-replacement-media
python3 -B tests/replacement_media/stills_check.py build/linux-x64/check-replacement-stills
python3 -B tests/replacement_media/check_movie.py build/linux-x64/check-replacement-movie
python3 -B tests/replacement_media/check_measure.py build/linux-x64/measure-movie build/linux-x64/check-measure-movie
python3 -B tools/bench/media_report.py /path/to/isolated-test-installation
```

The first check exercises PNG drawing with SDL software rendering and known
synthetic reference pixels. It uses a stand-in for archived media and the
blocking movie backend. It verifies fallback, toggling, and the persisted
decision before the movie's first request. The stills check runs the production
slide and world map paths the same way: each switch by itself, the master,
another module, damaged, oversized and wrongly shaped files, and the position of
a map point under its marker. Slide and credit replacements must match the original
aspect exactly. A bounded PNG header check precedes decoding (4096 pixels per
axis, at most 64 MiB encoded); credits retain at most 64 MiB of logical RGBA
replacement pixels across all pages, falling back page by page once the budget
is exhausted. This excludes original pages, temporary decode data, allocator
and GPU overhead; it is not a measured Deck memory bound. The movie check runs the production
movie path, pinned FFmpeg and software SDL on generated Bink. Its deadline
tests hold real blocking I/O in a synthetic worker and verify that the
original starts before that I/O resumes, including both terminal ownership orders and a completed result observed
after a delayed main-thread check. It also shows generated 2:1 and 4:3 pictures in the real preset
dimensions on a resizable dummy window, and checks the size chosen for each
screen, set of presets, damaged file and slow file. The timing is Linux test evidence, not a Steam Deck measurement or
a hard guarantee about OS scheduling, renderer calls or original playback.

To measure real playback on a device, put the movie under
`modern-ui/hd-movies/` in an empty directory and run from there, with no game
data and no game running:

```sh
/path/to/measure-movie NAME.bik [DISPLAY] [WIDTHxHEIGHT]
```

It plays the file once through the production player, full screen unless a size
is given, with vertical sync and the real sound device at zero volume. It
assumes 30 frames per second. The JSON line reports late pictures, missed slots,
work per picture without waiting for its time or the display, and picture time
minus sound time. Drawing happens while presenting, so it counts towards
lateness but not towards work. Input is ignored.

| Exit | `result` | Meaning |
| ---: | --- | --- |
| 0 | `measured` | Played to its end. The window's display, size and vertical sync were read back before and after playback and match the request. |
| 1 | `failed` | No window, or the replacement was not played to its end. |
| 2 | none | Wrong arguments or no such display. |
| 3 | `inconclusive` | The display, size or vertical sync was not granted, changed, or could not be read. `reason` says which; there are no timing figures. |

Vertical sync is read from the graphics driver, because SDL reports it as on
even when the driver refuses and a timer takes its place. It can be confirmed
with the OpenGL, OpenGL ES and Vulkan renderers only. This shows that the driver
accepted it, not when the monitor lit up. `refresh_hz` belongs to the display the
window is on, and is `null` when that display does not state it. Native Wayland
does not let a window be placed; use X11 or Xwayland.

The count command prints one JSON record with top-level regular-file counts in
the three folders and, as `movie_presets`, in each preset folder. It does not
open files, name them, follow symlinks, or count other child directories. A missing folder counts as zero. A count is not evidence that
files match usable replacements or are cleared for publication.
