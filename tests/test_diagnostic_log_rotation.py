"""Compile the shared diagnostic writer; use only temporary synthetic logs."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / "source/src/game/modern_diagnostic_log.h"
LIMIT = 1024 * 1024


class Rotation(unittest.TestCase):
    def test_native_writer(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            binary = p / "test"
            source = p / "test.c"
            source.write_text(r'''
#include <errno.h>
#include "modern_diagnostic_log.h"
int main(int argc, char** argv)
{
    if (argc != 3) return 1;
    errno = EDOM;
    modern_diagnostic_log_append(argv[1], argv[2], "event");
    return errno != EDOM;
}
''')
            subprocess.run(
                shlex.split(os.environ.get("CC", "cc")) +
                ["-std=c11", "-Wall", "-Wextra", "-Werror",
                 "-I", str(HEADER.parent), str(source), "-o", str(binary)], check=True)
            active, previous = p / "active.log", p / "previous.log"

            def run():
                subprocess.run([binary, active, previous], check=True)

            run()
            self.assertEqual(active.read_bytes(), b"event\n")
            self.assertFalse(previous.exists())
            active.write_bytes(b"a" * (LIMIT - 6))
            run()
            self.assertEqual(active.stat().st_size, LIMIT)
            self.assertFalse(previous.exists())
            run()
            self.assertEqual(previous.stat().st_size, LIMIT)
            self.assertEqual(active.read_bytes(), b"event\n")
            active.write_bytes(b"b" * (LIMIT - 1))
            run()
            self.assertEqual(previous.read_bytes(), b"b" * (LIMIT - 1))
            self.assertEqual(active.read_bytes(), b"event\n")
            previous.unlink()
            previous.mkdir()
            (previous / "occupied").touch()
            active.write_bytes(b"c" * LIMIT)
            run()
            self.assertEqual(active.stat().st_size, LIMIT)
            self.assertTrue((previous / "occupied").exists())
            active.unlink()
            active.mkdir()
            run()
            self.assertTrue(active.is_dir())

    def test_scope(self):
        for name, active, previous in (
            ("sector.c", "sector-save-errors.log", "sector-save-errors.previous.log"),
            ("modern_world_updates.c", "world-updates/errors.log", "world-updates/errors.previous.log"),
        ):
            s = (HEADER.parent / name).read_text()
            self.assertIn(f'modern_diagnostic_log_append("ArcanumModern/{active}",', s)
            self.assertIn(f'"ArcanumModern/{previous}"', s)


if __name__ == "__main__":
    unittest.main()
