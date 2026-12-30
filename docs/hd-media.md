# HD textures

Renaissance offers its optional HD textures (pictures and movies) and HD maps before
the menu, in up to two questions:

1. **Improve graphics?** downloads what makes the game look better, as one choice:
   movies, portraits and story slides. The window names only the parts
   that are offered and says that the places keep their original graphics.
2. **Generate HD maps?** makes local maps on the player's computer.

The world map keeps its original picture: no replacement is offered. The helper and the
game still support one (`worldmap` below), so it can be listed later.

**Options → Graphics**, page 2, [lists the same files](#in-the-options) at any time,
also after the offer was declined. Without them the game uses the original artwork.

No source is listed in this repository, so an ordinary build offers only
maps. Listing one requires established distribution rights.

## The window

- **Download** takes everything. The size and the free space are shown before it.
  The kinds of pictures are never separate choices.
- **Advanced** shows the movies alone: with or without them, and their size. The
  suggested size follows the current screen: the smallest preset whose 2:1 picture
  fills it without enlargement. Left and right change it.
- The light pictures are installed before the movies. If only the movies do not
  fit, **Download** installs the pictures and the movies wait.
- A full disk does not hide the offer. It shows how much space is missing.
  Nothing can be started while the free space is unknown; the window keeps
  asking for it.
- If the system does not start `ArcanumModern/hd/hd-media-helper`, for example because
  an archive tool dropped its permission to run, the window and the options say
  so. A package without the helper offers no download.
- **Play now** starts the game. The download goes on in the background and
  stops with the game; maps continue when they are next prepared.
- An unanswered or declined offer returns at the next start. **Skip and don’t
  ask again** ends it for that question.
- Once something is installed, a larger screen is offered its own movie size once,
  and so are the pictures. What is published after that is listed only in the options.

An agreed download that was interrupted continues at the next start without
asking. If it no longer fits on the disk, the offer returns with the missing
amount; choosing another size or refusing deletes what was received of it, but
never a preset that was complete before an update. A movie that is damaged at
its source ends the agreement, so it is not downloaded again at every start; ask
for it again here or in the options. A failed part shows its reason and **Try
again**.

Choices are stored in `modern-ui/settings.ini`: `SkipMapGeneration`,
`SkipHdOffer`, and `HdMoviesOffered`, a bit mask of the movie sizes already suggested
(1, 2, 4) and of the pictures (8).

The launcher makes the [same offer](launcher.md#hd-download-offer) before the game starts.

## In the options

The second page of **Options → Graphics** has one switch, **Improved graphics**, and
below it one row for each kind of file. No kind has a switch of its own: whoever
does not want one does not download it, or deletes it.

| Row | Button |
| --- | --- |
| **HD textures** | **Download all** takes the pictures and the movies in the shown size. The row says how much is missing and how much space is free. |
| **HD world** | None yet. The row appears only in builds with an HD world, once an installed pack is in use. |
| **HD artwork** | **Download**, **Cancel** with the progress, or **Delete**: portraits, story slides and the world map picture together. |
| **HD movies** | The same. The second button chooses the size: at first the one that is installed or on its way, otherwise the one for this screen. |
| **HD maps** | **Create** makes the local maps on this computer. |

- **Delete** asks for a second press. The player's own replacements are never deleted.
- Another installed movie size counts as complete, so **Download all** does not add one.
  A size agreed to earlier that is not complete goes on, even while another one is shown.
- The download goes on when the page is closed. New portraits appear in the running game.
- A refused offer changes nothing here. What is downloaded from here also continues
  at the next start if it was interrupted.

While **Improved graphics** is off, the game uses only original artwork and offers
nothing. Installed files stay and can be deleted; downloads need the switch. Separate
choices of earlier versions, for the kinds of pictures and for world textures, no
longer count.

## Files

| Path under `modern-ui/` | Content |
| --- | --- |
| `hd-movies/<preset>/<original name>.bik` | Installed movies; `<preset>` is `800`, `1080` or `1440` |
| `hd-portraits/<original name>.png` | Installed portraits, preset `portraits` |
| `hd-slides/<module>-<original name>.png` | Installed story slides, preset `slides` |
| `hd-worldmap/<module>-<tile prefix>.png` | Installed world map, preset `worldmap` |
| `hd-movies/*.bik` | The player's own replacements; never changed or removed |
| `hd-media/installed.json` | Movies the helper has put in place, with size and SHA-256 (legacy state) |
| `hd-media/pending-<preset>.json` | The change in progress; not yet proof that a movie is the helper's |
| `hd-media/unresolved-<preset>-<name>.json` | A change that waits until the player has moved an unknown file out of the movie's place |
| `hd-media/<preset>-<name>.<sha256>.removed` | Says that this movie of the helper is given up; empty or with the movie's content |
| `hd-media/wanted` | Presets agreed to and not finished |
| `hd-media/complete` | Presets that were complete once; `cancel` keeps their movies |
| `hd-media/<sha256>.part` | Partial downloads |
| `hd-media/partials` | Partial downloads the helper started; others are never touched |
| `hd-media/catalogue` | The signed source list that was accepted last, for all components |
| `hd-media/progress` | `stage preset done total` in bytes |
| `hd-media/helper.log` | Outcomes and errors, limited to two 64 KiB files |
| `hd-media/{portraits,slides,worldmap}/` | Independently owned state for each picture component: the same manifest, installed, wanted, complete, partials, pending notes, part and removal files, never movie state |

A movie preset is received and checked completely before any of its movies is put
in place; pictures are enabled one by one. The one exception is a preset that holds the same movie under two names:
the second is received after the first is in place. The session service must not
list such a preset; the helper refuses it.

A file is enabled only after its size and SHA-256 match. They are checked once
more right before the move, under the private `.part` name that the game does not
read, and again after the move, before the movie is recorded as installed. The
file stays open in between: Windows moves that very file, and nobody can write,
move or delete it until it is recorded. macOS and Linux move it by name and then
compare the file that arrived with the open one. If it was changed, it goes back;
if another file came along, that one is kept as `<sha256>.part.unknown`. The
earlier movie returns, the run ends with exit 1, and the next one goes on. This is
for accidents, not against a program of the same user that wants to interfere, and
it does not guard a recorded movie against later changes by its owner.
Files in a preset
folder that the helper did not install, or that were edited later, are kept and
count as installed; delete such a file to download the original again.

After an install a movie preset is exactly what its list says: a movie of the helper
that the list no longer has is deleted once all listed ones are in place, so
going back to an earlier list also undoes what the later one added. Until then
`needed` is at least 1.

The installed picture folders have no preset subfolder and also hold the
player's own files. Removing a preset deletes only what the helper installed.
Each picture component has its own separate store. Movie state remains exactly
where prior movie-only helpers expect it; no picture ownership or agreement is
written there. Only lock, progress, helper log and drive-test files are shared
at top level, and the same lock admits one mutating helper at a time. The
new helper also locks status refresh. An older movie-only helper can keep
operating on the legacy movie store without reading or changing the picture
stores; its old status refresh predates locking. New cache writes use an
exclusive separate temporary file. Simultaneous legacy/new refreshes are
supported only for the same pinned movie list; stop the old helper before
switching movie lists or downgrading across different pins. The new helper
checks the recorded bytes before applying the list but cannot lock an old
status refresh that uses a different pin. No migration from the earlier disposable mixed-list trial is
provided; a recognizable mixed store is refused.

Removal and updates stop without touching movies if `modern-ui`, `hd-movies` or
the preset folder is a link or junction. A file is deleted only while it is
still the one that was checked. A movie being updated, and on macOS and Linux
one being deleted, is first moved to `hd-media/<preset>-<name>.updating` or
`.removing`. After an interruption the next `install` or `cancel` puts it back,
and `remove` deletes it.

A movie belongs to the helper only after it was moved into place. Before the
move, `pending-<preset>.json` notes the identity of the file itself, not only its
content. After an interruption the movie is accepted only if it is that very
file with the listed content. That very file with other content was changed on the
way: it goes back to the state folder and the earlier movie returns. An identical
copy of the new movie, or any file that came while the helper's own were still in
their places, is the player's and is kept.

If an update has taken the earlier movie aside, or the new movie has left the state
folder without being recorded, and an unknown file is in the place, nobody can tell
whose it is. The helper then leaves that file and the earlier movie alone and notes
it in `unresolved-<preset>-<name>.json`. Only this movie waits: the others and other
presets are installed, and `cancel` works. The preset is not ready, `install` ends
with exit 1, and `helper.log` and `status` (`unresolved` in JSON) name the file. The
game may play that file. Move it away, and the next `install` brings the earlier or
the new movie; or `remove` the preset, which deletes the earlier movie and leaves
the unknown file. This also applies to a drive that gives a moved file a new
identity, if its content is not the listed one.

While any such note exists, the preset is not ready, even if the present list no
longer has that movie or the whole preset, and an agreement to it stays. `removable` includes earlier movies that lie aside.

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
version, mostly for FAT, exFAT, network drives and `ntfs-3g`. All component
state and installed preset folders must be on the very filesystem of the
shared drive-test folder; the helper compares open-directory filesystem
identities before caching or modifying the component, and checks handles
again before moves. A separately mounted state or target filesystem is
refused (exit 8); its ability to perform a non-clobbering move is not inferred
from the shared drive test.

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
ArcanumModern/hd/hd-media-helper status --game "$PWD" --component slides --refresh --json
ArcanumModern/hd/hd-media-helper install --game "$PWD" --component slides --preset slides
ArcanumModern/hd/hd-media-helper cancel --game "$PWD" --component slides
ArcanumModern/hd/hd-media-helper remove --game "$PWD" --component slides --preset slides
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

The game uses `--component media`: the portraits, story slides, world map and then the
movies, as one job. Each keeps its own state, one that fails does not stop the others,
and the first failure gives the exit code. Every choice is recorded before the first
download. `install` without `--preset` continues all that was agreed to, `--instead`
without a movie size gives up unfinished movies, and `--pictures-only` leaves them for
later. `status` names the source of each component in a line `component NAME SOURCE`.
A component that cannot be used is named in `helper.log` and missing from that answer. With `--source PLACE` the pictures
are expected in `PLACE/pictures/<component>/`.

All commands default to the legacy movie component. For pictures alone, use
`--component portraits|slides|worldmap` and that component's preset (same name).
`status --json` reports only the selected component; a listed complete preset
has `"needed": 0`. A component without a configured source is not offered.
If its source becomes unavailable, an already agreed install returns exit 5
and keeps consent and tracked partials. Checksum failure and a movie size
removed from a new movie list keep their existing meanings.

For textures, `status` reports `removable`: about the bytes that `remove` would free.
It is `null` when the record of installed parts is damaged, and absent when there is nothing.
The other components report it for each preset, and beside them the partial downloads of
an earlier list, which any `remove` of the component deletes.

## Sources and the file list

Each component has a separate immutable, versioned base and its own format-1
`manifest.json`. Movie bases list any of the legacy 800/1080/1440 presets;
picture bases list only their own preset. For example:

```text
movies-v1/manifest.json
movies-v1/800/50000.bik
movies-v1/1080/50000.bik
slides-v1/manifest.json
slides-v1/slides/arcanum-NAME.png
portraits-v1/manifest.json
portraits-v1/portraits/NAME.png
worldmap-v1/manifest.json
worldmap-v1/worldmap/arcanum-PREFIX.png
```

Slides and world maps carry the module name because modules reuse file names
for different pictures. Both are lower case. A portrait is named after the
64-pixel original, with its exact case, never the _b name.

Build the manifest from one component base only:

```sh
python3 tools/build-hd-media-manifest.py /path/to/movies-v1
python3 tools/build-hd-media-manifest.py /path/to/slides-v1 --component slides
```

Before publishing a movie base, check that every preset lists all ten movies of
the release. The builder itself accepts a partial folder:

```sh
python3 tools/check-hd-movie-list.py /path/to/movies-v1/manifest.json
```

It reads only the list, names every missing, unexpected or repeated movie and
exits with 1. `--preset 1080` checks one size.

The builder prints totals and SHA-256 as JSON and rejects a mixed base or unusable
file. The manifest format stays 1 (preset, name, byte count and SHA-256).
The compiled sources configuration is format 2, mapping component names
to lists of HTTPS mirrors. All mirrors for a component must pin the same
manifest hash. Missing component means not offered. Example structure
(the placeholders are illustrative, not configured sources):

```json
{"format": 2, "components": {
  "movies": [{"base":"https://example.org/movies-v1/", "manifest_sha256":"…"}],
  "slides": [{"base":"https://example.org/slides-v1/", "manifest_sha256":"…"}]
}}
```

Changing the compiled list requires a new immutable base/pin and build. Keep the
existing movie base and pin for the legacy helper; do not put picture presets in it.

### The signed catalogue

A signed catalogue takes the place of the compiled list, so that the project can
change sources and versions, go back to an earlier version or stop a component
without a new build. `tools/hd-media/catalogue.json` names whom a build trusts:
the public keys, the addresses of the catalogue (copies at different providers)
and the origins that a catalogue may name. **It is empty in this repository**, so
an ordinary build asks nobody and uses the compiled list as before.

The file is an Ed25519 signature in 128 hexadecimal digits, a line feed, and then
the signed bytes, at most 64 KiB in all. Before them, the text
`Arcanum Renaissance HD source catalogue` and a line feed are signed too, but not sent.

```json
{"format": 1, "revision": 3, "expires": 1830000000,
 "sources": {"format": 2, "components": {"movies": ["…as in the compiled list…"]}}}
```

- **When:** `status --refresh` and `install` ask all addresses at once, without
  following redirects, and take the highest revision. Nothing else asks.
- **Refused as a whole:** a wrong signature, an unknown format or field, an expired
  catalogue, an origin that is not approved, mirrors that pin different lists, a
  lower revision than the one kept or compiled in, and other content under the same
  revision. The one in force stays, and `helper.log` says why.
- **Contradiction:** if the highest acceptable revision arrives with two different contents,
  neither is used and nothing is downloaded this time, also not by the kept catalogue, which
  stays unchanged. A size asked for in that moment is not added to the agreed downloads, as it
  would be without a connection. Identical copies are normal, and a higher revision settles it.
- **Kept:** the accepted file replaces the earlier one under the lock, by a rename
  after a flush. `install` stops if it cannot be kept, since an older one could
  then be accepted later. It is checked again at each use.
- **Going back** is a higher revision that points to the earlier, unchanged base and
  pin. Like every other version it is only offered: the player starts the change.
- **Stopping:** a component without a source in the catalogue is not downloaded from
  anywhere, also not from the compiled list. Installed files, agreements and partial
  files stay. `status --refresh` then reports `none`.
- **Without a connection** the kept catalogue counts until it expires. After that, or
  if the kept file is damaged, nothing is downloaded until a good one arrives; the
  compiled list does not step in, because it may be what the project has stopped.
  Installed files play in any case. A computer whose clock is far ahead has no downloads.
- **The compiled list** counts while no catalogue has been kept, and in a build whose
  `catalogue.json` has a higher `revision` than the kept one. Set that number to the
  revision that the compiled list corresponds to.

An unknown component or field refuses the whole catalogue, so a later format needs an
address of its own; earlier builds keep the one they know. A trial source
(`--source`, `ARCANUM_HD_MEDIA_SOURCE`) ignores the catalogue.

Sign with OpenSSL 3, away from this repository. The private key belongs neither in
Git nor in the Worker or launcher, and it is not the Worker's session key:

```sh
openssl genpkey -algorithm ed25519 -out /private/place/key.pem
python3 tools/sign-hd-catalogue.py --key /private/place/key.pem --public
python3 tools/sign-hd-catalogue.py --key /private/place/key.pem --revision 3 --days 90 \
  --sources movies-v1.json --output catalogue
```

A private trial of the whole path needs a build of its own, which alone may use HTTP
on localhost. It trusts the file named when it is built; there is no such choice when it
runs. No release does this:

```sh
HD_MEDIA_STAGE_TRUST=/absolute/stage.json cargo build --locked --release -p hd-media-helper --features stage
```

`tools/hd-trial.py` does this for a whole game. `--from lab` downloads from Lab-01
through an SSH tunnel, `--from r2` from the production service over HTTPS. The trust
file names the source and must fit that choice. The game folder is only read: the
trial runs in a new copy of the same size, without earlier HD downloads and without
the setting that can point at the real saves folder. Players have no such choice.
`play` starts the game itself, not the launcher, which could install a public release
over the trial; a command of your own after `--` has to stay in the foreground as well.
Downloaded textures show from the next start of the copy, in builds that support them.

What the launcher sets is missing in a trial: a language pack needs `ARCANUM_UI_LANGUAGE`
and `ARCANUM_GAME_ENCODING` by hand, or its text looks wrong; the window size is the
game's own; and on Linux `SDL_RENDER_DRIVER=vulkan` gives the renderer players get.

```sh
python3 tools/hd-trial.py build --from lab --trust lab.json --output /private/helper
python3 tools/hd-trial.py prepare --from lab --trust lab.json --helper /private/helper --game /path/to/game --copy /path/to/trial
python3 tools/hd-trial.py play --copy /path/to/trial --host lab-01
```

A source with `"access": "session"` is the project's delivery service. Its base
ends in the version, `https://example.org/v1/packs/VERSION/`. The helper asks
`session` once with an empty `POST`, then gets the list as `parts/manifest.json`
and a movie as `parts/800-a0021.bik`, the preset and the name in lower case, with
the session in the `Authorization` header. It renews a session only when the
service answers `session_expired`. When the answer is `rate_limited`, an install
waits as long as `Retry-After` says, at most twice and at most 60 seconds in all
for one request (the session, the list or one part); a longer wait ends the run,
and `status` never waits. There is no common limit for a whole install: each later
request has its own minute. Any other refusal ends this run without another
source, and the next start asks again. That includes redirects, which are not
followed, every other status that is not a session or a part, with or without a
readable reason, and an unusable session. The one exception is 416 for the rest
of a partial file, which is then received from the start. A broken connection, or
a part with the wrong length or range, is retried as with any other source.
Each component is a version of its own and needs its own session: four for one status
with `--refresh`, and four more for the download that follows. A limit on new sessions
must allow at least 20 a minute from one address, or a player waits in between.
For trials: `session+http://127.0.0.1:8000/v1/packs/1/`.

For a disposable local trial, pass an absolute component base or localhost URL
using `--source`. The existing movie-only environment override also works:

```sh
ARCANUM_HD_MEDIA_SOURCE=/path/to/movies-v1 ./arcanum-modern
ArcanumModern/hd/hd-media-helper install --game "$PWD" --component slides --preset slides --source /path/to/slides-v1
```

A server without Range support restarts the interrupted file. A mirror that
supports Range resumes the same hash from accumulated bytes. A newer list for
the same component preserves installed or partial file content when its
preset/name/hash is unchanged. Other component files and state are never
reconciled by this command.

## Verification

These need neither game data nor a network:

```sh
cargo test --locked -p hd-media-helper
python3 -B tests/test_hd_media_manifest.py
python3 -B tests/test_hd_movie_list.py
cargo build --locked --release -p hd-media-helper
cmake --build build/linux-x64 --target check-hd-files
python3 -B tests/hd_files/check.py build/linux-x64/check-hd-files target/release/hd-media-helper --captures /tmp/hd-files
```

The last command drives the production window with a mouse, a keyboard and a
virtual gamepad against the real helper, and saves its screens at 1280 × 800.

## Adding another part

Portraits, slides and world map have independent helper sources and stores.
The window and the options show them together as HD artwork. The world map has no
published files yet; verify the helper via its component commands, without
claiming public picture delivery or physical device acceptance.

The cross-version synthetic check takes actual new and legacy movie-only
helper binaries compiled from identified commits:

```sh
python3 -B tests/hd_files/component_compat.py NEW_HELPER LEGACY_HELPER
# macOS: actual disposable separate-volume refusal, no administrator access
python3 -B tests/hd_files/component_volume.py NEW_HELPER
```

No real game, assets, remote sources or release is needed.

## World textures (private staging only)

Textures use a second signed catalogue, not an entry in the existing media
catalogue. A build may include `texture_addresses` in its trust configuration;
without them it reports `none` and makes no texture request. The signed texture
document uses format 1, its own revision and expiry, and an entry (or `null`),
with exact list and set hashes and the project's approved source origins. It
uses the same project keys but the distinct texture signature purpose. To sign
an already prepared entry object (or `null`) with a synthetic stage key:

```sh
python3 tools/sign-hd-catalogue.py --key TEST_KEY.pem --revision 1 --days 1 \
    --textures texture-entry.json --output texture-catalogue
```

Keep this output separate from the media catalogue. No production trust or
source is added here. The private stage trust can be compiled with the existing
`stage` feature; neither `--source` nor an environment source override selects
textures. With the actual helper in an isolated synthetic game folder:

```sh
hd-media-helper status --game DIR --component textures --refresh --json
hd-media-helper install --game DIR --component textures --preset textures
hd-media-helper install --game DIR --component textures  # resume consent
hd-media-helper cancel --game DIR --component textures --preset textures
hd-media-helper rollback --game DIR --component textures  # the set before this one
hd-media-helper remove --game DIR --component textures --preset textures
```

Status is `known`, `none`, or `cannot be said`; only `known` reports numbers.
`bytes` and `files` are the verified list totals for the parts. `received`, `free`
and `missing` are about transfers, not about unpacked files (`install_space` is
`unknown`); a part in the store counts as received. `installed` is the number of
parts in the store. `usable` is false when this build cannot read the set; then
`install` exits with 5 and downloads no part. `active` is the set, or the older
pack, that the game opens at its next start.

The list and `set.json` are rechecked before part requests, including when using
the cached catalogue. Texture transfers take their own private lock and probe moves
in the private state `modern-ui/hd-media/textures/`; the four media components keep
their shared lock and probe, and texture progress/logs do not overwrite theirs.

### What an install does

1. The set is checked by the rules of the game's reader, `hd_set.c`, and refused in
   a few more cases (nesting over 127 levels, real numbers from 9.2e18). Sizes
   that do not fit the known form of the transfer files are refused here as well:
   they may belong to a newer form. The good and
   bad sets in `tools/hd-media/testdata/sets.json` are given to both readers, and a
   test compares the reader level with `hd_set.h`.
2. Each part is downloaded, laid out in `modern-ui/hd-store/parts/PART_ID`, and its
   transfer file is deleted. A part that is in the store is not downloaded. Parts
   of the beginning of the game come first.
3. When the beginning is there, `modern-ui/hd-store/SET_SHA256/set.json` gets its
   place, and then `modern-ui/hd-store/active` is replaced in one step with
   `[new, old]`. A running game notices nothing; the next start opens the new set.
4. The rest follows. Places whose part is missing stay original.

An active set, or older pack, that is complete stays until **all** of the new one is there. A
switch after the beginning would take HD away from places that have it. So a part
of the new set that was published with an error keeps the old set until a corrected
release. If the active set has holes and the one before it is complete, that one
stays for `rollback`.

Agreement is kept in `wanted` until everything is there. `install` without a preset
then goes on, also after a stop at any step; `wanted` in `status` tells. `rollback` swaps the two sets of
`active`, clears the agreement, and uses only the disk. It refuses when the index
or a part of the beginning of the earlier set is missing.

| Situation | Result |
|---|---|
| The beginning does not fit, no HD set yet | Exit code 4 with the missing bytes, before any part |
| Less than 2 GiB would stay free during later downloads | Exit code 4. What is installed stays active; the next `install` goes on |
| A part was published with an error | Its transfer is kept and not downloaded again. In the beginning it prevents the switch; later the other parts still come, and the exit code is 1 |
| Something else is in the place of the pointer or the set | An error; it stays as it is |

The names of parts and sets that the helper publishes are recorded in `owned` in
the private state, before they get their place. After an update the recorded ones
that neither of the two sets of `active` needs are deleted.

### Removal and repair

`remove` needs no network. It ends the agreement, notes that it has begun, deletes
`active`, so that the next start of the game shows the original graphics, and then
deletes the transfers and the recorded parts, sets and reports. It prints the bytes
that this run has freed. On a full disk nothing can be written at first, so
the cached list and index and the transfers go, and then parts are deleted where they are, manifest
first, until there is room; a part without its manifest counts as damaged. After a stop the next `install` without a preset ends the removal;
an `install` with a preset is a new agreement and ends the note instead, once the
release is known. Each part leaves the store in one step, so it is
there whole or not at all.

What the helper did not publish stays. If the active set is somebody else's, it
stays active, and so do the parts it needs; `remove` says so. If such a set cannot be
read, no part is deleted and the exit code is 1.

The game leaves an empty file `modern-ui/hd-store/reports/PART_ID.quarantine` for a
part that it could not read. The next `install`, also without a preset, checks these
parts against their hashes. For a whole part only the report is deleted. Any other
is downloaded again, and replaced after the new transfer has been checked. The same
start brings back a lost index or a lost part of the beginning of the active set; a
missing later part waits for an agreement, as after a cancelled download. Without an
agreement only parts of the active set are repaired. Without
the network, or when the present release does not have the part, it stays reported
and the exit code is 5. In `status`, `damaged` counts the reported parts.

### Laying a part out

`tools/hd-media/src/part.rs` turns one verified transfer file into the folder
`modern-ui/hd-store/parts/PART_ID`. Its form is described in
[tools/arc-hd/README.md](../tools/arc-hd/README.md#transfer-files-of-a-set).

1. The whole file is checked against the list, then the manifest against the
   Part ID, then the manifest by the rules of the game, then the table of sizes
   and the numbers of `set.json`, then the free space. Nothing is written before.
2. Each image is checked in memory and written to the new folder `unpacking` in the
   private state. The manifest follows. When all files have reached the disk, the
   folder gets its final name in one step.

A part is therefore there whole or not at all. A leftover `unpacking` is deleted
and the part starts again; a part that is there is not touched. `install` deletes
the transfer file afterwards, and keeps it after a refusal.

| Refusal | Meaning |
|---|---|
| `checksum mismatch` | The transfer file is damaged. Another download helps |
| `this build cannot unpack the set`, `this build cannot read the set` | Not damage. A newer build is needed |
| `part ID was published with an error: …` | The bytes are the published ones. Another download does not help |
| `not enough disk space`, `the disk is full` | Not damage. Free some space and try again |

The manifests in `tools/hd-media/testdata/manifests.json` are given both to the
game's reader (`tests/hd_slice/manifest.py`) and to the helper. The helper refuses
two more things: an image that is named twice, and a name that Windows keeps for a
device.

The Lab publishing tool still needs the texture preset/raw-name support before
these synthetic checks can be taken as real service delivery evidence. The
Worker route is generic, but no deployment or R2 upload is covered here.

```sh
cargo test --locked -p hd-media-helper
python3 -B tests/test_hd_texture_signing.py  # OpenSSL 3, synthetic key only
```
