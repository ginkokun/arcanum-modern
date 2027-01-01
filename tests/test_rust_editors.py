"""Launch the native Rust windows with a synthetic empty DAT on each host."""
import os
from pathlib import Path
import runpy
import shutil
import struct
import subprocess
import sys
import tempfile
import time


def windows_software_gl(root, binaries):
    """Run the same executables on Windows runners without hardware OpenGL."""
    repo = Path(__file__).resolve().parents[1]
    download = runpy.run_path(str(repo / "tools/build-uap.py"))["download"]
    name = "opengl32sw-64-mesa_11_2_2-signed_sha256.7z"
    archive = download(
        repo / "build/editor-ci-cache", name,
        "https://download.qt.io/development_releases/prebuilt/llvmpipe/windows/" + name,
        "c61f801c1760aa24b02c7a8354323cddf368b86f8f5c34b50b3b224f7d728afd",
    )
    # Keep the test driver out of the Cargo target and the release archive.
    driver = root / "software-gl"
    driver.mkdir()
    seven = shutil.which("7z") or r"C:\Program Files\7-Zip\7z.exe"
    subprocess.run([seven, "e", archive, "opengl32sw.dll", "-o" + str(driver)],
                   check=True, timeout=30, stdout=subprocess.DEVNULL)
    (driver / "opengl32sw.dll").rename(driver / "opengl32.dll")
    for program in ("worlded-renaissance-v2.exe", "screditor-renaissance.exe"):
        shutil.copyfile(binaries / program, driver / program)
    return driver


def main(binaries):
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        if os.name == "nt" and os.environ.get("WORLDED_TEST_MESA") == "1":
            binaries = windows_software_gl(root, binaries)
            print("Using Mesa software OpenGL for Windows GUI tests", flush=True)
        game = root / "Arcanum test"
        (game / "modules" / "Fixture").mkdir(parents=True)
        (game / "arcanum1.dat").write_bytes(struct.pack("<II4sII", 4, 0, b" TAD", 0, 16))
        for program, key, scenario, options in [
            ("worlded-renaissance-v2", "WORLDED", "start", []),
            ("worlded-renaissance-v2", "WORLDED", "module", ["--module", "Fixture"]),
            ("screditor-renaissance", "SCREDITOR", "scripts", []),
        ]:
            exe = binaries / (program + (".exe" if os.name == "nt" else ""))
            capture = root / (scenario + ".bmp")
            env = dict(os.environ, **{key + "_SCREENSHOT": str(capture)})
            env.pop("WORLDED_SCREEN", None)
            if not options:
                # An invalid launch in screenshot mode must report the error without a dialog.
                error = subprocess.run([exe, "--game"], env=env, cwd=root,
                                       timeout=15, capture_output=True)
                assert error.returncode == 1 and b"game" in error.stderr, error.stderr[-4096:]
                assert not capture.exists()
            start = time.monotonic()
            print(f"Starting {program} ({scenario})", flush=True)
            try:
                subprocess.run([exe, "--game", game, *options], env=env, cwd=root,
                               timeout=55, check=True, capture_output=True)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
                print(f"{program} ({scenario}) failed after {time.monotonic()-start:.1f}s, "
                      f"capture written={capture.is_file()}", file=sys.stderr)
                print((error.stderr or b"")[-4096:].decode(errors="replace"), file=sys.stderr)
                raise
            data = capture.read_bytes()
            assert data[:2] == b"BM" and len(data) >= 54
            width, height = struct.unpack_from("<ii", data, 18)
            assert width >= 480 and abs(height) >= 320
            assert len(set(data[4096::17])) > 8, "Unexpected blank window"
            print(program, scenario, width, abs(height))
        assert (root / "start.bmp").read_bytes() != (root / "module.bmp").read_bytes()


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
