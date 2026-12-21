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

Each `parts[i].spec` is one H8 family and can be saved as that part's `SPEC`. H8 requires an isolated `FRAMES` tree containing only that part's prepared RGBA inputs; this command does not create that view. Each record reports whole-group IDs, member/image counts, total decoded RGBA bytes, SPEC bytes and projected v1 manifest bytes using the current H8 naming/serialization. The planner enforces 64 members, 4,096 images, 64 MiB total decoded RGBA, a 1 MiB SPEC and a 16 MiB manifest per part, plus the H8 logical-frame limits. CLI `--max-members`, `--max-images`, `--max-decoded-bytes`, and `--max-manifest-bytes` can only tighten those ceilings. The input safety bounds are 100,000 group/member records and 16 MiB per JSONL line; frame metadata is discarded after planning each group.

A part ID covers its source metadata and spec, not the prepared PNG bytes or verified output. A later builder must recheck the independent source witnesses and actual prepared inputs, and keep resume evidence in the separate P1 path. These specs are not manifests, verified packs, a multi-root runtime feature or an activation instruction. Use authored fixtures only under this checkpoint. The test reports synthetic input/plan bytes, elapsed time and measured child RSS; these are not production rates.
