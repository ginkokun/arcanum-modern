# Localization boundary: MRV-700, step 1 (MRV-735)

## L1 · MRV-735: opt-in text encoding

This fork ports Adraenor's [upstream adaptation of #21 and #27](https://github.com/adraenor/arcanum-modern/commit/d73c68db567c2c37a92064787b1beb2fc26b122c)
from the [v2.3.2 line](https://github.com/adraenor/arcanum-modern/commit/ba136e882eea0b08181e0fbc14003c07f72ed81e),
not the rest of that release. It retains the fork's independent graphics preference.
As of 2026-12-14 [upstream language packs #24](https://github.com/adraenor/arcanum-modern/pull/24)
are **open, not merged** ([proposal head](https://github.com/ginkokun/arcanum-modern/commit/e963874667af3cacfb5a80d7920fbe0f92204bd8)).
This change does not mount a pack or switch the built-in interface language.

For legacy Cyrillic text, set `GameEncoding=windows-1251` in
`modern-ui/settings.ini` or use `ARCANUM_GAME_ENCODING=cp1251` for one process.
Other choices: `windows-1250`, `windows-1252` and `utf-8`. A nonempty environment
value wins without rewriting the saved preference; missing or invalid selection
uses Windows-1252. Remove both overrides to restore the default. Match the encoding
of the installed text; this does not transcode existing saves.

Run `python3 tests/test_localization_baseline.py --sdl` on Linux with SDL3 via
pkg-config, or supply absolute SDL include/link flags in `L1_SDL_FLAGS`. Exit 0
and both PASS lines confirm the baseline and six synthetic cases. The native
probe checks pixels from the UI draw function on a software surface using a
distinct colour per Unicode point, journal search folding, encoded input and
settings. MES/DLG go through production parsers; TSV is split by the fixture
runner, not a pack loader. The existing `check-name-input` target tests actual
character/save input and byte limits. No font coverage, typography, installed
translation or physical-device result is implied.

## Historical baseline before L1

**Baseline, not a Russian release.** This step changes no engine, game data, defaults or mount order. The research [reference pin](https://github.com/adraenor/arcanum-modern/commit/fe877d31d8d122b97e9b17d7e56199c377c7d476) is the common ancestor of two distinct fork builds:

| Build | What its sources establish |
| --- | --- |
| [`deck/workflow` at `f6caaf7`](https://github.com/inechay/arcanum-modern/commit/f6caaf727b6016905e36f5c076b61574b503a1a5), the tested base | Seven Deck tooling/docs commits after the pin; no localization runtime changes. The [built-in UI selector](https://github.com/inechay/arcanum-modern/blob/f6caaf727b6016905e36f5c076b61574b503a1a5/source/src/ui/modern_ui.c#L230-L231) checks message 0. `Niveau` selects French; any other marker selects English. |
| [MRV-698 integration snapshot at `bd9b63d`](https://github.com/inechay/arcanum-modern/commit/bd9b63dfb53e99c6ba9521bae11954147b9d5ca0), **not** the tested base | Contains [opt-in CP1251](https://github.com/inechay/arcanum-modern/blob/bd9b63dfb53e99c6ba9521bae11954147b9d5ca0/source/src/ui/modern_encoding.h#L54-L75), the [external UI table](https://github.com/inechay/arcanum-modern/blob/bd9b63dfb53e99c6ba9521bae11954147b9d5ca0/source/src/ui/modern_ui.c#L293-L348), [global/module overlays](https://github.com/inechay/arcanum-modern/blob/bd9b63dfb53e99c6ba9521bae11954147b9d5ca0/source/src/game/modern_uap.c#L75-L176), and a [native/fallback save-loading label](https://github.com/inechay/arcanum-modern/blob/bd9b63dfb53e99c6ba9521bae11954147b9d5ca0/source/src/ui/mainmenu_ui.c#L3784-L3791). Integrated functionality is not evidence that the final upstream fixes were included or that this snapshot passed CI. |

**Historical reconciliation gate at the baseline revision.** [#21](https://github.com/adraenor/arcanum-modern/pull/21) closed without merging its branch; use the [upstream adaptation `d73c68d`](https://github.com/adraenor/arcanum-modern/commit/d73c68db567c2c37a92064787b1beb2fc26b122c), not a second application of the old patch. [#26](https://github.com/adraenor/arcanum-modern/pull/26) merged at [`15cebb6`](https://github.com/adraenor/arcanum-modern/commit/15cebb66e7cfdb1e2d6e3533e39d5c8b3e0971fa) after the pin. [#24](https://github.com/adraenor/arcanum-modern/pull/24) is an open proposal ([`163042f`](https://github.com/inechay/arcanum-modern/commit/163042f9b28bdd5c196eb6ebb05129334f96b445)); do not enable it. Before promotion, reconcile those changes on one pinned candidate, resolve the [mount lifetime and standalone-test review](https://github.com/adraenor/arcanum-modern/pull/24#issuecomment-7633149152), then rerun the no-pack cases on *that* candidate. A green baseline here is not that approval.

## Reproduce, without a game copy

```sh
python3 tests/test_localization_baseline.py
python3 tests/test_ui_localization.py
# Optional: emit the same generated fixtures into a new directory (never a game installation).
python3 tests/test_localization_baseline.py --emit-fixtures /tmp/arcanum-localization-example
```

The first command compiles the fork's actual MES and DLG parsing functions, UI accessor and selector, using stdio in place of TIG file I/O. It verifies EN, FR and an unrecognized marker with no pack mounted. Fixtures also exercise two distinct CP1251 values at the same path/key in `global` and `module`, both meanings of a DLG's third field (alternate NPC text vs. PC gender selector), and a UTF-8 CRLF TSV with an exact English key, Cyrillic value and matched `%d`. The TSV and separate trees are fixture inputs, **not** a claim that the pack loader works or that a layer wins in the VFS. The second command checks the production bilingual literal pairs and their format arguments. No donor, save, archive or font is needed.

**Deferred to a later integration, not required to run this baseline:** a builder, missing-key and encoding fallback, overlay order/unload/reload, glyph availability and on-device rendering. Use the [isolated Deck workflow](deck-workflow.md), never the live save, for an eventual no-pack EN/FR comparison and, only on the reconciled candidate, Cyrillic save names/Continue/manual load. No screenshot or Deck result is asserted here.
