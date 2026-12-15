# L2 · Building a text overlay (MRV-700)

Project-side CLI, not an installer or a game mount. Under [D-21](https://github.com/ginkokun/arcanum-renaissance-research/blob/main/wiki/decisions.md)
the project prepares the installer's credited language packs. Do not assume a player-owned
donor, permission to ship a translation, or permission to redistribute original files.
Use synthetic inputs here. Keep snapshots, staged files and receipts outside Git.
Rights, credits and real coverage require L5; this does not implement native UI labels
(L3), font checks or a playable slice. See [L1](localization-baseline.md) for encoding
and loader status.

## Reproduce

From the repository root, run `python3 -B tests/test_text_overlay.py` with a C17
compiler. Exit 0 checks both languages, including the production parsers via the
baseline probe. For a prepared inventory in `INPUT` and a **new** sibling `OUT`:

```sh
python3 tools/text_overlay.py lookup INPUT OUT
python3 tools/text_overlay.py build INPUT OUT --language uk
python3 tools/text_overlay.py lookup INPUT OUT --language uk
python3 tools/text_overlay.py lookup INPUT OUT --language off
```

Use `ru` instead for a Russian inventory. The first and last JSON maps must
match. Lookup reports the SHA-256 of each selected **whole file**. Off (default)
reads only the inventory and the target. On requires a byte-exact rebuild match,
including diagnostics, or returns all reference hashes with status `fallback`
(exit 1). This tests file selection offline, not live VFS precedence or unloading.

## Trusted inventory contract

`INPUT/inventory.json` (UTF-8; replace the digest placeholders with lowercase
SHA-256 of the corresponding raw bytes and use the exact 40-hex engine revision):

```json
{
  "profile": "arcanum-uap2.0.2-hotfix1.1.0-v1",
  "engine": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "module": "arcanum", "language": "uk", "translation_encoding": "utf-8",
  "files": [{
    "scope": "module", "path": "mes/probe.mes",
    "surface": "inventory", "winner": "hotfix",
    "baseline": "<baseline>", "for_english": "<baseline>",
    "target": "<effective>", "translation": "<translation>",
    "display": [401], "protected": [8]
  }]
}
```

Each file has three snapshots under `INPUT/{baseline,target,translation}/{scope}/{path}`.
Supply the **resolved English winner**, not an arbitrary loose file: the project
inventory records the observed layer (`archive`, `loose`, `uap`, `hotfix`) for
each `global` or `module` path. This tool verifies those pins, not their origin.
Use lowercase letters, digits, underscores and hyphens under `mes/*.mes` or
`dlg/*.dlg`; surface is `dialogue`, `hud`, `inventory`, `journal`, `menu` or `other`.
The translation's declared English identity (`for_english`) must match the pinned
baseline. Use null for a missing translation; a new resource without a baseline
has all three of baseline, for_english and translation null. English snapshots
are CP1252, translations UTF-8 or CP1251. List every effective ID exactly once.
Only whitelist known display records; mixed, rule and unknown rows belong in
`protected`. No guessing based on file extension or the presence of Cyrillic.

The target supplies the complete key set, record order and non-display bytes.
Only unchanged baseline records with matching controls qualify. Dialogue field 2
(zero-based) is prose only for an NPC; a PC selector, IQ, conditions, response
and actions are never replaced. Reused, changed, added, missing or unsafe entries
keep English. Removed records stay removed. Display fields must round-trip in
CP1251; unsupported encodings or structures require review, never lossy conversion.

## Results

A successful build (exit 0) stages `OUT/{language}/{scope}/{path}` and prints
JSON field counts and the receipt hash. This does **not** certify completeness.
Keep `receipt.json` (pins, hashes and field outcomes) and `gaps.csv` (non-translated
fields by surface, scoped path, numeric ID, zero-based field, reason and target
byte offset where applicable) separate from the pack. No display strings are
included in diagnostics. An unencodable or oversized result yields only these
diagnostics and exit 1. Invalid inputs or I/O errors return exit 2. Fix the
inventory or input and use a fresh output directory; no existing build is replaced.
