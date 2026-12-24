# F1 evidence contract (offline validator only)

For the no-census C7/F1-a run use `f1_classifier.py`, not this historical census validator.

`python3 -B tools/bench/f1_receipt.py SYNTHETIC-EVIDENCE.json` validates supplied JSON.
The example generator is `evidence()` in `test_f1_receipt.py`. The output is one
JSON object with a result, reason, scope, and SHA-256 of the supplied bytes
when they fit the input cap. Exit codes: 0 PASS, 1 FAIL, 2 INCONCLUSIVE,
3 scene not applicable. A PASS is not a trusted device receipt, acceptance,
or permission to launch. Nothing here opens, prepares, or runs the game.

## Producer obligations for future review

- Pin the plan before collecting evidence. Use an opaque local object alias,
  chosen from retained draw evidence; do not export original art or raw IDs.
  Confirm the manifest includes the complete group. Use an unambiguous output
  identity, not resolution alone; fingerprint the read-only display snapshot.
- For each launch, hash the exact package, retained fixture, pack manifest,
  store and canonical settings (excluding only the F1 flag) before and after.
  Verify the fresh copy against the architect's change allowlist and verify
  cleanup. Digest equality is checked on supplied values only; hashing and
  custody are producer duties.
- In one shared monotonic clock, `interval` is launch, hold start, hold end,
  and native exit, in milliseconds. Use a single gameplay generation per
  hold and measure actual physical window pixels, actual external output and
  `exclusive_fullscreen` or `borderless` mode (unchanged across launches), actual
  logical size, zoom, and origin. Report the observed completed steps
  `["load", "still", "end"]`, zero movement, and zero actual keyboard, mouse,
  controller and injected input, independently of the requested plan. The
  in-menu generation is explicitly excluded. Guard flags are assertions of
  continuous evidence, not defaults; missing or ambiguous observations may
  not be represented as zero.
- For the chosen object, count a lookup once per candidate draw; ambient
  rejection and actual sampling are disjoint outcomes of those lookups.
  Count a tint only where non-identity ambient tint was actually sampled.
  Generic palette mismatches or aggregate family draws are not substitutes.
- Count every successful gameplay present between the hold boundaries,
  including those with no HD request. Count requested/shown and one known
  fallback reason for each requested but unshown present. Hold evidence is
  invalid if its coverage is incomplete, any flip was ambiguous, or the
  actual generation changed. Coverage pins the same hold start/end timestamps,
  first and last successful-present serial, observed record count and zero
  discontinuities. The producer counts every gap, duplicate or out-of-order
  serial as a discontinuity; the validator also checks the span and count
  against the reported total. Positive ON evidence requires every successful
  present to be requested and shown. Do not mix in menu or post-hold frames.
- Preserve the OFF gate: no ON after an invalid or inapplicable OFF. This
  validator evaluates evidence for one object only and does not authorize or
  coordinate an object re-pick. Any approved re-pick still needs producer
  provenance from that same view and separate attempt accounting within the
  single F1 slot.
- Fixture isolation, slot ownership, free-space and lock checks, display
  ownership, launch sequencing, raw-evidence collection and verification of
  the merged SHA remain outside this validator. Do not consume any F1/S5
  slot on the basis of its output.

Malformed, contradictory, incomplete or guard-failing evidence is
INCONCLUSIVE. A trustworthy OFF with no ambient-rejected target is
`f1_scene_not_applicable`. After a valid OFF, trustworthy ON evidence of
no sampled target or any non-HD present is FAIL, except memory fallbacks
invalidate the fixture conditions and are INCONCLUSIVE. If ON is entirely
HD and the target sampled but never yielded a tinted sample, the result is
INCONCLUSIVE.
