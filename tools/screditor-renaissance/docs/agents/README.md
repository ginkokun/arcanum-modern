# ScrEditor for LLM agents

Use ScrEditor for file validation and project compilation. Use a
[WorldEd session](../../../worlded-renaissance-v2/docs/agents/README.md) for
installed resource lookup, script attachment, in-memory compilation and playtests.
The [tool reference](../../../worlded-renaissance-v2/docs/agents/reference.md#scripts-and-dialogue)
lists request fields. No desktop control is required.

## Select resources

- Check `search_scripts`, `script_references` and the project tree before assigning an ID.
- Keep source files in UTF-8. Match the filename stems of a paired `.wscript` and
  `.wdlg`, including the numeric prefix. Build them in one project to resolve labels.
- Keep project sources separate from output. A matching native SCR beside
  a source supplies its header. Review flags and counters before replacing it.
- Use the [native editing workflow](#edit-an-existing-scr) to relocate references
  when changing an existing compiled script.
- Use [operations.jsonl](operations.jsonl) for the event indexes, conditions
  and actions. Each record has a `kind`, `code` and native `name`. Conditions
  and actions also have ordered `arguments` and a `syntax` entry. Fields
  named `out` or prefixed with `out_` need writable destinations.
  For `encoded_map` operands add 4999 to the plain map ID.

## Edit an existing SCR

Work on a copy of the complete module. Replace `PROJECT` with its root.
Use the same game and module options for preview and publication if the
project depends on installed resources.

```sh
screditor-renaissance --structured PROJECT/scr/01999.scr --output draft.txt
screditor-renaissance --apply-structured PROJECT/scr/01999.scr --draft draft.txt --project PROJECT
screditor-renaissance --apply-structured PROJECT/scr/01999.scr --draft draft.txt --project PROJECT --output PROJECT/scr/01999.scr
```

For a script in game archives, replace the input path in each command
with `--game GAME_DIR --module Arcanum --script 1009`. Use the original
filename under the project's existing `scr/` directory as the output.
After publication, use the loose SCR as the input for subsequent edits.

Edit the UTF-8 draft after the first command. Keep the SCR checksum comment
and each original `label row_N:` with its instruction. New statements need
no row label. Use named jumps. Direct self-calls use original row numbers.
The second command prints a plan without writing files. Check its exit
status, paths, reference counts and event entry jumps before publishing.

`--project DIR` scans project subfolders. Without it, place the SCR and its
dependencies together or in sibling `scr/` and `dlg/` folders. Add
`--game GAME_DIR --module NAME` to include archive resources. Review loose
outputs for affected dialogues and callers. No archive or saved game is
rewritten. Resolve errors such as a removed target, a dynamic call or a
stale draft before retrying. Regenerate the draft after publication.
See [reference handling](../users/language.md#edit-code-and-update-references).

## Compile files

Use the [sample project](../../../../examples/scripts) to check a local installation.
Run from the repository root with ScrEditor on the executable search path.
Set `OUT` to a fresh build directory.

```sh
screditor-renaissance --validate examples/scripts/49000_reward_chest.wscript
screditor-renaissance --compile-project examples/scripts --output OUT
screditor-renaissance --validate OUT/scr/49000_reward_chest.scr
screditor-renaissance --validate OUT/scr/49001_reward_keeper.scr
screditor-renaissance --validate OUT/dlg/49001_reward_keeper.dlg
```

Use `--compile FILE.wscript --output FILE.scr` for a single script. An
existing destination supplies its header and is then replaced. Validating
a WDLG source alone checks its source structure. Build the project to catch
missing script labels and validate the resulting native dialogue. Read any
warnings even when the process exits successfully.

## Automate compilation and testing

Start a [WorldEd JSONL session](../../../worlded-renaissance-v2/docs/agents/README.md).
Use `search_scripts` to find existing resources and `script_references`
to find attachments before allocating an ID. For an existing script,
`read_script` shows native instructions and defaults. `read_dialogue` returns
the native bytes as base64 in `dlg` and, for complete records, an editable
`source` string. If `source` is null, inspect `warnings` and flag the original
for manual review. The reader may have recovered a missing brace or
final field. Preserve the native bytes while reviewing the record. Adding
or deleting dialogue rows requires re-encoding and can lose comments.

```jsonl
{"op":"compile_script","source":"dialog(1); return; label reward: adjust_gold(player, 50); return;"}
```

Read `result.labels.reward`. When sending `compile_dialogue`, supply the
entire label map from that compilation and the JSON source as a string.
For the short program above the reward starts at instruction 2.

```jsonl
{"op":"compile_dialogue","labels":{"reward":2},"source":"{\"format\":\"renaissance-dialogue-source\",\"version\":1,\"lines\":[[\"1\",\"Ready?\",\"Ready?\",\"\",\"\",\"0\",\"\"],[\"2\",\"Yes.\",\"\",\"1\",\"\",\"@reward\",\"\"]]}"}
```

These requests compile in memory. Inspect `warnings`, the script’s source
line map and the base64 `scr` or `dlg` payload. To export, start with
`--output-root OUT` and supply a positive `id` and `export: true` in the
request. The output names use a minimum of five digits, such as `49001.scr`.
Choose a fresh destination. Supplying an existing game script ID also
loads its header defaults.

To debug a module, use `script_references` to locate the
attachment, then run a playtest. Inspect `script_trace` for the branch and
counter values. Use `reload_script` with the ID and optional source to try a
change in that session. Check the trace for acceptance before repeating the
event. Stop the playtest and save the intended project changes separately.

## Attach the result

Check that the compiled resource is available in the module before editing the map.
Use `set_script` with the event code for an object, or omit the event for a tile.
Review the target with `inspect_object` or `inspect_region` and confirm the result
with `script_references`. Follow the [reward example](../../../worlded-renaissance-v2/docs/agents/scenarios.md#give-a-reward-once)
for an end-to-end attachment test.
