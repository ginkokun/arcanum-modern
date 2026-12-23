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
| Movies | `modern-ui/hd-movies/` | Match the original `.bik` filename; at most 3,840 × 2,160 and within the active renderer’s limits. |

Missing or invalid replacements fall back to the original. Before displaying
a replacement movie, the player checks its structure, dimensions and first
decoded frame. The two-second monotonic limit covers the selected path lookup,
open, checks and first decode. The player starts from the same open input and
retains that first frame, uploading it before changing the screen or cursor.
If preflight times out, the original starts without waiting for the worker;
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

This does not ship or grant permission to redistribute any art,
video, or game asset.

## Asset-free verification

```sh
cmake --build build/linux-x64 --target check-replacement-media check-replacement-stills check-replacement-movie
python3 -B tests/replacement_media/check.py build/linux-x64/check-replacement-media
python3 -B tests/replacement_media/stills_check.py build/linux-x64/check-replacement-stills
python3 -B tests/replacement_media/check_movie.py build/linux-x64/check-replacement-movie
python3 -B tools/bench/media_report.py /path/to/isolated-test-installation
```

The first check exercises PNG drawing with SDL software rendering and known
synthetic reference pixels. It uses a stand-in for archived media and the
blocking movie backend. It verifies fallback, toggling, and the persisted
decision before the movie's first request. The stills check runs the production
slide and world map paths the same way: each switch by itself, the master,
another module, damaged, oversized and wrongly shaped files, and the position of
a map point under its marker. The movie check runs the production
movie path, pinned FFmpeg and software SDL on generated Bink. Its deadline
tests hold real blocking I/O in a synthetic worker and verify that the
original starts before that I/O resumes, including a late-result cleanup
case. The timing is Linux test evidence, not a Steam Deck measurement or
a hard guarantee about OS scheduling, renderer calls or original playback.

The count command prints one JSON record with top-level regular-file counts in
the three folders. It does not open files, name them, follow symlinks, or count
child directories. A missing folder counts as zero. A count is not evidence that
files match usable replacements or are cleared for publication.
