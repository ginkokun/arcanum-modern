"""Damage and shortage of one part: quarantine, marker, hold, and what is drawn. Synthetic files only."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from part_store import Paint, Store, Table, art, png, quarantined, reader, size_of

ORIGINAL = "HD: original for art/part%d.art palette %d (%s)"
SOURCE, GROUP = 440 + 28, 80 + 16 + 6 * 8 * 4  # resident bytes of one source and of one of its palettes


def tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None for p in root.rglob("*")}


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    serial = 0

    def place(parts=((0, 1), (2,), (3,)), **options):
        """Three parts and the folder for reports."""
        global serial
        serial += 1
        root = tmp / f"store{serial}"
        root.mkdir()
        store = Store(root, parts, **options)
        root.joinpath("reports").mkdir()
        return store

    def spoil(store, n, palette=0):
        """Another picture under the declared hash."""
        store.of(n)[1].joinpath(f"images/{n}_{palette}_0.png").write_bytes(png(99, 0, 0))

    # The marker: empty, named by the index, the only thing the game writes.
    store = place()
    at, folder = store.of(0)
    folder.joinpath("manifest.json").write_bytes(b"{}")
    before = tree(store.root)
    marker = f"reports/{store.ids[at]}.quarantine"
    run = Table(store)
    run("load")
    assert run("use", at)[0] == "damage"
    assert tree(store.root) == {**before, marker: b""}
    # One attempt a run, and no listing or repair brings the part back.
    store.root.joinpath(marker).unlink()
    shutil.rmtree(folder)
    assert run("use", at)[0] == "damage" and run("load")[0] == "open" and run("use", at) == ("damage", 0, 0, 0, 0)
    fresh = place()
    shutil.copytree(fresh.of(0)[1], folder)
    assert run("load")[0] == "open" and run("use", at)[4] == 0
    assert run.end() == [quarantined(store, at, marker=True)] and not store.root.joinpath(marker).exists()
    # The next start knows nothing of it.
    run = Table(store)
    run("load")
    assert run("use", at)[0] == "open" and run.end() == []

    # A marker that is there already is as good; without a usable folder there is none, and nothing is made.
    def reports(change, left):
        store = place()
        at, folder = store.of(0)
        folder.joinpath("manifest.json").unlink()
        change(store.root / "reports", f"{store.ids[at]}.quarantine")
        before = tree(store.root)
        run = Table(store)
        run("load")
        assert run("use", at)[0] == "damage" and run("use", 1 - at if at < 2 else 0)[0] == "open"
        assert run.end() == [quarantined(store, at, marker=left)]
        assert tree(store.root) == before

    reports(lambda folder, name: folder.joinpath(name).write_bytes(b"kept"), True)
    reports(lambda folder, name: folder.joinpath(name).symlink_to("nowhere"), True)
    reports(lambda folder, name: folder.rmdir(), False)
    reports(lambda folder, name: (folder.rmdir(), folder.write_bytes(b"")), False)
    reports(lambda folder, name: (folder.rename(folder.parent / "elsewhere"), folder.symlink_to("elsewhere")), False)
    reports(lambda folder, name: folder.rename(folder.parent / "Reports"), False)

    if os.geteuid():  # root may write anywhere
        reports(lambda folder, name: folder.chmod(0o555), False)

    # A part that never arrived is pending: no marker, whatever happened before the restart.
    store = place()
    at, folder = store.of(0)
    folder.rename(store.root / "kept")
    before = tree(store.root)
    run = Table(store)
    run("load")
    assert run("use", at)[0] == "pending" and run.end() == [] and tree(store.root) == before

    # Every failing call while the part is quarantined.
    store = place()
    store.root.joinpath("parts", store.ids[0], "manifest.json").write_bytes(b"{}")
    p = subprocess.run([reader, "--marker-faults", store.root], text=True, capture_output=True)
    assert p.returncode == 0, p
    points, held, unmarked = map(int, p.stdout.split()[::2])
    assert held and unmarked and points > held + unmarked, p.stdout  # the rest failed before and left a marker

    work = tmp / "work"
    work.joinpath("art").mkdir(parents=True)
    for n in range(4):
        work.joinpath(f"art/part{n}.art").write_bytes(art(n))
    good = Paint(work, place())
    good("load"), good("configure")
    pictures = {(n, p): good("draw", n, p)[0] for n in range(4) for p in (0, 1)}
    assert good.end() == [] and all(v.startswith("hd ") for v in pictures.values())

    # A bad image quarantines its part: loaded groups of the part go at once, other parts stay.
    store = place()
    spoil(store, 1)
    run = Paint(work, store)
    run("load"), run("configure")
    for n, palette in ((0, 0), (0, 1), (2, 0)):
        assert run("draw", n, palette)[:2] == (pictures[n, palette], 0)
    assert run("bytes")[0] == str(2 * SOURCE + 3 * GROUP)
    assert run("draw", 1, 0)[:3] == ("original", 0, 1)  # and its table is closed
    assert run("bytes")[0] == str(3 * SOURCE + GROUP)
    for _ in range(2):
        for n, palette in ((0, 0), (0, 1), (1, 0), (1, 1)):
            assert run("draw", n, palette) == ("original", 0, 1, 0), (n, palette)
        assert run("draw", 2, 0) == (pictures[2, 0], 0, 1, 0)
        run("load")
    # Not before a restart: neither a toggle nor a repair helps.
    store.of(1)[1].joinpath("images/1_0_0.png").write_bytes(png(1, 0, 0))
    for command in ("classic", "configure", "load", "flush"):
        run(command)
    assert run("draw", 0, 0)[::3] == run("draw", 1, 0)[::3] == ("original", 0)
    assert run("draw", 3, 1)[0] == pictures[3, 1]
    reason = "part_quarantined"
    named = [(1, 0), (0, 0), (0, 1), (1, 1), *((n, p) for n in (0, 1) for p in (0, 1)), (0, 0), (1, 0)]  # once a listing
    assert run.end() == [quarantined(store, store.of(1)[0], marker=True), *(ORIGINAL % (n, p, reason) for n, p in named)]
    assert [p.name for p in store.root.joinpath("reports").iterdir()] == [f"{store.ids[store.of(1)[0]]}.quarantine"]
    run = Paint(work, store)
    run("load"), run("configure")
    assert run("draw", 0, 0)[:2] == (pictures[0, 0], 0) and run("draw", 1, 0)[:2] == (pictures[1, 0], 0)
    assert run.end() == []

    # The same when its manifest is found bad after its table was closed.
    store = place()
    run = Paint(work, store)
    run("load"), run("configure"), run("budget", max(size_of(rows) for rows in store.docs.values()))
    for n in (0, 2):
        assert run("draw", n, 0)[:3] == (pictures[n, 0], 0, 1)
    store.of(0)[1].joinpath("manifest.json").write_bytes(b"{}")
    assert run("draw", 0, 0)[::3] == (pictures[0, 0], 0)
    assert run("draw", 1, 0)[:2] == ("original", 0) and run("draw", 0, 0)[::3] == ("original", 0)
    assert run("bytes")[0] == str(3 * SOURCE + GROUP) and len(run.end()) == 3

    # A pinned action finishes in HD, also after its ART left the cache. The next one is the original.
    store = place()
    spoil(store, 2, palette=1)
    run = Paint(work, store)
    run("load"), run("configure")
    assert run("act", 7, 0)[:2] == run("act", 8, 0)[:2] == ("hd 020000", 0)
    assert run("act", 9, 1)[:2] == ("original", 0)
    assert run("bytes")[0] == str(SOURCE + GROUP)
    assert run("act", 7, 0) == ("hd 020000", 0, 0, 0)
    run("flush")
    assert run("act", 7, 0)[:2] == ("hd 020000", 0)
    assert run("act", 6, 0)[:2] == ("original", 0)  # another actor, the same action
    run("still", 8)
    assert run("act", 8, 0)[:2] == ("original", 0) and run("act", 7, 0)[:2] == ("hd 020000", 0)
    run("still", 7)
    assert run("bytes")[0] == str(SOURCE)  # its group went with the last pin
    assert run("act", 7, 0)[:2] == ("original", 0)
    assert run("draw", 3, 0)[:2] == (pictures[3, 0], 0)
    log = run.end()
    assert log == [quarantined(store, store.of(2)[0], marker=True), ORIGINAL % (2, 1, reason), ORIGINAL % (2, 0, reason)], log

    # Scenery that a batch still holds changes with the rest of its part, not one by one.
    store = place()
    spoil(store, 1)
    run = Paint(work, store)
    run("load"), run("configure")
    run("begin"), run("ready", 0), run("ready", 2)
    assert run("paint", 0)[0] == "hd 000000" and run("paint", 2)[0] == "hd 020000"
    run("ready", 1)
    assert run("paint", 0)[0] == "original 884422" and run("paint", 2)[0] == "hd 020000"
    assert run("bytes")[0] == str(3 * SOURCE + 2 * GROUP)
    run("end")
    assert run("bytes")[0] == str(3 * SOURCE + GROUP)
    assert len(run.end()) == 2

    # A shortage holds the whole part until a listing succeeds. What is loaded stays, and no marker is left.
    store = place()
    run = Paint(work, store)
    run("load"), run("configure")
    assert run("draw", 0, 0)[0] == pictures[0, 0] and run("draw", 2, 0)[0] == pictures[2, 0]
    run("files", 0)
    assert run("draw", 0, 1)[:2] == ("original", 0)
    run("files", 1)
    for n, palette in ((0, 1), (1, 0), (1, 1), (0, 1)):
        assert run("draw", n, palette)[::3] == ("original", 0), (n, palette)
    assert run("draw", 0, 0)[::3] == (pictures[0, 0], 0) and run("draw", 2, 1)[0] == pictures[2, 1]
    run("classic"), run("configure")  # a toggle lists nothing, so the hold stays
    assert run("draw", 0, 0)[::3] == ("original", 0)
    store.root.joinpath("parts").rename(store.root / "away")
    assert run("load")[0] == "unlisted"
    store.root.joinpath("away").rename(store.root / "parts")
    assert run("draw", 1, 0)[::3] == ("original", 0)  # not asked for since the toggle
    assert run("draw", 0, 0)[::3] == ("original", 0)
    assert run("load")[0] == "listed"
    for n, palette in ((0, 1), (1, 0), (1, 1), (0, 0)):
        assert run("draw", n, palette)[:2] == (pictures[n, palette], 0)
    assert not list(store.root.joinpath("reports").iterdir())
    log = run.end()
    assert set(log) == {ORIGINAL % (n, p, "part_io") for n, p in ((0, 1), (1, 0), (0, 0))}, log

    # So does an allocation that returns no memory, for the group or for its pixels.
    for allocation in (1, 2):
        store = place()
        run = Paint(work, store)
        run("load"), run("configure")
        assert run("draw", 0, 0)[0] == pictures[0, 0]
        run("memory", allocation)
        assert run("draw", 0, 1)[:2] == ("original", 0) and run("draw", 0, 1)[::3] == ("original", 0)
        assert run("draw", 1, 0)[::3] == ("original", 0) and run("draw", 2, 0)[0] == pictures[2, 0]
        assert run("bytes")[0] == str(2 * SOURCE + 2 * GROUP)
        run("load")
        assert run("draw", 0, 1)[0] == pictures[0, 1] and run("draw", 1, 0)[0] == pictures[1, 0]
        assert run.end() == [ORIGINAL % (n, p, "part_io") for n, p in ((0, 1), (1, 0))]

print(f"PASS: HD quarantine, {points} failed calls while a part is quarantined, {held} held it instead")
