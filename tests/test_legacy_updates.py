"""Install the candidate in disposable fixtures using the released Rust launchers."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib

# 2.5.2 introduced support for new modern-ui paths, including subtitles.
LAUNCHERS = {
    "2.5.2": "422f7aa7739fc74f0d3c13a80cdbe278211782b3",
    "2.6.0": "9f1b64f5e0dee24227ef8acd2f78c274124bc355",
    "2.7.3": "cddce54b5e3ae2d632e9ce1a4a4a78131270d3a2",
}


def check(dist, tag, work, version, revision, previous):
    print(f"Testing launcher {version or revision}", flush=True)
    # Cargo resolves all workspace members, even when testing only the launcher.
    manifest = subprocess.check_output(["git", "show", f"{revision}:Cargo.toml"])
    members = tomllib.loads(manifest.decode("utf-8"))["workspace"]["members"]
    subprocess.run(["git", "archive", "--format=tar", "-o", str(work / "launcher.tar"),
                    revision, "Cargo.toml", "Cargo.lock", "source/Cargo.toml",
                    "source/src/ui", *(m for m in members if m != "source")], check=True)
    subprocess.run(["tar", "xf", "launcher.tar"], cwd=work, check=True)
    # Append tests only. Keep the published unpacking and installation code intact.
    with (work / "tools/launcher/src/install_tests.rs").open("ab") as tests:
        if version:
            tests.write(b"\n" + Path("tests/legacy_update_test.rs").read_bytes())
        if previous:
            tests.write(b"\n" + Path("tests/previous_launcher.rs").read_bytes())
    # Historical launchers share a Cargo package version. Isolate their build outputs.
    env = dict(os.environ, CARGO_TARGET_DIR=str(work / "target"), RELEASE_TAG=tag,
               OLD_VERSION=version, RENAISSANCE_LAUNCHER_PACKAGE=str(dist / "ArcanumModern-linux-x64.zip"),
               RENAISSANCE_UPDATE_DIR=str(dist),
               CANDIDATE_LAUNCHER_CONFIG=str(Path("tools/launcher/launcher.json").resolve()))
    cases = ["distributed_package", "distributed_package_upgrade"] if version else []
    if previous:
        cases.append("previous_launcher_upgrade")
    for case in cases:
        # Cargo also succeeds when the filter matches zero tests.
        result = subprocess.run(["cargo", "test", "--locked", "--release", "-p", "renaissance-launcher",
                                 "install::tests::" + case, "--", "--exact", "--nocapture"],
                                cwd=work, env=env, check=True, stdout=subprocess.PIPE, text=True)
        print(result.stdout, flush=True)
        if "test result: ok. 1 passed;" not in result.stdout:
            raise RuntimeError(f"Missing test in {revision}: {case}")


if __name__ == "__main__":
    if sys.argv[1] == "--revisions":
        print(*LAUNCHERS.values())
    else:
        # Test the latest stable build even if it is newer than our fixed baselines.
        previous = sys.argv[3]
        builds = {revision: version for version, revision in LAUNCHERS.items()}
        builds.setdefault(previous, "")
        for revision, version in builds.items():
            with tempfile.TemporaryDirectory() as tmp:
                check(Path(sys.argv[1]).resolve(), sys.argv[2], Path(tmp), version, revision, revision == previous)
