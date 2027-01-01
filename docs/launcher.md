# Renaissance launcher

The launcher is included in the Windows setup and in the Windows x64, Linux x64
and macOS ZIPs. Shortcuts, the macOS application and the Play scripts open
it. Starting the engine directly redirects to the launcher. A launch marker
allows the engine to continue after an update, an explicit skip or an offline
check; it is a routing convention, not authentication.

The window supports English, French and Spanish. Release notes come from the release provider and retain their original language. By default, the launcher waits
for **Play** so you can read the notes. Check **Launch the game automatically**
to start the game after a countdown, which the **Play** button shows. The launcher remembers your choice for
this installation. Each metadata check has a six-second timeout. The game has no separate update notification.

The window is the wide board of the game's menu: **Play** and **Game language** above, then
what the launcher is doing, and three tabs. A progress bar appears only while something
is being downloaded or installed.

- **News** shows the five latest stable releases, grouped by version. The launcher always opens it.
- **Improvements** has a card for the HD files and one for UAP or its Hotfixes. A red
  number on the tab counts the cards that ask something. The tab opens by itself only for an
  installation or a failure, and not while you write a feedback. Both cards ask at the same
  time, in any order.
- **Feedbacks** is described below.

On a large screen the window opens at 1170 × 806 instead of 900 × 620, except in the game
mode of a Steam Deck, where it fills the screen. Drag a window edge or corner to enlarge
it at its original 45:31 aspect ratio. The panel fits more text across and shows more
lines without enlarging the font.
The launcher follows each display's scale setting and shrinks to fit the
available desktop when you move it to a smaller screen.
Scroll with the wheel, arrow keys, Page Up, Page Down or the scrollbar.
The launcher formats Markdown headings, lists, emphasis, strikethrough and code.
Links show their destination as text. A click or a tap on one that begins with `https://` opens
it in the browser, unless the press was pulled away or the text has moved. Other addresses stay
text. The keyboard and the controller do not reach these links. No external images or HTML are loaded.
The notes remain available offline after loading once. Use the link above the notes to open the release history.

## The controller

Everything works with a controller, as well as with the mouse, the keyboard and a touch
screen. Its letters appear beside the keys with the first press, or at once in the game mode
of a Steam Deck, and go away when it is unplugged.

- **The cross or the left stick** moves the ring, **A** presses what is in it. The first press
  only shows the ring, except that **A** starts the game where **Play** has it.
- **Y** opens and closes the list of languages, **X** cancels the download of a language or
  presses **Try again**, **LB** and **RB** turn the pages, the right stick scrolls.
- **B** closes the list, a question in it or the privacy text. It never closes the launcher.
- While **Play** is grey, the ring waits on **Try again**, the language or the open page, and
  goes back to **Play** once that works again, unless you have moved it. After **Install** or
  **Try again** it stays there as long as another card asks, since **Play** would refuse that.
- **X** does nothing for half a second after its meaning has changed, so a second press of
  **Cancel** does not become **Try again**.
- With several controllers, the first one that was connected works, as in the game.
- A button that is held when the window opens or comes back is no press. Controllers with
  the layout of Nintendo press with their own **A**.

The launcher closes its window, and with it the controller, before the game starts.

## Answers to the improvements

- **Install** on a card installs that one. The other card keeps its question.
- **Play** starts the game and means "not now" for each card that was on the screen for at
  least a second. Nothing asks for them again, and they stay in **Improvements** with their
  **Install** key. A card that was not seen was not refused: its number stays, also at the
  next start. Closing the launcher is no refusal.
- No question holds the game. **Play** starts it from every tab, also during the update check,
  and what would have been asked after that waits for the next start.
- While the card of the patch asks, a line below **Play** says on the other tabs that the patch
  is best installed before a new campaign. It gives way to the line about the language if both do
  not fit. It holds nothing and is not a key.
- With **Launch the game automatically**, the countdown runs while the tab has its number, and
  its end refuses nothing. The game does not start by itself while an improvement is being
  installed, or while **Improvements** or **Feedbacks** is open.
- One job runs at a time. The patch and the languages come first: HD files that are being
  downloaded pause, go on by themselves afterwards, and keep what they have received.
- A card that cannot be installed says why: the edition of the game is not known to the
  patch, the patch in the game folder is not UAP 2.0.2 or was changed, macOS is too old,
  the drive is not safe for HD files, or their list could not be loaded. In the last case,
  open the tab again to retry.

## A language with the patch

The language packs need UAP 2.0.2 with Hotfixes 1.2.0. Before the patch is installed, its card
offers the language of the system together with it. **News** and the card say so below **Play**
in that language:

- **Install + Русский** installs the patch, then the language. **Patch only** installs the
  patch and is remembered as `declined-ru` in `modern-ui/language-packs`, where
  `declined-fr` already keeps the answer to the question about French. A choice in the list
  of languages is an answer to that question, too, and while it downloads, the card of French
  has no **Install**. **Play** refuses the
  card as before, and says nothing about the language.
- It is offered only for the English edition, if the pack will fit this version of Renaissance
  once the patch is there, and if the player has not chosen a game language, English included.
  With an `Arcanum5.dat` in the game folder no language is offered.
- In the list, such a language is marked **Needs UAP 2.0.2** or **Needs Hotfixes 1.2.0**.
  Choosing it opens the card with that language. If no patch can be installed, the reason is
  shown instead. Packs can also be updated, removed and imported while the question is
  open. A window of an older version has the page **Manage languages…** for that.
- If the patch fails, the language is not tried. If the language fails or is cancelled, the
  patch stays, and the language can be chosen again in the list.

A launcher and a window of different versions, as in the middle of an update, ask one
question at a time, and the game does not start by itself until it is answered.

## UAP and Hotfix preparation

Before starting the game, the launcher checks for an optional UAP 2.0.2 Base +
Race Mod installation or UAP Hotfixes 1.2.0. Nothing is installed without an explicit choice,
and an offer does not hold the game. Skipping a Renaissance
update does not skip this check. Closing an unanswered offer does not remember
a refusal. A failed preparation leaves manual game startup available. When you open
**Improvements**, the launcher also finds out what was refused before or is installed already.

The bundled UAP helper detects the game edition and preserves existing choices.
It downloads the UAP installer and the Hotfixes ZIP from the Renaissance CDN.
If a download fails or its size or SHA-256 checksum differs from the expected
value, the helper retries that file once from GitHub using the same checks.
It backs up saves before activating a completed overlay. With eligible English game files,
selecting ES also offers the [Spanish text pack](uap-es.md). The launcher
selects Spanish by default for all Spanish system language variants. Changing
the launcher language leaves existing game files intact. macOS automatic preparation requires
version 13 or later, as do the bundled extraction tools.

The initial check is logged in `modern-ui/uap-probe.log`; installation progress
and logs remain under `modern-ui/uap-en`, `modern-ui/uap-fr`, `modern-ui/uap-es` or
`modern-ui/uap-hotfix/en` and `fr`. Preparation is completed before the engine
starts and loads these overlays. HD map preparation remains in the game.

## HD download offer

After the update check, beside the question about UAP, the launcher asks once whether to
improve the graphics. Its card shows what is included, the download size and the free space,
and a key for each movie size and for no movies. The pictures are never separate choices.

- **Install** starts `ArcanumModern/hd/hd-media-helper`, the same helper as in the game. The
  bar shows its progress. **Play** stops it, and the game continues the download.
- A refusal is remembered as `SkipHdOffer=1` in `modern-ui/settings.ini`. The download stays
  available on the card and in the game under **Options > Graphics**.
- A failure shows its reason and leaves the game playable. What was received is kept, and
  the game continues with it. A drive that HD files cannot be installed on safely is
  remembered in `modern-ui/hd-unsafe-drive` with the folder of the game, so that the card
  offers them again when the game has moved.
- Movies that do not fit are left out, and the pictures are installed. The free space is
  read again before the download starts.

The launcher asks only if no HD file is installed or agreed to, the source answers
within ten seconds, **Replacement media** is not **Originals only**, and the display
size is known. Everything else, for example a
larger screen or an interrupted download, is left to [the window in the game](hd-media.md#in-the-game).
Both share the agreement and settings, so the game does not ask again. A package
without the helper offers nothing. The answer and the helper's exit code are in
`ArcanumModern/launcher.log`.

## Try again and an open game

When the update check, the update, the patch or the HD files have failed, **Try again** beside
the lines below **Play** repeats exactly that, once the question about the patch or about French has its answer. No second job begins beside another one, and the key is not there when
it would end the same way. The patch comes without another question, with the language that was
chosen for it. An update first lets the HD files pause; what they have received is kept. The
update itself is downloaded from the beginning.

**Play** while the game is open keeps the launcher and says so. It refuses no card and stops no
download. The launcher sees by itself that the game was closed. Then **Play** works again, and
nothing starts without it. Starting the launcher over the game or over another launcher shows a short message, or
writes to `ArcanumModern/launcher.log` that it could not be shown.

## Update boundaries

At startup, the launcher reads [the project configuration](https://cdn.arcanum-renaissance.org/launcher.json)
over HTTPS. Only newer stable releases from the configured source are eligible.
An unavailable or invalid configuration leaves the launcher offline. Cached news
and local preferences cannot redirect updates. The
launcher reads `renaissance-update.json` to find the ZIP for its operating system
and processor. It checks the index and ZIP against `SHA256SUMS.txt`, then
checks the archive size and the hash of `ArcanumModern/manifest.json` against
the index. The manifest identifies the target, version and exact files to
install, including the SHA-256 digest of each file.
Extraction rejects traversal, duplicate paths, links, oversized payloads and
paths outside the distributed mod resources. All downloads use HTTPS. Redirects stay on the same origin except for
GitHub downloads redirected to its approved asset hosts.

After a successful update, the launcher restarts automatically and resumes
game preparation without repeating the game update check. Turning off automatic
game startup keeps the new launcher open until you choose **Play**.

After the question about UAP, the launcher checks the catalogue for a
newer compatible version of your selected language pack. It verifies and
installs the update before starting the game. If the download or verification
fails, the installed files remain available. **Play without updating** skips
the automatic check. Disabled packs and local translations outside the
catalogue are left alone.

Game archives, saves, preferences, generated maps, UAP installation state and
custom portraits/backgrounds are outside the update paths. Existing files that
were never owned by the installed manifest are left in place. If one occupies
a required path, the launcher accepts it only when its checksum matches the
incoming file. A mismatch stops the update before installation. An obsolete
distributed file is removed only if it still matches its previous package hash.

A journal and complete file backups support rollback and recovery after an
interrupted installation. Executables remain present until their replacements
are ready. Windows runs a private cached copy of the launcher so it can replace
the installed launcher. It also runs the SDL renderer from a temporary
directory so the updater can replace both executables while the window is open.
Unix replacements preserve executable permissions.
Installation is not cancellable during replacement; downloading can be skipped.
A recovery failure stops game startup instead of opening an inconsistent install.

The launcher stores its language and automatic-start preference in
`modern-ui/launcher.json`, cached release text in
`ArcanumModern/launcher-release.json` and `ArcanumModern/launcher-history.json`, and diagnostics in
`ArcanumModern/launcher.log`. This log records update restarts and retains
one previous segment of up to 1 MiB. These files are local to the installation.
On all three platforms, renderer startup, stderr and exit timing are recorded in
`ArcanumModern/launcher-ui.log`, with one rotated `.previous.log` segment
(up to 1 MiB each). On Linux, a renderer crash triggers one software/X11 retry
unless `SDL_RENDER_DRIVER` was explicitly selected. Set
`RENAISSANCE_LAUNCHER_SOFTWARE=1` to use software rendering for the launcher
without changing the game renderer.

## Feedback

The Feedbacks tab sends a message of 10–2000 characters to the developer through
an HTTPS relay and Amazon SES. Enter an email address if you would like a reply.
Leave it blank to send only the message and launcher version. No save,
diagnostic log or installation identifier is attached. The launcher
pauses automatic game startup while this tab is open. An unsuccessful send keeps
both fields available for another attempt. A message that is not sent is kept in
`modern-ui/feedback-draft.txt` and is there the next time. The file holds the text only, never
the email address, and is deleted once the message is sent or emptied. The Privacy button
explains in the place of the message what is sent and what stays on the computer, and a second press brings the message
back. The GitHub button opens the project repository.

The recipient address and AWS credentials are not distributed in the launcher.
The service configuration lives in `tools/community-service/`; its deployment
and operational limits are described in that directory. No player statistics
are collected by this feature.

## Building and verification

`tools/build-launcher.py --target windows|linux|macos --output PATH` uses Rust 1.85+
and the shared Cargo lockfile. All three desktop packages include the
`renaissance-launcher-ui` CMake target linked with SDL. It draws with the Book and Heading
fonts and the pictures of the menu in `game/modern-ui`. It needs `Book.ttf`; without
one of the others it opens plainer. The launcher background is only for the windows of older launchers. All platforms package the renderer as
`ArcanumModern/launcher/renaissance-launcher-ui` for compatibility with older
updaters. Windows adds `.exe` to the temporary copy it runs. The Rust launcher handles updates,
preferences and game startup. The SDL child process only handles presentation
and input. Players need no separate SDL installation.

The two programs talk through private files in a temporary directory and the output of
the window. `state.txt` has the format of the first SDL launcher, so that during an update
one of the two can still be older. What is newer is in `state.txt.window`: a name and its
values on each line. It begins with the checksum of the `state.txt` it belongs to.
`tools/launcher/src/window.rs` writes it, and `read_extra()` in
`tools/launcher-ui/main.c` reads it. `tools/launcher-ui/export-signs.py` rebuilds the
brass signs of the website, Discord and GitHub.

Run `cargo test --locked -p renaissance-launcher` at the repository root. Tests cover verified downloads, corrupt
archives, personal-file preservation, rollback, interrupted recovery and Unix
permissions. Windows tests also exercise real file locks, self-replacement and
game arguments. Set `RENAISSANCE_LAUNCHER_PACKAGE` to a ZIP to verify the complete
distributed payload. Set `RENAISSANCE_LAUNCHER_BINARY` to test a complete
update and restart with the compiled launcher. On Windows this also tests
the bootstrap. Set `RENAISSANCE_ENGINE_BINARY` for the Windows engine redirect
test. These tests use disposable fixtures.

`tests/test_launcher_ui.py PATH_TO_RENDERER` exercises the SDL interface in the supported
languages without a desktop. `tools/launcher-ui/check.h` lists the steps that it can send. Release jobs run the launcher tests on their native
platforms, validate archive contents and permissions, and retain the installer
tests for shortcuts and uninstall behavior. macOS packaging signs the launcher,
renderer, engine and application bundle with ad-hoc signatures, then verifies
the bundle before creating the ZIP.

## Moving the update service

Upload [the public configuration](../tools/launcher/launcher.json) to the root of
the R2 bucket serving `cdn.arcanum-renaissance.org` as `launcher.json` (8 KiB maximum).
Keep this URL stable. Protect write access to the bucket and the release host.
The checksums detect damaged or inconsistent files. Anyone who can replace
the configuration or the entire release can distribute executable code.

The UAP helper uses two separate objects in the same bucket, independent of
`launcher.json`. Allow GET and HEAD without a query string on the three exact
paths. When updating a patch, keep older filenames available for existing launchers.

| CDN path | GitHub fallback |
| --- | --- |
| `/UAP2.0.2.exe` | [Ginko’s UAP mirror](https://github.com/ginkokun/arcanum-uap-mirror/releases/tag/uap-2.0.2) |
| `/uap-hotfixes-ce-1.2.0.zip` | [Dergash’s Hotfixes](https://github.com/Dergash/arcanum-uap-hotfixes/releases/tag/1.2.0) |

For a GitHub move, change `repository` to the new HTTPS project URL. The launcher
derives the releases API, download URLs and default catalogue from that URL.
For any other Git host, also specify a public HTTPS directory in `updates`.
This mode uses plain file downloads and works independently of the forge API.

```json
{
  "format": 1,
  "repository": "https://git.example.org/team/project",
  "releases": "https://git.example.org/team/project/tags",
  "updates": "https://files.example.org/stable/",
  "index": "renaissance-update.json",
  "checksums": "SHA256SUMS.txt",
  "catalogue": "https://files.example.org/stable/language-packs-2.json"
}
```

- Publish the stable ZIPs, index and checksums together in that directory.
  The optional `index` and `checksums` fields default to the names above.
  The index can include Markdown in a top-level `notes` string. Compute
  checksums after finalizing the index. Each metadata file is limited to 64 KiB.
- In directory mode, `releases` defaults to the project page and `catalogue`
  to `language-packs-2.json` in the same directory. Separate translation packs
  still use the repositories listed in the catalogue.
- Verify the new downloads before replacing the R2 object. Check the public
  response after publication and purge any stale cached copy. Keep the old
  release available until existing users have received a CDN-aware launcher.

### Keeping older launchers updatable

Use the default source for normal releases. If a future package needs a newer
updater, publish a bridge release that the old launcher can install first.
Keep the top-level format-1 source pointing to that bridge. The optional
`routes` array can then point newer launchers to a different feed.

```json
{
  "format": 1,
  "repository": "https://github.com/example/project",
  "updates": "https://files.example.org/bridge",
  "routes": [
    {
      "minimum": "3.0.0",
      "source": {
        "format": 1,
        "repository": "https://github.com/example/project"
      }
    }
  ]
}
```

In this example, the bridge directory serves the verified 3.0.0 packages,
index and checksums. Launchers without routing support use the top level.
A routing-aware launcher selects the highest minimum it meets using its own
build version. Each route supplies a complete source with its own defaults.
Keep minimum versions unique. All sources use the same HTTPS and integrity
checks. A successful update restarts the launcher, and the next regular
launch checks the new feed. Test both steps before changing the public file.

Run `cargo test --locked -p renaissance-launcher live_update_source -- --ignored --nocapture`
to check the public configuration, download the latest runtime for the current
platform and verify its manifest in a temporary directory without installing it.
