"""The set in the live game path: start, mode switch, resize, map load, frame. Synthetic files only."""
from hashlib import sha256
from pathlib import Path
import re
import shutil
import tempfile

from part_store import Live, Store, activate, art, manifest, png, quarantined, resource

ROOT = Path(__file__).resolve().parents[2]
ARTS = 4
V1_FAILED = "HD: disabled root 0: unreadable or invalid v1 manifest"
READY, PACK = "hd 1", "classic 8"  # HD_READY and HD_PACK of tig/video.h
ORIGINAL = [f"{0x884422 + n:06x}" for n in range(ARTS)]
DETAIL = [f"{n:02x}0003" for n in range(ARTS)]


def see(run, arts=ARTS):
    words = run("frame", arts).split()
    return " ".join(words[:2]), words[2:]


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    work = tmp / "work"
    work.joinpath("art").mkdir(parents=True)
    for n in range(ARTS):
        work.joinpath(f"art/part{n}.art").write_bytes(art(n))
    work.joinpath("art/mouse.art").write_bytes(art(0))
    serial = 0

    def place(parts=((0, 1), (2,), (3,))):
        global serial
        serial += 1
        root = tmp / f"store{serial}"
        root.mkdir()
        return Store(root, parts)

    # The start reads the pointer and the set and lists once, in Classic too. No part is read before HD asks.
    store = place()
    run = Live(work, store.root)
    run("state")
    assert run.now == dict(kind="set", listings=1, open=0, leases=0, hashes=1, failed=0, redraw=0), run.now
    assert see(run) == ("classic 0", ORIGINAL) and run.now["hashes"] == run.now["open"] == 0
    run("hd")
    assert run.now["hashes"] == 0
    assert see(run, 1) == (READY, DETAIL[:1]) and (run.now["open"], run.now["hashes"]) == (1, 3)  # manifest, source, image
    assert see(run) == (READY, DETAIL) and (run.now["open"], run.now["hashes"]) == (3, 8)
    # A toggle reads sources and images again, but no index, manifest or folder.
    run("classic")
    assert see(run) == ("classic 0", ORIGINAL)
    run("hd")
    assert see(run) == (READY, DETAIL)
    assert (run.now["listings"], run.now["open"], run.now["hashes"]) == (1, 3, 8), run.now
    # A resize, as each step of the zoom is, keeps the images and reads nothing.
    for _ in range(2):
        run("resize")
        assert see(run) == (READY, DETAIL)
        assert (run.now["listings"], run.now["open"], run.now["hashes"]) == (1, 3, 0), run.now
    # Classic chosen between a resize and the next frame still closes the set.
    run("resize"), run("classic")
    assert see(run) == ("classic 0", ORIGINAL)
    run("resize"), run("hd")
    assert see(run) == (READY, DETAIL) and run.now["hashes"] == 8
    # HD chosen again after a resize does not need another reading either.
    run("resize"), run("classic"), run("hd")
    assert see(run) == (READY, DETAIL) and run.now["hashes"] == 0
    run("resize")  # the end of the game with a held set leaves nothing behind
    assert run.end() == []

    # A part that arrives is used after the next map load, not after a toggle. Classic lists too.
    store = place()
    at, folder = store.of(3)
    folder.rename(tmp / "later")
    run = Live(work, store.root)
    run("hd")
    assert see(run) == (READY, DETAIL[:3] + ORIGINAL[3:])
    tmp.joinpath("later").rename(folder)
    run("classic"), see(run), run("hd")
    assert see(run) == (READY, DETAIL[:3] + ORIGINAL[3:]) and run.now["listings"] == 1
    run("load")
    assert see(run) == (READY, DETAIL) and run.now["listings"] == 2
    run("classic"), see(run), run("load")
    assert run.now["listings"] == 3 and see(run) == ("classic 0", ORIGINAL)
    assert run.end() == ["HD: original for art/part3.art palette 0 (part_pending)"] * 2

    # A damaged part: its pictures are the originals, everything else stays HD, a toggle does not help.
    store = place()
    store.root.joinpath("reports").mkdir()
    at, folder = store.of(1)
    folder.joinpath("images/1_0_0.png").write_bytes(png(9, 0, 0))
    run = Live(work, store.root)
    run("hd")
    # Its first picture was drawn before the damage was found, so the whole world is drawn again, once.
    assert see(run) == (READY, DETAIL[:1] + ORIGINAL[1:2] + DETAIL[2:]) and run.now["redraw"] == 1
    for _ in range(2):
        assert see(run) == (READY, ORIGINAL[:2] + DETAIL[2:]) and run.now["redraw"] == 0
        run("classic"), see(run), run("load"), run("hd")
    assert run.end()[0] == quarantined(store, at, marker=True)

    # Set, v1 and set again by the pointer alone. A start decides; a toggle in between never mixes them.
    store = place()
    making = tmp / "making"
    text = manifest([resource(making, 2)])
    making.joinpath("manifest.json").write_bytes(text)
    v1 = sha256(text).hexdigest()
    making.rename(store.root / v1)
    old = ORIGINAL[:2] + DETAIL[2:3] + ORIGINAL[3:]
    for names, kind, wanted in (((store.version, v1), "set", DETAIL), ((v1, store.version), "v1", old), ((store.version, v1), "set", DETAIL)):
        activate(store.root, *names)
        run = Live(work, store.root)
        run("hd")
        assert see(run) == (READY, wanted) and run.now["kind"] == kind
        activate(store.root, *names[::-1])
        run("classic"), see(run), run("hd")
        # The set is still the one of the start. A v1 store reads the pointer again, as before, and finds no manifest.
        assert see(run) == ((READY, DETAIL) if kind == "set" else (PACK, ORIGINAL)) and run.now["kind"] == kind
        activate(store.root, *names)
        run("classic"), see(run), run("hd")
        assert see(run) == (READY, wanted)
        assert run.end() == ([] if kind == "set" else [V1_FAILED]), kind
    # A refused set is refused until a restart: neither the second name nor a v1 store is used instead.
    good = store.root.joinpath(store.version, "set.json")
    shutil.copy(store.root / v1 / "manifest.json", good.parent)
    for reason in ("pointer_both", "pointer_neither", "set_hash"):
        activate(store.root, store.version, v1)
        run = Live(work, store.root)
        for _ in range(2):
            run("hd")
            assert see(run) == (PACK, ORIGINAL) and run.now["kind"] == "refused" and run.now["listings"] == 0, reason
            activate(store.root, v1)
            run("classic"), see(run), run("load")
        assert run.end() == [f"HD: no set until restart ({reason})"]
        good.parent.joinpath("manifest.json").unlink(missing_ok=True)
        if reason == "pointer_both":
            index = good.read_bytes()
            good.unlink()
        else:
            good.write_bytes(index + b" ")
    # Without a store nothing is started.
    for path in ("", tmp / "absent"):
        run = Live(work, path)
        run("load"), run("hd")
        assert see(run) == (PACK, ORIGINAL) and run.now["kind"] == "none" and run.now["listings"] == 0
        assert run.end() == []

# The game tells the store of every map it opens for play, and only of those.
calls = {}
for path in sorted((ROOT / "source/src").rglob("*.c")):
    text = re.sub(r'"[^"\n]*"', "0", path.read_text("utf-8", "replace"))
    for name, last in re.findall(r"^\s+[^\n]*\b(map_open|tig_video_hd_map_loaded)\((?:[^()\n]*, )?(\w*)\)", text, re.M):
        calls.setdefault(name, []).append((path.name, last))
assert calls == {"map_open": [("map.c", "1"), ("map.c", "false"), ("map.c", "1"), ("multiplayer.c", "1"), ("modern_map_generator.c", "false")],
                 "tig_video_hd_map_loaded": [("map.c", "")]}, calls
assert "    if (a3) tig_video_hd_map_loaded();\n" in (ROOT / "source/src/game/map.c").read_text("utf-8", "replace")
print("PASS: HD set in the live path")
