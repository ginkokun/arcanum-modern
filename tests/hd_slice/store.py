"""Pointer kind, set opening and part listings. Synthetic stores; no part is ever opened."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

probe = str(Path(sys.argv[1]).resolve())
IDS = [c * 64 for c in "0369cf"]
V1 = json.dumps(dict(
    schema_version=1, pack_id="z", pack_version="0.0.1", pixel_format="rgba8-srgb-straight",
    resources=[dict(art_path="art/a.art", source_sha256="a" * 64, scale=2, rotations=1, frames_per_rotation=1,
                    fps=12, action_frame=-1, frames=[dict(
                        rotation=0, frame=0, palette=0, logical_size=[3, 2], anchor=[0, 0], offset=[0, 0],
                        image="images/a.png", image_sha256="b" * 64)])])).encode()


def document(ids=IDS, below=2, twice=()):
    paths = [f"art/{n:03}.art" for n in range(len(ids))]
    arts = [dict(path=p, part=i, source_sha256="a" * 64) for p, i in zip(paths, ids)]
    return json.dumps(dict(schema=1, engine=dict(min=1, below=below),
                           parts=[dict(id=i, manifest_bytes=9, starter=n < 2) for n, i in enumerate(ids)],
                           arts=arts + list(twice))).encode()


class Run:
    """One process. The files may change between two commands."""

    def __init__(self, store):
        self.p = subprocess.Popen([probe, "--store", store], text=True, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def __call__(self, command, *more):
        self.p.stdin.write(" ".join([command, *more]) + "\n")
        self.p.stdin.flush()
        return self.p.stdout.readline().rstrip("\n")

    def end(self, *errors):
        out, err = self.p.communicate()
        assert (self.p.returncode, out, err.splitlines()) == (0, "", list(errors)), (self.p.returncode, out, err)


OFF = "HD: no set until restart (%s)"
UNLISTED = "HD: part folders not listed (parts_unreadable)"
V1_FAILED = "HD: disabled root 0: unreadable or invalid v1 manifest"
QUIET = " calls 0"

with tempfile.TemporaryDirectory() as tmp:
    serial = 0

    def store(files, name=None, second=None, parts=()):
        """A store whose pointer names one folder with these files."""
        global serial
        serial += 1
        root = Path(tmp, f"store{serial}")
        name = name or sha256(files["set.json"]).hexdigest()
        root.joinpath(name).mkdir(parents=True)
        for file, data in files.items():
            root.joinpath(name, file).write_bytes(data)
        root.joinpath("parts").mkdir()
        for part in parts:
            root.joinpath("parts", part).mkdir()
        point(root, name, *([second] if second else []))
        return root

    def point(root, *names):
        root.joinpath("active").write_text(json.dumps(names))

    def once(root, wanted, *errors, v1="none"):
        run = Run(root)
        got = run("start").split(" calls ")[0]
        assert got == wanted, (wanted, got)
        # The v1 reader decides for itself and never takes a set.
        assert run("v1") == v1
        run.end(*errors, *([V1_FAILED] if v1 == "failed" else []))

    whole = document()
    this = sha256(whole).hexdigest()

    # What the pointer names. A valid second name is never used instead.
    once(store({"set.json": whole}, parts=IDS), "set RRRRRR", v1="failed")
    once(store({"manifest.json": V1}, name="d" * 64), "v1", v1="active")
    once(store({"manifest.json": b"x"}, name="d" * 64), "v1", v1="failed")
    once(store({"manifest.json": V1, "set.json": whole}), "refused pointer_both", OFF % "pointer_both", v1="active")
    for files in ({}, {"Set.json": whole}, {"readme": b""}):
        root = store(files, name="d" * 64, second=this)
        root.joinpath(this).mkdir()
        root.joinpath(this, "set.json").write_bytes(whole)
        once(root, "refused pointer_neither", OFF % "pointer_neither", v1="failed")

    # No usable name: nothing to refuse, and nothing new is said.
    root = store({"set.json": whole})
    for text in ("", "[]", "{}", '"x"', json.dumps([this[:-1]]), json.dumps([this.upper()]), json.dumps([this, "x"]),
                 json.dumps([this, this, this]), json.dumps([this, 1]), json.dumps([this]).ljust(257)):
        root.joinpath("active").write_text(text)
        once(root, "none")
    root.joinpath("active").unlink()
    once(root, "none")
    once(Path(tmp, "absent"), "none")
    Path(tmp, "link").symlink_to(root)
    point(root, this)
    once(root, "set PPPPPP", v1="failed")
    once(Path(tmp, "link"), "none")
    point(root, "e" * 64)  # a folder that is not there
    once(root, "none", v1="failed")
    root.joinpath("e" * 64).symlink_to(root / this)
    once(root, "none", v1="failed")
    run = Run("")
    assert run("start") == "none" + QUIET
    run.end()

    # A set that breaks its contract. Its name is the hash of its exact bytes.
    for data, why in [(whole + b" ", None), (document(below=1), "set_invalid"), (whole[:-1], "set_invalid"),
                      (whole.replace(b'"schema": 1', b'"schema": 2'), "set_schema"),
                      (whole.replace(b'"min": 1, "below": 2', b'"min": 2, "below": 3'), "set_engine"),
                      (document(twice=[dict(path="art/005.art", part=IDS[0], source_sha256="a" * 64)]), "set_duplicate_path"),
                      (document(twice=[dict(path="art/005.art", part=IDS[0], source_sha256="b" * 64)]), "set_conflicting_digest"),
                      (document(twice=[dict(path="art/006.art", part="1" * 64, source_sha256="b" * 64)]), "set_part_mismatch"),
                      (b"", "set_unreadable")]:
        root = store({"set.json": data}, parts=IDS, second=this)
        if why:
            root.joinpath(this).mkdir()
            root.joinpath(this, "set.json").write_bytes(whole)
            once(root, f"refused {why}", OFF % why, v1="failed")
        else:
            once(root, "set RRRRRR", v1="failed")
    once(store({"set.json": whole + b" "}, name=this), "refused set_hash", OFF % "set_hash", v1="failed")
    root = store({"set.json": whole})
    root.joinpath("kept").write_bytes(whole)
    for make in (lambda p: p.symlink_to(root / "kept"), lambda p: p.mkdir()):
        root.joinpath(this, "set.json").unlink()
        make(root / this / "set.json")
        once(root, "refused set_unreadable", OFF % "set_unreadable", v1="failed")

    # Pending and ready. Only a start and a map load list; only the exact name counts.
    root = store({"set.json": whole}, parts=[IDS[1], "scratch", "x" * 64, IDS[4].upper(), "1" * 64])
    parts = root / "parts"
    run = Run(root)
    first = run("start")
    assert first.startswith("set PRPPPP calls ") and not first.endswith(QUIET), first
    parts.joinpath(IDS[2]).mkdir()
    assert run("state") == run("start") == "set PRPPPP" + QUIET  # it arrived during play
    assert run("toggle") == "none"
    assert run("state") == "set PRPPPP" + QUIET
    assert run("load").startswith("set PRRPPP calls ")
    shutil.rmtree(parts / IDS[1])  # shown once: whoever opens it will miss it
    assert run("load").startswith("set PRRPPP calls ")
    # A listing that fails changes nothing, whatever it had shown.
    parts.joinpath(IDS[3]).mkdir()
    parts.rename(root / "away")
    assert run("load").startswith("set PRRPPP calls ")
    parts.symlink_to(root / "away")
    assert run("load").startswith("set PRRPPP calls ")
    parts.unlink()
    parts.write_bytes(b"")
    assert run("load").startswith("set PRRPPP calls ")
    parts.unlink()
    root.joinpath("away").rename(parts)
    root.joinpath("Parts").mkdir()
    if len([p for p in root.iterdir() if p.name.lower() == "parts"]) == 2:
        assert run("load").startswith("set PRRPPP calls ")
        root.joinpath("Parts").rmdir()
    else:
        run("load")
    # The store is pinned: another one under the same path is not read.
    point(root, "e" * 64)
    root.rename(Path(tmp, "moved"))
    assert run("load").startswith("set PRRRPP calls ")
    assert run("stop") == run("start") == run("load") == "none" + QUIET
    run.end(*[V1_FAILED] * 2, *[UNLISTED] * 4)  # two of the toggles asked the v1 reader

    # A restart remembers nothing. An empty listing and a failed one at the start both leave all pending.
    root = store({"set.json": whole})
    once(root, "set PPPPPP", v1="failed")
    root.joinpath("parts").rmdir()
    once(root, "set PPPPPP", UNLISTED, v1="failed")

    # The pointer alone: a set, back to v1, forward again.
    root = store({"set.json": whole}, parts=IDS)
    root.joinpath("d" * 64).mkdir()
    root.joinpath("d" * 64, "manifest.json").write_bytes(V1)
    for names, wanted, v1 in (((this, "d" * 64), "set RRRRRR", "failed"), (("d" * 64, this), "v1", "active"),
                              ((this, "d" * 64), "set RRRRRR", "failed")):
        point(root, *names)
        once(root, wanted, v1=v1)

    # Too many names are a failed listing: 65536 fit, "." and ".." included.
    for n in range(65536 - 2 - len(IDS)):
        root.joinpath("parts", str(n)).touch()
    once(root, "set RRRRRR", v1="failed")
    root.joinpath("parts", "one more").touch()
    once(root, "set PPPPPP", UNLISTED, v1="failed")

    # More parts than one state byte, and every one its own.
    many = sorted(sha256(bytes([n // 256, n % 256])).hexdigest() for n in range(300))
    root = store({"set.json": document(many)}, parts=many[::3])
    once(root, "set " + "RPP" * 100, v1="failed")

    # Every failing call under every errno, and every failed allocation.
    root = store({"set.json": whole}, parts=IDS)
    p = subprocess.run([probe, "--store-faults", root], text=True, capture_output=True)
    assert p.returncode == 0 and not p.stderr, p
    label, kinds = p.stdout.rstrip().split(": ")
    assert kinds == "open openat openat2 fdopendir readdir fstat fdopen fread fgetc", p.stdout
    calls, blocks = map(int, label.split()[2::2])
    assert calls >= 12 * 30 and blocks >= 40, label

print(f"PASS: HD store, {calls} failed calls and {blocks} failed allocations")
