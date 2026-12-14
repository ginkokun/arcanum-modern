"""Exercise the CI gate against a real, disposable CTest project."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class InventoryTest(unittest.TestCase):
    def test_launcher_requires_both_archive_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner = Path(tmp) / "launcher tests"
            archive = Path(tmp) / "fixture.zip"
            runner.write_text(
                "#!/usr/bin/env python3\n"
                "import os, sys, pathlib\n"
                "assert 'RENAISSANCE_LAUNCHER_BINARY' not in os.environ\n"
                "assert sys.argv[1:] == ['-test.v', "
                "'-test.run=^(TestDistributedPackage|TestPosixNativeArchiveDetection)$']\n"
                "print(pathlib.Path(os.environ['RENAISSANCE_LAUNCHER_PACKAGE']).read_text())\n"
            )
            runner.chmod(0o700)
            cmd = [sys.executable, Path(__file__).with_name("check_launcher_archive.py"), runner, archive]
            env = dict(os.environ, RENAISSANCE_LAUNCHER_BINARY="not-the-archive")
            missing = subprocess.run(cmd, env=env, capture_output=True, text=True)
            self.assertIn("Required prebuilt launcher input missing", missing.stderr)
            self.assertNotEqual(missing.returncode, 0)
            first = "--- PASS: TestDistributedPackage (0s)\n"
            second = "TestPosixNativeArchiveDetection (0s)"
            archive.write_text(first + "--- SKIP: " + second)
            skipped = subprocess.run(cmd, env=env, capture_output=True, text=True)
            self.assertIn("Missing launcher test passes: TestPosixNativeArchiveDetection", skipped.stderr)
            self.assertNotEqual(skipped.returncode, 0)
            archive.write_text(first + "--- PASS: " + second)
            subprocess.run(cmd, env=env, check=True, capture_output=True)

    def test_unregistered_file_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "tests"
            build = Path(tmp) / "build"
            src.mkdir()
            check = src / "check_ctest_registry.py"
            shutil.copyfile(Path(__file__).with_name(check.name), check)
            (src / "test_registered.py").touch()
            (src / "CMakeLists.txt").write_text(
                "cmake_minimum_required(VERSION 3.20)\n"
                "project(Fixture LANGUAGES NONE)\n"
                "enable_testing()\n"
                'add_test(NAME tests/test_registered.py COMMAND "' + sys.executable + '" '
                '"${CMAKE_CURRENT_SOURCE_DIR}/test_registered.py")\n'
            )
            subprocess.run(["cmake", "-S", src, "-B", build], check=True)
            cmd = [sys.executable, check, build]
            subprocess.run(cmd, check=True)
            (src / "test_unregistered.py").touch()
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(json.loads(result.stdout)["missing"], ["tests/test_unregistered.py"])


if __name__ == "__main__":
    unittest.main()
