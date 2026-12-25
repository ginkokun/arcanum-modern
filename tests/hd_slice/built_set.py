"""Asset-free: parts made by the real offline builder, read as a set by the real game reader.

The builder makes v1 versions and make_set.py writes the index over them. This
harness only does the installer's part: the same bytes under their Part IDs.
"""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
import tempfile

from a3a import PYTHON, capture, command, part, passed, planner_rows
from catalogue_parts import STATIC, write_static
from part_store import Live, Paint, Table, activate, size_of
from prepared import ART, PALETTES, fixture

builder, manifest_probe, planner = (Path(p).resolve(strict=True) for p in sys.argv[3:6])
make_set = planner.with_name("make_set.py")


def index(store, versions, starter, dest):
    """The command that writes the index. `starter` is a list of Part IDs or the bytes of the file."""
    lists = [dest.with_name(f"{dest.name}-{n}.json") for n in ("versions", "starter")]
    lists[0].write_text(json.dumps(versions))
    lists[1].write_bytes(starter if type(starter) is bytes else json.dumps(dict(schema=1, starter=starter)).encode())
    return [*PYTHON, make_set, store, *lists, dest]


def refused(tmp, reason, store, versions, starter=()):
    before = capture([store])
    result = command(index(store, versions, list(starter), tmp / "refused"), tmp)
    assert (result.returncode, result.stdout) == (1, "") and reason in result.stderr, (reason, result)
    assert not (tmp / "refused").exists() and capture([store]) == before


def assemble(root, built):
    """Copies built versions into a new set store. Returns their IDs, sizes and rows by ART path."""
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
        # Built and not attested: no set, whichever part it is.
        for s, frames, version in zip(specs, (static, animation), made):
            refused(tmp, f"{version}: not attested", store, made)
            assert part(builder, "attest", store, install, s, frames, tmp) == version
        versions.append([store / v for v in made])
    reports = []
    for i, built in enumerate(versions):
        root = tmp / f"set{i}"
        entries = assemble(root, built)
        # The order in which the versions are named does not matter, nor does the store.
        names = [v.name for v in built]
        ids = sorted(name for name, _, _ in entries.values())
        call = index(stores[i], names[::-1] if i else names, ids, root)
        before = capture([stores[i]])
        report = json.loads(passed(call, tmp))
        assert json.loads(passed(call, tmp)) == report and capture([stores[i]]) == before
        assert not root.joinpath("active").exists()
        reports.append(report)
        activate(root, report["set"])
    assert reports[0] == reports[1] and set(entries) == {STATIC, ART}
    folder = tmp / "set0" / report["set"]
    text, marks = folder.joinpath("set.json").read_bytes(), tmp.joinpath("set0-starter.json").read_bytes()
    weight = {i: sum(p.stat().st_size for p in tmp.joinpath("set0/parts", i).rglob("*") if p.is_file()) for i in ids}
    count = {entries[STATIC][0]: 2, entries[ART][0]: 33}
    assert report == dict(schema=1, set=sha256(text).hexdigest(), set_bytes=len(text), parts=2, arts=2, starter_parts=2,
                          starter_bytes=sum(weight.values()), starter_list_sha256=sha256(marks).hexdigest())
    assert {p.name for p in folder.iterdir()} == {"set.json", "set.receipt.json"}
    assert json.loads(folder.joinpath("set.receipt.json").read_bytes()) == report

    def content(*starter):
        sizes = {name: size for name, size, _ in entries.values()}
        return dict(
            schema=1, engine=dict(min=1, below=2),
            parts=[dict(id=i, starter=i in starter, manifest_bytes=sizes[i], files=count[i], bytes=weight[i]) for i in ids],
            arts=[dict(path=a, part=entries[a][0], source_sha256=sha256((install / "data" / a).read_bytes()).hexdigest())
                  for a in sorted((STATIC, ART))])

    assert json.loads(text) == content(*ids)

    # Only the starter list differs: another set over the same parts.
    names, versions_seen = [v.name for v in versions[0]], {report["set"]}
    for n, starter in enumerate(([], ids[:1], ids[1:])):
        dest = tmp / f"marked{n}"
        marked = json.loads(passed(index(stores[0], names, starter, dest), tmp))
        assert json.loads(dest.joinpath(marked["set"], "set.json").read_bytes()) == content(*starter)
        assert (marked["starter_parts"], marked["starter_bytes"]) == (len(starter), sum(weight[i] for i in starter))
        versions_seen.add(marked["set"])
    assert len(versions_seen) == 4
    # The same list in another file form is another approval: it does not replace the record.
    compact = json.dumps(dict(schema=1, starter=ids[1:]), separators=(",", ":")).encode()
    other = command(index(stores[0], names, compact, dest), tmp)
    assert other.returncode == 1 and "exists and differs" in other.stderr, other
    # Without the starter argument there is no default.
    usage = command([*PYTHON, make_set, stores[0], tmp / "set0-versions.json", tmp / "refused"], tmp)
    assert usage.returncode == 2 and "usage" in usage.stderr and not (tmp / "refused").exists(), usage

    refused(tmp, "not a part of this set", stores[0], names, ["0" * 64])
    refused(tmp, "not a part of this set", stores[0], names[:1], ids)
    refused(tmp, "must ascend", stores[0], names, ids[::-1])
    refused(tmp, "must ascend", stores[0], names, ids[:1] * 2)
    for wrong in (ids[0].upper(), ids[0][:-1]):
        refused(tmp, "not a Part ID", stores[0], names, [wrong])
    refused(tmp, "in two places", stores[0], names[:1] * 2)
    refused(tmp, "not attested", stores[0], ["0" * 64])
    refused(tmp, "not a version", stores[0], ["../" + names[0]])
    refused(tmp, "one or more", stores[0], [])
    refused(tmp, "expected a JSON list", stores[0], {names[0]: 1})

    # A receipt counts for its own version, its own manifest and the one check it names.
    receipts = [stores[1] / f"{name}.verified.json" for name in names]
    good = receipts[0].read_bytes()
    assert [p.read_bytes() for p in receipts] == [stores[0].joinpath(p.name).read_bytes() for p in receipts]
    receipt = json.loads(good)
    bad = [(receipts[1].read_bytes(), "another version")]
    bad += [(dict(receipt, **{key: value}), f"another {key}") for key, value in (
        ("schema", 2), ("check", "h8-verify-2"), ("recipe", "prepared-1"), ("part_id", "0" * 64),
        ("manifest_bytes", receipt["manifest_bytes"] + 1))]
    bad += [(dict(receipt, note=1), "other members"), ([], "other members")]
    bad += [({k: v for k, v in receipt.items() if k != key}, "other members") for key in receipt]
    bad += [(dict(receipt, images=receipt["images"] + 1), "other images"), (dict(receipt, schema=True), "another form"),
            (good + b"\n", "another form"), (b"{", f"{receipts[0]}: ")]
    for change, reason in bad:
        if type(change) is not bytes:
            change = json.dumps(change, sort_keys=True, separators=(",", ":")).encode()
        receipts[0].write_bytes(change)
        refused(tmp, reason, stores[1], names)
    receipts[0].write_bytes(good)
    image = json.loads(versions[1][0].joinpath("manifest.json").read_bytes())["resources"][0]["frames"][0]["image"]
    for file, reason in (("manifest.json", "another part_id"), (image, "changed image")):
        path = versions[1][0] / file
        kept = path.read_bytes()
        path.write_bytes(kept[:-1] + bytes([kept[-1] ^ 1]))
        refused(tmp, reason, stores[1], names)
        path.write_bytes(kept)
    extra = versions[1][0] / "note.txt"
    extra.write_text("not of the builder")
    refused(tmp, "unexpected file", stores[1], names)
    extra.unlink()
    extra.mkdir()
    refused(tmp, "unexpected file", stores[1], names)
    extra.rmdir()
    # A link in place of an image, even to the same bytes.
    linked, kept = versions[1][0] / image, tmp / "kept.png"
    linked.rename(kept)
    linked.symlink_to(kept)
    result = command(index(stores[1], names, ids, tmp / "refused"), tmp)
    assert result.returncode == 1 and "unexpected file" in result.stderr and not (tmp / "refused").exists(), result
    linked.unlink()
    kept.rename(linked)
    away = tmp / "away"
    versions[1][0].rename(away)
    refused(tmp, "missing or not a folder", stores[1], names)
    versions[1][0].symlink_to(away)
    result = command(index(stores[1], names, ids, tmp / "refused"), tmp)
    assert result.returncode == 1 and "missing or not a folder" in result.stderr and not (tmp / "refused").exists(), result
    versions[1][0].unlink()
    away.rename(versions[1][0])
    # Only a store of the builder, and never a result inside it.
    marker = stores[1] / ".arc-hd-store"
    marker.unlink()
    refused(tmp, ".arc-hd-store: missing", stores[1], names)
    marker.write_text("other")
    refused(tmp, ".arc-hd-store: too large", stores[1], names)
    marker.write_text("")
    before = capture([stores[1]])
    result = command([*index(stores[1], names, ids, tmp / "refused")[:-1], stores[1] / "inside"], tmp)
    assert result.returncode == 1 and "outside STORE" in result.stderr and capture([stores[1]]) == before, result
    assert json.loads(passed(index(stores[1], names, ids, tmp / "again"), tmp)) == report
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
