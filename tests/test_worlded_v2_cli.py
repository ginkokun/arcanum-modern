"""Exercise WorldEd's public agent transports against a disposable module."""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main(binaries):
    suffix = ".exe" if os.name == "nt" else ""
    world = binaries / ("worlded-renaissance-v2" + suffix)
    scripts = binaries / ("screditor-renaissance" + suffix)
    examples = Path(__file__).resolve().parents[1] / "examples/scripts"
    with tempfile.TemporaryDirectory(prefix="worlded-agent-") as directory:
        root = Path(directory)
        game = root / "Test game"
        terrain = game / "data/module template/terrain"
        terrain.mkdir(parents=True)
        (terrain / "terrain.mes").write_text("{0}{grass}\n{1}{dirt}", encoding="utf-8")

        def run(*args, requests=()):
            data = "".join(json.dumps(item) + "\n" for item in requests)
            result = subprocess.run(
                [world, "--game", game, "--module", "Harbor", *args],
                input=data, capture_output=True, encoding="utf-8", cwd=root, timeout=30,
            )
            assert result.returncode == 0, result.stderr
            if requests:
                return [json.loads(line) for line in result.stdout.splitlines()]
            return json.loads(result.stdout)

        create = {"op": "create_module"}
        assert not run("--jsonl", requests=[create])[0]["ok"]
        assert not (game / "modules/Harbor").exists()
        replies = run("--write", "--jsonl", requests=[
            create,
            {"op": "new_map", "width": 256, "height": 256},
            {"op": "set_start", "x": 96, "y": 96},
            {"op": "save_map_as", "name": "Landing"},
        ])
        assert len(replies) == 4 and all(r["ok"] for r in replies), replies
        state = run("--map", "Landing", "status")
        assert state["size"] == [256, 256] and state["map"]["x"] == 96
        export = {"op": "export_module"}
        assert not run("--jsonl", requests=[export])[0]["ok"]
        modules = root / "clean/modules"
        modules.mkdir(parents=True)
        changed = run("--map", "Landing", "--output-root", modules, "--jsonl", requests=[
            {"op": "set_start", "x": 97, "y": 96}, export, {"op": "undo"}, export, export,
        ])
        assert [r["ok"] for r in changed] == [True, False, True, True, False], changed
        archive = modules / "Harbor.dat"
        assert archive.stat().st_size == changed[3]["result"]["bytes"]
        assert not (game / "modules/Harbor.dat").exists()
        reopened = subprocess.check_output(
            [world, "--game", modules.parent, "--module", "Harbor", "--map", "Landing", "status"],
            cwd=root, timeout=30,
        )
        assert json.loads(reopened)["map"] == state["map"]
        schema = run("--schema")
        replies = run("--map", "Landing", "--mcp", requests=[
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                        "clientInfo": {"name": "test", "version": "1"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "inspect_terrain", "arguments": {"sx": 1, "sy": 1}}},
        ])
        assert [r["id"] for r in replies] == [1, 2, 3]
        assert replies[1]["result"]["tools"] == schema["tools"]
        assert replies[2]["result"]["structuredContent"]["primary"] == 0

        missing = run("--jsonl", requests=[{"op": "get_sprite", "art": 0x400004C0}])[0]
        assert not missing["ok"] and "0x400004c0" in str(missing), missing

        # Both editors must resolve symbolic dialogue targets identically.
        compiled = root / "compiled"
        subprocess.run([scripts, "--compile-project", examples, "--output", compiled],
                       cwd=root, timeout=30, check=True)
        stem = "49001_reward_keeper"
        script = (examples / (stem + ".wscript")).read_text(encoding="utf-8")
        dialogue = (examples / (stem + ".wdlg")).read_text(encoding="utf-8")
        result = run("--jsonl", requests=[{"op": "compile_script", "source": script}])
        labels = result[0]["result"]["labels"]
        assert labels["reward"] > 0
        request = {"op": "compile_dialogue", "source": dialogue, "labels": labels,
                   "id": 49001, "export": True}
        assert not run("--jsonl", requests=[request])[0]["ok"]
        output = root / "review"
        output.mkdir()
        results = run("--output-root", output, "--jsonl", requests=[request, request])
        assert results[0]["ok"] and not results[1]["ok"], results
        expected = (compiled / "dlg" / (stem + ".dlg")).read_bytes()
        assert base64.b64decode(results[0]["result"]["dlg"]) == expected
        assert (output / "49001.dlg").read_bytes() == expected
        folder = game / "modules/Harbor/dlg"
        folder.mkdir(exist_ok=True)
        incomplete = b"// comment\r\n{999}{legacy}{}{}{}{}"
        for number, payload in [(49001, expected), (49002, incomplete), (49003, b"{1}{broken")]:
            (folder / f"{number}keeper.dlg").write_bytes(payload)
        clean, legacy, broken = run("--jsonl", requests=[
            {"op": "read_dialogue", "id": i} for i in [49001, 49002, 49003]
        ])
        assert clean["result"]["source"] and not clean["result"]["warnings"]
        assert legacy["result"]["source"] is None and legacy["result"]["warnings"]
        assert legacy["result"]["lines"] == 1
        assert base64.b64decode(legacy["result"]["dlg"]) == incomplete
        assert not broken["ok"]
        print("WorldEd module, JSONL, MCP and ScrEditor dialogue checks passed")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
