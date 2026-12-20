"""Authored xrandr query receipts; no X server or display actions."""

import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from s5_stationary import Blocked, Result
from s5_stationary_display import QUERY, require_display, verify_display_query

APPROVED = 59.9399986
HEAD = b"Screen 0: minimum 320 x 200, current 3440 x 1440, maximum 16384 x 16384\n"
GOOD = HEAD + (
    b"DisplayPort-0 connected primary 3440x1440+0+0 (normal left inverted right x axis y axis) 797mm x 334mm\n"
    b"   3440x1440    59.94*+  100.00\n"
    b"   1920x1080   120.00    60.00\n"
    b"eDP-1 connected (normal left inverted right x axis y axis)\n"
    b"   1280x800     60.00+   40.00\n"
    b"HDMI-A-0 disconnected (normal left inverted right x axis y axis)\n"
)
TWO_OUTPUTS = GOOD.replace(b"eDP-1 connected (", b"eDP-1 connected 1280x800+0+0 (").replace(
    b"60.00+   40.00", b"60.00*+  40.00")
CONNECTION = (":1.0", "/tmp/.X11-unix/X1", "/approved/Xauthority", (1, 2, 3))
WARNING = b"WARNING: running xrandr against an Xwayland server. See the xrandr man page for details.\n"


class DisplayTests(unittest.TestCase):
    def assert_rejected(self, callback, *args, **kwargs):
        with self.assertRaises(Blocked) as failure:
            callback(*args, **kwargs)
        self.assertEqual(failure.exception.result, Result.PREFLIGHT)

    def test_exact_single_output_from_realistic_query_shape(self):
        verify_display_query(GOOD, APPROVED)
        verify_display_query(GOOD.replace(b"59.94*+", b"59.94* "), 59.94)

    def test_global_size_active_size_origin_and_refresh_must_all_match(self):
        for raw in (
            GOOD.replace(b"current 3440 x 1440", b"current 4720 x 1440"),
            GOOD.replace(b"3440x1440+0+0", b"1920x1080+0+0"),
            GOOD.replace(b"3440x1440+0+0", b"3440x1440+10+0"),
            GOOD.replace(b" 3440x1440    59", b" 1920x1080    59"),
            GOOD.replace(b"59.94*+", b"60.00*+"),
            GOOD.replace(b"59.94*+", b"59.93*+"),
        ):
            with self.subTest(raw=raw):
                self.assert_rejected(verify_display_query, raw, APPROVED)

    def test_refuses_missing_ambiguous_malformed_or_two_outputs(self):
        for raw in (
            b"", GOOD[:-1], GOOD.replace(HEAD, b""), GOOD.replace(b"Screen 0:", b"Screen 1:"),
            TWO_OUTPUTS, GOOD.replace(b"59.94*+", b"59.94+"),
            GOOD.replace(b"100.00", b"100.00*"), GOOD.replace(b"60.00+   40.00", b"60.00*+  40.00"),
            GOOD.replace(b" primary 3440x1440+0+0", b""),
            GOOD.replace(b"HDMI-A-0", b"DisplayPort-0"), GOOD + HEAD, GOOD + b"\x00\n",
            GOOD.replace(b"59.94*+", b"59.94+**"),
        ):
            with self.subTest(raw=raw):
                self.assert_rejected(verify_display_query, raw, APPROVED)

    def test_query_arguments_pinned_to_verified_session(self):
        result = SimpleNamespace(returncode=0, stdout=GOOD, stderr=b"")
        with patch("s5_stationary_display.subprocess.run", return_value=result) as invoke:
            require_display(CONNECTION, APPROVED, timeout=1.5)
            invoke.assert_called_once_with(QUERY, stdin=subprocess.DEVNULL, capture_output=True,
                                           env={"LC_ALL": "C", "DISPLAY": ":1.0",
                                                "XAUTHORITY": "/approved/Xauthority"}, timeout=1.5)
        self.assertEqual(QUERY, ("/usr/bin/xrandr", "--query", "--current"))

    def test_records_warning_only_for_the_exact_line(self):
        for stderr, xwayland_warning in ((b"", False), (WARNING, True)):
            result = SimpleNamespace(returncode=0, stdout=GOOD, stderr=stderr)
            with self.subTest(stderr=stderr), patch("s5_stationary_display.subprocess.run", return_value=result):
                self.assertIs(require_display(CONNECTION, APPROVED, timeout=1), xwayland_warning)

    def test_warning_does_not_mask_command_failure_or_other_stderr(self):
        for status, stderr in (
            (1, WARNING),
            (0, WARNING + b"unexpected\n"), (0, b"unexpected\n" + WARNING),
            (0, WARNING * 2), (0, WARNING.replace(b"details.", b"details!")),
            (0, WARNING[:-1]), (0, WARNING + b"\n"), (0, WARNING[:-1] + b"\r\n"),
        ):
            result = SimpleNamespace(returncode=status, stdout=GOOD, stderr=stderr)
            with self.subTest(status=status, stderr=stderr), patch(
                "s5_stationary_display.subprocess.run", return_value=result
            ):
                self.assert_rejected(require_display, CONNECTION, APPROVED, timeout=1)

    def test_warning_does_not_mask_invalid_geometry(self):
        combined_screen = GOOD.replace(b"current 3440 x 1440", b"current 3440 x 2240")
        for stdout in (TWO_OUTPUTS, combined_screen):
            result = SimpleNamespace(returncode=0, stdout=stdout, stderr=WARNING)
            with self.subTest(stdout=stdout), patch("s5_stationary_display.subprocess.run", return_value=result):
                self.assert_rejected(require_display, CONNECTION, APPROVED, timeout=1)

    def test_query_command_failure_never_admits(self):
        for error in (FileNotFoundError(), subprocess.TimeoutExpired(QUERY, 1)):
            with self.subTest(error=error), patch("s5_stationary_display.subprocess.run", side_effect=error):
                self.assert_rejected(require_display, CONNECTION, APPROVED, timeout=1)
        for result in (SimpleNamespace(returncode=1, stdout=GOOD, stderr=b""),
                       SimpleNamespace(returncode=0, stdout=GOOD, stderr=b"ambiguous")):
            with patch("s5_stationary_display.subprocess.run", return_value=result):
                self.assert_rejected(require_display, CONNECTION, APPROVED, timeout=1)


if __name__ == "__main__":
    unittest.main()
