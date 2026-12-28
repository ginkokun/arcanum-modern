"""Generate the launcher reference from the finished runtime archives."""
import argparse
import hashlib
import json
import re
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {"windows-x86_64", "linux-x86_64", "macos-arm64", "macos-x86_64"}
# Pre-index launchers use these literal names. Intel support starts at 2.5.2.
LEGACY = {
    "linux-x86_64": "ArcanumModern-linux-x64.zip",
    "macos-arm64": "ArcanumModern-macos-arm64.zip",
    "windows-x86_64": "ArcanumModern-windows-x64.zip",
}
MANIFEST = "ArcanumModern/manifest.json"


def entry(path, version, revision):
    with zipfile.ZipFile(path) as archive:
        if MANIFEST not in archive.namelist():
            return None  # WorldEd and dependency sources are separate downloads.
        raw = archive.read(MANIFEST)
        meta = json.loads(raw)
        if (meta["version"] != version or meta["revision"] != revision
                or meta["launcher_format"] != 1 or meta["includes_game_data"] is not False
                or meta["working_tree_modified"] is not False
                or not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*\.zip", path.name)):
            raise ValueError(f"Incompatible package: {path}")
        files = meta["sha256"]
        if (len(files) + 1 != len(archive.infolist())
                or set(archive.namelist()) != set(files) | {MANIFEST}):
            raise ValueError(f"Incomplete manifest: {path}")
        for name, digest in files.items():
            with archive.open(name) as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError(f"Checksum mismatch: {path} / {name}")
        engine = next(n for n in files if n in ("arcanum-modern", "arcanum-modern.exe")
                      or n.endswith("/MacOS/Arcanum Community Edition"))
        binary = archive.read(engine)
        for image in ("modern-ui/character-panels.png", "modern-ui/character-sheet.png",
                      "modern-ui/confirmation.png", "modern-ui/gamepad-buttons.png",
                      "modern-ui/gamepad-wheel.png",
                      "modern-ui/inventory-actions.png", "modern-ui/inventory-rack.png"):
            if image in files or (ROOT / "game" / image).read_bytes() not in binary:
                raise ValueError(f"Expected embedded artwork: {path} / {image}")
    with path.open("rb") as stream:
        return dict(target=meta["target"], archive=path.name, size=path.stat().st_size,
                    sha256=hashlib.file_digest(stream, "sha256").hexdigest(),
                    manifest_sha256=hashlib.sha256(raw).hexdigest())


def make_index(paths, revision, private_target=None):
    header = (ROOT / "source/src/ui/modern_version.h").read_text()
    version = re.search(r'ARCANUM_RENAISSANCE_VERSION "([0-9.]+)"', header)[1]
    packages = [item for path in sorted(paths) if (item := entry(path, version, revision))]
    expected = TARGETS if private_target is None else {private_target}
    if len(packages) != len(expected) or {p["target"] for p in packages} != expected:
        if private_target is not None:
            raise ValueError(f"Expected exactly one runtime for private target {private_target}")
        raise ValueError("Expected exactly one runtime per platform")
    return dict(format=1, tag="v" + version, packages=packages)


def stage_packages(dist, output, index, names):
    """Keep local build names separate from the public release contract."""
    if set(names) != TARGETS:
        raise ValueError("Expected one public archive name per target")
    copies = {}
    for package in index["packages"]:
        target = package["target"]
        source = dist / package["archive"]
        name = names[target]
        if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*\.zip", name):
            raise ValueError(f"Invalid public archive name: {name}")
        package["archive"] = name
        for public in {name, LEGACY.get(target, name)}:
            if public.lower() in copies or (dist / public != source and (dist / public).exists()):
                raise ValueError(f"Conflicting release asset: {public}")
            copies[public.lower()] = (source, public, package["sha256"])
    output.mkdir()
    for source, public, digest in copies.values():
        path = output / public
        shutil.copyfile(source, path)
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError(f"Staged archive changed: {public}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dist", type=Path)
    cli.add_argument("revision")
    cli.add_argument("tag", nargs="?")
    cli.add_argument("--stage", type=Path, help="Fresh directory for public ZIPs and the release index")
    cli.add_argument("--private-target", choices=sorted(TARGETS), action="append",
                     help="Stage exactly one runtime for a private local rehearsal (not a release)")
    args = cli.parse_args()
    private_target = None
    if args.private_target:
        if len(args.private_target) != 1 or args.stage is None or args.tag is not None:
            cli.error("--private-target requires exactly one target, a fresh --stage and no tag")
        if args.stage.exists():
            cli.error("--private-target requires a fresh --stage directory")
        private_target = args.private_target[0]
    index = make_index(args.dist.glob("*.zip"), args.revision, private_target)
    if args.tag and args.tag != index["tag"]:
        raise ValueError("Release tag differs from package version")
    if args.stage:
        names = json.loads((ROOT / "tools/launcher/release-packages.json").read_text())
        stage_packages(args.dist, args.stage, index, names)
    output = args.stage or args.dist
    (output / "renaissance-update.json").write_text(json.dumps(index, indent=2) + "\n", encoding="ascii")

    if private_target is not None:
        files = sorted(output.glob("*.zip")) + [output / "renaissance-update.json"]
        with (output / "SHA256SUMS.txt").open("w", encoding="ascii", newline="\n") as sums:
            for path in files:
                with path.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                sums.write(f"{digest}  {path.name}\n")
