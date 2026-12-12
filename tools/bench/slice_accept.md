# PLAN-001 • docked slice checklist
Run `python3 tools/bench/slice_accept.py --template > "$PRIVATE/proof.json"` in a fresh private workspace.
The file is an operator attestation, not a sensor. Fill nulls only from retained evidence: true = verified,
false = observed failure, null = missing/inconclusive. Hash fields use lowercase SHA-256; commit is the full fork SHA.

1. Follow [D](../../docs/deck-workflow.md) in the isolated test install only. Check space, healthy non-SD storage,
   backups and protected paths. Hash SDK/compiler record, deployment receipt, fixtures, private pack and instrumented binary.
   Record install file-tree and protected fingerprints before deployment and after rollback using identical scopes.
2. Run the [oracle](../../tests/hd_slice/README.md) and matched-tick comparisons: feature absent vs reference, off,
   missing/invalid pack and HD→Classic. Require identical base RGB and final output, picks, events, AP/timing and normalized saves.
   Check main_loop (one tick/input sequence), sorted object flush (overlap), tig_video_flip (one complete present, no mixed frame).
   Reject a stretch, present Classic, then require HD recovery after full overwrite only. Check existing UI/media adapters.
3. Follow the [capture protocol](README.md) with one ARC_BENCH + ARC_HD_SLICE build. Record AC, KDE/Xwayland,
   keyboard/mouse, actual SDL output (`3440x1440`), fixed_hz (number, not nominal; null if unknown), compositor/scale,
   VSync/VRR, focus, matched settings and thermal band. Require stable A/A **before** HD. Check instrumentation cost separately.
   Under PRIVATE use LOGICAL/SCENE/ENTRY/route.json and sibling process directories 0…19 (trace.csv and markers.json).
   Require ≥57 s of main intervals per ordinary window. Chronological order: ten Classic runs, then AB BA AB BA AB.
   A Classic, B slice (non-primary controls only). One boot; repeat cold and warm-1…5 windows in order on each transition trace. Use the same binary and invariant calibration.
4. For each primary B window add visible.json beside markers: objects `static` and `actor`, each with integer frame counts
   `hd incomplete rejected output texture pack` from observed publications by reason while that pilot was visible.
   Count only completed main intervals; zero all if absent. Verify complete detail separately; bytes alone cannot prove visibility.
   Require five B repeats per pilot in a cell. Unknown? Omit the file; don't infer from switch logs. Record latency/peak bytes.
5. Hash the separate 30-minute primary soak report (memory, swap, pacing, sensors or NA). Growth with swap pressure vetoes.
   Owner on 1720×720 → 2×: compare static pair with nearest; subpixel detail, clean seam while panning, no halos.
   Turn, walk under roof, complete action: planted feet, hands, palette, timing and occlusion. Check clicks, edges, dialogue,
   inventory, toggles during movement/fade/permitted combat, save/reload, disable/uninstall and rollback. Smoke is not assent.
   Hash the private observations log covering all checks. Keep captures, traces, paths, saves and generated content local.
Archive only stdout of `python3 tools/bench/slice_accept.py "$PRIVATE"`: pass (0), fail (1), inconclusive (2).
For loads, gate input-to-interactive and longest all-path gap separately per cold/warm entry alongside main cadence.
Five-pair median delta above max(worst A/A difference, 5% of Classic median or 1 percentage point for misses)
with ≥4 worse pairs fails. Noise reaching that budget, borderline results, missing evidence or invalid cells block a pass.
At most half HD while visible fails. Return cadence ≠ scanout. Keep Classic unless qualified; no extrapolation to release.
