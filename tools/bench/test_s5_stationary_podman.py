import json
import os
import subprocess
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import deck_guard
from s5_stationary import Blocked, Result
from s5_stationary_podman import PrivateLog, RootlessOwnedTransport, process_snapshot, verify_owned_mounts


class Podman(unittest.TestCase):
    def _declared_doc(self):
        def m(dest, src, rw, opts=None):
            return dict(Destination=dest,Source=src,RW=rw,Options=opts)
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        home = Path(holder.name).resolve()
        ident = "a" * 64
        anchor = home / ident / "userdata"
        source = anchor / "overlay" / "1160549960" / "merge"
        anchor.mkdir(parents=True, exist_ok=True)
        source.mkdir(parents=True)
        mount=m("/game",str(source),True,["upperdir=/owned/game-upper","workdir=/owned/game-work"])
        mount["Type"] = "bind"
        doc=dict(Id=ident,Config={"Labels":{"label":"secret"}},StaticDir=str(anchor),
                 State={"Status":"initialized","Running":False,"Pid":234},
                 HostConfig={"ReadonlyRootfs":True,"Tmpfs":{"/tmp":"rw,noexec,nosuid,nodev,size=16m"}},
                 Mounts=[mount,m("/private/modules","/owned/modules",True),m("/run/candidate.zip","/artifact",False),
                         m("/run/bench-scenario","/owned/scenario.txt",False),m("/store","/read/store",False),
                         m("/tmp/X","/tmp/X",False),m("/run/host-xauth","/local/xauth",False)])
        args=SimpleNamespace(install=Path("/test"),store=Path("/read/store"))
        kw=dict(ident=ident,token="secret",label="label",args=args,run=Path("/owned"),
                snapshot=Path("/artifact"),scenario_path="/run/bench-scenario",
                socket=Path("/tmp/X"),xauth=Path("/local/xauth"))
        return doc, kw, mount, m

    def test_require_actual_named_mounts_and_no_broad_writable_bind(self):
        doc, kw, mount, m = self._declared_doc()
        verify_owned_mounts(doc,**kw)
        import copy
        for bad in ({}, {"/tmp":"rw,noexec,nosuid,nodev,size=32m"},
                    {"/tmp":"rw,noexec,nosuid,nodev,size=16m","/other":"rw"},
                    {"/tmp":"rw,exec,nosuid,nodev,size=16m"}):
            with self.subTest(bad=bad), self.assertRaises(Blocked):
                d = copy.deepcopy(doc)
                d["HostConfig"]["Tmpfs"] = bad
                verify_owned_mounts(d,**kw)
        alt = copy.deepcopy(doc)
        alt["Mounts"].append(dict(Destination="/tmp",Type="tmpfs",
                                  Options=["rw","noexec","nosuid","nodev","size=16m"]))
        verify_owned_mounts(alt,**kw)
        alt["Mounts"][-1]["Options"].remove("noexec")
        with self.assertRaises(Blocked):
            verify_owned_mounts(alt,**kw)
        # Inspect is only the declaration; actual upper/work proof is mandatory
        # through the live table inside the transport.
        mount["Options"]=["O"]
        verify_owned_mounts(doc,**kw)
        doc["Mounts"].append(m("/private","/owned",True))
        with self.assertRaises(Blocked):
            verify_owned_mounts(doc,**kw)

    def test_host_tmpfs_one_exact_destination_and_observed_defaults(self):
        doc, kw, _, _ = self._declared_doc()
        required = ["rw", "noexec", "nosuid", "nodev", "size=16m"]
        for extras in ([], ["rprivate"], ["tmpcopyup"], ["rprivate", "tmpcopyup"]):
            with self.subTest(extras=extras):
                doc["HostConfig"]["Tmpfs"] = {"/tmp": ",".join(required + extras)}
                verify_owned_mounts(doc, **kw)

        for flag in ("rshared", "shared", "rslave", "slave", "private", "unbindable", "runbindable",
                     "exec", "suid", "dev", "size=32m", "size=16m", "rw", "noexec", "unlisted"):
            with self.subTest(flag=flag), self.assertRaises(Blocked):
                doc["HostConfig"]["Tmpfs"] = {"/tmp": ",".join(required + [flag])}
                verify_owned_mounts(doc, **kw)
        for missing in required:
            with self.subTest(missing=missing), self.assertRaises(Blocked):
                doc["HostConfig"]["Tmpfs"] = {"/tmp": ",".join(opt for opt in required if opt != missing)}
                verify_owned_mounts(doc, **kw)
        for bad in (required[:-1] + ["size=32m"], required + ["rprivate", "rprivate"],
                    required + ["tmpcopyup", "tmpcopyup"]):
            with self.subTest(bad=bad), self.assertRaises(Blocked):
                doc["HostConfig"]["Tmpfs"] = {"/tmp": ",".join(bad)}
                verify_owned_mounts(doc, **kw)

    def test_supplemental_tmpfs_must_be_exact_and_cannot_replace_host_declaration(self):
        doc, kw, _, _ = self._declared_doc()
        required = ["rw", "noexec", "nosuid", "nodev", "size=16m"]
        entry = dict(Destination="/tmp", Type="tmpfs", Options=required)
        doc["Mounts"].append(entry)
        doc["HostConfig"]["Tmpfs"] = {"/tmp": ",".join(required + ["rprivate", "tmpcopyup"])}
        verify_owned_mounts(doc, **kw)
        for extra in ("rprivate", "tmpcopyup", "runbindable", "noexec", "size=16m"):
            with self.subTest(extra=extra), self.assertRaises(Blocked):
                entry["Options"] = required + [extra]
                verify_owned_mounts(doc, **kw)
        entry["Options"] = required
        entry["Type"] = "bind"
        with self.assertRaises(Blocked):
            verify_owned_mounts(doc, **kw)
        entry["Type"] = "tmpfs"
        doc["Mounts"].append(dict(entry))
        with self.assertRaises(Blocked):
            verify_owned_mounts(doc, **kw)
        doc["Mounts"].pop()
        for bad in (None, {}, {"/elsewhere": ",".join(required)}):
            with self.subTest(host=bad), self.assertRaises(Blocked):
                doc["HostConfig"]["Tmpfs"] = bad
                verify_owned_mounts(doc, **kw)
        del doc["HostConfig"]["Tmpfs"]
        with self.assertRaises(Blocked):
            verify_owned_mounts(doc, **kw)

    def test_game_source_is_bound_to_matching_initialized_container(self):
        doc, kw, mount, _ = self._declared_doc()
        source, anchor = mount["Source"], doc["StaticDir"]
        verify_owned_mounts(doc, **kw)
        bad_sources = [
            "/test", source.replace("a" * 64, "b" * 64), source + "/",
            source.replace("/merge", "//merge"), source.replace("/merge", "/./merge"),
            source.replace("/merge", "/../merge"), source + "-other",
            source.replace("1160549960", "notdecimal"), source.replace("1160549960", "١٢"),
            source.replace("1160549960", "12345678901"),
        ]
        for bad in bad_sources:
            with self.subTest(bad=bad), self.assertRaises(Blocked):
                mount["Source"] = bad
                verify_owned_mounts(doc, **kw)
        mount["Source"] = source
        for stamp in ("b" * 64, "A" * 64):
            with self.subTest(stamp=stamp), self.assertRaises(Blocked):
                doc["StaticDir"] = anchor.replace("a" * 64, stamp)
                verify_owned_mounts(doc, **kw)
        doc["StaticDir"] = anchor
        for raw in (0, True, None, "234"):
            with self.subTest(pid=raw), self.assertRaises(Blocked):
                doc["State"]["Pid"] = raw
                verify_owned_mounts(doc, **kw)
        doc["State"]["Pid"] = 234
        doc["State"]["Status"] = "running"
        with self.assertRaises(Blocked):
            verify_owned_mounts(doc, **kw)
        doc["State"]["Status"] = "initialized"
        mount["RW"] = False
        with self.assertRaises(Blocked):
            verify_owned_mounts(doc, **kw)

    def test_game_source_rejects_missing_static_dir_and_short_matching_id(self):
        doc, kw, mount, _ = self._declared_doc()
        anchor = doc.pop("StaticDir")
        with self.assertRaises(Blocked):
            verify_owned_mounts(doc, **kw)

        ident = kw["ident"]
        short = ident[:12]
        # All three shapes agree and directories exist; a short ID is still
        # rejected rather than being accepted as an owned path component.
        static_dir = Path(anchor)
        static_dir.parent.rename(static_dir.parent.with_name(short))
        doc["StaticDir"] = anchor.replace(ident, short)
        mount["Source"] = mount["Source"].replace(ident, short)
        doc["Id"] = kw["ident"] = short
        with self.assertRaises(Blocked):
            verify_owned_mounts(doc, **kw)

    def test_game_source_rejects_symlink_components_even_if_spelling_matches(self):
        doc, kw, mount, _ = self._declared_doc()
        source = Path(mount["Source"])
        redirected = source.with_name("redirected")
        source.rename(redirected)
        source.symlink_to(redirected, target_is_directory=True)
        with self.assertRaises(Blocked):
            verify_owned_mounts(doc, **kw)
        source.unlink()
        redirected.rename(source)
        base = Path(doc["StaticDir"]).parent
        moved = base.with_name("moved")
        base.rename(moved)
        base.symlink_to(moved, target_is_directory=True)
        with self.assertRaises(Blocked):
            verify_owned_mounts(doc, **kw)

    def _transport(self, reports=None, readings=None, *, init_status=0, owned_changes=None):
        seen = []
        ident = "a" * 64
        owner = "own"
        child = SimpleNamespace(poll=lambda: None)

        class Owned:
            attempted = False
            id = ident
            token = owner

            def create(self, argv, deadline):
                self.attempted = True
                seen.append("create")
                return self.id

            def cleanup(self):
                seen.append("cleanup")

        def doc(pid=234, active=False, token=owner):
            return json.dumps([{"Id": ident, "Config": {"Labels": {"label": token}},
                                "State": {"Status": "running" if active else "initialized",
                                          "Running": active, "Pid": pid}}])

        def run(action, *args, timeout):
            self.assertEqual(args[-1], ident)
            self.assertLessEqual(timeout, 5)
            seen.append(action)
            if action == "init":
                return SimpleNamespace(returncode=init_status, stdout="")
            return SimpleNamespace(returncode=0, stdout=next(report_rows))

        def proc(pid, *, with_mounts):
            self.assertEqual(pid, 234)
            seen.append("table" if with_mounts else "stat")
            row = next(process_rows)
            if isinstance(row, Exception):
                raise row
            return row

        def attach(container, log):
            self.assertEqual(container, ident)
            seen.append("attach")
            return child

        def verify(declared, container, token):
            self.assertEqual((declared["Id"], container, token), (ident, ident, owner))
            seen.append("declared")

        default_reports = [doc(), doc(), doc(active=True)]
        default_readings = [(50, "mountinfo", (4, 12))] * 2 + [(50, None, None)] * 2
        owned_rows = iter([(4, 12)] * 2 if owned_changes is None else owned_changes)
        report_rows = iter(default_reports if reports is None else reports(doc))
        process_rows = iter(default_readings if readings is None else readings)
        guard = SimpleNamespace(OwnedContainer=Owned, LABEL="label",
                                run_podman=run, attach_podman=attach)
        t = RootlessOwnedTransport(guard, clock=lambda: 1, sleep=lambda _: None, read_process=proc,
                                   read_owned_modules=lambda _: next(owned_rows))
        kw = dict(log=None, deadline=9, verify=verify, install=Path("/test"), run=Path("/owned"))
        return t, kw, child, seen

    def test_init_verify_then_attach_same_process(self):
        t, kw, child, seen = self._transport()
        with patch("s5_stationary_podman.verify_mountinfo") as kernel:
            self.assertIs(t.launch([], **kw), child)
        self.assertEqual(kernel.call_count, 2)
        self.assertEqual(kernel.call_args.args, ("mountinfo",))
        self.assertEqual(kernel.call_args.kwargs["run"], Path("/owned"))
        self.assertEqual(kernel.call_args.kwargs["install"], Path("/test"))
        self.assertEqual(seen, ["create", "init", "inspect", "declared", "table", "inspect",
                                "declared", "table", "stat", "attach", "inspect", "stat"])

    def test_initialized_pid_or_mount_changed_after_external_reservation_never_attaches(self):
        for kind, build in {
            "pid": dict(reports=lambda row: [row(), row(pid=235)]),
            "start": dict(readings=[(50, "mountinfo", (4, 12)), (51, "mountinfo", (4, 12))]),
            "mount": dict(readings=[(50, "mountinfo", (4, 12)), (50, "changed", (4, 12))]),
        }.items():
            with self.subTest(kind=kind), patch("s5_stationary_podman.verify_mountinfo"):
                t, kw, _, seen = self._transport(**build)
                log = kw.pop("log")
                t.prepare([], **kw)
                seen.append("reservation")
                with self.assertRaises(Blocked):
                    t.attach_prepared(log=log, deadline=kw["deadline"])
                self.assertNotIn("attach", seen)
                self.assertLess(seen.index("reservation"), seen.index("cleanup"))

    def test_wait_for_owned_attach_to_start(self):
        t, kw, child, seen = self._transport(
            reports=lambda row: [row(), row(), row(), row(active=True)],
            readings=[(50, "mountinfo", (4, 12))]*2 + [(50, None, None)]*3)
        with patch("s5_stationary_podman.verify_mountinfo"):
            self.assertIs(t.launch([], **kw), child)
        self.assertEqual(seen[-5:], ["attach", "inspect", "stat", "inspect", "stat"])

    def test_does_not_attach_after_inspection_failure(self):
        t, kw, _, seen = self._transport(reports=lambda row: [row(token="not ours")])
        with self.assertRaises(Blocked):
            t.launch([], **kw)
        self.assertEqual(seen, ["create", "init", "inspect", "cleanup"])

    def test_prestart_failures_never_attach(self):
        cases = {
            "init_unavailable": dict(init_status=125),
            "no_pid": dict(reports=lambda row: [row(pid=0)]),
            "already_running": dict(reports=lambda row: [row(active=True)]),
            "gone_before_mount_read": dict(readings=[FileNotFoundError()]),
            "unreadable_mountinfo": dict(readings=[PermissionError()]),
            "pid_changed_after_mount_check": dict(reports=lambda row: [row(), row(pid=235)]),
            "start_time_changed_before_attach": dict(readings=[(50, "mountinfo", (4, 12)), (51, None, None)]),
            "effective_modules_mismatch": dict(readings=[(50, "mountinfo", (4, 99))]),
            "owned_modules_replaced_before_attach": dict(owned_changes=[(4, 12), (4, 99)]),
        }
        for kind, build in cases.items():
            with self.subTest(kind=kind), patch("s5_stationary_podman.verify_mountinfo"):
                t, kw, _, seen = self._transport(**build)
                with self.assertRaises((Blocked, OSError)):
                    t.launch([], **kw)
                self.assertNotIn("attach", seen)
                self.assertEqual(seen[-1], "cleanup")

    def test_mount_proof_failure_never_attaches(self):
        t, kw, _, seen = self._transport()
        with patch("s5_stationary_podman.verify_mountinfo", side_effect=Blocked(1)):
            with self.assertRaises(Blocked):
                t.launch([], **kw)
        self.assertNotIn("attach", seen)
        self.assertEqual(seen[-1], "cleanup")

    def test_stop_if_running_process_identity_changes(self):
        cases = {
            "pid_changed": dict(reports=lambda row: [row(), row(), row(pid=235, active=True)]),
            "pid_reused": dict(readings=[(50, "mountinfo", (4, 12))]*2 + [(50, None, None), (51, None, None)]),
            "owned_id_no_longer_valid": dict(reports=lambda row: [row(), row(), row(active=True, token="else")]),
        }
        for kind, build in cases.items():
            with self.subTest(kind=kind), patch("s5_stationary_podman.verify_mountinfo"):
                t, kw, _, seen = self._transport(**build)
                with self.assertRaises(Blocked):
                    t.launch([], **kw)
                self.assertIn("attach", seen)
                self.assertEqual(seen[-1], "cleanup")

    def test_proc_snapshot_is_bound_to_pid_directory(self):
        with tempfile.TemporaryDirectory() as d:
            proc = Path(d)
            fields = ["S", *(["1"] * 18), "12400", "0"]
            original = "234 (proc ) comp) " + " ".join(fields) + "\n"
            stat_path = proc / "stat"
            stat_path.write_text(original)
            (proc / "mountinfo").write_text("authored rows\n")
            modules = proc / "root" / "private" / "modules"
            modules.mkdir(parents=True)
            st = modules.stat()
            real_open = os.open

            def redirect(path, flags, **kw):
                if path == "/proc/234":
                    path = d
                return real_open(path, flags, **kw)

            with patch("s5_stationary_podman.os.open", side_effect=redirect):
                self.assertEqual(process_snapshot(234, with_mounts=True),
                                 (12400, "authored rows\n", (st.st_dev, st.st_ino)))
                modules.rmdir()
                modules.symlink_to(proc)
                with self.assertRaises(Blocked):
                    process_snapshot(234, with_mounts=True)
                modules.unlink()
                modules.mkdir()

            def changed(path, flags, **kw):
                if path == "mountinfo":
                    stat_path.write_text(original.replace("12400", "12401"))
                return redirect(path, flags, **kw)

            with patch("s5_stationary_podman.os.open", side_effect=changed):
                with self.assertRaises(Blocked):
                    process_snapshot(234, with_mounts=True)

    def _partial_create(self, mismatch):
        t = RootlessOwnedTransport(deck_guard)
        ident = "a" * 64
        token = t.owned.token
        first = subprocess.TimeoutExpired("authored create", 1)
        seen = []

        def run(*argv, **_kw):
            seen.append(argv)
            if argv[0] == "create":
                raise first
            if argv[0] == "ps":
                self.assertEqual(argv[-1], f"label={deck_guard.LABEL}={token}")
                output = ident + "\n"
            elif argv[:2] == ("container", "exists"):
                self.assertEqual(argv[-1], ident)
                return SimpleNamespace(returncode=int(any(a[0] == "rm" for a in seen)), stdout="")
            elif argv[0] == "inspect":
                self.assertEqual(argv[-1], ident)
                output = f"{ident} {'foreign' if mismatch else token}\n"
            else:
                self.assertIn(argv[0], ("stop", "rm"))
                self.assertEqual(argv[-1], ident)
                output = ""
            return SimpleNamespace(returncode=0, stdout=output)

        with patch("deck_guard.require_rootless"), patch("deck_guard.run_podman", side_effect=run):
            with self.assertRaises(subprocess.TimeoutExpired) as caught:
                t.launch([], log=None, deadline=float("inf"), verify=None, install=None, run=None)
            self.assertIs(caught.exception, first)
            after_first = list(seen)
            if mismatch:
                self.assertTrue(t.cleanup_failed)
                with self.assertRaises(Blocked) as cleanup:
                    t.stop()
                self.assertIs(cleanup.exception.result, Result.CLEANUP)
            else:
                self.assertFalse(t.cleanup_failed)
                t.stop()
            self.assertEqual(after_first, seen)  # No second cleanup attempt.
        return [argv[0] for argv in seen]

    def test_stopped_transport_cannot_be_reused(self):
        t, kw, _, seen = self._transport()
        t.stop()
        with self.assertRaises(Blocked):
            t.launch([], **kw)
        self.assertEqual(seen, ["cleanup"])

    def test_partial_create_recovers_only_exact_verified_label(self):
        self.assertEqual(self._partial_create(False),
                         ["create", "ps", "container", "inspect", "stop", "rm", "container"])

    def test_partial_create_label_mismatch_preserves_first_failure(self):
        self.assertEqual(self._partial_create(True), ["create", "ps", "container", "inspect"])

    def test_private_stream_bounded_and_no_link(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"own"; p.write_bytes(b"abcd"); p.chmod(0o600)
            f=PrivateLog(p,3)
            try:
                with self.assertRaises(Blocked):
                    list(f.trailing())
            finally:
                f.close()
            link=Path(d)/"symlink"; link.symlink_to(p)
            with self.assertRaises(OSError):
                PrivateLog(link,4)
            f=PrivateLog(p,4)
            try:
                self.assertEqual(list(f.until_exit(SimpleNamespace(poll=lambda:0), float("inf"))),[b"abcd"])
            finally:
                f.close()


if __name__=="__main__":
    unittest.main()
