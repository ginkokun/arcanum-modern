# HD files

Renaissance offers its optional HD files in one start-up window: local maps,
made on the player's computer, and movies, downloaded in one of three sizes.
**Options → Graphics → Manage files** opens the same parts later. Without them
the game uses the original artwork.

No movie source is listed in this repository, so an ordinary build offers only
maps. Listing one requires established distribution rights.

## The window

- One confirmation starts every ticked part. The size of each part, the total
  and the free space are shown before it.
- The suggested movie size follows the current screen: the smallest preset
  whose 2:1 picture fills it without enlargement. Left and right change it.
- A full disk does not hide the offer. It shows how much space is missing, and
  the start button works once the ticked parts fit. Nothing can be started while
  the free space is unknown, also with movies switched off; the window keeps
  asking for it.
- **Play now** starts the game. Movies keep downloading in the background and
  stop with the game; maps continue when they are next prepared.
- An unanswered or declined offer returns at the next start. **Skip and don’t
  ask again** ends it for the parts shown in that window.
- After a preset is installed, a larger screen is offered its own preset once. A
  size published after that is listed only in the options.

An agreed download that was interrupted continues at the next start without
asking. If it no longer fits on the disk, the offer returns with the missing
amount; choosing another size or refusing deletes what was received of it, but
never a preset that was complete before an update. A movie that is damaged at
its source ends the agreement, so it is not downloaded again at every start; ask
for it again here or in the options. A failed part shows its reason and **Try
again**.

Choices are stored in `modern-ui/settings.ini`: `SkipMapGeneration`,
`SkipHdOffer`, and `HdMoviesOffered`, a bit mask of presets already suggested.

## Switches

Movies need **Improved graphics** and **Videos** (*Use replacements when
available*), nothing else. They are offered, downloaded, managed and played the
same with **World textures: Original** or **HD**, and with portraits, icons or
detailed maps off. Movie delivery is independent from map generation and the other graphics choices.

While **Improved graphics** is off, the game uses only original artwork, offers
nothing, and **Manage files** is unavailable. Installed files and all choices
stay.

## Files

| Path under `modern-ui/` | Content |
| --- | --- |
| `hd-movies/<preset>/<original name>.bik` | Installed movies; `<preset>` is `800`, `1080` or `1440` |
| `hd-portraits/<original name>.png` | Installed portraits, preset `portraits` |
| `hd-slides/<module>-<original name>.png` | Installed story slides, preset `slides` |
| `hd-worldmap/<module>-<tile prefix>.png` | Installed world map, preset `worldmap` |
| `hd-movies/*.bik` | The player's own replacements; never changed or removed |
| `hd-media/installed.json` | Movies the helper has put in place, with size and SHA-256 |
| `hd-media/pending-<preset>.json` | The change in progress; not yet proof that a movie is the helper's |
| `hd-media/<preset>-<name>.<sha256>.removed` | Says that this movie of the helper is given up; empty or with the movie's content |
| `hd-media/wanted` | Presets agreed to and not finished |
| `hd-media/complete` | Presets that were complete once; `cancel` keeps their movies |
| `hd-media/<sha256>.part` | Partial downloads |
| `hd-media/partials` | Partial downloads the helper started; others are never touched |
| `hd-media/progress` | `stage preset done total` in bytes |
| `hd-media/helper.log` | Outcomes and errors, limited to two 64 KiB files |

A file is enabled only after its size and SHA-256 match. Files in a preset
folder that the helper did not install, or that were edited later, are kept and
count as installed; delete such a file to download the original again.

The picture folders have no preset subfolder and also hold the player's own
files. Removing a preset deletes only what the helper installed and leaves the
folder. Every preset is installed, updated and removed by itself.

Removal and updates stop without touching movies if `modern-ui`, `hd-movies` or
the preset folder is a link or junction. A file is deleted only while it is
still the one that was checked. A movie being updated, and on macOS and Linux
one being deleted, is first moved to `hd-media/<preset>-<name>.updating` or
`.removing`. After an interruption the next `install` or `cancel` puts it back,
and `remove` deletes it.

A movie belongs to the helper only after it was moved into place. Before the
move, `pending-<preset>.json` notes the identity of the file itself, not only its
content. After an interruption the movie is accepted only if it is that very
file. Anything else in its place, also an identical copy, is the player's and is
kept. If a drive gives a moved file a new identity, a movie interrupted at that
moment is kept as well and has to be deleted by hand.

After that a movie is recognized by its content, so that the game folder can be
moved or copied. A movie the helper installed, deleted by the player and copied
back unchanged therefore still counts as the helper's.

The helper gives up a movie before it deletes it. If the disk is too full to
record that, the movie is renamed to `.removed` and emptied; that name stands in
until the record fits.

`remove` and `cancel` end the agreement in `wanted` last. If they fail, it is
unchanged and they can be repeated.

Files are moved only in a way that cannot replace another file. Before the first
move, the helper tests this on the drive with two files of its own: a move onto a
taken name must be refused and leave both unchanged, and a move onto a free name
must work. Otherwise it stops with exit code 8, before anything is downloaded or
changed. The result depends on the drive's format and on the driver of the system
version, mostly for FAT, exFAT, network drives and `ntfs-3g`.

The test may cost one of its two files, so nothing else ever takes their place.
If the disk is too full even for these few bytes, installing or removing movies
stops with exit code 4 and changes nothing; free some space and repeat.

## Helper

`ArcanumModern/hd/hd-media-helper` (`.exe` on Windows) does all network and disk
work. The game starts it and reads the files above.

```sh
ArcanumModern/hd/hd-media-helper status --game "$PWD" --refresh --json
ArcanumModern/hd/hd-media-helper install --game "$PWD" --preset 800
ArcanumModern/hd/hd-media-helper remove --game "$PWD" --preset 800
ArcanumModern/hd/hd-media-helper cancel --game "$PWD"
```

`--help` lists every option. On Windows, redirect or pipe the output to read it.

`install --instead` cancels the other unfinished presets once the new one is
known to be listed and to fit. It concerns the three movie sizes only: pictures
neither cancel movies nor are cancelled by them. If that cannot be checked, for example without a
connection, both stay agreed to and continue later.

| Exit code | Meaning |
| --- | --- |
| 0 | Done |
| 1 | Failed; see `helper.log` |
| 2 | Wrong usage |
| 3 | Another helper is working |
| 4 | Not enough disk space; 64 MiB stays free |
| 5 | Source unavailable; partial files are kept |
| 6 | Size or SHA-256 mismatch at the source |
| 7 | Stopped with the game |
| 8 | The drive did not prove that it moves a file without replacing another one |

To verify an installation, run `status --json`: a complete preset has
`"needed": 0`.

## Sources and the file list

A source is a folder with this layout, on disk or behind HTTP:

```text
manifest.json
800/50000.bik
1080/50000.bik
1440/50000.bik
portraits/NAME.png
slides/arcanum-NAME.png
worldmap/arcanum-PREFIX.png
```

Slides and world maps carry the module name because modules reuse file names for
different pictures. Both are lower case. A portrait is named after the 64-pixel
original, with its exact case, also when it was made from the 128-pixel `_b`
file: the game never asks for `_b.png`.

The first public manifest is movie-only (800, 1080, 1440). Pinned project sources reject
picture presets; a helper predating picture support rejects a mixed list, and its
shared ownership state also cannot be downgraded safely. Multiple sources are
mirrors of one list, not independent part lists. Production picture distribution
is gated on an approved, compatible routing and ownership-state design; do not
publish a second picture list or install it in a real player folder yet. The local
folder/loopback mixed-list tests use disposable game roots only. A list switch
that omits another pending part is refused rather than dropping its consent or
tracked partials.

Build `manifest.json` from finished Bink 1 and PNG files:

```sh
python3 tools/build-hd-media-manifest.py /path/to/folder
```

It prints the totals and the list's own SHA-256 as JSON, and exits with 1 and an
`error` if a file is unusable. The list holds the preset, file name, byte count
and SHA-256 of each file.

`tools/hd-media/sources.json` lists the sources built into the helper, tried in
order. Each needs an HTTPS address and the SHA-256 of its list, so a changed
list requires a new build:

```json
{"format": 1, "sources": [{"base": "https://example.org/movies/", "manifest_sha256": "…"}]}
```

For trials, replace the list with an absolute folder or a localhost server:

```sh
ARCANUM_HD_MEDIA_SOURCE=/path/to/folder ./arcanum-modern
ARCANUM_HD_MEDIA_SOURCE=http://127.0.0.1:8000/ ./arcanum-modern
```

A server without range support works, but an interrupted file starts again.

## Verification

These need neither game data nor a network:

```sh
cargo test --locked -p hd-media-helper
python3 -B tests/test_hd_media_manifest.py
cargo build --locked --release -p hd-media-helper
cmake --build build/linux-x64 --target check-hd-files
python3 -B tests/hd_files/check.py build/linux-x64/check-hd-files target/release/hd-media-helper --captures /tmp/hd-files
```

The last command drives the production window with a mouse, a keyboard and a
virtual gamepad against the real helper, and saves its screens at 1280 × 800.

## Adding another part

The helper supports `portraits`, `slides` and `worldmap` in disposable local mixed-list
fixtures, but neither a supported public delivery path nor window rows exist yet.
The movie window leaves other queued parts alone, including Skip and automatic
resume.

A part is a row in `source/src/ui/modern_map_startup.inc` with a job state and a
size. A texture pack also needs its own files in the helper's list; no download
for one exists yet.
