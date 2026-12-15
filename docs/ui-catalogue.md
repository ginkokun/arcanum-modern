# L3 · Interface catalogue preflight (MRV-781)

Run `python3 -B tools/ui_catalogue.py PACKS` at build time against the **pair**
`PACKS/ru/interface.tsv` and `PACKS/uk/interface.tsv`. This is a project-side
check, not a way to install or activate a language. Use only generated test data
in CI. Keep production inputs outside Git; [D-21](https://github.com/ginkokun/arcanum-renaissance-research/blob/main/wiki/decisions.md)
requires credits and permission to ship. See the [L1 boundary](localization-baseline.md).
The [upstream pack proposal](https://github.com/adraenor/arcanum-modern/pull/24)
at `e963874667af3cacfb5a80d7920fbe0f92204bd8` is not a loader in this branch.

## Contract

- One exact English key, a tab, then a non-blank UTF-8 value per line. Keep
  whitespace in keys. Use LF or CRLF, no BOM or NUL. Empty lines and lines
  starting with `#` are ignored. Limit each file to 256 KiB and 1,024 entries.
- Preserve the ordered printf directives exactly, including widths and escapes.
  No positional arguments, new conversions or `%n`. The current literal
  percent followed by a comma is treated as punctuation.
- Output is JSON. Exit 0 means both catalogues cover the indexed keys without
  errors, not that anyone reviewed the translations. Exit 1 lists catalogue
  problems. Fix missing entries at the reported call sites, remove stale or
  duplicate rows and recheck formats. An invalid entry is not coverage.
  Exit 2 indicates invocation or inventory failure; review changed source shapes.
- Key IDs are SHA-256 of exact UTF-8 keys. The offline selection model uses
  English for absent or rejected entries. Its fingerprint is SHA-256 of the
  concatenated lowercase hex digests of selected UTF-8 values in sorted English
  key order. No translated strings are printed.

## Scope and proof

The index follows native `tr` / `modern_ui_translate` calls and finite tables
including keyboard and tactical controls, portrait errors and background rules.
Menu, HUD, tactical and loading (map preparation) are source groupings, not a
claim that every possible screen was exercised. The save-loading splash reads
an installed MES message via `gamelib.c`, not a literal interface key. Installed
messages, names, generated item descriptions, arbitrary strings outside those
accessors and font coverage are not audited here.

Run `python3 -B tests/test_ui_catalogue.py` with a C17 compiler for generated
catalogues, negative controls and a native tactical routing probe. Run
`python3 -B tests/test_ui_localization.py` for the existing English/French selector.
No real pack, runtime mount, translation approval or device result follows
from these checks. Check the credited production catalogues, verify loaded
fallback in the integrated runtime and obtain the owner's reading of both
languages before treating L3 as complete.
