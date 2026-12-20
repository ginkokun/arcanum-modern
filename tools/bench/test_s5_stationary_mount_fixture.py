from contextlib import contextmanager, redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import s5_stationary_mount_fixture as fixture
from s5_stationary import Blocked, Result
from s5_stationary_mountinfo import OverlayUpperMismatch


class Child:
    def wait(self, *, timeout):
        return 0


class FakeTransport:
    def __init__(self, guard, *, read_process, early=False, skip_negative_gate=False,
                 lower_write=False, cleanup_fail=False, unrelated_refusal=False):
        self.guard, self.read = guard, read_process
        self.early, self.skip = early, skip_negative_gate
        self.lower_write, self.cleanup_fail = lower_write, cleanup_fail
        self.unrelated_refusal = unrelated_refusal

    def launch(self, argv, *, log, deadline, verify, install, run):
        if self.early:
            raise Blocked(Result.PREFLIGHT)
        self.read(99, with_mounts=True)
        wrong = f"upperdir={run/'wrong-upper'}" in ",".join(argv)
        if wrong and not self.skip:
            if self.unrelated_refusal:
                raise Blocked(Result.PREFLIGHT)
            raise OverlayUpperMismatch(Result.PREFLIGHT)
        child = self.guard.attach_podman("owned", log)
        (run / "game-upper/authored-canary.txt").write_bytes(fixture.CANARY)
        if self.lower_write:
            (install / "authored-lower.txt").write_bytes(b"changed")
        log.write(b"tmp_entries=7\n")
        return child

    def stop(self):
        if self.cleanup_fail:
            raise Blocked(Result.CLEANUP)


class FixtureTests(unittest.TestCase):
    def setUp(self):
        context = TemporaryDirectory()
        self.addCleanup(context.cleanup)
        self.base = Path(context.name).resolve()
        self.run = self.base / "case"
        self.run.mkdir(mode=0o700)

    def simulate(self, *, wrong, **failure):
        def snapshot(_pid, *, with_mounts):
            self.assertTrue(with_mounts)
            upper = self.run / ("wrong-upper" if wrong else "game-upper")
            return 1, f"20 19 0:43 / /game rw - overlay overlay rw,upperdir={upper}", (1, 2)

        with patch.object(fixture.guard, "attach_podman", return_value=Child()) as attach:
            result = fixture.fixture_case(self.run, wrong=wrong, snapshot=snapshot,
                                          transport_factory=lambda g, **kwargs:
                                              FakeTransport(g, **kwargs, **failure))
            self.assertEqual(attach.call_count, int(not wrong))
        return result

    def test_fixed_shell_command_only(self):
        fixture.fixture_inputs(self.run)
        argv, _ = fixture.fixture_options(self.run, wrong=False)
        self.assertEqual(argv[-3:], ["/bin/sh", "-ec", fixture.PROBE])
        self.assertNotIn(fixture.deck.START, argv)
        self.assertIn("--network=none", argv)
        self.assertIn("--pull=never", argv)
        self.assertNotIn("/tmp/.X11-unix", " ".join(argv))
        for flag in ("-i", "--interactive", "-t", "--tty"):
            self.assertNotIn(flag, argv)
        self.assertNotIn(".s5-stationary-after-92.once", " ".join(argv))

    def test_positive_canary_and_observation(self):
        self.assertEqual(self.simulate(wrong=False), 7)

    def test_negative_requires_observed_mismatch_before_attach(self):
        self.assertIsNone(self.simulate(wrong=True))

    def test_early_failure_does_not_count_as_negative_pass(self):
        with self.assertRaises(Blocked):
            self.simulate(wrong=True, early=True)

    def test_unrelated_preflight_after_wrong_upper_observation_is_not_a_pass(self):
        with patch.object(fixture.guard, "attach_podman") as attach:
            def snapshot(_pid, *, with_mounts):
                self.assertTrue(with_mounts)
                upper = self.run / "wrong-upper"
                return 1, (f"20 19 0:43 / /game rw - overlay overlay rw,upperdir={upper}"), (1, 2)

            with self.assertRaises(Blocked):
                fixture.fixture_case(self.run, wrong=True, snapshot=snapshot,
                                     transport_factory=lambda g, **kwargs: FakeTransport(
                                         g, **kwargs, unrelated_refusal=True))
            attach.assert_not_called()

    def test_refused_fixture_fails_if_gate_attempts_attach(self):
        with self.assertRaises(Blocked):
            self.simulate(wrong=True, skip_negative_gate=True)

    def test_positive_fails_if_lower_changes(self):
        with self.assertRaises(Blocked):
            self.simulate(wrong=False, lower_write=True)

    def test_unverified_container_cleanup_fails(self):
        with self.assertRaises(Blocked) as caught:
            self.simulate(wrong=False, cleanup_fail=True)
        self.assertEqual(caught.exception.result, Result.CLEANUP)

    def test_canonical_owned_external_test_root_accepted(self):
        with (patch.object(fixture, "DECK_TEST_ROOT", self.base),
              patch.object(fixture.guard, "mount_source", return_value="/dev/sdb2"),
              patch.object(fixture.deck, "output", return_value=f"{self.base.parent} ext4")):
            fixture.private_parent(self.base)

    def test_unrelated_same_uid_path_and_symlink_refused_before_mount_query(self):
        candidate = self.run / "alias"
        candidate.symlink_to(self.base, target_is_directory=True)
        for pinned, requested in ((self.base, self.run), (candidate, candidate)):
            with (patch.object(fixture, "DECK_TEST_ROOT", pinned),
                  patch.object(fixture.guard, "mount_source") as mount,
                  self.assertRaises(Blocked)):
                fixture.private_parent(requested)
            mount.assert_not_called()

    def test_wrong_media_or_unmounted_root_refused(self):
        for source, target in (
            ("/dev/mmcblk0p1", f"{self.base.parent} ext4"),
            ("/dev/nvme0n1p2", f"{self.base.parent} ext4"),
            ("/dev/sdb2[/elsewhere]", f"{self.base.parent} ext4"),
            ("/dev/sdb2", f"{self.base.parent} btrfs"),
            ("/dev/sdb2", "/ ext4"),
        ):
            with (self.subTest(source=source, target=target),
                  patch.object(fixture, "DECK_TEST_ROOT", self.base),
                  patch.object(fixture.guard, "mount_source", return_value=source),
                  patch.object(fixture.deck, "output", return_value=target),
                  self.assertRaises(Blocked)):
                fixture.private_parent(self.base)

    def test_cli_rejects_literal_alias_before_checkout_or_scratch_access(self):
        stdout = io.StringIO()
        with (patch.object(fixture, "DECK_TEST_ROOT", self.base),
              patch.object(fixture, "bound_checkout") as checkout,
              patch.object(fixture, "private_parent") as parent,
              redirect_stdout(stdout)):
            args = ["--scratch-parent", str(self.base)+"/.", "--sha", "1"*40,
                    "--reviewed-tree", "2"*40]
            self.assertEqual(fixture.main(args), 1)
        checkout.assert_not_called()
        parent.assert_not_called()
        self.assertFalse(json.loads(stdout.getvalue())["private_fixture_retained"])

    def test_writes_only_private_scratch_under_lock(self):
        running = False

        @contextmanager
        def lock(_deck, _args):
            nonlocal running
            running = True
            try:
                yield None
            finally:
                running = False

        def case(path, *, wrong):
            self.assertTrue(running)
            self.assertEqual(path.parent.parent, self.base)
            return None if wrong else 0

        stdout = io.StringIO()
        with (patch.object(fixture, "DECK_TEST_ROOT", self.base),
              patch.object(fixture, "bound_checkout") as checkout,
              patch.object(fixture, "private_parent"),
              patch.object(fixture, "locked_state", side_effect=lock),
              patch.object(fixture.guard, "check_containers"),
              patch.object(fixture, "fixture_case", side_effect=case),
              redirect_stdout(stdout)):
            args = ["--scratch-parent", str(self.base), "--sha", "1"*40,
                    "--reviewed-tree", "2"*40]
            self.assertEqual(fixture.main(args), 0)
            checkout.assert_called_once_with("1"*40, "2"*40)
        self.assertTrue(json.loads(stdout.getvalue())["cleanup"])
        self.assertEqual(list(self.base.iterdir()), [self.run])


if __name__ == "__main__":
    unittest.main()
