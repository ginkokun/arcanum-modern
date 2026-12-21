"""Deterministic transfer doubles; never contact the network or run an archive."""
import hashlib
import io
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

mod = runpy.run_path(str(Path(__file__).with_name("fetch-windows-inputs.py")))
URL = "https://example.invalid/input"
VALID = b"expected archive bytes"
PIN = hashlib.sha256(VALID).hexdigest()


class VerifiedFetch(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.output = Path(temp.name) / "fixture.zip"

    def test_wrong_bytes_then_exact_bytes(self):
        calls = []

        def transfer(url, dest):
            self.assertEqual(url, URL)
            self.assertFalse(dest.exists())
            self.assertFalse(self.output.exists())
            calls.append(dest)
            dest.write_bytes(b"wrong" if len(calls) == 1 else VALID)

        mod["fetch_archive"](URL, self.output, PIN, transfer)
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.output.read_bytes(), VALID)
        self.assertEqual(list(self.output.parent.iterdir()), [self.output])

    def test_network_failure_with_partial_bytes_then_wrong_then_exact(self):
        calls = []

        def transfer(url, dest):
            self.assertFalse(dest.exists())
            self.assertFalse(self.output.exists())
            calls.append(dest)
            if len(calls) == 1:
                dest.write_bytes(VALID)
                raise subprocess.CalledProcessError(28, "curl.exe")
            dest.write_bytes(b"wrong" if len(calls) == 2 else VALID)

        mod["fetch_archive"](URL, self.output, PIN, transfer)
        self.assertEqual(len(calls), 3)
        self.assertEqual(self.output.read_bytes(), VALID)

    def test_persistently_wrong_bytes_do_not_publish(self):
        calls = []

        def transfer(url, dest):
            self.assertFalse(dest.exists())
            self.assertFalse(self.output.exists())
            calls.append(dest)
            dest.write_bytes(b"wrong")

        with self.assertRaisesRegex(mod["FetchError"], "pinned SHA-256 after 3 attempts"):
            mod["fetch_archive"](URL, self.output, PIN, transfer)
        self.assertEqual(len(calls), 3)
        self.assertEqual(list(self.output.parent.iterdir()), [])

    def test_main_fails_before_exposing_any_archive_if_pin_never_matches(self):
        dest = self.output.parent / "ci-inputs"

        def return_wrong_bytes(args, check):
            self.assertTrue(check)
            Path(args[-1]).write_bytes(b"not the pinned archive")

        with (patch.object(subprocess, "run", side_effect=return_wrong_bytes) as run,
              patch.object(sys, "argv", ["fetch-windows-inputs.py", str(dest)]),
              patch.object(sys, "stderr", new_callable=io.StringIO) as stderr,
              self.assertRaises(SystemExit) as stopped):
            mod["main"]()
        self.assertEqual(stopped.exception.code, 1)
        self.assertEqual(run.call_count, 3)
        self.assertEqual(list(dest.iterdir()), [])
        self.assertIn("python.zip: expected pinned SHA-256 after 3 attempts", stderr.getvalue())

    def test_https_transfer_has_one_timed_attempt(self):
        with patch.object(subprocess, "run") as run:
            mod["https_fetch"](URL, self.output)
        run.assert_called_once_with(
            ["curl.exe", "-fsS", "--proto", "=https", "--max-time", "90",
             "--remove-on-error", URL, "-o", str(self.output)], check=True)


if __name__ == "__main__":
    unittest.main()
