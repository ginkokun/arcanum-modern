"""Asset-free: parts made by the real offline builder, read as a set by the real game reader.

The builder makes v1 versions. This harness turns them into a set the way an
installer would: the same bytes under their Part IDs, and an index over them.
No tool in the repository does that yet.
"""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
import tempfile

from a3a import command, part, planner_rows
from catalogue_parts import STATIC, write_static
from part_store import Live, Paint, Table, activate, png, publish, size_of
from prepared import ART, PALETTES, fixture

builder, manifest_probe, planner = (Path(p).resolve(strict=True) for p in sys.argv[3:6])


def assemble(root, built):
    """Copies built versions into a new set store. Returns the index entries by ART path."""
    root.joinpath("parts").mkdir(parents=True)
    root.joinpath("reports").mkdir()
    entries = {}
    for version in built:
        text = version.joinpath("manifest.json").read_bytes()
        rows = json.loads(text)["resources"]
        name = sha256(text).hexdigest()
        shutil.copytree(version, root / "parts" / name)
        entries[rows[0]["art_path"]] = (name, len(text), rows)
    return entries


class At:
    def __init__(self, root):
        self.root = root


with tempfile.TemporaryDirectory(prefix="arcanum-built-set-") as tmp:
    tmp = Path(tmp).resolve()
    install, spec, animation, _ = fixture(tmp / "authored")
    static = tmp / "static-frames"
    picks = [write_static(install, static), json.loads(spec.read_bytes())[0][1]]
    specs = []
    for i, planned in enumerate(planner_rows(tmp, builder, planner, install, picks)):
        specs.append(tmp / f"part-{i}.json")
        specs[-1].write_text(json.dumps(planned), encoding="utf-8")

    # Two builds of the same inputs give the same Part IDs, so the same set.
    stores, versions = [tmp / "one", tmp / "two"], []
    for store in stores:
        made = [part(builder, "build", store, install, s, frames, tmp) for s, frames in zip(specs, (static, animation))]
        assert [part(builder, "verify", store, install, s, frames, tmp) for s, frames in zip(specs, (static, animation))] == made
        versions.append([store / v for v in made])
    sets = []
    for i, built in enumerate(versions):
        root = tmp / f"set{i}"
        entries = assemble(root, built)
        sets.append(publish(root, list(entries.values())))
        activate(root, sets[-1])
    assert sets[0] == sets[1] and set(entries) == {STATIC, ART}
    store, scene = tmp / "set0", install / "data"

    # Every table of a built part is taken whole and charged exactly.
    run = Table(At(store))
    run("load")
    for number, (_, _, rows) in enumerate(sorted(entries.values())):
        assert run("use", number)[:3] == ("open", number + 1, sum(size_of(r) for _, _, r in sorted(entries.values())[:number + 1]))
    assert run.end() == []

    # The same pixels as from each version by itself: every palette, rotation and frame.
    draws = [("draw", 0, 0)] + [("unit", 0, p) for p in PALETTES]
    alone = []
    for version, commands in zip(versions[0], (draws[:1], draws[1:])):
        run = Paint(scene, v1=version)
        run("configure", 64 << 20)
        alone += [run(*c)[0] for c in commands]
        assert run.end() == []
    run = Paint(scene, At(store))
    run("load"), run("configure", 64 << 20)
    together = [run(*c)[:2] for c in draws]
    assert together == [(picture, 0) for picture in alone] and all(p.startswith("hd ") for p in alone), (together, alone)
    assert [int(p.split()[1]) for p in alone] == [1] + [16] * len(PALETTES)
    assert run.end() == []

    # And through the start, the switch and the frame of the game.
    scene.joinpath("art/mouse.art").write_bytes(scene.joinpath(STATIC).read_bytes())
    run = Live(scene, store)
    before = run("frame", 1)
    run("hd")
    assert run("frame", 1) == "hd 1 1f40c9" and run.now["kind"] == "set" and run.now["open"] == 1
    run("classic")
    assert run("frame", 1) == before and before.startswith("classic 0 ") and run.end() == []

    # One changed byte anywhere is found at first use, though the version of the builder still matches.
    name, _, rows = entries[STATIC]
    for file in ("manifest.json", rows[0]["frames"][0]["image"]):
        path = store / "parts" / name / file
        good = path.read_bytes()
        path.write_bytes(good[:-1] + bytes([good[-1] ^ 1]))
        run = Paint(scene, At(store))
        run("load"), run("configure", 64 << 20)
        assert run(*draws[0])[:2] == ("original", 0) and run(*draws[1])[:2] == (alone[1], 0)
        assert f"HD: part {name} quarantined until restart (marker left)" in run.end(), file
        store.joinpath("reports", f"{name}.quarantine").unlink()
        path.write_bytes(good)
    # The builder's own native check reads a part of the set as it read the version.
    for (part_id, _, _), version in zip((entries[STATIC], entries[ART]), versions[0]):
        reports = [command([manifest_probe, "--verify-part", folder], tmp) for folder in (store / "parts" / part_id, version)]
        assert reports[0].returncode == 0 and reports[0].stdout == reports[1].stdout, reports

print(f"PASS: {len(entries)} parts of the offline builder as a set, {sum(int(p.split()[1]) for p in alone)} images equal")
