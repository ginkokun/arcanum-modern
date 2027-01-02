# Arcanum Renaissance

**English** · [Français](docs/README.fr.md) · [Deutsch](docs/README.de.md) · [Español](docs/README.es.md) · [Italiano](docs/README.it.md) · [Polski](docs/README.pl.md) · [Русский](docs/README.ru.md) · [Українська](docs/README.uk.md) · [日本語](docs/README.ja.md)

This English README is the full reference. The other guides cover installation,
controls and settings specific to each language.

An unofficial interface and gameplay mod for **Arcanum: Of Steamworks and
Magick Obscura**, based on
[Arcanum Community Edition](https://github.com/alexbatalov/arcanum-ce).

## Our goal

**The best possible original Arcanum experience in 2027 — in your language, on your platform.**

We love the original game. We want to play Arcanum the way we remember it from our childhood — on the devices we use today.

Renaissance is for players who want to experience Troika Games' Arcanum on modern hardware, not replace its original campaign with a collection of unrelated mods.

Our guiding principles:

- **Preserve the original.** Keep Troika's world, story, atmosphere and gameplay identity at the center. Fix bugs and consider restoring unfinished content only where supported by the original game or documented Troika material. Keep new, non-original additions optional and separate from the core experience.
- **Modern presentation.** Improve widescreen support, resolution, HD artwork and visual quality while respecting the original art direction and building on the existing engine.
- **Play in your language.** Aim for high-quality, complete localization; contributions from translators and native speakers are welcome.
- **Modern quality of life.** Adopt useful RPG interface and control conventions without changing the original adventure; give players control over enhancements and aim to keep a classic experience available.
- **Play on your platform.** Aim for Windows, Linux, Steam Deck, and macOS (Intel and Apple Silicon), with keyboard, mouse and controller support.
- **Easy to get started.** Aim for a simple launcher-based installation for the player's own Steam or GOG copy, with clear options for installing, configuring and removing enhancements.

These principles describe the project's direction; see the features, installation instructions and language-pack documentation below for current availability.

[Discord](https://discord.gg/QNAjr6fHVf)

## Windows Quick start

Download the [installer](https://github.com/adraenor/arcanum-modern/releases/latest/download/ArcanumModern-windows-x64-setup.exe), select your Arcanum folder, and launch the game from the "Arcanum Renaissance" desktop shortcut. Check the Installation guide for more details and operating systems. Windows SmartScreen may warn that Arcanum Renaissance is from an unknown publisher because its executables are not yet digitally signed

## Features

- Switch between real-time and turn-based combat mid-fight. Control companions
  directly, preview actions, see HP changes above characters and review the combat log.
- Native gamepad support for movement, combat and menu navigation, with radial shortcuts and vibration feedback.
- New **Expert AI** for allies and enemies: plan sequences of moves, attacks and spells.
- Redesigned HUD, character sheet, inventory, trading, dialogue, journal, maps,
  spell and skill panels, save/load menus, and display options.
- Custom portraits imported during character creation or from your
  hero’s in-game character sheet, with cropping, zoom, and automatic conversion
- Custom backgrounds in character creation
- Interactive voiced tutorial on a dedicated island
- Zoom the world, pan with the keyboard or middle mouse button, or use Follow Camera to move your character with WASD.
  Remap your keys and play in windowed, desktop fullscreen, or exclusive fullscreen mode.
- Inventory search, categories, equipment comparison, item details, stack
  transfers, and two banks of ten personal quick slots per controlled character.
- Integrated **AID descriptions in English, French and Spanish** for the Arcanum
  campaign: item effects, strength requirements, quest and crafting tags,
  offerings, and gifts.
- Independent companion positioning, regrouping, and control outside combat.
- Check the journal to see where your companions are waiting.
- Improved trap avoidance for your party.
- Select automatic level-up schemes for your character and companions.
  Choose None for a companion to assign their available points yourself.
- Equal combat XP for the hero and living companions at the end of each fight,
  with adjustable XP gain and an optional level cap.
- Three rotating autosaves before and after combat and before eligible area
  transitions
- Journal search, quest filters, favorites, quest tracking, and personal map notes.
- Zoomable local maps with exploration fog, localized labels, every place you have found in town, and route planning without a waypoint limit.
- Longer-distance pathfinding for zoomed-out movement and local-map routes with fewer automatic waypoints.
- Books, letters, newspapers, inscriptions, telegrams and floating dialogue
  using the installed game's text, plus playback of its original cinematics.
- Optional unlimited companions; disabled by default. Recruitment conditions apply.

Game text follows the installed edition or the [selected language pack](#optional-language-packs).

### Player housing

Edwin Harrow, in the office inside Tarant Town Hall, sells a furnished woodland house for 10,000
coins. The house is on the main map and supports storage in existing saves.
See [player housing](docs/housing.md) for the catalogue and content authoring.

### WorldEd and ScrEditor

On Windows x64, open **Tools** in the launcher and choose **Download both**.
Then launch **WorldEd** or **ScrEditor** from the same tab. **Editor guide**
opens the HTML presentation in your browser, even before installation.
For a standalone installation, [download the editors](https://github.com/adraenor/arcanum-modern/releases/latest/download/worlded-renaissance-win.zip)
and extract the entire ZIP.
Use [WorldEd](tools/worlded-renaissance-v2/docs/users/README.md) to create a
module, change the campaign or design a [house for Edwin Harrow](docs/housing.md#creating-a-house).
Use [ScrEditor](tools/screditor-renaissance/docs/users/README.md) for scripts
and dialogues. Both editors [build on Windows, Linux and macOS](docs/worlded-build.md).
[ART Editor](docs/art-editor.md) is a separate download for sprites and animations.

## Installation

You need your own **Arcanum 1.0.7.4** installation. Downloads contain the mod;
original game files are required separately. Close the game before installing
or updating, and use a writable game folder.

Download the package for your platform from
[Releases](https://github.com/adraenor/arcanum-modern/releases/latest).

| Platform | Install and launch |
| --- | --- |
| Windows x64 | Run [the setup](https://github.com/adraenor/arcanum-modern/releases/latest/download/ArcanumModern-windows-x64-setup.exe) and select your Arcanum folder. Launch from the desktop or Start menu shortcut. For the ZIP, extract into the game folder and run **Play Arcanum Renaissance.bat**. |
| macOS Apple Silicon | Requires macOS 11 or later. Extract the arm64 ZIP into the game folder and open **Arcanum Modern.app**. |
| macOS Intel | The build targets macOS 13 or later. Extract the x86_64 ZIP into the game folder and open **Arcanum Modern.app**. |
| Linux x64 | Extract the ZIP into the game folder and run **Play Arcanum Renaissance.sh**, or enter `./"Play Arcanum Renaissance.sh"` in a terminal there. |

Installation preserves the original executable, saved games and personal settings.
Back up your saves before changing engines or installing game patches.

### Optional language packs

With the English edition, install **UAP 2.0.2** and **Hotfixes 1.2.0** from the launcher.
In **Game language**, choose [Français](docs/README.fr.md), [Deutsch](docs/README.de.md),
[Español](docs/README.es.md), [Italiano](docs/README.it.md), [Polski](docs/README.pl.md),
[Русский](docs/README.ru.md), [Українська](docs/README.uk.md) or [日本語](docs/README.ja.md).
An **Installed** entry switches immediately; **Download** installs and selects
the pack. If a language is missing, choose **Refresh** at the end of the list.
The launcher sets the encoding automatically. The French and
[German](https://github.com/adraenor/arcanum-renaissance-german-pack) packs include campaign voices.
German is available from Renaissance 2.8.0 and includes subtitles for films and ending slides.
Japanese requires Renaissance 2.8.1 or later and includes Japanese subtitles with English audio.

To import a ZIP offline, choose **From a ZIP…** at the end of the list, put the
file in the folder that opens (`modern-ui/language-packs/`) and choose it in the
list, then select its language. If a newer version of a pack is published, its row
offers the update. Installed packs work offline. Select **English** or
**Français** marked **Original edition** to play without an overlay. If the
older Spanish overlay is on disk and no managed Spanish pack is installed,
**Spanish (existing installation)** switches back to it without a download.
To uninstall a pack, press the bin in its row and confirm with **Remove**. The original game and saves stay in place. See the [translator guide](https://github.com/adraenor/arcanum-modern/blob/main/docs/language-packs.md).

### Manually installed translations

These settings apply only to translations installed outside the launcher.
Check compatibility with [UAP and Hotfixes](#unofficial-arcanum-patch-uap)
before using a manual translation. The launcher installs these patches
automatically on supported installations without saves.

Close the game. Open or create `modern-ui/settings.ini` in the game folder.
Keep a single `GameEncoding` line with no section header. Use plain text
without a byte order mark. For Russian and Ukrainian translations distributed
in Windows-1251, add the following line.

```ini
GameEncoding=windows-1251
```

If the translation's MES and DLG files use UTF-8, use `GameEncoding=utf-8`
instead. For Central European Windows-1250 files use `GameEncoding=windows-1250`.
Restart the game and check a dialogue and character name in the modern UI.
English, French and Spanish installations use Windows-1252 by default. The environment
variable `ARCANUM_GAME_ENCODING` overrides the file for the current launch.
Use the same encoding when reopening saves with non-ASCII names.

If you moved from such a translation to a UTF-8 one, add the old encoding on a
second line. Accepted values are `windows-1250`, `windows-1251` and `windows-1252`.

```ini
GameEncoding=utf-8
LegacyGameEncoding=windows-1251
```

Hero names, save descriptions and map notes typed earlier are then shown correctly.
Your saves are not rewritten; a map note is stored as UTF-8 only after you change it.
The setting is for the whole installation, so names from saves made in a third
encoding can still look wrong. The variable `ARCANUM_LEGACY_GAME_ENCODING`
overrides it for the current launch. The launcher sets this variable itself for
its own UTF-8 language packs.

### Updates

**Updating from 2.5.1 or earlier** requires one manual installation. Close the game
and launcher, then run the latest Windows installer or extract the [ZIP for your
platform](https://github.com/adraenor/arcanum-modern/releases/latest) into your
existing Arcanum folder. Keep your saves and settings. From 2.5.2 onward, use
the launcher to update.

The Windows setup and all platform ZIPs include the Renaissance launcher.
Desktop shortcuts, the macOS application and the Play scripts open it. It downloads
and installs newer stable releases before starting the game. Release notes are
displayed in a scrollable panel in their published language. The **News** tab
preserves Markdown formatting. Drag a window edge or corner to enlarge the
launcher. The panel shows more lines at the same text size.

By default, the launcher waits for you to press **Play**. Check **Launch the game
automatically** to start after the countdown. The launcher remembers your choice.
Choose **Play without updating** to use the installed version. An unavailable connection does not prevent playing. Updates preserve
saves, settings, custom portraits and backgrounds; failed installations are rolled
back. Opening the game executable directly also opens the launcher. The game
itself does not check for updates.

### Crash reports on Windows

Unhandled engine crashes create local reports in `ArcanumModern/CrashReports`
inside the game folder. If that location is not writable, reports go to
`%LOCALAPPDATA%/ArcanumRenaissance/CrashReports`. Keep the `.txt`, `.dmp` and
available `.manifest.json` files together when reporting a crash, and include
what you were doing. The minidump records thread stacks, registers and loaded
modules; it may contain fragments of process data. Nothing is uploaded
automatically. Forced termination, power loss and crashes before engine startup
may leave no report.


### Local maps

Use the compass beside the zoom controls to show or hide world travel zones.
A blue route endpoint means you can resume world travel there.

When HD maps are missing, Renaissance asks whether to generate them from your
game files. Allow about **8 GB** for Arcanum and Vormantown, plus temporary
working space. Choose **Play now** to use the original maps or **Skip and don’t
ask again** to hide the prompt.

Start or resume generation from **Options → Graphics → Improved graphics → Manage
files…**, under **Local maps**. Completed tiles are reused. If preparation fails, check `modern-ui/.map-work/generation.log`
in the game folder.

### Unofficial Arcanum Patch (UAP)

**Future releases will require [UAP 2.0.2](https://terra-arcanum.com/drog/uap.html)
with Base, Race Mod and [Dergash’s Hotfixes 1.2.0](https://github.com/Dergash/arcanum-uap-hotfixes).**
The launcher checks the installed game files and the active Arcanum save folder,
including an external folder if you selected one.

- **No saves.** The launcher installs missing patches automatically on supported
  English and French editions. Allow about 485 MB for the full download and
  2 GB of temporary space.
- **Existing saves without UAP.** Choose **Install and convert**, then load a
  copy marked **UAP**. The launcher keeps the original slots and writes a
  conversion report under `save-backups/before-uap-…/migration/`. If no save
  can be converted, the patch stays inactive. **Without UAP** postpones the
  decision for this session only.
- **Existing UAP installation with saves.** The launcher offers missing
  hotfixes separately when it recognizes the installation.

**Conversion is experimental.** A converted save can load successfully and
still have a blocked quest or a different ending. Starting a new campaign
with UAP is the safest option. See the installation and recovery guides for
the [English edition](docs/uap.md) and [French edition](docs/uap-fr.md).

## Controls

Choose an AZERTY or QWERTY preset or customize controls in **Options → Key bindings**.

| Action | Default |
| --- | --- |
| Inventory / journal / character sheet | I / L / C |
| Map | G |
| Spells / skills / schematics | M / K / T |
| Rest | H |
| Stealth / pickpocket | Shift + H / P |
| Ready / unready weapons | R |
| Last active shortcut | Shift + A |
| Aim for head / arms / legs | Hold `,` / `.` / `/` (`;` / `:` / `!` on AZERTY) while attacking |
| Switch between real-time and turn-based combat | Space |
| End turn | E |
| Move (follow camera) or pan (free camera) | WASD or ZQSD on AZERTY. Arrow keys also pan. |
| Hide or restore the HUD in either camera mode | U |
| Slide the view (free camera) or a map | Hold the middle mouse button and move the mouse |
| Previous / next party member during exploration | `[` / `]` (the same physical keys on every layout: `^` / `$` on AZERTY) |
| Zoom the world or a map | Mouse wheel |
| Use a quick slot | 1–0 |
| Assign a quick slot | Hover over an item, spell or skill and press 1–0, or drag it to the bar |
| Second quick-slot bar | Hold Shift while using or assigning a slot |
| Next / previous character in the inventory or character sheet | Tab / Shift + Tab, or click a portrait |
| Item menu: equip, read, use, send or drop | Right-click an item in your own inventory |
| Sort inventory / transfer a stack | Middle-click / Shift-click |
| Interact with scenery / attack it in combat | Left-click / Alt + left-click |
| Choose a dialogue answer | 1–5, also on the number pad with Num Lock on |
| Close panel | Escape or Space |
| Open pause menu | Escape |

**Inventory.** Switching weapons keeps their shortcuts in place. Potion and scroll
shortcuts reactivate when you restock. **Transfer all** moves bag contents to
or from a companion or container, leaving equipped and immovable items in place.
When trading, select **Sellable** to see which items the merchant accepts.
Items marked **!** cost more gold than the merchant has. Each shop has its own
buying list. For example, inventors normally buy pocket watch parts and
eyeglasses but decline Eye Gear. Expert Haggle bypasses these lists.
Outside combat, press Tab or click a portrait above the window to go through your
party's inventories. The search and filter stay in place. Put down any item you are
holding first. Closing the panel returns control to the character you had selected.
The character sheet works the same way and stays on the open tab. Points already
spent are kept, as when you close it. To change your hero's portrait while you
have companions, click **...** on it.

Right-click an item to equip, take off, read or use it, send it to another party
member, or drop it. The main action opens under the pointer, so a second click
runs it. A greyed name cannot take the item, and the reason is shown beside it.
Items cannot be sent during combat. In trades, containers and shared inventories,
right-click still moves the item. With a controller, press **X / Square** for the same
menu: move with the D-pad or left stick, choose with **A / Cross**, close with
**B / Circle**. **Y / Triangle** still equips or uses the item directly.

You can also drag an item onto a portrait above the window to give it to that
person. The bar under each name shows their load. Anyone who cannot take the item
is greyed. When the names do not fit, point at a portrait to read one.

A triangle on an item means a penalty for the character shown, such as too little
strength for a weapon. A barred red circle means that character cannot use it, for
example armor of another size. A companion's belongings are judged for that
companion. Highlight the item to read the reason. A refused item also explains why
where you dropped it.

**Companions.** Click a portrait to control a companion during exploration
and real-time combat. A grouped companion leads the party, including your
hero, while selected. Outside combat, click `=` to detach or `/` to regroup
without changing selection. To return to your hero, click their portrait at
the top left or click the selected companion again. Outside combat, you can
also right-click the ground. While aiming a spell, skill or item, click a portrait,
your hero’s included, to target that character. With a controller, point at it with the
right stick and press **A / Cross**. Right-click a familiar’s portrait to give orders
or dismiss it permanently.

**Combat** starts in turn-based mode. Use the initiative bar to switch between
allies with consecutive turns and action points left. Point at an enemy’s portrait
with the mouse or right stick to highlight them and preview the attack cost.
Click or press **A / Cross** to attack or use the selected spell, skill or item.
If the enemy is off screen, the first press brings them into view. Right-click
or press **Y / Triangle** to center the camera without acting.
**End turn** (the green arrow) affects only the selected character. During turns, two round
buttons in the panel are lit when on: **manual companions** (off lets the combat AI play them) and
**turn-based combat** (off is real time, also **Space**). Point at a button to read what
it does; with a controller, use the right stick and **A / Cross**, or **L3** to end the
turn. In real time, the other companions act on their own. Returning to turn-based
combat resumes the round with the same initiative order and remaining action points.
You control the selected companion when their turn comes, even with manual companions
off. Your save remembers both settings.

During turns, the bar above the quick slots shows the action points of whoever acts:
green stays after the action, orange is its cost, red is missing. A cost in brackets
belongs to an action that is not possible; the panel says why in red.
Moves, attacks, spells, and using or picking up something in the world show their cost
first; skills and inventory items do not. With a controller, the cost is that of what
**A / Cross** would do.

During turns, pointing at an enemy shows your chance to hit on a **bullseye**, with a
symbol for each condition that lowers it: low strength for the weapon, range,
distance, cover, light, injuries, a blocked shot, or conflicting magick and
technology. Move the pointer onto that panel to read what a symbol or the bullseye
means; **Escape** returns to your character. Choose **Body, Head, Arm or Leg** there to
aim every attack on that enemy until you choose again or the turn ends. With a controller, point at the
enemy or select them with R3, move the right stick to the panel and press **A / Cross**.

The **Combat log** shows conversations and fights in the order they happened, while
exploring and in both kinds of combat. Its button appears above the bar once there is
something to read. It is not part of a save: it starts empty when a game is loaded.
Drag its borders to resize it. With a controller, point at the button or a border with the
right stick and press **A / Cross**; hold it on a border and move the stick to resize.

**Expert AI** is optional in single-player combat. It plans action sequences in
turn-based mode and reassesses threats between actions in real time. The first launch
offers to enable it for both sides. Press Escape to decide next time. In the
gameplay options, change **Enemy AI** and **Ally AI** independently without
changing game difficulty. Automatic companions can switch weapons and spend
their own supplies, including rare consumables. Recognized quest items and
scripted items are excluded from automatic consumption. Use manual control
to save a particular item for later.

**Maps and journal.** Drag with the left or middle mouse button to pan. Use **Note** to mark a spot by clicking or
entering coordinates. In the journal, star a quest to mark it as a favorite
or pin it to track it. The [Companions chapter](docs/companion-journal.md)
shows each companion’s status and last known location.

### Controllers and Steam Deck

**Confirm / Back** defaults to **Auto**, which detects the controller layout.
To swap buttons or adjust vibration, stick dead zone and pointer speed, open
page 2 of **Options → Key bindings → Gamepad**. Prompts and the tutorial
follow your button layout.

During exploration, a gold outline marks the object you can interact with.
In combat, a red outline marks your selected target.

| Xbox / PlayStation | Action |
| --- | --- |
| Left stick | Tilt to walk, push fully to run, or navigate panels |
| D-pad | Navigate panels or open the journal (↑), character sheet (←), map (→) or inventory (↓) |
| Right stick | Point at objects, targets or map locations |
| A / Cross | Confirm or interact with the object ahead or under the pointer |
| B / Circle | Cancel or go back |
| X / Square | Open inventory. On an item in your own inventory, open its menu: use, assign a quick slot, send or drop. In trades, containers, spells and skills, assign a quick slot. |
| Y / Triangle | Ready weapons, equip or remove gear, use or transfer an item, or open orders from a companion’s portrait |
| Hold LB / L1 | Open quick slots. Hold LT / L2 for the second bar. |
| Hold RB / R1 | Open the menu wheel |
| Left stick click (L3) | Switch party members during exploration, take all loot from a container or corpse, or end your turn in combat |
| Right stick click (R3) | Cycle visible targets |
| LT / RT (L2 / R2) | Zoom the world or map. In inventory, cycle item categories. |
| LB / RB (L1 / R1) in inventory | Switch party members outside combat. Scroll when looting or trading. |
| LB / RB (L1 / R1) on the character sheet | Switch party members. RT / R2 goes to the next section. Alone, LB / RB change section. |
| LT / L2 on the character sheet | Hold and press left to remove a point or right to add one. Release the direction between adjustments. |
| LB / RB (L1 / R1) in other panels | Cycle menu choices, tabs, journal chapters or schematic disciplines. Turn pages in key bindings. |
| Start / Options | Pause menu |
| Back / View | Open the journal or skip an optional gamepad tutorial lesson |

When an NPC opens your inventory for identification or repair, highlight an item
to see the price. Press **Confirm** on the item to pay for the service.

Use either stick to select a wheel option, then release the shoulder button to confirm.
On Steam Deck, choose a **Gamepad** layout in Steam Input and press **Steam + X**
to open the on-screen keyboard.

## Preferences and saves

The game remembers **Compare equipment** in the inventory, **Show notes** on
the map and the journal’s **Favorites** filter across characters and restarts.
Your notes and favorite entries stay separate for each character. Opening a
tracked quest temporarily shows all quests until you reopen the journal.

In **Options → Graphics**, set **Camera mode** to **Follow Camera** to keep
your character centered or **Free** to pan manually. In turn-based combat,
the camera follows the active character.

Set **Replacement media** to **Originals only** to use the game's original
portraits, inventory icons, story slides and cinematics. **When available** uses
installed replacements by default. The Renaissance death screen stays in both cases.

Replacement story slides are PNG files in `modern-ui/hd-slides/`, named
`<module>-<slide>.png` in lower case, for example `arcanum-tale.png` for `slide\Tale.bmp`
of the main campaign. They need the proportions of the original, at most 4,096 pixels
on a side. A file that cannot be used leaves the original slide.

Turn on **Subtitles** in **Options → Visual effects and messages** for
cinematics and ending slides. The game uses subtitles from the selected
[language pack](docs/language-packs.md#3-translate-the-text), then the
campaign, and falls back to English.

In **Options → Graphics** (page 2), choose **Dialogue background**:
**Wood** keeps the standard dialogue panels (default), while **Transparent**
shows outlined dialogue text and answers directly over the scene. The
speaker's name, answer controls and scrolling remain. The preference is
saved between sessions.

**Text size** adjusts the HUD, dialogues, descriptions and journal.
**Button label size** scales labels separately. Both range from 75% to 150%
(default 100%). The journal’s **A− / A+** controls adjust reading size only.
Long labels wrap or show their full text on hover. The original interface (F9)
keeps its native fonts.

In **Options → Game**, choose the progression rules for single-player games.
Changes from the main menu set defaults for new games. Changes during play
are stored with your next save. Older saves start uncapped at 100% XP gain.

- **Level cap** defaults to **50**. Choose **100** or **Uncapped** to keep
  leveling. Characters at or above the cap keep their levels and points but
  earn no further XP until the cap is raised above their level.
- **XP gain** ranges from **25% to 200%** in steps of 25 percentage points.
  The default is **100%**. The game applies
  the rate to combat and quest rewards after difficulty and background
  modifiers. Fractional points carry over to the next reward.

| Path relative to the game folder | Contents |
| --- | --- |
| `modern-ui/settings.ini` | Interface and gameplay preferences |
| `modern-ui/graphics.ini` | Display mode and resolution |
| `modern-ui/media.ini` | Replacement media preference |
| `modern-ui/keys.ini` | Keyboard and inventory sorting bindings |
| `modern-ui/gamepad.ini` | Controller settings |
| `modern-ui/notebook-*.txt` | Favorites, tracked quests and map notes per character |
| `arcanum.cfg` | Engine and game settings |
| `modern-ui/save-directory.txt` | Selected save directory |
| `modules/<module>/Save/` | Default save directory for each campaign |

You can edit the suggested area name and timestamp when creating a save.
In **Options → Game → Save directory**, choose where Renaissance stores manual
saves and autosaves. You can move existing saves or leave them in their current
folder. Each campaign has its own subfolder. Choose **Default location** to
return to the game's save folders. If filenames conflict, the move stops and
the original saves stay available.

Autosaves run when the game permits saving; dialogue, menus and some transitions
can defer or skip them. Notebook files are independent of saves: loading an
older save does not restore older notes. Keep both when moving an installation.

In **Options → Game**, **Companion auto-pickup** controls whether companions
spontaneously collect items and search junk piles. It is enabled by default;
turning it off preserves explicit pickup orders. This option applies in single
player and is saved between sessions.

## Compatibility

- Keep your original saves if you plan to return to the classic game. Saves made
  with [UAP](#unofficial-arcanum-patch-uap) may depend on its data.
- The game uses its original sprites and terrain artwork.
- Do not apply the original High Resolution Patch to the Renaissance executable.
- AID descriptions cover the Arcanum campaign and UAP. Item rebalance mods may
  make their reference statistics inaccurate. Other campaigns use their installed
  descriptions. Quest tags remain after quest completion.
- Intel macOS, mobile platforms, multiplayer and engine patches beyond the
  documented UAP options are not validated.
- F9 switches between the modern and original interfaces outside tactical combat.

## Video

[Watch the presentation video](https://www.youtube.com/watch?v=O50LVRPCGFI). 

## Screenshots

| Tactical combat | Exploration | Local map |
| --- | --- | --- |
| [![Edmund and Virgil face two wolves at the crash site, with a move costing eight action points](https://raw.githubusercontent.com/adraenor/arcanum-modern/main/website/media/thumb/combat.webp)][shot-combat] | [![Edmund and Virgil outside Tarant Town Hall](https://raw.githubusercontent.com/adraenor/arcanum-modern/main/website/media/thumb/streets.webp)][shot-streets] | [![A route with three waypoints plotted through the streets of Tarant](https://raw.githubusercontent.com/adraenor/arcanum-modern/main/website/media/thumb/map.webp)][shot-map] |

| Character sheet | Journal | Gamepad controls |
| --- | --- | --- |
| [![Edmund’s character sheet showing attributes, resistances and combat skill ranks](https://raw.githubusercontent.com/adraenor/arcanum-modern/main/website/media/thumb/character.webp)][shot-character] | [![The journal filtered to quests in progress, with controls to track a quest or mark it as a favorite](https://raw.githubusercontent.com/adraenor/arcanum-modern/main/website/media/thumb/journal.webp)][shot-journal] | [![Gamepad menu wheel with Maps selected and button icons for release and cancel](https://raw.githubusercontent.com/adraenor/arcanum-modern/main/website/media/thumb/controller.webp)][shot-controller] |

| Inventory | Trading |
| --- | --- |
| [![An enchanted sword compared with the equipped sword, with options to equip it, send it to Virgil or drop it](https://raw.githubusercontent.com/adraenor/arcanum-modern/main/website/media/thumb/inventory.webp)][shot-inventory] | [![A merchant’s prices in Shrouded Hills, with an old flintlock pistol selected](https://raw.githubusercontent.com/adraenor/arcanum-modern/main/website/media/thumb/trade.webp)][shot-trade] |

| Woodland House — exterior | Woodland House — interior |
| --- | --- |
| [![Woodland House on the main map](docs/screenshots/house-exterior.webp)](docs/screenshots/house-exterior.webp) | [![Furnished Woodland House with storage](docs/screenshots/house-interior.webp)](docs/screenshots/house-interior.webp) |

[shot-combat]: https://raw.githubusercontent.com/adraenor/arcanum-modern/main/website/media/combat.webp
[shot-streets]: https://raw.githubusercontent.com/adraenor/arcanum-modern/main/website/media/streets.webp
[shot-map]: https://raw.githubusercontent.com/adraenor/arcanum-modern/main/website/media/map.webp
[shot-character]: https://raw.githubusercontent.com/adraenor/arcanum-modern/main/website/media/character.webp
[shot-journal]: https://raw.githubusercontent.com/adraenor/arcanum-modern/main/website/media/journal.webp
[shot-inventory]: https://raw.githubusercontent.com/adraenor/arcanum-modern/main/website/media/inventory.webp
[shot-controller]: https://raw.githubusercontent.com/adraenor/arcanum-modern/main/website/media/controller.webp
[shot-trade]: https://raw.githubusercontent.com/adraenor/arcanum-modern/main/website/media/trade.webp

## Build and contribute

See the [development guide](docs/development.md#build-from-source) for build
requirements, platform commands, packaging and tests, and the
[repository guide](docs/repository.md) for the source layout. On Linux, `./build.sh`
compiles and installs the executable into `game/`. Supply your own game files
to run it.

## Credits and licenses

Arcanum was created by **Troika Games** and published by **Sierra**. Renaissance is unofficial and includes
no original game data in its standard packages.

- **Arcanum Community Edition**, by **Alex Batalov and contributors**.
  Renaissance includes and modifies its engine source, based on
  [revision `a7ff41b300ef712f0e7d088183a3d08957110cdd`](https://github.com/alexbatalov/arcanum-ce/commit/a7ff41b300ef712f0e7d088183a3d08957110cdd).
  See the included [Sustainable Use License](source/LICENSE.md) and
  [engine provenance](source/README.md).
- **Unofficial Arcanum Patch** by Drog Black Tooth, with hotfixes by Dergash.
- **Arcanum Improved Descriptions (AID)**, by **SCARaw and contributors**, with
  French and Spanish translations for Renaissance.
  [original mod](https://www.nexusmods.com/arcanumofsteamworksandmagickobscura/mods/13),
  [source](https://github.com/SCARaw/Arcanum-Item-Description-Project),
  [MIT license](resources/aid/LICENSE.txt).
- **Spanish translation** by Clan DLAN, with the V3 adaptation by L@Zar0.
  Adraenor and contributors adapted the translation for UAP and Dergash Hotfixes
  and translated the new interface and campaign content. The [Spanish pack
  repository](https://github.com/adraenor/arcanum-renaissance-spanish-pack)
  includes the original notices and source checksums.
- [Russian pack](https://github.com/ginkokun/arcanum-renaissance-russian-pack) by ginkokun,
  based on Grand Fix by Double G (Gentle_Giant) and eml78, with Thorn’s Mini Fix.
- [Ukrainian pack](https://github.com/ginkokun/arcanum-renaissance-ukrainian-pack) by ginkokun,
  based on [Arcanum UA](https://github.com/lu4nik/arcanum-ua) by Artem Sylchuk (lu4nik), CC BY-NC-SA 4.0.
- [Italian pack](https://github.com/adraenor/arcanum-renaissance-italian-pack) translated by
  [Tommaso (Sololuminoso)](https://github.com/Sololuminoso/arcanum-traduzione) and adapted for Renaissance by
  [Michele (MicheleLopsDev)](https://github.com/MicheleLopsDev/arcanum-renaissance-italian-pack).
- [Polish pack](https://github.com/ginkokun/arcanum-renaissance-polish-pack) by ginkokun, based on the Polish
  edition by Play-It and [Spolszczenie Arcanum 1.7](https://www.moddb.com/mods/spolszczenie-arcanum) by Eselter.
- [Japanese pack](https://github.com/adraenor/arcanum-renaissance-japanese-pack) based on
  [higesho's Japanese translation](https://higesho.github.io/arcanum-ja/)
  ([original repository](https://github.com/higesho/arcanum-ja)). Adraenor and contributors adapted some wording
  with permission and distribute the pack free of charge. Report issues to
  [Arcanum Renaissance](https://github.com/adraenor/arcanum-modern/issues).
- **French localization** by the official team, with Philippe Tessier.
  Adraenor adapted it for Renaissance.
- **German localization** by the official translation and voice teams.
  Adraenor adapted the pack from Drog Black Tooth for Renaissance.
- **Czech localization** by Birdman and team, adapted for UAP by DDTerr
  and for Renaissance by Ilya Nechay (ginkokun).
- **Noto fonts and Japanese glyphs**: [SIL Open Font License](game/modern-ui/FONT-LICENSE.txt).
- **FFmpeg**: LGPL 2.1 or later. Runtime packages include license notices;
  matching dependency sources and build scripts are distributed as separate
  release assets. See [dependency source packages](docs/development.md).

Packages include license notices for SDL, SDL_mixer, zlib, fpattern, stb and
other bundled dependencies.

## Special thanks

- **Project maintainer** — Adraenor
- **Core contributor** — Ilya Nechay ([ginkokun](https://github.com/ginkokun))

Thanks to javicacheiro, xojltoh, hwang207, 7guest, Arrjik, petrepatrasc,
[OliverCooperMirror](https://github.com/OliverCooperMirror),
[Seldon24](https://www.reddit.com/user/Seldon24),
[LazarusHimself](https://www.reddit.com/user/LazarusHimself) and [SCARaw](https://www.reddit.com/user/SCARaw/) for contributing code, testing the game and suggesting improvements.

## Contribute a translation

[Create a language pack repository, publish your ZIP and open a pull request to add it to the launcher](https://github.com/adraenor/arcanum-modern/blob/main/docs/language-packs.md).
