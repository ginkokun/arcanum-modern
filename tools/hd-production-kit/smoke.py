"""Exercise the actual staged CLI, with no game, network, GPU or pip."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile


def fixture(root, spec):
    (root / "data/art").mkdir(parents=True)

    def member(name, color, actor=False):
        # Same geometry and colours as the nearest-control TIG static probe.
        size = 9 if actor else 12
        cells = 16 if actor else 1
        header = [not actor, 12, 8, 1, 0, 0, actor, 1 if actor else -1, 2 if actor else 1]
        data = struct.pack("<33i", *header, *([0]*8 + [18 if actor else 12]*8 + [0]*8))
        data += struct.pack("<I", color)*256*(2 if actor else 1)
        data += struct.pack("<7i", 3, size//3, size, -1, 1, -2, 1)*cells
        data += b"".join(bytes([2+i])*size for i in range(cells))
        path = "art/" + name + ".art"
        (root / "data" / path).write_bytes(data)
        return [path, hashlib.sha256(data).hexdigest() + "@data/" + path]

    strip = [member("part0", 0x884422), member("part1", 0x448822)]
    member("part2", 0x551122)  # intentionally outside this pack
    spec.write_text(json.dumps([["strip", strip], ["action", [member("unit", 0x331122, True)]]]))


def runtime(probe, source, pack, tmp):
    scene = tmp / "scene"
    shutil.copytree(source / "data", scene)
    shutil.copytree(pack, scene / "first")
    subprocess.run([probe, "nearest"], cwd=scene, check=True, env=dict(os.environ, ARC_HD_STATIC="1"))

    def decode(palette):
        # Probe counts >0 additionally expect unrelated 4x2 translucent test pixels.
        # With 0, TIG still opens and decodes the whole group; fallback prints 'original'.
        return subprocess.check_output([probe, palette, "1000000", "1000000", "1024", "0"], cwd=scene)

    assert decode("0") == decode("3") == b""
    manifest = json.loads((pack / "manifest.json").read_bytes())
    (scene / "first" / manifest["resources"][-1]["frames"][-1]["image"]).unlink()
    assert decode("3") == b"original\n"


def exercise(tmp, kit, pin, probe, stock):
    source, spec, work, export = [tmp / n for n in ("source", "groups.json", "work", "export")]
    fixture(source, spec)
    prefix = ([kit / "hd-kit.cmd"] if os.name == "nt" else
              [sys.executable, "-I", "-B", kit / "kit.py"])

    # No GPU required: an absent or deliberately mismatched pin must never launch.
    for extra in ([], ["--driver-sha256", "0"*64]):
        failed = subprocess.run([*prefix, "cuda-smoke", "--lock-sha256", pin, *extra],
                                capture_output=True, timeout=30)
        assert failed.returncode == 2 and not failed.stderr, failed
        assert json.loads(failed.stdout)["event"] == "error"

    def cli(command, *extra, fail=False, job=work, lock=pin):
        result = subprocess.run([*prefix, command, "--lock-sha256", lock, "--owned-local",
                                 "--input", source, "--spec", spec, "--work", job, *extra],
                                capture_output=True, timeout=60)
        if fail:
            assert not result.stderr and b".art" not in result.stdout, "private diagnostic escaped"
        rows = [json.loads(line) for line in result.stdout.splitlines()]
        assert rows and rows[-1]["event"] == ("error" if fail else "ok"), result
        assert bool(result.returncode) == fail, result
        return {r["event"]: r for r in rows}

    cli("preflight", lock="0"*64, fail=True)
    cli("build", job=source / "bad", fail=True)
    cli("build", job=source / ".." / "bad", fail=True)
    assert not work.exists()
    print(json.dumps(cli("preflight")["planned"]), flush=True)
    result = cli("build")
    version = result["planned"]["version"]
    assert result["planned"]["images"] == 34 and result["built"]["reused_groups"] == 0
    store = work / "cache"
    pack = store / version
    manifest = pack / "manifest.json"
    baseline = manifest.read_bytes()
    batch = json.loads(baseline)
    actor = batch["resources"][-1]
    assert batch["schema_version"] == 1 and batch["pixel_format"] == "rgba8-srgb-straight"
    assert actor["rotations"] == 8 and actor["frames_per_rotation"] == 2
    assert actor["fps"] == 12 and actor["action_frame"] == 1
    assert [(f["palette"], f["rotation"], f["frame"]) for f in actor["frames"]] == [
        (p, r, f) for p in (0, 3) for r in range(8) for f in range(2)]
    for resource in batch["resources"]:
        assert resource["scale"] == 2
        for frame in resource["frames"]:
            assert frame["anchor"] == [-1, 1] and frame["offset"] == [-2, 1]
            png = (pack / frame["image"]).read_bytes()
            assert struct.unpack(">IIBB", png[16:26]) == (*(2*n for n in frame["logical_size"]), 8, 6)
            assert png[37:42] == b"sRGB\0" and hashlib.sha256(png).hexdigest() == frame["image_sha256"]
    if probe:
        runtime(probe, source, pack, tmp)

    # Model power loss after first group checkpoint, halfway through the second.
    receipt = store / (version + ".json")
    journal = json.loads(receipt.read_bytes())
    del journal["hashes"][journal["target"]["groups"][1][0]]
    receipt.write_text(json.dumps(journal))
    manifest.unlink()
    image = pack / actor["frames"][-1]["image"]
    image.unlink()
    (store / ".arc-hd-txn").write_bytes(b"partial")
    cli("export", "--out", export, fail=True)
    assert not export.exists()
    assert cli("resume")["built"]["reused_groups"] == 1 and manifest.read_bytes() == baseline
    image.write_bytes(b"damaged")
    cli("verify", fail=True)
    assert cli("resume")["built"]["reused_groups"] == 1
    assert cli("resume")["built"]["reused_groups"] == 2
    original = spec.read_bytes()
    spec.write_bytes(original.replace(b"@data/", b"@missing/"))
    cli("resume", fail=True)
    spec.write_bytes(original)
    cli("export", "--out", export)
    cli("verify", "--out", export)
    assert not (store / "active").exists()
    assert not (export / "cache/active").exists()
    assert cli("cleanup", "--out", export)["cleanup"]["dry_run"] and manifest.exists()

    def refuse(path):
        cli("cleanup", "--out", export, "--apply", job=path, fail=True)
        assert manifest.read_bytes() == baseline

    impostor = tmp / "wrong"
    shutil.copytree(work, impostor)
    refuse(impostor)
    sentinel = work / "foreign"
    sentinel.touch()
    refuse(work)
    sentinel.unlink()
    link = work / "link"
    if os.name == "nt":
        subprocess.run(["cmd.exe", "/c", "mklink", "/J", link, export], check=True, capture_output=True)
        refuse(work)
        link.rmdir()
    else:
        link.symlink_to(export)
        refuse(work)
        link.unlink()
    index = export / "inventory.json"
    copy = index.read_bytes()
    index.write_bytes(b"damaged")
    refuse(work)
    index.write_bytes(copy)
    cli("cleanup", "--out", export, "--apply")
    assert not work.exists() and index.read_bytes() == copy and spec.read_bytes() == original
    assert (export / "cache" / version / "manifest.json").read_bytes() == baseline
    cli("verify", "--out", export)  # transferable with no workspace
    if stock:
        target = subprocess.check_output([sys.executable, "-I", "-B", stock, "verify",
                                          export / "cache", source, "Arcanum", "nearest",
                                          spec, "--owned-local"])
        assert target.decode().strip() == version
    # Covers versioned paths, receipt, manifest and every PNG, not the host-specific kit.
    file_map = json.dumps(json.loads(copy)["files"], sort_keys=True).encode()
    print(json.dumps(dict(event="smoke_pass", version=version, images=34, tig=bool(probe),
                          stock_verified=bool(stock), cache_sha256=hashlib.sha256(file_map).hexdigest(),
                          manifest_sha256=hashlib.sha256(baseline).hexdigest())))


if __name__ == "__main__":
    if not __debug__:
        sys.exit("enable assertions")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--lock-sha256", required=True)
    cli.add_argument("--probe", type=Path, help="optional Linux check-hd-group")
    cli.add_argument("--stock-builder", type=Path, help="stock Linux arc-hd.py to verify the transfer")
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        exercise(Path(temp), Path(__file__).resolve().parent, args.lock_sha256,
                 args.probe.resolve() if args.probe else None, args.stock_builder)
