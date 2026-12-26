"""Asset-free: the parts of a real offline build as transfer files, laid out again and compared with the store.

    packed_set.py BUILDER [OUT]     OUT, if named, is a new folder that keeps the transfer files

The reader below is a second, plain statement of the form. It checks nothing: that is the installer's work.
"""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import shutil
import struct
import sys
import tempfile

import catalogue_parts
from a3a import PYTHON, capture, command, part, passed
from prepared import fixture

builder = Path(sys.argv[1]).resolve(strict=True)
tools = Path(__file__).resolve().parents[2] / "tools/arc-hd"
STILLS = ((catalogue_parts.STATIC, (31, 64, 201, 255)), ("art/catalogue-second.art", (201, 64, 31, 255)))


def sha(data):
    return sha256(data).hexdigest()


def compact(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def file(path, value):
    path.write_bytes(value if type(value) is bytes else compact(value))
    return path


def tree(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def lay_out(data, manifest_bytes):
    assert data[:8] == b"ARCPART1"
    end = 8 + manifest_bytes
    result = {"manifest.json": data[8:end]}
    names = [f["image"] for r in json.loads(data[8:end])["resources"] for f in r["frames"]]
    sizes = struct.unpack_from(f"<{len(names)}I", data, end)
    end += 4 * len(names)
    for name, size in zip(names, sizes, strict=True):
        result[name] = data[end:end + size]
        end += size
    assert end == len(data) and len(result) == len(names) + 1
    return result


with tempfile.TemporaryDirectory(prefix="arcanum-packed-set-") as tmp:
    tmp = Path(tmp).resolve()

    # The limits of the helper that downloads, just reached and just passed.
    tool = runpy.run_path(str(tools / "pack_parts.py"))
    helper = Path(__file__).resolve().parents[2].joinpath("tools/hd-media/src/manifest.rs").read_text()
    assert "MANIFEST_LIMIT: u64 = 1 << 20;" in helper and "FILE_LIMIT: u64 = 8 << 30;" in helper
    assert (tool["LIST_LIMIT"], tool["FILE_LIMIT"]) == (1 << 20, 8 << 30)
    empty = len(tool["list_bytes"]([""]))
    assert len(tool["list_bytes"](["x" * ((1 << 20) - empty)])) == 1 << 20
    small = file(tmp / "small", b"1234")
    tool["listed"].__globals__["FILE_LIMIT"] = 4
    assert tool["listed"](small) == dict(preset="textures", name="small", bytes=4, sha256=sha(b"1234"))
    tool["listed"].__globals__["FILE_LIMIT"] = 3
    for reason, call, value in (("exceeds 1 MiB", "list_bytes", ["x" * ((1 << 20) - empty + 1)]), ("exceeds 8 GiB", "listed", small)):
        try:
            tool[call](value)
        except ValueError as exc:
            assert reason in str(exc), exc
        else:
            raise AssertionError(reason)
    install, spec, moving, _ = fixture(tmp / "authored")
    jobs = [("walk", json.loads(spec.read_bytes())[0][1], moving)]
    for n, (name, color) in enumerate(STILLS):
        catalogue_parts.STATIC = name
        jobs.append((f"static-{n}", catalogue_parts.write_static(install, tmp / f"frames{n}", color), tmp / f"frames{n}"))

    def make(store, versions, starter, name):
        """A set of these versions by the real command. Returns its set.json."""
        dest = tmp / f"set-{name}"
        report = json.loads(passed([*PYTHON, tools / "make_set.py", store, file(tmp / f"{name}-versions.json", versions),
                                    file(tmp / f"{name}-starter.json", dict(schema=1, starter=starter)), dest], tmp))
        return dest / report["set"] / "set.json"

    def pack(store, versions, index, dest):
        return [*PYTHON, tools / "pack_parts.py", store, file(tmp / "pack-versions.json", versions), index, dest]

    # Two builds of the same inputs, named in another order, give the same files.
    stores, results = [tmp / "one", tmp / "two"], []
    for store in stores:
        versions = []
        for family, members, frames in jobs:
            row = file(tmp / f"{family}.json", [[family, members]])
            versions.append(part(builder, "build", store, install, row, frames, tmp))
            assert part(builder, "attest", store, install, row, frames, tmp) == versions[-1]
        ids = {json.loads((store / f"{v}.verified.json").read_bytes())["part_id"]: v for v in versions}
        stills = sorted(i for i, v in ids.items() if v != versions[0])  # marked for the test only
        index = make(store, versions, stills, store.name)
        before = capture([store])
        report = json.loads(passed(pack(store, versions[::-1] if results else versions, index, tmp / f"{store.name}-packed"), tmp))
        assert capture([store]) == before
        results.append((tree(tmp / f"{store.name}-packed"), report))
    assert results[0] == results[1]
    packed, report = results[0]
    rows = json.loads(packed["set.json"])["parts"]
    assert set(packed) == {*ids, "set.json", "manifest.json"} and packed["set.json"] == index.read_bytes()
    assert packed["manifest.json"] == json.dumps(dict(format=1, files=[
        dict(preset="textures", name=n, bytes=len(packed[n]), sha256=sha(packed[n])) for n in (*sorted(ids), "set.json")]),
        separators=(",", ":")).encode() + b"\n"
    assert report == dict(list_sha256=sha(packed["manifest.json"]), set_sha256=sha(packed["set.json"]), parts=3,
                          bytes=sum(len(packed[i]) for i in ids))

    # Every file of the store comes back, and the numbers in the set describe exactly these files.
    pictures = 0
    for row in rows:
        laid = lay_out(packed[row["id"]], row["manifest_bytes"])
        assert laid == tree(stores[0] / ids[row["id"]]) and sha(laid["manifest.json"]) == row["id"]
        assert (row["files"], row["bytes"]) == (len(laid), sum(map(len, laid.values())))
        assert len(packed[row["id"]]) == 8 + 4 * (row["files"] - 1) + row["bytes"]
        pictures += row["files"] - 1
    assert pictures == 34

    if len(sys.argv) > 2:
        shutil.copytree(tmp / "one-packed", sys.argv[2])

    store, dest = stores[1], tmp / "refused"

    def refused(reason, versions, index, dest=dest):
        before, beside = capture([store]), {p.name for p in tmp.iterdir()}
        result = command(pack(store, versions, index, dest), tmp)
        assert (result.returncode, result.stdout) == (1, "") and reason in result.stderr, (reason, result)
        assert capture([store]) == before and {p.name for p in tmp.iterdir()} == beside, reason

    # The versions and the parts of the set are the same ones.
    refused("a part of the set without a version", versions[1:], index)
    refused("is there twice", [*versions, versions[0]], index)
    refused("is not in the set", versions, make(store, versions[1:], [], "fewer"))
    refused("not attested", [*versions[1:], "0" * 64], index)
    refused("not a version", ["../" + versions[0]], index)
    refused("expected a JSON list", dict(versions=versions), index)
    refused("without a version", [], index)

    # The set is the one of these versions, to the byte.
    good = json.loads(index.read_bytes())
    other = tmp / "other-set.json"
    for key in ("manifest_bytes", "files", "bytes"):
        for change in (lambda row: row.update({key: row[key] + 1}), lambda row: row.pop(key)):
            wrong = json.loads(index.read_bytes())
            change(wrong["parts"][1])
            refused(f"{wrong['parts'][1]['id']}: the set has another {key}", versions, file(other, compact(wrong) + b"\n"))
    for wrong in (dict(good, more=1), dict(good, arts=good["arts"][1:]), dict(good, engine=dict(min=1, below=3)),
                  dict(good, parts=good["parts"][::-1])):
        refused("not the one make_set.py writes", versions, file(other, compact(wrong) + b"\n"))
    refused("not the one make_set.py writes", versions, file(other, compact(good)))
    refused("other-set.json: ", versions, file(other, b"{"))
    refused("KeyError", versions, file(other, {}))
    refused("there twice", versions, file(other, b'{"schema":1,"schema":1}'))

    # Where the result goes.
    refused("outside STORE", versions, index, store / "inside")
    for make_dest in (Path.mkdir, lambda p: p.symlink_to(tmp / "nowhere"), lambda p: p.write_bytes(b"")):
        make_dest(tmp / "taken")
        refused("exists", versions, index, tmp / "taken")
        tmp.joinpath("taken").rmdir() if (tmp / "taken").is_dir() else (tmp / "taken").unlink()
    refused("No such file", versions, index, tmp / "nowhere/packed")
    marker = store / ".arc-hd-store"
    marker.unlink()
    refused(".arc-hd-store: missing", versions, index)
    marker.write_bytes(b"")

    # The bytes of the store are read again, not believed.
    folder, receipt = store / versions[1], store / f"{versions[1]}.verified.json"
    manifest = folder / "manifest.json"
    kept, sealed = manifest.read_bytes(), receipt.read_bytes()
    picture = folder / json.loads(kept)["resources"][0]["frames"][0]["image"]
    for path, reason in ((manifest, "another part_id"), (picture, "changed image"), (receipt, "verified.json")):
        data = path.read_bytes()
        path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        refused(reason, versions, index)
        path.write_bytes(data)
    file(folder / "note.txt", b"")
    refused("unexpected file", versions, index)
    (folder / "note.txt").unlink()

    # Parts that the builder never makes. Their receipts are rewritten here so that only the named check can refuse.
    def reseal(data):
        manifest.write_bytes(data)
        file(receipt, dict(json.loads(sealed), part_id=sha(data), manifest_bytes=len(data)))

    image = picture.relative_to(folder).as_posix()
    for name, reason in (("images/u0/nul.png", "a device name"), ("images/com1/0.png", "a device name"),
                         ("images/u0/A.png", "not an image path"), ("other/0.png", "not an image path")):
        reseal(kept.replace(image.encode(), name.encode()))
        moved = folder / name
        moved.parent.mkdir(parents=True, exist_ok=True)
        picture.rename(moved)
        for empty in (picture.parent, picture.parent.parent):
            if not any(empty.iterdir()):
                empty.rmdir()
        refused(reason, versions, make(store, versions, [], "renamed"))
        picture.parent.mkdir(parents=True, exist_ok=True)
        moved.rename(picture)
        if moved.parent != picture.parent:
            moved.parent.rmdir()
    data = picture.read_bytes()
    picture.write_bytes(b"")
    reseal(kept.replace(sha(data).encode(), sha(b"").encode()))
    refused("an empty image", versions, make(store, versions, [], "empty"))
    picture.write_bytes(data)
    manifest.write_bytes(kept), receipt.write_bytes(sealed)

    # One file named by two frames: neither tool counts it as two.
    walk, sealed = store / versions[0], (store / f"{versions[0]}.verified.json").read_bytes()
    doc = json.loads(walk.joinpath("manifest.json").read_bytes())
    first, second = doc["resources"][0]["frames"][:2]
    walk.joinpath(second["image"]).unlink()
    second.update(image=first["image"], image_sha256=first["image_sha256"])
    data = compact(doc)
    walk.joinpath("manifest.json").write_bytes(data)
    file(store / f"{versions[0]}.verified.json", dict(json.loads(sealed), part_id=sha(data), manifest_bytes=len(data)))
    refused("an image is named twice", versions, index)
    result = command([*PYTHON, tools / "make_set.py", store, tmp / "two-versions.json", tmp / "fewer-starter.json", dest], tmp)
    assert result.returncode == 1 and "an image is named twice" in result.stderr and not dest.exists(), result

print(f"PASS: {len(ids)} parts packed and laid out again, {pictures} images, {report['bytes']} bytes")
