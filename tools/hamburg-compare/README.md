# H7 · Blind comparison (MRV-790)

Offline Python 3.12 + Pillow. Use the existing inference environment; no model,
GPU, service or game installation needed. Keep inputs, page and key on private
local storage **outside Git**. The page itself contains every result image.

```sh
python tools/hamburg-compare/compare.py --exports INPUT --results OUT --out REVIEW
```

- INPUT/GROUP/export.json is a completed H2 `arc-hd-export-1` receipt. The
  tool uses logical sizes, anchors, FPS, rotation/frame indices and palette
  slots. It does not read original images or use game paths from the receipt.
- OUT/CANDIDATE/GROUP/rgba/pP/rD/NNNN.png matches H4. Use a clean set of
  completed results, including plain doubling as one of the candidates. Every
  direct folder under OUT is one candidate (2–26); the folder name is its
  identity. Each must cover the same groups, palettes, rotations and frames as
  INPUT. Exactly one straight sRGB RGBA8 PNG per frame at double its logical
  dimensions. Non-PNG receipts are ignored. Compare only a small selection,
  not a production catalogue: all images are held in memory. This is a
  size/count gate, not a check of provenance, visual fidelity or model coverage.
- REVIEW must not exist. Exit 0 prints one JSON object with counts and the
  page SHA-256. Invalid data or I/O errors return 1 and JSON on stderr; CLI
  syntax errors return 2. Use a fresh output directory after an interrupted write.

Open **only** `REVIEW/comparison.html` at 100% browser zoom, offline. Letters
are shuffled once per build and stay consistent across sequences. Each view
plays frames in numeric order at the supplied FPS around a common anchor
(no simulated world movement). Pause or step to inspect edges. Inspect a letter
to see 1.5×, 2× and 3× together; the browser scales the 2× results in CSS pixels.
Record the favourite before reading `REVIEW/reveal.json` (letter → folder, group
number → folder, page hash). Review the matched recipes separately. Browser
playback is not Deck or in-game acceptance.

## Synthetic checks

```sh
python tools/hamburg-compare/test_compare.py -v
H7_CHROME="$(command -v google-chrome)" python tools/hamburg-compare/test_compare.py -v
```

The second command also tests animation, controls, scales and the static case
on a temporary local page in headless Chrome. CI requires the browser test.
