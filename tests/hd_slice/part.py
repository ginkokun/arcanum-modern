"""Lazy part tables of a set, and drawing from them. Synthetic ART and PNG only."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

reader, painter = (str(Path(p).resolve()) for p in sys.argv[1:3])
W, H = 3, 4


def art(n, count=1):
    header = [1, 12, 8, 1, 1, 0, 0, count if count > 1 else -1, count] + [0] * 8 + [W * H] * 8 + [0] * 8
    colours = struct.pack("<I", 0x884422 + n) * 256 + struct.pack("<I", 0x226688 + n) * 256
    return struct.pack("<33i", *header) + colours + struct.pack("<7i", W, H, W * H, -1, 1, -2, 1) * count + bytes([2]) * (W * H * count)


def png(n, palette, frame):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\0" + bytes((n, palette * 100 + frame, y, 255)) * (2 * W) for y in range(2 * H))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", 2 * W, 2 * H, 8, 6, 0, 0, 0))
            + chunk(b"sRGB", b"\0") + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def resource(folder, n, palettes=(0, 1), source=None, count=1):
    frames = []
    for palette in palettes:
        for frame in range(count):
            name, data = f"images/{n}_{palette}_{frame}.png", png(n, palette, frame)
            folder.joinpath("images").mkdir(parents=True, exist_ok=True)
            folder.joinpath(name).write_bytes(data)
            frames.append(dict(rotation=0, frame=frame, palette=palette, logical_size=[W, H], anchor=[-1, 1], offset=[-2, 1],
                               image=name, image_sha256=sha256(data).hexdigest()))
    return dict(art_path=f"art/part{n}.art", source_sha256=sha256(source or art(n, count)).hexdigest(), scale=2, rotations=1,
                frames_per_rotation=count, fps=12, action_frame=count if count > 1 else -1, frames=frames)


def manifest(resources):
    return json.dumps(dict(schema_version=1, pack_id="z", pack_version="0.0.1", pixel_format="rgba8-srgb-straight",
                           resources=resources)).encode()


class Store:
    """Each part is a list of ART numbers. Keeps the manifests as Python objects."""

    def __init__(self, root, parts, change=lambda number, rows: rows, declare=lambda rows: rows, pad=lambda number: 0, more=0, **options):
        self.root, self.docs = root, {}
        made = []
        for number, arts in enumerate(parts):
            folder = root / "making"
            rows = change(number, [resource(folder, n, **options) for n in arts])
            text = manifest(rows)
            text += b" " * max(0, pad(number) - len(text))
            folder.joinpath("manifest.json").write_bytes(text)
            name = sha256(text).hexdigest()
            root.joinpath("parts").mkdir(exist_ok=True)
            folder.rename(root / "parts" / name)
            self.docs[name] = rows
            made.append((name, len(text) + more, declare(rows)))
        self.ids = sorted(self.docs)
        index = json.dumps(dict(
            schema=1, engine=dict(min=1, below=2),
            parts=[dict(id=i, starter=True, manifest_bytes=size) for i, size, _ in sorted(made)],
            arts=sorted((dict(path=r["art_path"], part=i, source_sha256=r["source_sha256"]) for i, _, rows in made for r in rows),
                        key=lambda r: r["path"]))).encode()
        version = sha256(index).hexdigest()
        root.joinpath(version).mkdir()
        root.joinpath(version, "set.json").write_bytes(index)
        root.joinpath("active").write_text(json.dumps([version]))

    def of(self, n):
        """The part of an ART: its number in the index and its folder."""
        name = next(i for i, rows in self.docs.items() if any(r["art_path"] == f"art/part{n}.art" for r in rows))
        return self.ids.index(name), self.root / "parts" / name


class Run:
    def __init__(self, *command, **more):
        self.p = subprocess.Popen([str(c) for c in command], text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, **more)

    def __call__(self, *command):
        self.p.stdin.write(" ".join(map(str, command)) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline().rstrip("\n")
        assert line, (command, self.p.communicate())
        return line

    def end(self):
        out, err = self.p.communicate()
        assert (self.p.returncode, out) == (0, ""), (self.p.returncode, out, err)
        return [line for line in err.splitlines() if line.startswith("HD:")]


class Table(Run):
    """Answers of the table probe: result, open tables, their bytes, leases, calls to the system."""

    def __init__(self, store, *budget):
        super().__init__(reader, "--parts", store.root, *budget)

    def __call__(self, *command):
        head, tail = super().__call__(*command).split(" | ")
        words = tail.split()
        return (head, *map(int, words[1::2]))


class Paint(Run):
    """Answers of the drawing probe: picture, failure flag, open parts, leases, hashes."""

    def __init__(self, work, store="", v1=""):
        super().__init__(painter, "parts", store and store.root, v1, cwd=work,
                         env=dict(os.environ, ARC_HD_STATIC="1", ARC_HD_ACTOR="1"))

    def __call__(self, *command):
        words = super().__call__(*command).split()
        at = words.index("failed")
        failed, opened, leases, hashes = map(int, words[at + 1::2])
        # No lease outlives a call, except the one a test holds itself.
        assert leases == self.held, words
        return " ".join(words[:at]), failed, opened, hashes

    held = 0


HEADER, ART, FRAME = 40, 24, 60  # 64-bit sizes; every table is charged exactly


def size_of(rows):
    frames = [f for r in rows for f in r["frames"]]
    return HEADER + ART * len(rows) + FRAME * len(frames) + sum(len(f["image"]) + 1 for f in frames)


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    serial = 0

    def place():
        global serial
        serial += 1
        root = tmp / f"store{serial}"
        root.mkdir()
        return root

    # Tables. 80 tiny parts: nothing opens before the first use, never more than 64 are open.
    many = Store(place(), [[n] for n in range(80)])
    run = Table(many)
    assert run("use", 0) == ("pending", 0, 0, 0, 0)
    assert run("load")[:4] == ("open", 0, 0, 0)
    sizes = [size_of(many.docs[i]) for i in many.ids]
    for n in range(80):
        head, tables, used, leases, calls = run("use", n)
        assert (head, tables, leases) == ("open", min(n + 1, 64), 0) and calls
        assert used == sum(sizes[max(0, n - 63):n + 1])
    assert run("use", 16) == ("open", 64, sum(sizes[16:]), 0, 0)  # the oldest open one, now the newest
    assert run("use", 0)[1:4:2] == (64, 0)
    assert run("use", 16)[4] == 0 and run("use", 17)[4] > 0  # 17 was the oldest
    # What a table holds is what the manifest says, again after it was closed.
    for n in (0, 17, 0):
        rows = many.docs[many.ids[n]]
        wanted = " ".join(str(v) for r in rows for v in (
            "open", r["art_path"], r["scale"], r["rotations"], r["frames_per_rotation"], r["fps"], r["action_frame"],
            *(v for f in r["frames"] for v in (f["rotation"], f["frame"], f["palette"], *f["logical_size"], *f["anchor"],
                                               *f["offset"], f["image"], f["image_sha256"]))))
        assert run("show", n)[0] == wanted
        for other in range(20, 80):
            run("use", other)
        for other in range(1, 5):
            run("use", other)
    # A lease keeps its table open; 64 leases leave no slot, and one return gives one back.
    for n in range(64):
        assert run("hold", n)[0] == "open"
    assert run("use", 70)[:4] == ("no_room", 64, sum(sizes[:64]), 64)
    assert run("use", 5)[0] == "open"
    run("drop", 9)
    assert run("use", 70)[:2] == ("open", 64) and run("use", 9)[0] == "open"
    assert all(run("use", n)[4] == 0 for n in range(64) if n != 9)
    assert run.end() == []

    # The budget counts every table exactly and closes only what it must.
    room = sum(sizes[:3])
    run = Table(many, room)
    run("load")
    assert [run("use", n)[2] for n in range(3)] == [sum(sizes[:n + 1]) for n in range(3)]
    assert run("use", 3)[1] == 3 and run("use", 0)[4] > 0
    run.end()
    run = Table(many, room - 1)
    run("load")
    assert [run("use", n)[1] for n in range(3)] == [1, 2, 2]
    # Beside leases that do not leave enough, nothing is closed in vain.
    run("hold", 1), run("hold", 2)
    assert run("use", 0)[:4] == ("no_room", 2, sizes[1] + sizes[2], 2)
    run("drop", 1)
    assert run("use", 0)[0] == "open" and run("use", 2)[4] == 0
    run.end()
    run = Table(many, min(sizes) - 1)
    run("load")
    assert run("use", 0)[:4] == ("no_room", 0, 0, 0)
    run.end()

    # Several ART paths in one part, in any order, with more than one frame each.
    mixed = Store(place(), [[3, 7, 12, 1], [2]], change=lambda number, rows: rows[::-1], count=3)
    run = Table(mixed)
    run("load")
    at = mixed.of(7)[0]
    shown = run("show", at)[0].split()
    assert [w for w in shown if w.endswith(".art")] == [f"art/part{n}.art" for n in (1, 12, 3, 7)]
    assert shown.count("images/12_1_2.png") == 1 and run("use", at)[2] == size_of(mixed.docs[mixed.ids[at]])
    run.end()

    # What is not the part the index names is damage; the other part stays good.
    def damaged(store, edit=lambda folder: None):
        run = Table(store)
        at, folder = store.of(0)
        run("load")
        edit(folder)
        assert run("use", at)[:4] == ("damage", 0, 0, 0)
        assert run("use", 1 - at)[:2] == ("open", 1)
        assert run.end() == []

    def edited(edit):
        damaged(Store(place(), [[0, 1], [2]]), edit)

    def rewrite(change):
        def edit(folder):
            file = folder / "manifest.json"
            file.write_bytes(change(file.read_bytes()))
        return edit

    edited(lambda folder: folder.joinpath("manifest.json").unlink())
    edited(shutil.rmtree)
    edited(rewrite(lambda b: b[:-1]))
    edited(rewrite(lambda b: b + b" "))
    edited(rewrite(lambda b: b.replace(b'"fps": 12', b'"fps": 13', 1)))
    edited(rewrite(lambda b: b""))
    edited(lambda folder: (folder.rename(folder.parent.parent / "kept"), folder.symlink_to("../kept")))
    edited(lambda folder: (folder.rename(folder.parent.parent / "kept"), folder.write_bytes(b"")))
    edited(lambda folder: (folder.joinpath("manifest.json").rename(folder / "kept"), folder.joinpath("manifest.json").symlink_to("kept")))
    edited(lambda folder: (folder.joinpath("manifest.json").unlink(), folder.joinpath("manifest.json").mkdir()))

    # The hash is right, the content is not: v1 rules first, then exactly the index rows.
    good = Store(place(), [[0, 1], [2]], pad=lambda number: 5000)  # white space is the builder's matter
    run = Table(good)
    run("load")
    assert run("use", 0)[0] == run("use", 1)[0] == "open"
    run.end()
    first = lambda edit: lambda number, rows: edit(rows) if number == 0 else rows
    for change in (lambda rows: [dict(rows[0], scale=3), rows[1]], lambda rows: [dict(rows[0], more=1), rows[1]],
                   lambda rows: [dict(rows[0], frames=rows[0]["frames"] * 2), rows[1]],
                   lambda rows: [dict(rows[0], frames=[dict(rows[0]["frames"][0], image="images/../a.png")]), rows[1]]):
        damaged(Store(place(), [[0, 1], [2]], change=first(change)))
    index = lambda edit: lambda rows: edit(rows) if len(rows) == 2 else rows
    for declare in (lambda rows: rows[:1],  # a row more than the index has
                    lambda rows: [rows[0], dict(rows[1], art_path="art/part9.art")],
                    lambda rows: [rows[0], dict(rows[1], source_sha256="0" * 64)],
                    lambda rows: [*rows, dict(rows[1], art_path="art/part9.art")]):
        damaged(Store(place(), [[0, 1], [2]], declare=index(declare)))
    # The index has the right hash and another size.
    run = Table(Store(place(), [[0]], more=1))
    run("load")
    assert run("use", 0)[0] == "damage"
    run.end()
    # The same row twice.
    damaged(Store(place(), [[0, 1], [2]], change=first(lambda rows: [rows[0], rows[0]]),
                  declare=index(lambda rows: [rows[0], dict(rows[0], art_path="art/part9.art")])))
    # A row that is another part's: the index gives art/part2.art to the second part.
    damaged(Store(place(), [[0, 1], [2]], change=first(lambda rows: [rows[0], dict(
        rows[1], art_path="art/part2.art", source_sha256=sha256(art(2)).hexdigest())]),
                  declare=index(lambda rows: [rows[0], dict(rows[1], art_path="art/part9.art")])))

    # Every failing call under every errno, and every failed allocation.
    small = Store(place(), [[0, 1], [2]])
    p = subprocess.run([reader, "--part-faults", small.root], text=True, capture_output=True)
    assert p.returncode == 0 and not p.stderr, p
    label, kinds = p.stdout.rstrip().split(": ")
    assert kinds == "open openat openat2 fdopendir readdir fstat fdopen fread fgetc", p.stdout
    calls, blocks = map(int, label.split()[2::2])

    # The largest manifest: how much memory one parse takes, and what stays.
    row = resource(tmp / "none", 0)
    wide = [dict(row, art_path=f"art/w{n:03}.art", frames_per_rotation=4096, frames=[]) for n in range(16)]
    limit = 16 * 1024 * 1024
    root = place()
    big = Store(root, [[0]], change=lambda number, rows: [
        dict(r, frames=[dict(row["frames"][0], image="images/a.png", frame=f) for f in range(4096)]) for r in wide], pad=lambda number: limit)
    p = subprocess.run([reader, "--part-scratch", root], text=True, capture_output=True)
    assert p.returncode == 0, p
    size, peak, kept, table = map(int, p.stdout.split())
    assert size == limit and table <= size and kept <= table + 4096, p.stdout
    scratch = peak / size
    assert scratch < 9, scratch

    # Drawing. The same pictures as a v1 root with the same rows, in both palettes.
    work = tmp / "work"
    work.joinpath("art").mkdir(parents=True)
    for n in range(80):
        work.joinpath(f"art/part{n}.art").write_bytes(art(n))
    v1 = tmp / "v1"
    v1.mkdir()
    v1.joinpath("manifest.json").write_bytes(manifest([resource(v1, n) for n in range(80)]))
    old, new = Paint(work, v1=v1), Paint(work, many)
    new("load")
    old("configure"), new("configure")
    pictures = {}
    for n in range(80):
        for palette in (0, 1):
            a, b = old("draw", n, palette), new("draw", n, palette)
            assert a[0] == b[0] and a[0].startswith("hd 1 ") and not a[1] and not b[1], (n, palette, a, b)
            assert b[2] == min(n + 1, 64)
            # The source and an image, and in the set the manifest at its first use.
            assert (a[3], b[3]) == ((2, 3) if palette == 0 else (1, 1)), (a, b)
            pictures[n, palette] = a[0]
    assert len(set(pictures.values())) == 160
    logs = old.end(), new.end()
    assert logs == ([], []), logs

    # Nothing is read before the first request, and that opens one part. A toggle keeps it.
    run = Paint(work, many)
    assert run("load")[1:] == (0, 0, 0) and run("configure")[1:] == (0, 0, 0)
    assert run("draw", 5, 0) == (pictures[5, 0], 0, 1, 3)
    for command in ("classic", "configure"):
        assert run(command)[1:] == (0, 1, 0)
    assert run("draw", 5, 0) == (pictures[5, 0], 0, 1, 2)  # source and image again, no manifest
    # Its table closes and opens again behind the loaded picture.
    for n in range(10, 75):
        run("draw", n, 0)
    assert run("draw", 5, 0) == (pictures[5, 0], 0, 64, 0)
    assert run("draw", 5, 1) == (pictures[5, 1], 0, 64, 2)
    assert run.end() == []

    # A part that arrives during play waits for the next listing, for all its paths.
    late = Store(place(), [[0, 1], [2], [3]])
    folder = late.of(0)[1]
    folder.rename(late.root / "coming")
    run = Paint(work, late)
    run("load"), run("configure")
    for n, palette in ((0, 0), (0, 1), (1, 0), (0, 0)):
        assert run("draw", n, palette) == ("original", 0, 0, 0)
    assert run("draw", 3, 0)[:2] == (pictures[3, 0], 0)
    late.root.joinpath("coming").rename(folder)
    for command in ("classic", "configure"):
        run(command)
    assert run("draw", 0, 0)[0] == "original" and run("draw", 0, 0)[3] == 0
    late.root.joinpath("parts").rename(late.root / "away")
    assert run("load")[0] == "unlisted" and run("draw", 0, 0)[0] == "original"
    late.root.joinpath("away").rename(late.root / "parts")
    assert run("load")[0] == "listed"
    assert run("draw", 0, 0)[:2] == (pictures[0, 0], 0) and run("draw", 0, 1)[0] == pictures[0, 1]
    assert run("draw", 1, 0)[0] == pictures[1, 0]
    log = run.end()
    assert log == [f"HD: original for art/part{n}.art palette {p} (part_pending)" for n, p in ((0, 0), (1, 0), (0, 0))], log

    # An actor keeps the original for the whole action, even when the part arrives.
    folder = late.of(2)[1]
    folder.rename(late.root / "coming")
    run = Paint(work, late)
    run("load"), run("configure")
    assert run("act", 7, 0)[:2] == ("original", 0)
    late.root.joinpath("coming").rename(folder)
    run("load")
    assert run("act", 7, 0)[:2] == ("original", 0)
    assert run("act", 8, 0)[:2] == ("hd 020000", 0)
    run("still", 7)
    assert run("act", 7, 0)[:2] == ("hd 020000", 0)
    # A pinned action outlives its part's table and the folder.
    for file in ("manifest.json", "images"):
        folder.joinpath(file).rename(folder / f"no-{file}")
    run("budget", 1)
    assert run("act", 7, 0) == ("hd 020000", 0, 1, 0)
    for file in ("manifest.json", "images"):
        folder.joinpath(f"no-{file}").rename(folder / file)
    assert len(run.end()) == 1

    # Damage stays with its part: the rest is HD, and HD as a whole has not failed.
    for spoil, reads in ((lambda f: f.joinpath("manifest.json").write_bytes(b"{}"), 1),
                         (lambda f: f.joinpath("images/0_0_0.png").write_bytes(png(0, 1, 0)), 3),
                         (lambda f: f.joinpath("images/0_0_0.png").unlink(), 2)):
        store = Store(place(), [[0, 1], [2]])
        spoil(store.of(0)[1])
        run = Paint(work, store)
        run("load"), run("configure")
        assert run("draw", 0, 0)[:2] == ("original", 0) and run("draw", 0, 0)[3] == 0  # not read again
        assert run("draw", 2, 0)[:2] == (pictures[2, 0], 0)
        assert run.end() == ["HD: original for art/part0.art palette 0 (part_damaged)"]

    # A shortage teaches nothing: no failure, and another try only after the next listing.
    for closed in (False, True):  # the image alone, or the manifest first
        run = Paint(work, many)
        run("load"), run("configure")
        assert run("draw", 5, 0)[0] == pictures[5, 0]
        for n in range(10, 75 if closed else 10):
            run("draw", n, 0)
        run("files", 0)
        assert run("draw", 5, 1)[:2] == ("original", 0)
        run("files", 1)
        assert run("draw", 5, 1)[0::3] == ("original", 0) and run("draw", 5, 0)[0::3] == (pictures[5, 0], 0)
        many.root.joinpath("parts").rename(many.root / "away")
        assert run("load")[0] == "unlisted" and run("draw", 5, 1)[0::3] == ("original", 0)
        many.root.joinpath("away").rename(many.root / "parts")
        run("load")
        assert run("draw", 5, 1)[:2] == (pictures[5, 1], 0)
        assert run.end() == ["HD: original for art/part5.art palette 1 (part_io)"]

    # A sound part without this palette, or for another ART shape, is an ordinary miss.
    for options, change in ((dict(palettes=(0,)), None), ({}, lambda number, rows: [dict(r, fps=11) for r in rows]),
                            ({}, lambda number, rows: [dict(r, scale=4) for r in rows])):
        store = Store(place(), [[0]], **options, **(dict(change=change) if change else {}))
        run = Paint(work, store)
        run("load"), run("configure")
        assert run("draw", 0, 1)[:2] == ("original", 0) and run("draw", 0, 1)[3] == 0
        assert run.end() == ["HD: original for art/part0.art palette 1 (no complete sequence)"]

    # One changed ART file: its path alone draws the original, in every palette, and is read once.
    store = Store(place(), [[0, 1], [2]])
    work.joinpath("art/part0.art").write_bytes(art(0) + b"changed")
    run = Paint(work, store)
    run("load"), run("configure")
    assert run("draw", 0, 0) == ("original", 0, 0, 1) and run("draw", 0, 1) == ("original", 0, 0, 0)
    run("load"), run("flush")
    assert run("draw", 0, 0) == ("original", 0, 0, 0)
    assert run("draw", 1, 0)[:2] == (pictures[1, 0], 0)
    work.joinpath("art/part0.art").write_bytes(art(0))
    assert run("flush") and run("draw", 0, 0)[0] == "original"  # remembered until the next toggle
    run("configure")
    assert run("draw", 0, 0)[:2] == (pictures[0, 0], 0)
    assert run.end() == ["HD: original for art/part0.art (source_mismatch)"]

    # No room for the table beside another lease: the original until the next listing.
    run = Paint(work, store)
    run("load"), run("configure")
    room = max(size_of(rows) for rows in store.docs.values())
    run("budget", room)
    run.held = 1
    run("hold", store.of(2)[0])
    assert run("draw", 0, 0)[:3] == ("original", 0, 1) and run("draw", 0, 0)[3] == 0
    run.held = 0
    run("drop", store.of(2)[0])
    assert run("draw", 0, 0)[0] == "original"
    run("load")
    assert run("draw", 0, 0)[:3] == (pictures[0, 0], 0, 1)
    assert run.end() == ["HD: original for art/part0.art palette 0 (metadata_budget)"]

    # Under resident pressure the part is read as a v1 root is.
    old, new = Paint(work, v1=v1), Paint(work, many)
    new("load")
    for resident in (700, 1300, 1700, 2600):
        old("configure", resident), new("configure", resident)
        for n in (0, 1, 0, 2, 3, 3):
            assert old("draw", n, 0)[:2] == new("draw", n, 0)[:2], (resident, n)
    logs = old.end(), new.end()
    assert logs[0] == logs[1], logs
    # And a bad image there closes nothing that is loaded: the source has room, or not even that.
    store = Store(place(), [[0], [1]])
    store.of(1)[1].joinpath("images/1_0_0.png").write_bytes(b"x")
    for loaded in ((0,), (0, 1)):
        run = Paint(work, store)
        run("load"), run("configure", 1300)
        for palette in loaded:
            assert run("draw", 0, palette)[:2] == (pictures[0, palette], 0)
        assert run("draw", 1, 0)[:2] == ("original", 0)
        assert all(run("draw", 0, palette)[3] == 0 for palette in loaded)
        assert run.end() == ["HD: original for art/part1.art palette 0 (part_damaged)"], loaded

print(f"PASS: HD parts, {calls} failed calls and {blocks} failed allocations; one parse takes {scratch:.1f} times a 16 MiB manifest")
