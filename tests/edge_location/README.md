# Reaching ordinary play from a script (MRV-937)

Recognises the engine's own screens and clicks from launch to ordinary play, so the
map-edge location check can run without a person at the menu. It reads text only in the
places where `source/src/ui` draws it, and stops with a named reason when unsure.

| File | What it does |
| --- | --- |
| `screens.py` | Screens, their order and the walk. No input or output of its own. |
| `window.py` | Capture, OCR and mouse for one X11 window. Errors keep the tool, exit code and stderr, never stdout. |
| `test_screens.py` | Offline tests, and a check that the copied positions still match the engine source. |
| `synthetic_ui.py` | Imitates the screens with the repository's own plates and font. |
| `check_isolated.py`, `run_isolated.sh` | Twelve walks with real capture, OCR and clicks in invisible displays. |

```
python3 -B tests/edge_location/test_screens.py
bash tests/edge_location/run_isolated.sh game/modern-ui [LOCK_FILE]
```

The second command needs KWin, Xwayland, SDL3, SDL3_ttf, xdotool, ffmpeg and Tesseract with
`afr` data. It takes about three minutes on a Steam Deck. Neither command is in CTest.

## Rules

- "Single Player" and "New Game" are each a button on one screen and the title of the next,
  so a label counts only in its own slot, and every slot of a screen must be filled.
- A screen must be seen twice in a row before its one click. Moving back, skipping a menu or
  matching two screens stops the walk.
- The engine draws its own pointer into the picture and turns a pointed label red. After
  each click the pointer moves to the empty left margin, away from everything that is read.
- Ordinary play is the level and clock line alone in the bottom bar, with controls enabled.
  The engine shows the same line during dialogue, but outlines the pointed quick slot in gold
  only outside it. The pointer alternates between two empty quick slots and the outline must
  follow it. Unread text is therefore never taken as proof that no dialogue is open; any text
  read where the replies appear also refuses play. Combat stops the walk. Messages and hover text replace the line, so the walk waits. Play is never clicked.

## Limits

- Tested at 1280x800 on synthetic screens, in English. Below 900 pixels of height the outline
  is thinner than a pixel, so at some other small sizes play may never be recognised. Other languages stop at the first menu.
- The menu words come from the game's message files. The synthetic ones are stand-ins; a
  different real wording stops the walk without a click.
- With the chosen settings, OCR read 11 of 12 level and clock values and misread none as
  another value. The twelfth was refused; the walk looks again as the clock moves.
- The real desktop session and the real game are untested. The synthetic pointer is a
  stand-in arrow of the engine's size, not the game's art.
- An active gamepad or a filled quick slot 8 or 10 (worn item, or a long name hint) can hide
  the signal: the walk then stops instead of reporting play.
- Play is true only at the last look. An opening scene can start a dialogue right after it,
  so a check that acts later must look again.
- Films after choosing a character are not skipped. Loading and films together may take 240 s.
