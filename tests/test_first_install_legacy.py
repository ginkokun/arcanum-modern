#!/usr/bin/env python3
"""Runs the recovery code of released updaters on folders where a first
installation was cut, and the command line of the new installer. All files are
made here: no release archive, no game data and no installed updater.
"""
import hashlib
import json
import os
import shutil
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
GO = "19b25d0d7ae0c1919eb8b930ec125b4d30fd876d"
RUST = "a2d363803e95891079cd5162c860ee8d053f4213"
CUTS = 11


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def extract(rev, names, output):
    for name in names:
        dest = output / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(git("show", f"{rev}:{name}"))


def snapshot(root):
    return {str(p.relative_to(root)): None if p.is_dir() else p.read_bytes()
            for p in root.rglob("*")}


def times(root):
    return {str(p.relative_to(root)): p.stat().st_mtime_ns
            for p in root.rglob("*") if p.is_file()}


def run(args, cwd, **env):
    subprocess.run(args, cwd=cwd, env={**os.environ, **env}, check=True)


def check_cli(work):
    # This gate runs on Linux, and exercises the actual executable rather than
    # only the in-process install routine. All files here are authored fixtures.
    run(["cargo", "build", "--locked", "--release", "-p", "renaissance-launcher"], ROOT)
    metadata = json.loads(subprocess.check_output(
        ["cargo", "metadata", "--locked", "--no-deps", "--format-version", "1"], cwd=ROOT))
    binary = Path(metadata["target_directory"]) / "release" / "renaissance-launcher"
    source, game = work / "outside payload", work / "empty game folder"
    source.mkdir()
    game.mkdir()
    names = {
        "arcanum-modern": b"synthetic executable",
        "Play Arcanum Renaissance.sh": b"synthetic script",
        "ArcanumModern/README.md": b"synthetic documentation",
    }
    for name, data in names.items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    shutil.copy2(binary, source / binary.name)
    hashes = {name: hashlib.sha256((source / name).read_bytes()).hexdigest()
              for name in (*names, binary.name)}
    manifest = source / "ArcanumModern/manifest.json"
    manifest.write_text(json.dumps({"version": "2.7.1", "target": "linux-x86_64",
                                     "launcher_format": 1, "includes_game_data": False,
                                     "sha256": hashes}))
    # The release index that pins the manifest, as published beside the package.
    index = json.dumps({"format": 1, "tag": "v2.7.1", "packages": [{
        "target": "linux-x86_64", "archive": "package.zip", "size": 1, "sha256": "a" * 64,
        "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest()}]}).encode()
    (source / "SHA256SUMS.txt").write_text(
        f"{hashlib.sha256(index).hexdigest()}  renaissance-update.json\n{'a' * 64}  package.zip\n")
    command = [str(source / binary.name), "--install-to", str(game)]
    env = {**os.environ, "XDG_CACHE_HOME": str(work / "cache")}
    failed = subprocess.run(command, env=env, capture_output=True, text=True)
    assert failed.returncode != 0 and "arcanum1.dat" in failed.stderr
    assert not list(game.iterdir())
    (game / "Arcanum1.dat").write_bytes(b"synthetic original")
    failed = subprocess.run(command, env=env, capture_output=True, text=True)
    assert failed.returncode != 0 and "incomplete installer" in failed.stderr
    assert snapshot(game) == {"Arcanum1.dat": b"synthetic original"}
    (source / "renaissance-update.json").write_bytes(index)
    (game / "arcanum-modern").write_bytes(b"unowned")
    before = snapshot(game)
    failed = subprocess.run(command, env=env, capture_output=True, text=True)
    assert failed.returncode != 0 and "existing files differ" in failed.stderr
    assert snapshot(game) == before
    (game / "arcanum-modern").unlink()
    # An ordinary program in the place of the running game.
    shutil.copy2(shutil.which("sleep"), game / "arcanum-modern")
    for path in (game / "arcanum-modern", game / "Arcanum1.dat"):
        os.utime(path, (1_000_000_000, 1_000_000_000))
    before, old = snapshot(game), times(game)
    with subprocess.Popen([str(game / "arcanum-modern"), "60"]) as running:
        failed = subprocess.run(command, env=env, capture_output=True, text=True)
        assert running.poll() is None
        running.kill()
    assert failed.returncode != 0 and "Close Arcanum Renaissance first." in failed.stderr
    assert snapshot(game) == before and times(game) == old
    (game / "arcanum-modern").unlink()
    subprocess.run(command, env=env, check=True)
    before = snapshot(game)
    assert before["Arcanum1.dat"] == b"synthetic original"
    assert not (game / ".renaissance-install").exists()
    for name, sha in hashes.items():
        assert hashlib.sha256((game / name).read_bytes()).hexdigest() == sha
    repeat = subprocess.run(command, env=env, capture_output=True, text=True, check=True)
    assert "already installed" in repeat.stdout and snapshot(game) == before
    print("PASS: actual first-install CLI missing original, collision, install, idempotent repeat")
    check_steam(work, source / binary.name, env, hashes)


def check_steam(work, launcher, env, hashes):
    """The same program finds the folder itself in a made-up Steam."""
    home, card = work / "home", work / "card \u041c\u043e\u044f"
    env = {**env, "HOME": str(home)}
    env.pop("XDG_DATA_HOME", None)

    def launch(*args):
        return subprocess.run([str(launcher), *args], env=env, capture_output=True, text=True)

    for command in ("--install", "--find-game"):
        failed = launch(command)
        assert failed.returncode == 1 and "--install-to" in failed.stderr and not failed.stdout
        assert launch(command, "folder").returncode == 1

    def add(library):
        # As in Steam's build 1301960: the game is beside the old launcher.
        game = library / "steamapps/common/Arcanum/Arcanum"
        game.mkdir(parents=True)
        (game.parent / "SierraLauncher.exe").write_bytes(b"synthetic launcher")
        (game / "arcanum1.dat").write_bytes(b"synthetic original")
        (library / "steamapps/appmanifest_500810.acf").write_text(
            '"AppState"\n{\n\t"appid"\t\t"500810"\n\t"StateFlags"\t\t"4"\n'
            '\t"installdir"\t\t"Arcanum"\n}\n')
        return game

    steam = home / ".local/share/Steam"
    (steam / "steamapps").mkdir(parents=True)
    (steam / "steamapps/libraryfolders.vdf").write_text(
        f'"libraryfolders"\n{{\n\t"0"\n\t{{\n\t\t"path"\t\t"{steam}"\n\t}}\n'
        f'\t"1"\n\t{{\n\t\t"path"\t\t"{card}"\n\t}}\n}}\n', encoding="utf-8")
    game = add(card)
    other = add(steam)
    before = snapshot(home), snapshot(card)
    found = launch("--find-game")
    assert found.returncode == 0 and found.stdout.splitlines() == [str(other), str(game)]
    failed = launch("--install")
    assert failed.returncode == 1 and str(game) in failed.stderr and str(other) in failed.stderr
    assert (snapshot(home), snapshot(card)) == before
    # The current folder is no Steam.
    for wrong in ({"HOME": ""}, {"HOME": "home"}):
        failed = subprocess.run([str(launcher), "--find-game"], env={**env, **wrong}, cwd=work,
                                capture_output=True, text=True)
        assert failed.returncode == 1 and not failed.stdout and "--install-to" in failed.stderr
    empty = work / "empty home"
    empty.mkdir()
    for data in ("", ".local/share"):
        failed = subprocess.run([str(launcher), "--find-game"], cwd=home, capture_output=True, text=True,
                                env={**env, "HOME": str(empty), "XDG_DATA_HOME": data})
        assert failed.returncode == 1 and not failed.stdout
    shutil.rmtree(steam / "steamapps/common")
    (steam / "steamapps/appmanifest_500810.acf").unlink()
    before = snapshot(home), snapshot(card)
    done = launch("--install")
    assert done.returncode == 0 and str(game) in done.stdout, done.stderr
    # Only the package is new, and only in the folder of the game.
    after = snapshot(card)
    prefix = str(game.relative_to(card)) + "/"
    new = {name.removeprefix(prefix) for name in after.keys() - before[1].keys() if after[name] is not None}
    assert new == {*hashes, "ArcanumModern/manifest.json"}, new
    assert {name: after[name] for name in before[1]} == before[1] and snapshot(home) == before[0]
    print("PASS: actual CLI finds the game in Steam, refuses to guess, installs, leaves Steam as it was")


def main():
    for rev in (GO, RUST):
        if subprocess.run(["git", "cat-file", "-e", rev], cwd=ROOT,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
            run(["git", "fetch", "--depth=1", "--filter=blob:none", "origin", rev], ROOT)
    with tempfile.TemporaryDirectory(prefix="first-install-legacy-") as raw:
        work = Path(raw)
        check_cli(work)
        fixtures = work / "fixtures"
        fixtures.mkdir()
        run(["cargo", "test", "--locked", "--release", "-p", "renaissance-launcher",
             "export_first_install_legacy_fixtures"], ROOT,
            FIRST_INSTALL_LEGACY_FIXTURES=str(fixtures))
        before = snapshot(fixtures)
        assert len(list(fixtures.iterdir())) == CUTS

        go = work / "go"
        go.mkdir()
        for name in ("target.go", "install.go", "update.go"):
            (go / name).write_bytes(git("show", f"{GO}:tools/launcher/{name}"))
        (go / "first_install_test.go").write_text("""
package main
import ("os"; "path/filepath"; "testing")
func TestFirstInstallIgnored(t *testing.T) {
    root := os.Getenv("FIRST_INSTALL_LEGACY_FIXTURES")
    entries, err := os.ReadDir(root)
    if err != nil { t.Fatal(err) }
    if len(entries) != CUTS { t.Fatalf("wrong fixture count: %d", len(entries)) }
    for _, entry := range entries {
        t.Run(entry.Name(), func(t *testing.T) {
            if err := recoverInstall(filepath.Join(root, entry.Name())); err != nil { t.Fatal(err) }
        })
    }
}
""".replace("CUTS", str(CUTS)))
        run(["go", "test", "-count=1", "-v", "-run", "TestFirstInstallIgnored"], go,
            GO111MODULE="off", FIRST_INSTALL_LEGACY_FIXTURES=str(fixtures))
        assert snapshot(fixtures) == before, "Go recovery changed first-install fixtures"

        rust = work / "rust"
        rust.mkdir()
        listing = git("ls-tree", "-r", "--name-only", RUST,
                      "shared", "tools/launcher").decode().splitlines()
        # Explicit source/metadata only. No packages, game assets or recordings.
        names = [name for name in listing if name.endswith((".rs", ".toml", ".json"))]
        names += ["Cargo.toml", "Cargo.lock", "source/Cargo.toml",
                  "source/src/ui/modern_version.h", "source/src/ui/map_tiles.rs",
                  "tools/uap/Cargo.toml", "tools/uap/src/main.rs"]
        extract(RUST, names, rust)
        with (rust / "tools/launcher/src/install_tests.rs").open("a") as out:
            out.write("""
#[test]
fn first_install_ignored() -> anyhow::Result<()> {
    let root = std::path::PathBuf::from(std::env::var_os("FIRST_INSTALL_LEGACY_FIXTURES").unwrap());
    assert_eq!(std::fs::read_dir(&root)?.count(), CUTS);
    for entry in std::fs::read_dir(root)? { recover_install(&entry?.path())?; }
    Ok(())
}
""".replace("CUTS", str(CUTS)))
        run(["cargo", "test", "--locked", "--release", "-p", "renaissance-launcher",
             "first_install_ignored"], rust, CARGO_TARGET_DIR=str(work / "old-target"),
            FIRST_INSTALL_LEGACY_FIXTURES=str(fixtures))
        assert snapshot(fixtures) == before, "first Rust recovery changed first-install fixtures"
        print("PASS: actual Go 2.5.0 and first Rust recovery ignore every cut")


if __name__ == "__main__":
    main()
