from contextlib import contextmanager, redirect_stdout
import errno
import io
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import s5_stationary_mount_fixture as fixture
from s5_stationary import Blocked, Result
from s5_stationary_mountinfo import OverlayUpperMismatch


class FlushBuffer(io.StringIO):
    def __init__(self):
        super().__init__()
        self.flush_count = 0

    def flush(self):
        self.flush_count += 1
        super().flush()

    def records(self):
        return [json.loads(row) for row in self.getvalue().splitlines()]


class Child:
    def wait(self, *, timeout):
        return 0


class FakeTransport:
    def __init__(self, guard, *, read_process, early=False, skip_negative_gate=False,
                 lower_write=False, cleanup_fail=False, unrelated_refusal=False,
                 replace_case=False):
        self.guard, self.read = guard, read_process
        self.early, self.skip = early, skip_negative_gate
        self.lower_write, self.cleanup_fail = lower_write, cleanup_fail
        self.unrelated_refusal = unrelated_refusal
        self.replace_case = replace_case
        self.owned = fixture.SimpleNamespace(id="1"*64, token="2"*32)

    def launch(self, argv, *, log, deadline, verify, install, run):
        if self.early:
            raise Blocked(Result.PREFLIGHT)
        self.run = run
        verify({}, self.owned.id, self.owned.token)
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
        if self.replace_case:
            self.run.rename(self.run.with_name("displaced-original"))
            self.run.mkdir(mode=0o700)


class FixtureTests(unittest.TestCase):
    def setUp(self):
        context = TemporaryDirectory()
        self.addCleanup(context.cleanup)
        self.base = Path(context.name).resolve()
        self.generation = self.base / "S5-mount-fixture-unit"
        self.generation.mkdir(mode=0o700)
        self.run = self.generation / "positive"
        self.run.mkdir(mode=0o700)

    def staged(self, state=None):
        state = fixture.FixtureState() if state is None else state
        state.generation_identity, state.case_identity = fixture.capture_fixture_identity(
            self.base, self.generation, self.run)
        return state

    def simulate(self, *, wrong, state=None, **failure):
        def snapshot(_pid, *, with_mounts):
            self.assertTrue(with_mounts)
            upper = self.run / ("wrong-upper" if wrong else "game-upper")
            return 1, f"20 19 0:43 / /game rw - overlay overlay rw,upperdir={upper}", (1, 2)

        with (patch.object(fixture, "DECK_TEST_ROOT", self.base),
              patch.object(fixture, "verify_owned_mounts"),
              patch.object(fixture.guard, "attach_podman", return_value=Child()) as attach):
            result = fixture.fixture_case(self.run, wrong=wrong, snapshot=snapshot,
                                          state=self.staged(state),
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
        with (patch.object(fixture, "DECK_TEST_ROOT", self.base),
              patch.object(fixture, "verify_owned_mounts"),
              patch.object(fixture.guard, "attach_podman") as attach):
            def snapshot(_pid, *, with_mounts):
                self.assertTrue(with_mounts)
                upper = self.run / "wrong-upper"
                return 1, (f"20 19 0:43 / /game rw - overlay overlay rw,upperdir={upper}"), (1, 2)

            with self.assertRaises(Blocked):
                fixture.fixture_case(self.run, wrong=True, snapshot=snapshot, state=self.staged(),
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
        state = fixture.FixtureState()
        with self.assertRaises(Blocked) as caught:
            self.simulate(wrong=False, state=state, cleanup_fail=True)
        self.assertEqual(caught.exception.result, Result.CLEANUP)
        self.assertEqual((state.status, state.tmp_entries, state.stop_error), ("pass", 7, errno.EIO))
        self.assertIsNone(state.removal)

    def test_case_replaced_during_container_stop_never_yields_removal_receipt(self):
        state = fixture.FixtureState()
        with self.assertRaises(fixture.CleanupFailure) as caught:
            self.simulate(wrong=False, state=state, replace_case=True)
        self.assertEqual(caught.exception.errno, errno.ESTALE)
        self.assertEqual((state.status, state.tmp_entries, state.stop_error), ("pass", 7, errno.ESTALE))
        self.assertIsNone(state.removal)
        self.assertEqual(list(self.run.iterdir()), [])
        self.assertTrue((self.generation / "displaced-original/lower/authored-lower.txt").is_file())

    def test_wrong_staged_identity_refused_before_any_fixture_files_or_attach(self):
        state = self.staged()
        dev, ino = state.case_identity
        state.case_identity = dev, ino + 1
        with (patch.object(fixture, "DECK_TEST_ROOT", self.base),
              patch.object(fixture, "fixture_inputs") as write_inputs,
              patch.object(fixture.guard, "attach_podman") as attach,
              self.assertRaises(fixture.CleanupFailure) as caught):
            fixture.fixture_case(self.run, wrong=False, state=state)
        self.assertEqual(caught.exception.errno, errno.ESTALE)
        write_inputs.assert_not_called()
        attach.assert_not_called()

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
        records = [json.loads(row) for row in stdout.getvalue().splitlines()]
        self.assertEqual([r["record"] for r in records], ["scenarios", "cleanup"])
        self.assertFalse(records[1]["private_fixture_retained"])

    def run_main(self, *, failure=None, stop_failure=False, absence_failures=None):
        running = False

        @contextmanager
        def lock(_deck, _args):
            nonlocal running
            running = True
            try:
                yield None
            finally:
                running = False

        def case(path, *, wrong, state):
            self.assertTrue(running)
            self.assertEqual(path.parent.parent, self.base)
            state.status = "pass"
            state.tmp_entries = None if wrong else 7
            if stop_failure and not wrong:
                state.stop_error = errno.EIO
                raise Blocked(Result.CLEANUP)
            state.removal = fixture.RemovalReceipt("1"*64, "2"*32, True, True,
                                                  state.generation_identity, state.case_identity)
            return state.tmp_entries

        stdout = FlushBuffer()

        def cleanup(parent, child, *, removal):
            self.assertTrue(running)
            self.assertEqual(child.parent, parent)
            self.assertTrue(removal.ownership_verified and removal.absent_after_removal)
            self.assertEqual((removal.generation_identity, removal.case_identity),
                             fixture.capture_fixture_identity(self.base, parent, child))
            self.assertEqual(stdout.flush_count, 1)
            outcomes, = stdout.records()
            self.assertEqual((outcomes["positive"], outcomes["negative"],
                              outcomes["tmp_direct_entries"]), ("pass", "pass", 7))
            if failure is not None:
                raise failure
            shutil.rmtree(child)
            return 0

        with (patch.object(fixture, "DECK_TEST_ROOT", self.base),
              patch.object(fixture, "bound_checkout") as checkout,
              patch.object(fixture, "private_parent"),
              patch.object(fixture, "locked_state", side_effect=lock),
              patch.object(fixture.guard, "check_containers"),
              patch.object(fixture, "fixture_case", side_effect=case),
              patch.object(fixture, "recheck_container_absence", side_effect=absence_failures),
              patch.object(fixture, "cleanup_owned_fixture", side_effect=cleanup) as cleanup_call,
              redirect_stdout(stdout)):
            args = ["--scratch-parent", str(self.base), "--sha", "1"*40,
                    "--reviewed-tree", "2"*40]
            result = fixture.main(args)
            checkout.assert_called_once_with("1"*40, "2"*40)
        self.assertEqual(stdout.flush_count, 2)
        return result, stdout.records(), cleanup_call.call_count

    def test_writes_only_private_scratch_under_lock(self):
        code, (first, second), calls = self.run_main()
        self.assertEqual((code, first["record"], second["record"], second["status"], calls),
                         (0, "scenarios", "cleanup", "done", 2))
        self.assertEqual(second["work_entries"], {"positive": 0, "negative": 0})
        self.assertEqual(list(self.base.iterdir()), [self.generation])

    def test_failed_chmod_preserves_flushed_scenarios_and_refuses_overall_pass(self):
        failed = fixture.CleanupFailure(errno.EACCES, "game-work/work")
        code, (first, second), calls = self.run_main(failure=failed)
        self.assertEqual((first["positive"], first["negative"], first["tmp_direct_entries"]),
                         ("pass", "pass", 7))
        self.assertEqual((code, calls, second["status"], second["errno"], second["relative_path"]),
                         (1, 1, "failed", errno.EACCES, "positive/game-work/work"))
        self.assertTrue(second["private_fixture_retained"])

    def test_other_cleanup_failure_preserves_flushed_scenarios(self):
        code, (first, second), calls = self.run_main(failure=OSError(errno.EBUSY, "untrusted path"))
        self.assertEqual((first["positive"], first["negative"], first["tmp_direct_entries"]),
                         ("pass", "pass", 7))
        self.assertEqual((code, calls, second["status"], second["errno"], second["relative_path"]),
                         (1, 1, "failed", errno.EBUSY, "positive"))
        self.assertNotIn("untrusted path", json.dumps(second))

    def test_replaced_case_cleanup_refusal_preserves_first_record(self):
        failed = fixture.CleanupFailure(errno.ESTALE, ".")
        code, (first, second), calls = self.run_main(failure=failed)
        self.assertEqual((first["positive"], first["negative"], first["tmp_direct_entries"]),
                         ("pass", "pass", 7))
        self.assertEqual((code, calls, second["status"], second["errno"], second["relative_path"]),
                         (1, 1, "failed", errno.ESTALE, "positive"))
        self.assertTrue(second["private_fixture_retained"])

    def test_unknown_second_container_absence_preserves_record_without_any_cleanup(self):
        failed = fixture.CleanupFailure(errno.EIO, ".")
        code, (first, second), calls = self.run_main(absence_failures=[None, failed])
        self.assertEqual((first["positive"], first["negative"], first["tmp_direct_entries"]),
                         ("pass", "pass", 7))
        self.assertEqual((code, calls, second["status"], second["errno"], second["relative_path"]),
                         (1, 0, "failed", errno.EIO, "negative"))

    def test_live_absence_recheck_refuses_existing_or_unknown_container_or_token(self):
        receipt = fixture.RemovalReceipt("1"*64, "2"*32, True, True, (3, 4), (3, 5))
        for codes, expected in (
            ([(0, "")], errno.EBUSY), ([(125, "")], errno.EIO),
            ([(1, ""), (0, "3"*64)], errno.EBUSY), ([(1, ""), (1, "")], errno.EIO),
        ):
            with (self.subTest(codes=codes),
                  patch.object(fixture.guard, "run_podman", side_effect=[
                      SimpleNamespace(returncode=code, stdout=out) for code, out in codes
                  ]) as command,
                  self.assertRaises(fixture.CleanupFailure) as caught):
                fixture.recheck_container_absence(receipt)
            self.assertEqual(caught.exception.errno, expected)
            self.assertEqual(command.call_args_list[0].args, ("container", "exists", "1"*64))
            if len(codes) == 2:
                self.assertEqual(command.call_args_list[1].args,
                                 ("ps", "--all", "--no-trunc", "--quiet", "--filter",
                                  f"label={fixture.guard.LABEL}={'2'*32}"))

    def test_live_absence_recheck_accepts_both_exact_empty_queries(self):
        receipt = fixture.RemovalReceipt("1"*64, "2"*32, True, True, (3, 4), (3, 5))
        with patch.object(fixture.guard, "run_podman", side_effect=[
            SimpleNamespace(returncode=1, stdout=""), SimpleNamespace(returncode=0, stdout="\n"),
        ]) as command:
            fixture.recheck_container_absence(receipt)
        self.assertEqual(command.call_count, 2)

    def test_failed_container_cleanup_is_separate_and_never_touches_backing(self):
        code, (first, second), calls = self.run_main(stop_failure=True)
        self.assertEqual((first["positive"], first["negative"], first["tmp_direct_entries"]),
                         ("pass", "not_run", 7))
        self.assertEqual((code, calls, second["status"], second["errno"], second["relative_path"]),
                         (1, 0, "failed", errno.EIO, "positive"))


if __name__ == "__main__":
    unittest.main()
