import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from s5_stationary import Blocked
from s5_stationary_podman import PrivateLog, RootlessOwnedTransport, verify_owned_mounts


class Podman(unittest.TestCase):
    def test_require_actual_named_mounts_and_no_broad_writable_bind(self):
        def m(dest, src, rw, opts=None):
            return dict(Destination=dest,Source=src,RW=rw,Options=opts)
        mount=m("/game","/test",True,["upperdir=/owned/game-upper","workdir=/owned/game-work"])
        doc=dict(Id="a"*64,Config={"Labels":{"label":"secret"}},HostConfig={"ReadonlyRootfs":True,"Tmpfs":{"/tmp":"rw,noexec,nosuid,nodev,size=16m"}},
                 Mounts=[mount,m("/private/modules","/owned/modules",True),m("/run/candidate.zip","/artifact",False),
                         m("/run/bench-scenario","/owned/scenario.txt",False),m("/store","/read/store",False),
                         m("/tmp/X","/tmp/X",False),m("/run/host-xauth","/local/xauth",False)])
        args=SimpleNamespace(install=Path("/test"),store=Path("/read/store"))
        kw=dict(ident="a"*64,token="secret",label="label",args=args,run=Path("/owned"),
                snapshot=Path("/artifact"),scenario_path="/run/bench-scenario",
                socket=Path("/tmp/X"),xauth=Path("/local/xauth"))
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
        del alt["HostConfig"]["Tmpfs"]
        verify_owned_mounts(alt,**kw)
        alt["Mounts"][-1]["Options"].remove("noexec")
        with self.assertRaises(Blocked):
            verify_owned_mounts(alt,**kw)
        mount["Options"]=["O"]
        with self.assertRaises(Blocked):
            verify_owned_mounts(doc,**kw)
        mount["Options"]=["upperdir=/owned/game-upper","workdir=/owned/game-work"]
        doc["Mounts"].append(m("/private","/owned",True))
        with self.assertRaises(Blocked):
            verify_owned_mounts(doc,**kw)

    def test_does_not_attach_after_inspection_failure(self):
        seen=[]
        ident="a"*64
        class Owned:
            attempted=False
            id=ident
            token="own"
            def create(self,argv,deadline):
                self.attempted=True
                seen.append("create")
                return self.id
            def cleanup(self):
                seen.append("cleanup")
        guard=SimpleNamespace(OwnedContainer=Owned,run_podman=lambda *_a,**_k:
                              SimpleNamespace(returncode=0,stdout='[{}]'),
                              attach_podman=lambda *_:seen.append("attach"))
        t=RootlessOwnedTransport(guard,clock=lambda:1)
        def blocked(*_):
            raise Blocked(1)
        with self.assertRaises(Blocked):
            t.launch([],log=None,deadline=9,verify=blocked)
        t.stop()
        self.assertEqual(seen,["create","cleanup"])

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
