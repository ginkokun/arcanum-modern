# Campaign ending evidence

Spoilers for Shrouded Hills and the Wheel Clan. These cases belong to
[issue 127](https://github.com/adraenor/arcanum-modern/issues/127).
Instruction numbers start at zero. The script fingerprints in
[`campaign_scripts.c`](../source/src/game/campaign/campaign_scripts.c) cover the complete instruction
array, excluding the file header. Both defects occur in the English and
French campaigns, including UAP 2.0.2 with Race Mod and Hotfixes 1.2.0.

## Shrouded Hills when the bridge is left unresolved

Paying the toll is one route to this outcome. Dialogue 1041 offers payment
at 97 and gives the key at 139. Neither sets the three bridge flags.
The low-intelligence route at 350 and 370 also leaves them clear.
Later intervention can still change the outcome.

| State when script 2928 runs | Source | City result |
| --- | --- | --- |
| 1015 or 1016 set | Lukan leaves in dialogue 1041 at 222, or script 1043 counts three deaths | 10 unless quest 1152 is complete, then 8 with 2640 or 9 without |
| Neither set, 1014 set | Script 1106 counts three destroyed supplies | 7, the player destroyed the materials |
| All three clear | Instruction 8 requests 46, the second credits page | Lukan hires someone else to destroy the materials |

The unused English and French recordings `v42_m.mp3` describe the last
case explicitly. Trade stops and the temple survives above the ruins.
Slide 7 shows those ruins in `ShroudedDeath.bmp`. Its recording
`v2_m.mp3` attributes the sabotage to the player. The other unused
English recording, `v38_m.mp3`, concerns the world as a whole.

Only the recognized instruction in 2928 queues the alternate narration.
The resolver checks the stock pair `Credits2.bmp` and `10second.mp3` at 46
before selecting the installed ruins and voice. A replacement mapping at
46 wins. Missing assets skip this slide. Jongle's optional slide 6 precedes
the city, and instruction 17 continues to 2927. Script 999 still uses
46 in the credits. The queue value is private to the engine.

## Loghaire after a successful resurrection

The royal instance on map 5006 at (480, 224) has GUID
`c477a800-e38e-44f1-a996-c66bf9e2b3f2`. Other instances share prototype
17110. Death script 2263 and resurrection script 3054 both set flag
2690 to one. With flag 1050 set, script 2922 picks slide 31 for a living
king and 32 for a dead one.

The original 1.0.7.4 healing routine at 0x4B58C0 runs attachment 18
before the final refusal check. Changing the assignment in 3054 to zero
would count a rejected spell as a resurrection. The engine preserves the
prior flag across the callback on the identified instance and clears it
only after a successful resurrection with positive hit points. Reanimation
as undead is separate. A second death still sets 2690. When 1050 is clear,
2922 bypasses this test.

Neither repair changes the save format or infers earlier events from a
loaded flag. A past resurrection with an incorrect flag remains ambiguous.

## Verification

Run `python3 tests/test_campaign_routes.py` and
`python3 tests/test_campaign_endings.py` with a C17 compiler. The fixtures
use synthetic instructions and simulated hit points. The checks cover
changed scripts, other campaigns and NPCs, denied or insufficient healing,
reanimation, missing narration, custom mappings and ordinary credits.

For archive checks use the [campaign inventory tool](../tools/audit-campaign-bugs.py)
with the installed data and overlays in mount order. Inspect scripts 997,
999, 1043, 1106, 2263, 2922, 2928 and 3054. Check the effective
`rules/slide.mes` and the voice selected under `sound/speech/slide`.

| Resource | SHA-256 |
| --- | --- |
| English `modules/Arcanum.dat` | `8bddf7ae4b8f0606efd64f9137f904cfa4787d80ef85fa04d06a3def9dadc76f` |
| French `modules/Arcanum.dat` | `bdb533e18fda4003ec42ffd2aebe1c36bb94d1d287a346e3bb13196254eda2b6` |
| English `v42_m.mp3` | `2aaa8da42479b8fca04a126b9fd1be5cfbbf34038875efeeac14c16d57bfafcf` |
| French `v42_m.mp3` | `9eaecbbb29efa1007fb6c5a0282a2a93a941bbafe2e9c2a65034373e702a9f7d` |
| `ShroudedDeath.bmp` | `b9b607a2b42da5a810f33ecb0d0dc38f888e246e50ec83e505b5db1fb75af51a` |

Native fixture checks used the installed scripts, dialogue files, royal
MOB and slide resolver on Windows and Linux. Quest values, hit points and
party membership were simulated. Full playthroughs and save round trips
remain unverified.
