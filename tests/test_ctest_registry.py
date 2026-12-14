"""Exercise the CI gate against a real, disposable CTest project."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class InventoryTest(unittest.TestCase):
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
