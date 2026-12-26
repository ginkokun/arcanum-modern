"""An index the size of the planned catalogue: time, memory and lookups. Synthetic names, no images.

1,168 parts and 29,401 pairs of an ART and a palette are the figures of the
metadata-only plan; the full build does not exist yet. Every pair counts as an
ART of its own here, so this is an upper bound for the rows. Then 80 parts with
as many images as the builder puts in one group.
"""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile

from part_store import Table, activate, manifest, publish, size_of

PARTS, ARTS = 1168, 29401
FILE_LIMIT, METADATA_LIMIT = 16 << 20, 48 << 20

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    ids = [sha256(b"part %d" % n).hexdigest() for n in range(PARTS)]
    rows = [[] for _ in ids]
    for n in range(ARTS):
        path = f"art/critter/creature{n % 97:02d}/creature{n % 97:02d}_{n:05d}_stand_walk.art"
        rows[n % PARTS].append(dict(art_path=path, source_sha256=sha256(path.encode()).hexdigest()))
    version = publish(root, [(i, 1 << 20, r) for i, r in zip(ids, rows)])
    activate(root, version)
    for i in ids:
        root.joinpath("parts", i).mkdir(parents=True)
    size_set = root.joinpath(version, "set.json").stat().st_size
    p = subprocess.run([sys.argv[1], "--scale", root, root / version / "set.json"], text=True, capture_output=True, timeout=120)
    assert p.returncode == 0 and not p.stderr, p
    words = p.stdout.split()
    figures = dict(zip(words[::2], map(float, words[1::2])))
    assert (figures["parts"], figures["arts"], figures["ready"]) == (PARTS, ARTS, PARTS), p.stdout
    # The times are for the report: a shared machine decides them, and the limit of 100 ms is for the Deck.
    assert size_set < FILE_LIMIT and figures["resident"] < METADATA_LIMIT // 4, (size_set, p.stdout)


class Big:
    """80 parts of 4,096 images each. The names of the images are long, so the budget binds before the 64 open parts do."""

    def __init__(self, root):
        self.root, parts = root, []
        for n in range(80):
            frames = [dict(rotation=r, frame=f, palette=p, logical_size=[3, 4], anchor=[-1, 1], offset=[-2, 1],
                           image=f"images/{'long' * 32}/{n}_{p}_{r}_{f}.png", image_sha256="ab" * 32)
                      for p in range(4) for r in range(8) for f in range(128)]
            rows = [dict(art_path=f"art/part{n}.art", source_sha256="cd" * 32, scale=2, rotations=8, frames_per_rotation=128, fps=12,
                         action_frame=5, frames=frames)]
            text = manifest(rows)
            name = sha256(text).hexdigest()
            root.joinpath("parts", name).mkdir(parents=True)
            root.joinpath("parts", name, "manifest.json").write_bytes(text)
            parts.append((name, len(text), [dict(art_path=rows[0]["art_path"], source_sha256="cd" * 32)], size_of(rows)))
        self.sizes = [size for _, _, _, size in sorted(parts)]
        self.largest = max(size for _, size, _, _ in parts)
        activate(root, publish(root, [p[:3] for p in parts]))


with tempfile.TemporaryDirectory() as tmp:
    big = Big(Path(tmp))
    run = Table(big)
    run("load")
    most = 0
    for n in range(80):
        result, opened, size, leases = run("use", n)[:4]
        first = n + 1 - opened
        assert (result, leases) == ("open", 0) and size == sum(big.sizes[first:n + 1]) < METADATA_LIMIT, (n, opened, size)
        # One more table would not have fitted: nothing was closed too early.
        assert not first or size + big.sizes[first - 1] > METADATA_LIMIT - (64 << 10), (n, opened, size)
        most = max(most, opened)
    assert 32 < most < 64, most
    assert run("use", 79)[4] == 0 and run("use", 0)[:2] == ("open", opened) and run("use", 0)[4] == 0
    assert run.end() == []
print(f"PASS: set.json of {size_set} bytes, {p.stdout.strip()}; {most} of 80 parts with manifests of up to {big.largest} bytes stay open")
