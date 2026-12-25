"""Synthetic v1 envelope. Optional argv[2]: MRV-712 Draft 2020-12 schema."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

probe = str(Path(sys.argv[1]).resolve())
frame = dict(rotation=0, frame=0, palette=0, logical_size=[7, 9], anchor=[-4, 2],
             offset=[0, -2], image="images/unit.png", image_sha256="b" * 64)
resource = dict(art_path="art/items/unit.art", source_sha256="a" * 64, scale=2,
                rotations=1, frames_per_rotation=1, fps=12, action_frame=-1, frames=[frame])
gold = dict(schema_version=1, pack_id="z", pack_version="0.0.1",
            pixel_format="rgba8-srgb-straight", resources=[resource])
# Public CI pins the golden; authorized callers additionally validate the pinned private schema.
raw = json.dumps(gold).encode()
assert sha256(raw).hexdigest() == "4d2788b9d1e21b0cc349a99af9c23b6ac4134b8a4dde03b70ff937fa1c6203b4"
if len(sys.argv) > 2:
    from jsonschema import Draft202012Validator
    schema = Path(sys.argv[2]).read_bytes()
    assert sha256(schema).hexdigest() == "76dee950738439a74c2cc0e95e38ed1b7f6d7c284f8668b4f0ee53c991c98e55"
    Draft202012Validator(json.loads(schema)).validate(gold)

with tempfile.TemporaryDirectory() as tmp:
    root, other = Path(tmp, "first"), Path(tmp, "second")
    other.mkdir()
    manifest = root / "manifest.json"
    image = root / frame["image"]
    image.parent.mkdir(parents=True)
    image.write_bytes(b"X")
    other.joinpath("manifest.json").write_text(json.dumps(dict(gold, pack_id="a", pack_version="9.0.0")))
    def run(*roots):
        return subprocess.run([probe, *roots], input="", text=True, capture_output=True, check=True)
    for invalid in [b"{", raw + b"!", raw.replace(b'"z"', b'"'+bytes([255])+b'"'),
                    raw.replace(b'"pack_id":', b'"pack_id":"x", "pack_id":'),
                    raw.replace(b'"scale": 2', b'"scale": 3'), raw.replace(b'"z"', b'"UP"'),
                    raw.replace(b'"fps": 12', b'"rate": 12'), raw.replace(b'"rotation": 0', b'"rotation": 2'),
                    raw.replace(b'"art/items/', b'"art/../'), raw.replace(b'"images/unit', b'"Images/unit'),
                    json.dumps(dict(gold, resources=[resource, resource])).encode(),
                    json.dumps(dict(gold, resources=[dict(resource, frames=[frame, frame])])).encode()]:
        manifest.write_bytes(invalid)
        p = run(root)
        assert p.stdout == "ready\n\n" and p.stderr.count("disabled root") == 1, (p, invalid[:40])
    with manifest.open("wb") as f:
        f.truncate(16 * 1024**2 + 1)
    assert run(root, other).stdout == "a\nready\n-\n"
    manifest.write_bytes(raw)
    assert run(root, other).stdout == "z\na\nready\nX-\n"
    # The marker is native timing, not the zero-based indexed image number.
    numbered = [dict(frame, frame=i) for i in range(3)]
    for action in (-1, 0, 1, 3, 4):
        timed = dict(resource, frames_per_rotation=3, action_frame=action, frames=numbered)
        manifest.write_text(json.dumps(dict(gold, resources=[timed])))
        p = run(root)
        if action <= 3:
            assert p.stdout == "z\nready\nX\n", (action, p)
        else:
            assert p.stdout == "ready\n\n" and p.stderr.count("disabled root") == 1, (action, p)
    manifest.write_bytes(raw)
    assert run().stdout == "ready\n\n"
    with subprocess.Popen([probe, root], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as p:
        assert p.stdout.readline() == "z\n" and p.stdout.readline() == "ready\n"
        image.unlink()
        image.symlink_to(other / "manifest.json")
        assert p.communicate("\n")[0] == "-\n" and p.returncode == 0
    image.unlink()
    image.with_name("Unit.png").write_bytes(b"X")
    if not image.exists(): image.write_bytes(b"Y")
    assert run(root).stdout == "z\nready\n-\n"
    image.parent.rename(root / "old")
    other.joinpath("unit.png").write_bytes(b"B")
    image.parent.symlink_to(other, target_is_directory=True)
    assert run(root).stdout == "z\nready\n-\n"
    manifest.unlink()
    manifest.symlink_to(other / "manifest.json")
    assert run(root).stdout == "ready\n\n"


# Numeric bookkeeping identities keep declaration order, even when indexed in
# path order. The fallback lookup (no optional index) must agree for every row.
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    # The v1 manifest parser allows 512 bytes, not the native ART lookup's
    # shorter buffer. The optional lookup must not narrow that existing rule.
    long_path = "art/" + "a" * 504 + ".art"
    paths = ["art/items/z.art", "art/items/a.art", long_path, "art/items/m.art"]
    root.joinpath("manifest.json").write_text(json.dumps(dict(gold, resources=[
        dict(resource, art_path=path) for path in paths])))
    p = subprocess.run([probe, "--rows", root, paths[1], paths[0], paths[2],
                        "art/items/missing.art", paths[3], "art/items/Z.art"],
                       text=True, capture_output=True, check=True)
    assert p.stdout == "4\n2 2\n1 1\n3 3\n0 0\n4 4\n0 0\n", p


# The helper that installs parts refuses what the game would refuse. Its own test reads the same cases.
with tempfile.TemporaryDirectory() as tmp:
    shared = json.loads(Path(__file__).resolve().parents[2].joinpath("tools/hd-media/testdata/manifests.json").read_text(encoding="utf-8"))
    for case in shared["cases"]:
        assert case["old"] in shared["base"], case
        Path(tmp, "manifest.json").write_text(shared["base"].replace(case["old"], case["new"], 1), encoding="utf-8")
        p = subprocess.run([probe, tmp], input="", text=True, capture_output=True, check=True)
        assert (p.stdout.split("\n")[0] != "ready") == case["game"], (case, p)
