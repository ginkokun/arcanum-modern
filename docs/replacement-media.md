# Optional replacement media

In **Options → Graphics**, **Replacement media** controls portraits, inventory
icons and movies together. **When available** is the default, including for
older installations that have no preference file. **Originals only** skips all
three folders immediately and on the next launch, including the startup logos.
The Classic/HD setting affects the world only and does not change this choice.

| Replacement | Existing folder | Filename and limits |
| --- | --- | --- |
| Portraits | `modern-ui/hd-portraits/` | Match the basename of the 64-pixel portrait and use `.png`; at most 2,048 × 2,048 and 64 MiB. |
| Inventory icons | `modern-ui/hd-icons/` | Lowercase ART basename with `.png`, adding `.pN` before the extension for a nonzero palette; at most 256 × 256 and 1 MiB. |
| Movies | `modern-ui/hd-movies/` | Match the original `.bik` filename; at most 512 MiB and 3,840 × 2,160, within the active renderer’s limits. |

Missing or invalid replacements fall back to the original. Before displaying
a replacement movie, the player checks its structure, dimensions and first
decoded frame within a two-second preflight budget; it checks only the
requested clip. Playback starts from the same open input. If reading or
decoding fails later, including a short packet count at end of stream, the
original starts from the beginning. Skipping a movie is not a failure.
The setting is stored separately in `modern-ui/media.ini`; existing graphics,
save and gameplay settings are not rewritten when it changes.

This does not download, ship, or grant permission to redistribute any art,
video, or game asset.

## Asset-free verification

```sh
cmake --build build/linux-x64 --target check-replacement-media check-replacement-movie
python3 -B tests/replacement_media/check.py build/linux-x64/check-replacement-media
python3 -B tests/replacement_media/check_movie.py build/linux-x64/check-replacement-movie
python3 -B tools/bench/media_report.py /path/to/isolated-test-installation
```

The first check exercises PNG drawing with SDL software rendering and known
synthetic reference pixels. It uses a stand-in for archived media and the
blocking movie backend. It verifies fallback, toggling, and the persisted
decision before the movie's first request. The second runs the production
movie path, pinned FFmpeg and software SDL on generated Bink. It controls
the archived original, skip events and the timeout clock. The timeout tests
check interrupt registration and expiry on simulated open/read delay; they
do not establish real blocking-I/O or Steam Deck latency.

The count command prints one JSON record with top-level regular-file counts in
the three folders. It does not open files, name them, follow symlinks, or count
child directories. A missing folder counts as zero. A count is not evidence that
files match usable replacements or are cleared for publication.
