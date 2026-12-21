"""Compile and run the standalone invented canary; no TIG or SDL linkage."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class GuardCanary(unittest.TestCase):
    def test_isolated_guard(self):
        tests = Path(__file__).resolve().parent
        include = tests.parents[1] / "source/first_party/tig/src"
        with tempfile.TemporaryDirectory() as work:
            binary = str(Path(work) / "guard-canary")
            subprocess.run(["cc", "-std=c17", "-Wall", "-Wextra", "-Werror",
                            "-pthread", "-I", str(include), str(tests / "art_palette_guard_test.c"),
                            "-o", binary], check=True)
            for mode in ("normal", "independent"):
                normal = subprocess.run([binary, mode], capture_output=True, check=True, timeout=5)
                self.assertEqual(normal.stdout, b"")
                self.assertEqual(normal.stderr, b"")
            for mode, expected in (("busy", 86), ("changed", 87), ("saturated", 87)):
                with self.subTest(mode=mode):
                    run = subprocess.run([binary, mode], capture_output=True, check=False, timeout=5)
                    self.assertEqual(run.returncode, expected)
                    self.assertEqual(run.stdout, b"")
                    self.assertEqual(run.stderr, b"")
            read_fd, write_fd = os.pipe()
            try:
                os.set_blocking(write_fd, False)
                while True:
                    try:
                        os.write(write_fd, b"x" * 4096)
                    except BlockingIOError:
                        break
                while True:
                    try:
                        os.write(write_fd, b"x")
                    except BlockingIOError:
                        break
                os.set_blocking(write_fd, True)
                for mode, expected in (("busy", 86), ("changed", 87)):
                    with self.subTest(full_stderr=mode):
                        run = subprocess.run([binary, mode], stdout=subprocess.DEVNULL,
                                             stderr=write_fd, check=False, timeout=5)
                        self.assertEqual(run.returncode, expected)
            finally:
                os.close(write_fd)
                os.close(read_fd)



if __name__ == "__main__":
    unittest.main()
