# F1 §8 bench snapshots (telemetry; no runner)

The separately owned F1 scenario uses its existing stationary grammar:
exactly load, one 1–30 second still phase, end. A future isolated runner
must enable ARC_BENCH=1 with the dedicated F1 opt-in on both launches;
the existing ambient setting alone selects OFF/ON. Without the new opt-in
the existing scenario and output remain unchanged. The old HD admission
and still growth requirements apply to F1 ON; only F1 OFF skips them. The native F1 scenario establishes its own scene at the normal
confirmed load (after the existing successful menu flow, before the game
loop); a subsequent map close or load attempt voids that scene, even when
the map would be restored by a later event.

ARC_F1_SNAPSHOT on native stdout reports exactly confirmed_load, hold_start,
and hold_end. Each contains scene, presents, requested, shown, incomplete,
rejected, output, texture, pack, memory, palette, sampled, and tinted.
Counters are unsigned cumulative values. Scene 1 is the one confirmed
gameplay scene in that process, not the HD setting generation.
confirmed_load.presents is the pregame/menu count, before the first frame
in that scene; pregame draws do not contribute to the other counters.
Anchor and logical geometry retain the existing scenario evidence. Native
snapshots alone do not attest external output selection or isolation.

The presentation counter includes every existing successful render present;
the checked TIG flip records actual requested/shown/fallback values.
It is gameplay only in the existing BS_MAIN context captured by the
active bench tracer immediately at present, and not if slide, fade, or
an unrecognized overlay is present. The existing dialog-start callback
also latches failure in this separate F1 scenario. Loading label, map progress and both movie sites count their successful
display attempts but invalidate an active gameplay scene; a rejected/failed
or unclassifiable gameplay result also invalidates it. The draw counters
use the same existing rejection/sample branches, not stderr arrival or
row pairing. No change to SDL calls, arguments, or return values.

A consumer must require the three snapshots exactly once, same positive
scene, component-wise nondecreasing values and an increasing successful
present counter below the 8,192 hold limit. The native code refuses
invalid/overflowed/mixed intervals. Use hold-end minus hold-start for
every metric; require the current brief's success conditions, including
shown == presents and zero fallbacks for ON PASS. An early failure cannot emit a complete hold-end. After the deadline and
verified coverage the native hold-end precedes the remaining HD outcome
guard, preserving complete evidence even on failure. Interpretation by a
parent-owned failure receipt still belongs to the runner/classifier contract. No engine build, Deck
acceptance, protected fixture or package operation is implied.

The authored tests inventory all source submission sites and compile
the actual extracted counter/binding code. They also check snapshot wire
names and that the extra wrapper preprocesses away in non-bench builds.
