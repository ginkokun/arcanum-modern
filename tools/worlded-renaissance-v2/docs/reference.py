"""Check or refresh the English editor references using a matching WorldEd build."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

DOCS = Path(__file__).resolve().parent
TOOLS = DOCS.parents[1]
SCRIPT_DOCS = TOOLS / "screditor-renaissance" / "docs"
EXE = "worlded-renaissance-v2" + (".exe" if sys.platform == "win32" else "")
GROUPS = {
    "Projects and navigation": """
        list_modules create_module export_module list_maps new_map open_map set_start save_map_as save_map
        list_landmarks go_landmark search_project status""",
    "Inspection and rendering": """
        inspect_region search_objects inspect_object search_prototypes list_materials
        get_sprite render_region render_difference check_accessibility validate_map""",
    "Transactions and proposals": """
        begin_transaction commit_transaction rollback undo redo list_changes lock_layers
        propose_changes refresh_attachment""",
    "Terrain and structures": """
        inspect_terrain paint_terrain paint_ground repair_ground set_tile set_blocked set_light
        remove_light set_jump set_sector build_room place_opening place_facade""",
    "Objects and prefabs": """
        place_object move_object rotate_object delete_object damage_object set_properties
        set_inventory set_waypoints edit_prototype scatter_scenery capture_prefab paste_prefab""",
    "Scripts and dialogue": """
        search_scripts read_script read_dialogue script_references compile_script
        compile_dialogue set_script""",
    "Campaign and housing": """
        validate_patch revert_patch export_patch set_house_plot suggest_house validate_house
        test_purchase export_house""",
    "Playtesting": "start_playtest playtest_status script_trace reload_script stop_playtest",
}


# Runtime rules and response fields that are outside the input schema.
NOTES = {
    "create_module": "This writes the template immediately. Start without a map, before opening a transaction.",
    "save_map_as": "Choose an unused map name. Check the assigned ID with `list_maps`.",
    "status": "Check `map`, `revision`, `in_transaction`, `locked` and `pending_files` before editing.",
    "list_landmarks": "Use `results[].id` with `go_landmark`. A description can match even when the name differs.",
    "inspect_region": "Defaults to one tile. Results include `tiles` and `sectors` keyed by sector coordinates.",
    "search_objects": "After moving or removing an object, refresh the tile index before a second edit.",
    "get_sprite": "Size is 8–1024 pixels and defaults to 152. Check for an error before decoding the PNG. A substitute sprite is identified by `display_art`.",
    "render_region": "Defaults to 1024 × 768 with roofs visible. Each dimension accepts 1–4096 pixels.",
    "render_difference": "Requires a saved baseline or an attached snapshot. The reply includes `changed_pixels`.",
    "validate_map": "A successful call can still report map problems. Inspect the report before saving.",
    "lock_layers": "An empty array unlocks all layers. An attached session inherits the author's locks.",
    "refresh_attachment": "Send `discard: true` only after deciding to abandon the current private edits.",
    "set_inventory": "Pass the complete list. Each row needs exactly one of `existing` or `proto`. Omitted items are removed.",
    "set_properties": "The field ID comes from the object inspection. A null value restores inheritance.",
    "paint_ground": "Choose a radius of 0–64 or a diameter of 1–64. A polygon needs 2–255 vertices after the first.",
    "scatter_scenery": "Choose 1–256 scenery prototypes and 1–512 path points. One stroke places up to 2048 objects.",
    "set_light": "Each pixel offset is between −32767 and 32767. Copy light art from `list_materials`.",
    "set_script": "Use the [event index](../../../screditor-renaissance/docs/agents/operations.jsonl) for objects. Omit it for a tile.",
    "read_dialogue": "Preserve the base64 `dlg` bytes. If `source` is null, review `warnings` and inspect the original in ScrEditor.",
    "compile_script": "The reply includes base64 `scr`, `labels`, source line mappings and warnings. Export needs a positive ID.",
    "compile_dialogue": "Pass WDLG as a string and use the label map from the matching script build. Check `warnings` and `dlg`.",
    "validate_patch": "Build a selection from the returned `revision` and the `key` of each chosen row.",
    "export_patch": "Finish the transaction first. Use a new package ID under an existing `--output-root`.",
    "suggest_house": "The reply contains a draft listing, guard candidates and sector. See the [house example](scenarios.md#build-a-house-for-sale).",
    "export_house": "Use the same listing that passed validation. The new directory contains a catalog and scene under `resources/house/`.",
    "start_playtest": "The default is character 1 at noon at the view center. Choose character 1–8 and hour 0–23.",
}


def signature(schema):
    if "enum" in schema:
        return " / ".join(json.dumps(v) for v in schema["enum"] if v is not None)
    if "prefixItems" in schema:
        return "[" + ", ".join(map(signature, schema["prefixItems"])) + "]"
    if "items" in schema:
        count = schema.get("maxItems", "")
        return "[" + signature(schema["items"]) + (f" × {count}" if count else ", …") + "]"
    if "properties" in schema:
        return "{" + ", ".join(fields(schema)) + "}"
    if isinstance(schema.get("additionalProperties"), dict):
        return "{name: " + signature(schema["additionalProperties"]) + ", …}"
    value = schema.get("format", schema.get("type"))
    if isinstance(value, list):
        value = " / ".join(t for t in value if t != "null")
    if not value:
        raise ValueError(f"Unrecognized schema {schema}")
    return value


def fields(schema):
    for name, spec in schema.get("properties", {}).items():
        if name == "if_revision":
            continue
        suffix = "" if name in schema.get("required", []) else "?"
        default = " = " + json.dumps(spec["default"]) if "default" in spec else ""
        yield f"{name}{suffix}: {signature(spec)}{default}"


def check_guides(tools):
    """Check agent coverage and keep machine requests out of user guides."""
    seen = set()
    for root in (DOCS, SCRIPT_DOCS):
        for path in (root / "users").glob("*.md"):
            text = path.read_text(encoding="utf-8")
            if re.search(r'^```jsonl|--(?:mcp|jsonl)\b|"op"\s*:', text, re.M):
                raise SystemExit(f"Move automation examples out of {path}")
    for path in [*(DOCS / "agents").glob("*.md"), *(SCRIPT_DOCS / "agents").glob("*.md")]:
        if path.name in ("reference.md", "operations.md"):
            continue
        text = path.read_text(encoding="utf-8")
        seen.update(re.findall(r"\b[a-z][a-z_]+\b", text))
        for kind, body in re.findall(r"^```(jsonl?)\n(.*?)^```", text, re.M | re.S):
            payloads = body.splitlines() if kind == "jsonl" else [body]
            for payload in payloads:
                data = json.loads(payload)
                for row in data if isinstance(data, list) else [data]:
                    if isinstance(row, dict) and row.get("method") == "tools/call":
                        params = row["params"]
                        row = {"op": params["name"], **params.get("arguments", {})}
                    if not isinstance(row, dict) or "op" not in row:
                        continue
                    name = row["op"]
                    if name not in tools:
                        raise SystemExit(f"{path.name}: unknown operation {name}")
                    spec = tools[name]["inputSchema"]
                    missing = set(spec.get("required", [])) - row.keys()
                    extra = row.keys() - spec["properties"].keys() - {"op"}
                    if missing or extra:
                        raise SystemExit(f"{path.name}: review {name}, missing {missing}, extra {extra}")
    if tools.keys() - seen:
        raise SystemExit(f"Add guide coverage for {sorted(tools.keys() - seen)}")


def commands(binary):
    data = json.loads(subprocess.check_output([binary, "--schema"], timeout=30))
    tools = {t["name"]: t for t in data["tools"]}
    source = (DOCS.parent / "src/commands_api.rs").read_text(encoding="utf-8")
    enum = source.split("pub enum Command {", 1)[1].split("\n}", 1)[0]
    names = {re.sub(r"(?<!^)([A-Z])", r"_\1", v).lower()
             for v in re.findall(r"^    (\w+)\s*\{", enum, re.M)}
    if names != tools.keys():
        raise SystemExit(f"Rebuild WorldEd. Command mismatch: {sorted(names ^ tools.keys())}")
    groups = {k: v.split() for k, v in GROUPS.items()}
    ordered = [name for group in groups.values() for name in group]
    if set(ordered) != names or len(ordered) != len(names):
        raise SystemExit(f"Update GROUPS and guides for {sorted(names ^ set(ordered))}")
    if NOTES.keys() - names:
        raise SystemExit(f"Review notes for {sorted(NOTES.keys() - names)}")
    check_guides(tools)
    out = ["# WorldEd command reference", "",
           f"The editor exposes {len(tools)} operations. See [session setup](README.md),",
           "[worked examples](scenarios.md) and [editing rules](editing.md).", "",
           "Use the operation name as `op` in JSONL or as the MCP tool name.",
           "For example, `{\"op\":\"status\"}` returns the state of the current session.",
           "The argument lists below describe types. Send standard JSON with quoted keys.", "",
           "A question mark marks an optional field. An equals sign gives a schema default.",
           "`uint` types are unsigned. `[T, …]` means an array and `[T × N]` has exactly N entries.",
           "Every operation also accepts `if_revision`, the last nonnegative map revision.",
           "On a mismatch, inspect the map again before retrying. Use `--schema` for machine-readable details.", ""]
    for title in groups:
        out.append(f"- [{title}](#{title.lower().replace(' ', '-')})")
    for title, group in groups.items():
        out.extend(["", f"## {title}"])
        for name in group:
            tool = tools[name]
            args = list(fields(tool["inputSchema"]))
            if not tool.get("description"):
                raise ValueError(f"Document {name} in the Command enum")
            out.extend(["", f"### `{name}`", "", tool["description"], ""])
            if name in NOTES:
                out.extend([NOTES[name], ""])
            out.extend([f"- `{arg}`" for arg in args] or ["No operation-specific arguments."])
    return "\n".join(out) + "\n"


# Argument roles follow source/src/game/script.c. The native masks supply
# the types, but cannot distinguish a destination variable from an input.
ROLES = {
    "SCT_HAS_GOLD": "owner minimum",
    "SCT_LOCAL_FLAG": "flag",
    "SCT_EQ": "left right",
    "SCT_LE": "left right",
    "SCT_PC_QUEST_STATE": "player quest state",
    "SCT_GLOBAL_QUEST_STATE": "quest state",
    "SCT_OBJ_HAS_BLESS": "character blessing",
    "SCT_OBJ_HAS_CURSE": "character curse",
    "SCT_OBJ_MET_PC_BEFORE": "npc player",
    "SCT_OBJ_HAS_ITEM_NAMED": "owner item_name",
    "SCT_OBJ_FOLLOWING_PC": "npc player",
    "SCT_OBJ_IS_MONSTER_OF_TYPE": "creature monster_type",
    "SCT_OBJ_IS_NAMED": "object name_id",
    "SCT_OBJ_IS_WIELDING_ITEM": "character item_name",
    "SCT_OBJ_CAN_OPEN_CONTAINER": "character container",
    "SCT_OBJ_CAN_SEE_OBJ": "observer target",
    "SCT_OBJ_CAN_HEAR_OBJ": "listener target",
    "SCT_OBJ_IS_AT_LOCATION": "object x y",
    "SCT_OBJ_HAS_REPUTATION": "character reputation",
    "SCT_OBJ_WITHIN_RANGE": "object radius x y",
    "SCT_OBJ_IS_INFLUENCED_BY_SPELL": "target spell",
    "SCT_RUMOR_KNOWN": "character rumor",
    "SCT_RUMOR_QUELLED": "rumor",
    "SCT_GLOBAL_FLAG": "flag",
    "SCT_CAN_OPEN_PORTAL": "character portal direction",
    "SCT_SECTOR_IS_BLOCKED": "tile_x tile_y",
    "SCT_MONSTERGEN_DISABLED": "generator",
    "SCT_KNOWS_SPELL": "character spell",
    "SCT_MASTERED_SPELL_COLLEGE": "character college",
    "SAT_DIALOG": "line",
    "SAT_CHANGE_THIS_SCRIPT_TO_SCRIPT": "script",
    "SAT_CALL_SCRIPT": "script line triggerer attachee",
    "SAT_SET_LOCAL_FLAG": "flag",
    "SAT_CLEAR_LOCAL_FLAG": "flag",
    "SAT_ASSIGN_NUM": "out value",
    "SAT_ADD": "out left right",
    "SAT_SUBTRACT": "out left right",
    "SAT_MULTIPLY": "out left right",
    "SAT_ASSIGN_OBJ": "out_object source",
    "SAT_SET_PC_QUEST_STATE": "player quest state",
    "SAT_SET_QUEST_GLOBAL_STATE": "quest state",
    "SAT_CRITTER_FOLLOW": "follower leader",
    "SAT_FLOAT_LINE": "line speaker",
    "SAT_PRINT_LINE": "line message_type",
    "SAT_ADD_BLESSING": "blessing recipient",
    "SAT_REMOVE_BLESSING": "blessing recipient",
    "SAT_ADD_CURSE": "curse recipient",
    "SAT_REMOVE_CURSE": "curse recipient",
    "SAT_GET_REACTION": "npc player out",
    "SAT_SET_REACTION": "npc player reaction",
    "SAT_ADJUST_REACTION": "npc player delta",
    "SAT_GET_ARMOR": "object out",
    "SAT_GET_STAT": "stat character out",
    "SAT_GET_OBJECT_TYPE": "object out",
    "SAT_ADJUST_GOLD": "owner delta",
    "SAT_ATTACK": "target attacker",
    "SAT_RANDOM": "lower upper out",
    "SAT_GET_SOCIAL_CLASS": "character out",
    "SAT_GET_ORIGIN": "character out",
    "SAT_TRANSFORM_ATTACHEE_INTO_BASIC_PROTOTYPE": "prototype",
    "SAT_TRANSFER_ITEM": "item_name source recipient",
    "SAT_GET_STORY_STATE": "out",
    "SAT_SET_STORY_STATE": "state",
    "SAT_TELEPORT": "traveler encoded_map x y",
    "SAT_SET_DAY_STANDPOINT": "npc x y",
    "SAT_SET_NIGHT_STANDPOINT": "npc x y",
    "SAT_GET_SKILL": "skill character out",
    "SAT_CAST_SPELL": "caster spell target",
    "SAT_MARK_MAP_LOCATION": "area player",
    "SAT_SET_RUMOR": "rumor character",
    "SAT_QUELL_RUMOR": "rumor character",
    "SAT_CREATE_OBJECT": "prototype near_object",
    "SAT_SET_LOCK_STATE": "object locked",
    "SAT_CALL_SCRIPT_IN": "script line triggerer attachee delay_seconds",
    "SAT_CALL_SCRIPT_AT": "script line triggerer attachee time_seconds",
    "SAT_CHANGE_ART_NUM": "object art",
    "SAT_DAMAGE": "target amount damage_type",
    "SAT_CAST_SPELL_ON": "spell target",
    "SAT_ACTION_PERFORM_ANIMATION": "object animation",
    "SAT_GIVE_QUEST_XP": "character quest_level",
    "SAT_WRITTEN_UI_START_BOOK": "book object",
    "SAT_WRITTEN_UI_START_IMAGE": "image object",
    "SAT_CREATE_ITEM": "prototype owner",
    "SAT_ACTION_WALK_TO": "character x y",
    "SAT_GET_WEAPON_TYPE": "object out",
    "SAT_DISTANCE_BETWEEN": "first second out",
    "SAT_ADD_REPUTATION": "character reputation",
    "SAT_REMOVE_REPUTATION": "character reputation",
    "SAT_ACTION_RUN_TO": "character x y",
    "SAT_HEAL_HP": "character amount",
    "SAT_HEAL_FATIGUE": "character amount",
    "SAT_ADD_EFFECT": "target effect cause",
    "SAT_REMOVE_EFFECT": "target effect",
    "SAT_ACTION_USE_ITEM": "source item target skill modifier",
    "SAT_GET_MAGICTECH_ADJUSTMENT": "value item source target out",
    "SAT_CALL_SCRIPT_EX": "attachee event line triggerer",
    "SAT_PLAY_SOUND": "sound",
    "SAT_PLAY_SOUND_ON": "sound object",
    "SAT_GET_AREA": "object out",
    "SAT_QUEUE_NEWSPAPER": "newspaper priority",
    "SAT_PLAY_SOUND_SCHEME": "music ambient",
    "SAT_GET_FACTION": "object out",
    "SAT_GET_SCROLL_DISTANCE": "out",
    "SAT_GET_MAGICTECH_ADJUSTMENT_EX": "value item source out",
    "SAT_RENAME": "object name_id",
    "SAT_SET_WRITTEN_START": "object start",
    "SAT_GET_LOCATION": "object out_x out_y",
    "SAT_GET_DAY_SINCE_STARTUP": "out",
    "SAT_GET_CURRENT_HOUR": "out",
    "SAT_GET_CURRENT_MINUTE": "out",
    "SAT_CHANGE_SCRIPT": "object event script",
    "SAT_SET_GLOBAL_FLAG": "flag",
    "SAT_CLEAR_GLOBAL_FLAG": "flag",
    "SAT_FADE_AND_TELEPORT": "time sound movie traveler encoded_map x y",
    "SAT_FADE": "time sound movie delay",
    "SAT_PLAY_SPELL_EYE_CANDY": "effect object",
    "SAT_GET_HOURS_SINCE_STARTUP": "out",
    "SAT_TOGGLE_SECTOR_BLOCKED": "tile_x tile_y",
    "SAT_GET_HIT_POINTS": "character out_current out_max",
    "SAT_GET_FATIGUE_POINTS": "character out_current out_max",
    "SAT_TOGGLE_MONSTER_GENERATOR": "generator",
    "SAT_GET_ARMOR_COVERAGE": "object out",
    "SAT_GIVE_SPELL_MASTERY_IN_COLLEGE": "character college",
    "SAT_UNFOG_TOWNMAP": "map",
    "SAT_START_WRITTEN_UI": "text object",
    "SAT_ACTION_TRY_TO_STEAL_100_COINS": "thief victim",
    "SAT_STOP_SPELL_EYE_CANDY": "effect object",
    "SAT_CAST_FREE_SPELL": "caster spell target",
    "SAT_SET_PC_QUEST_UNBOTCHED": "character quest",
    "SAT_PLAY_SCRIPT_EYE_CANDY": "effect object",
    "SAT_ACTION_CAST_UNRESISTABLE_SPELL": "caster spell target",
    "SAT_ACTION_CAST_FREE_UNRESISTABLE_SPELL": "caster spell target",
    "SAT_TOUCH_ART": "art",
    "SAT_STOP_SCRIPT_EYE_CANDY": "effect object",
    "SAT_REMOVE_SCRIPT_CALL": "script attachee",
    "SAT_DESTROY_ITEM_NAMED": "item_name owner",
    "SAT_HEAL_POISON": "character amount",
    "SAT_STOP_SPELL": "spell object",
    "SAT_QUEUE_SLIDE": "slide",
    "SAT_SET_ROTATION": "object rotation",
    "SAT_SET_FACTION": "object faction",
    "SAT_DRAIN_CHARGES": "quantity object",
    "SAT_CAST_UNRESISTABLE_SPELL": "spell target",
    "SAT_ADJUST_STAT": "stat character delta",
    "SAT_APPLY_UNRESISTABLE_DAMAGE": "target amount damage_type",
    "SAT_SET_AUTOLEVEL_SCHEME": "character scheme",
    "SAT_SET_DAY_STANDPOINT_EX": "npc x y encoded_map",
    "SAT_SET_NIGHT_STANDPOINT_EX": "npc x y encoded_map",
}


def operations():
    header = (TOOLS / "worlded/src/script_labels.inc").read_text(encoding="utf-8")

    def values(field):
        block = header.split(field + "[]=", 1)[1].split("{", 1)[1].split("}", 1)[0]
        return json.loads("[" + re.sub(r"//.*", "", block).strip().rstrip(",") + "]")

    out = ["# Script events, conditions and actions", "",
           "See [the language guide](language.md) for expressions, control flow and examples.",
           "These tables use the same operation names and operand masks as the editors.",
           "Choose an [event](#events) on the object in WorldEd. Use [conditions](#conditions)",
           "in a test and [actions](#actions) as statements. The numeric codes belong to separate tables.", "",
           "In signatures, `object` is an object focus and `number` is a numeric operand.",
           "Arguments follow the occupied native slots from left to right. The last column",
           "names them in that order. Replace placeholders with actual arguments.", "",
           "- For `out` and `out_…` positions, use writable operands. For example, declare",
           "  `let hour = 0;` before calling `get_current_hour(hour);`.",
           "- An `item_name` refers to an internal name ID. A `prototype` creates an instance.",
           "- For `encoded_map`, add 4999 to the destination map ID. WorldEd jump points",
           "  take the plain map ID. Coordinates use tiles unless stated otherwise.",
           "- An `event` is an index in the table below. Script instruction numbers can",
           "  change after compilation. Check them before using a timed call.", "",
           "## Events", "", "| Index | Attachment |", "| ---: | --- |"]
    records = []
    for index, name in enumerate(values("attachmentNames")):
        records.append({"kind": "event", "code": index, "name": name})
        out.append(f"| {index} | `{name}` |")
    known = set()
    for kind in ("condition", "action"):
        out.extend(["", "## " + kind.title() + "s", "",
                    "| Code | Native operation | Structured call | Argument roles |",
                    "| ---: | --- | --- | --- |"])
        names = values(kind + "Names")
        known.update(names)
        masks = values(kind + "Operands")
        focuses = values(kind + "ObjectOperands")
        if not len(names) == len(masks) == len(focuses):
            raise ValueError(f"Inconsistent {kind} table")
        for code, (name, mask, focus) in enumerate(zip(names, masks, focuses)):
            args = ["object" if focus & (1 << slot) else "number"
                    for slot in range(8) if mask & (1 << slot)]
            call = f"`{name[4:].lower()}({', '.join(args)})`"
            if kind == "condition" and code == 0:
                call = "`true`"
            if kind == "action" and code == 3:
                call = "Use `goto name;` with `label name:`"
            if kind == "action" and code in (18, 19, 20):
                call = "Use structured loops and `break;`"
            if kind == "action" and code == 14:
                call = "Unavailable in the original runtime"
            labels = ROLES.get(name, "").split()
            if labels and len(labels) != len(args):
                raise ValueError(f"Check argument roles for {name}")
            records.append({
                "kind": kind, "code": code, "name": name, "syntax": call.replace("`", ""),
                "arguments": [
                    {"type": arg, "role": labels[i] if labels else arg}
                    for i, arg in enumerate(args)
                ],
            })
            roles = ", ".join(labels) or "—"
            out.append(f"| {code} | `{name}` | {call} | {roles} |")
    if ROLES.keys() - known:
        raise ValueError(f"Unknown operation roles: {sorted(ROLES.keys() - known)}")
    catalog = "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in records)
    return "\n".join(out) + "\n", catalog


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=TOOLS.parent / "target/release" / EXE)
    parser.add_argument("--write", action="store_true", help="Update the user tables, agent catalog and command reference")
    args = parser.parse_args()
    tables, catalog = operations()
    outputs = {
        SCRIPT_DOCS / "users/operations.md": tables,
        SCRIPT_DOCS / "agents/operations.jsonl": catalog,
        DOCS / "agents/reference.md": commands(args.binary.resolve()),
    }
    stale = False
    for path, content in outputs.items():
        if path.exists() and path.read_text(encoding="utf-8") == content:
            continue
        if args.write:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("w", encoding="utf-8", newline="\n") as handle:
                handle.write(content)
            print(f"Wrote {path.name}")
        else:
            print(f"Out of date: {path.name}. Run reference.py --write after rebuilding.")
            stale = True
    return int(stale)


if __name__ == "__main__":
    sys.exit(main())
