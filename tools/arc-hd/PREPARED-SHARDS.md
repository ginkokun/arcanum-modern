# Prepared catalogue shard planning (P2)

Plan offline using only UTF-8 JSONL metadata. No build, copy, verification, image read, installation access or activation is performed:

```sh
python3 -B tools/arc-hd/plan_prepared_shards.py catalogue.jsonl > plan.json
python3 -B tests/hd_slice/prepared_shards.py
```

Pass `-` instead of a filename to read stdin. Exit 0 emits one deterministic JSON plan, which may contain exclusions. Invalid catalogue headers, duplicate group IDs or duplicate canonical ART paths exit 2 with JSON on stderr and no plan. No pack paths are opened or created.

Each line is one indivisible group, in caller-defined priority order. Use the `resources` from a witnessed native `arc-hd plan` call: real palette slots in increasing order starting with slot 0, and every stored rotation × frame in native order. This example uses a dummy source hash and is not a real source witness:

```jsonl
{"group":"fixture","resources":[{"art_path":"art/fixture/one.art","source_sha256":"0000000000000000000000000000000000000000000000000000000000000000","source_location":"Data/art/fixture/one.art","rotations":1,"frames_per_rotation":1,"fps":13,"action_frame":-1,"palettes":[0],"frames":[{"rotation":0,"frame":0,"logical_size":[3,5],"anchor":[0,0],"offset":[0,0]}]}]}
{"group":"another","exclude":"unsupported-timing"}
```

Group IDs are unique ASCII tokens (up to 64 characters). An already known exclusion uses a short reason token and no resource data. Invalid geometry, incomplete frames and indivisible over-limit groups are excluded, never split or silently dropped. A determined sequence of parts and exclusions retains input order; an exclusion consumes no part capacity.

An otherwise valid palette list without the mandatory H8 default slot 0 excludes the whole group with `missing-palette-zero`. For scan-valid ASCII ART paths, a component longer than 255 bytes is excluded with `art-path-component-limit`; otherwise a path longer than 259 bytes is excluded with `art-path-length-limit` (the runtime key needs room for its terminator). The planner never inserts a palette, truncates a path or changes the v1 contract.

Each `parts[i].spec` is one H8 family and can be saved as that part's `SPEC`. H8 requires an isolated `FRAMES` tree containing only that part's prepared RGBA inputs; this command does not create that view. Each record reports whole-group IDs, member/image counts, total decoded RGBA bytes, SPEC bytes and projected v1 manifest bytes using the current H8 naming/serialization. The ordinary planner still enforces 64 members, 4,096 images, 64 MiB total decoded RGBA, a 1 MiB SPEC and a 16 MiB manifest per part, plus the H8 logical-frame limits. CLI `--max-members`, `--max-images`, `--max-decoded-bytes`, and `--max-manifest-bytes` can only tighten those ceilings. The input safety bounds are 100,000 group/member records and 16 MiB per JSONL line; each frame array is discarded once the compact group summary is calculated.

### Bounded singleton exception and complete creature fallback

When the ordinary **default** aggregate 64 MiB decoded cap alone is exceeded, a group containing **exactly one ART resource** may receive a separate part only if every complete ART+palette pair charges at most 64 MiB resident. This is half the unchanged live 128 MiB cache, not a promise that an occupied cache can admit it. A singleton keeps every real palette and every rotation/frame together in one ART manifest. The part is never merged with another part or divided by palette. Its `resident_share_bytes` records the maximum pair charge, and `decoded_bytes` still records the actual aggregate across all palettes: it can exceed the normal `limits.decoded_bytes` only for this marked exception. All other limits remain in force. A tightened `--max-decoded-bytes` still refuses an oversized group; a multi-ART group is not a singleton.

The reader's charge is `sizeof(HdSource) + sizeof(HdGroup) + N*(sizeof(HdGeometry)+sizeof(HdImage)) + 16*sum(w*h)`, where `N` is the number of stored rotation/frame tuples for **one** palette. P2 and H8 conservatively use `520 + 44*N + 16*sum(w*h)` (exact on supported 64-bit targets, enforced by native compile-time layout assertions in `hd_group.c`; an upper bound on smaller layouts). An oversized singleton with a pair that exceeds it is `unit-over-resident-share`, even if another cap is also exceeded; resident-valid multi-cap groups still fail their other caps. The existing ordinary 64 MiB raw-pixel limit, including its legacy exact boundary, is unchanged. The H8 prepared builder independently rechecks a singleton `prepared-shard` SPEC from authenticated native scanner geometry and refuses an over-limit pair before opening prepared images or a store. Other recipes and larger/multi-member specs retain the old pilot cap.

If that resident refusal concerns a creature, the input catalogue also excludes every other animation/equipment variant of the same model with `creature-family-over-resident-share`. Identity is its canonical `art/critter/<body+gender>/`, `art/monster/<species>/`, or `art/unique_npc/<model>/` directory; `name_resolve_path` in `source/src/game/name.c` supplies the filename prefix and fixed suffix lengths (five characters for critters/monsters, three for unique NPCs). The complete validated ART path and prefix/suffix form must agree; if this policy is needed and any actor path cannot be classified, planning fails closed with `ambiguous-creature-family`. No model names are hard-coded, and an effect has no creature family. This metadata prepass preserves input order and holds only compact summaries. It cannot classify ledger exclusions with no resource metadata or paths omitted from the catalogue; it is not evidence that every possible runtime animation is known. A warm load after cache pressure and the actual resident behavior remain native test/device gates.

A part ID covers its source metadata and spec, not the prepared PNG bytes or verified output. A later builder must recheck the independent source witnesses and actual prepared inputs, and keep resume evidence in the separate P1 path. These specs are not manifests, verified packs, a multi-root runtime feature or an activation instruction. Use authored fixtures only under this checkpoint. The test reports synthetic input/plan bytes, elapsed time and measured child RSS; these are not production rates.
