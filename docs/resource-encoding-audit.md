# Resource text encoding provenance

The text decoder uses the encoding declared by the actual successful read,
not the selected language pack's encoding. Raw MES/rule/action/path fields
retain their original bytes; the separate opt-in display routes cover dialogue
prose, gamebook/written document text and the five random NPC remark families.
No guesses based on a string's UTF-8 validity are made.

The managed installer copies pinned UAP archives with `copy_verified` in
`tools/uap/src/main.rs::prepare`. The FR builder preserves the common archives
and generates separate `french-global.dat` / `french-module.dat` files.
The supported ready marker and the exact mount path declare installation
provenance, not cryptographic proof of the bytes on every open: the DAT reader
reopens the archive and user replacement after installation can invalidate the
installation contract. Unrecognized or unaudited sources remain unknown.
TIG returns the actual held repository's path and identity at mount time.
Managed declarations require that exact path (separator normalization only,
not case folding) to match the marker-validated root and archive route.
A case-folded sibling remains mounted in its original search position but is
unknown, and such a mismatch blocks a stock declaration for the affected
base/module. A marker is rechecked after the mount, never substituted with
another root's marker. Metadata changes address the still-held mount identity,
not a second filesystem lookup. Manual UAP without a managed base does not
declare stock archives.

## Local read-only audit 2026-12-23

Owner/coordinator inspected an existing managed English installation
(`2.0.2-en-1`, hotfix `1.2.0-en-1`) with only numeric/path/hash receipts.
No game text was copied into this repository.

| Artifact | SHA-256 or catalog pin | MES/DLG / non-ASCII | Undefined CP1252 / UTF-8 coincidences | Declaration |
|---|---|---:|---|---|
| stock modules/Vormantown.dat | 163a9560ad7d684f486167bf91ad6da0fdef8bd7fd1082fc054084611da04345 | 65 / 7 | 0 / 0 | stock installation contract |
| global/arcanum5.dat | catalog patch pin | 343 / 18 | rules/effect.mes byte 81 / not needed | unknown |
| global/arcanumxraces.dat | catalog patch pin | 14 / 2 | rules/effect.mes byte 81 / not needed | unknown |
| global/arcanumxambient.dat, arcanumxanims1base.dat, arcanumxanims2dupes.dat, arcanumxanims3uap.dat | catalog patch pins | 0 / 0 each | 0 / 0 | omitted (no text) |
| modules/arcanum.patch1 | e6717483200e4ae3d6c80d9630dea6c682b64cee634d239e4cbc5bf644a2728f | 19 / 1 | 0 / 0 | Windows-1252, both managed layouts with same pinned artifact |
| modules/arcanum.patch9, modules/vormantown.patch9 | catalog patch pins | 0 / 0 each | 0 / 0 | omitted (no text) |
| hotfix/Arcanum8.dat | c894a833129ba60f8d4f82676ac1fbe5d5e605b8dba512f1d068e6b13ff99612 | 0 / 0 | 0 / 0 | omitted (no text) |
| hotfix/Arcanum.PATCH8 | 6e0f929a271dfe6ad1a060b6baeda5fd12c88ebe9b7853d1f1657f5e5f291558 | 28 / 1 | 0 / two length-three sequences, in one UTF-8-valid DLG | unknown |

The last audit locates the two sequences at offsets 34779 and 34899 in
`dlg/01047gilbertbatesdialogue.dlg` (resource SHA-256
`dea7e6021e7deb4d8f7dd75cb6a7447f041758ca1a2c95081ec2e87010306dbe`).
Both are EF BF BD, i.e. UTF-8 replacement characters. This is ambiguous/damaged
source material, not proof of CP1252. No exception by resource name is made.

Older hotfix 1.1.0, generated FR archives and actual stock FR Vormantown
were not audited here. No managed rows are declared for these unaudited
artifacts. Stock declarations are enabled only under a successfully mounted
English managed base, not French. Actual French stock acceptance remains to be
demonstrated before enabling it.

To audit an explicitly permitted local archive (no extraction, network or text
output), run:

```sh
python tools/audit-resource-encoding.py /path/to/one/archive.dat --expected-sha256 <approved-pinned-sha256>
```

The audit checks whole archive SHA before and after, strictly decodes MES/DLG
with CP1252, and reports paths, counts, hashes, and offset/length of each
UTF-8-looking multibyte sequence. Every coincidence requires human classification;
strict decoder success alone is not evidence that the underlying bytes are
Windows-1252. The source declaration table must never gain an unaudited row.
