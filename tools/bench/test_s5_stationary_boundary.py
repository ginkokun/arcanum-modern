import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from s5_stationary import Blocked
from s5_stationary_boundary import approved_build, checked_container_options, claim_in_state, changes, prepare_overlay
from s5_stationary_boundary import CONTROL_RECEIPT


class Boundary(unittest.TestCase):
    def test_strict_changes_include_only_paths_and_sizes(self):
        old = ({"a": (1, "h1"), "b": (2, "h2")}, frozenset())
        new = ({"a": (1, "h3"), "c": (8, "h4")}, frozenset({"w"}))
        self.assertEqual(changes(old,new), [("a",1,1),("b",2,None),("c",None,8),("w",None,None)])

    def test_only_exact_merge_tree(self):
        sha, ancestry, tree = "a"*40, "1"*40, "f"*40
        fake = SimpleNamespace(checked_sha=lambda *_: True,
            output=lambda *x: (
                f"{sha} {'b'*40} {'c'*40}" if x[4]=="rev-list" else
                (tree if x[4]=="rev-parse" else "")))
        self.assertEqual(approved_build(fake, Path("mock"), sha, sha, tree, tree, ancestry=ancestry), tree)
        with self.assertRaises(Blocked):
            approved_build(fake, Path("mock"), ancestry, sha, tree, tree, ancestry=ancestry)
        with self.assertRaises(Blocked):
            approved_build(fake, Path("mock"), sha, sha, tree, "d"*40, ancestry=ancestry)

    def test_canonical_state_new_single_marker_not_prior(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve()
            state=base/"state";state.mkdir()
            (state/".s5-route-probe-attempt-1").write_bytes(b"old")
            args=SimpleNamespace(lock=state/"heavy.lock", engine=base/"engine",
                 install=base/"test-install", fixture=base/"fixture", store=base/"store",
                 out=base/"out", protected=[base/"live"], sha="a"*40)
            deck=SimpleNamespace(guard=SimpleNamespace(mount_source=lambda _:"/dev/sda1"))
            fd=os.open(state,os.O_RDONLY|os.O_DIRECTORY)
            try:
                claim_in_state(fd,args,"b"*64,deck)
                with self.assertRaises(Blocked):
                    claim_in_state(fd,args,"c"*64,deck)
            finally:
                os.close(fd)
            self.assertEqual((state/".s5-route-probe-attempt-1").read_bytes(),b"old")
            self.assertEqual((state/CONTROL_RECEIPT).read_text(),"a"*40+" "+"b"*64+"\n")

    def test_only_stationary_native_invocation(self):
        args=SimpleNamespace(install=Path("/fixture/install"),store=Path("/fixture/store"))
        run, snap=Path("/owned/run"),Path("/owned/candidate.zip")
        def opts(*_):
            return ["--network=none","--memory","8g","--cpus","6","--env","ARC_BENCH_SCENARIO=/run/bench-scenario",
                    "--volume","/fixture/install:/game:O", "--volume","/owned/run/modules:/private/modules:rw",
                    "--volume","/owned/candidate.zip:/run/candidate.zip:ro",
                    "--volume","/owned/run/scenario.txt:/run/bench-scenario:ro",
                    "--volume","/fixture/store:/store:ro",
                    "--workdir","/game","image","bash","-euc",deck.START]
        deck=SimpleNamespace(container_options=opts,START="exec /game/arcanum-modern --renaissance-launcher",
                             SCENARIO_PATH="/run/bench-scenario")
        values=checked_container_options(deck,args,run,snap,None,123)
        self.assertIn("ARC_BENCH_ROUTE_CONTROL=1",values)
        self.assertNotIn("ARC_BENCH_ROUTE_PROBE=1",values)
        self.assertEqual(values.count("--network=none"),1)
        self.assertIn("--read-only",values)
        self.assertIn("/fixture/install:/game:O,upperdir=/owned/run/game-upper,workdir=/owned/run/game-work",values)
        self.assertNotIn("/owned/run:/private:rw",values)

    def test_create_only_private_overlay_dirs(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            self.assertEqual(prepare_overlay(root),(root/"game-upper",root/"game-work"))
            self.assertEqual({p.name for p in root.iterdir()},{"game-upper","game-work"})
            with self.assertRaises((Blocked,FileExistsError)):
                prepare_overlay(root)


if __name__ == "__main__":
    unittest.main()
