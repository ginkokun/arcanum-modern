#!/usr/bin/env python3
"""The private trial copy: which source it trusts, and that the real game is only read."""
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest

TOOL = Path(__file__).resolve().parents[1] / "tools/hd-trial.py"

GAME = {"darwin": "Arcanum Modern.app/Contents/MacOS/Arcanum Community Edition"}.get(sys.platform, "arcanum-modern")


def trust(base, **changes):
    return json.dumps({"format": 1, "revision": 0, "keys": ["0" * 64], "addresses": [base + "/catalogue"],
                       "texture_addresses": [base + "/textures"], "origins": [base], **changes})


class Trial(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="hd-trial-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.lab = self.root / "lab.json"
        self.lab.write_text(trust(f"http://127.0.0.1:{self.port}"))
        self.helper = self.root / "helper"
        self.helper.write_bytes(b"code" + self.lab.read_bytes() + b"code")
        self.game = self.root / "game"
        self.left_out = ["hd-media/catalogue", "hd-store/active", "hd-movies/800/a.bik", "hd-portraits/a.png",
                         "hd-slides/a.png", "hd-worldmap/a.png", "Save-Directory.txt"]
        for name in ["ArcanumModern/hd/hd-media-helper", "Modern-UI/settings.ini", "modules/hd-media/keep",
                     *("Modern-UI/" + n for n in self.left_out)]:
            (self.game / name).parent.mkdir(parents=True, exist_ok=True)
            (self.game / name).write_text("mine")
        self.saves = self.root / "saves"
        (self.saves / "deep").mkdir(parents=True)
        (self.saves / "one").write_text("save")
        (self.game / "saves").symlink_to(self.saves)
        self.copy = self.root / "copy"

    def tool(self, *args, env=None):
        return subprocess.run([sys.executable, "-B", TOOL, *map(str, args)], capture_output=True, text=True,
                              env=dict(os.environ, **(env or {})), timeout=60)

    def prepare(self, source="lab", file=None, copy=None, game=None):
        return self.tool("prepare", "--from", source, "--trust", file or self.lab, "--helper", self.helper,
                         "--game", game or self.game, "--copy", copy or self.copy)

    def refused(self, result, text):
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(text, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def everything(self, folder):
        return {str(p.relative_to(folder)): p.read_bytes() if p.is_file() else None for p in folder.rglob("*")}

    def test_copy(self):
        before = self.everything(self.game), self.everything(self.saves)
        result = self.prepare()
        self.assertEqual(result.returncode, 0, result.stderr)
        helper = self.copy / "ArcanumModern/hd/hd-media-helper"
        self.assertEqual(helper.read_bytes(), self.helper.read_bytes())
        self.assertTrue(os.access(helper, os.X_OK))
        self.assertEqual((self.copy / "Modern-UI/settings.ini").read_text(), "mine")
        self.assertTrue((self.copy / "modules/hd-media/keep").is_file())
        for name in self.left_out:
            self.assertFalse((self.copy / "Modern-UI" / name.split("/")[0]).exists(), name)
        self.assertFalse((self.copy / "saves").is_symlink())
        (self.copy / "saves/one").write_text("changed")
        self.assertEqual((self.everything(self.game), self.everything(self.saves)), before)
        self.refused(self.prepare(), "always starts from a new copy")

    def test_copy_beside_the_game_only(self):
        before = self.everything(self.root)
        places = [self.game / "copy", self.game / "modules/new/copy", self.saves / "copy", self.saves / "deep/copy"]
        if (self.root / "GAME").exists():  # a file system that ignores case
            places.append(self.root / "GAME/copy")
        for place in places:
            self.refused(self.prepare(copy=place), "cannot lie inside")
        self.assertEqual(self.everything(self.root), before)

    def test_unusable_links(self):
        link = self.game / "link"
        link.symlink_to(self.root / "nowhere")
        self.refused(self.prepare(), "is a link to nothing")
        link.unlink()
        link.symlink_to(self.game)
        self.refused(self.prepare(), "leads back")
        self.assertFalse(self.copy.exists())

    def test_wrong_source(self):
        lab, r2 = f"http://127.0.0.1:{self.port}", "https://downloads.example.org"
        other = self.root / "other.json"

        def check(source, text, reason):
            other.write_text(text)
            self.refused(self.prepare(source, other), reason)
        # Each file is wrong in one respect only.
        check("r2", trust(r2), "was not built with")
        for base in ("http://downloads.example.org", "https://127.0.0.1", "https://localhost"):
            check("r2", trust(base), "is not an R2 source")
        for base in ("http://127.0.0.1", f"https://127.0.0.1:{self.port}", f"http://192.168.0.2:{self.port}",
                     f"http://localhost:{self.port}"):
            check("lab", trust(base), "is not a Lab-01 source")
        for name in ("addresses", "texture_addresses", "origins"):
            check("r2", trust(r2, **{name: [lab]}), "is not an R2 source")
            check("lab", trust(lab, **{name: [r2]}), "is not a Lab-01 source")
            check("lab", trust(lab, **{name: [f"http://127.0.0.1:{self.port + 1}"]}), "is not a Lab-01 source")
        check("lab", trust(lab, keys=[]), "names no source yet")
        check("lab", trust(lab, addresses=[], texture_addresses=[]), "names no source yet")
        self.assertFalse(self.copy.exists())

    def play(self, host, code, **env):
        return [sys.executable, "-B", str(TOOL), "play", "--copy", str(self.copy), "--host", host, "--",
                sys.executable, "-c", code], dict(os.environ, PATH=f"{self.root / 'bin'}{os.pathsep}{os.environ['PATH']}", **env)

    def fake_ssh(self):
        """Listens where the tunnel would, until it is stopped."""
        ssh = self.root / "bin/ssh"
        ssh.parent.mkdir()
        ssh.write_text(f"""#!{sys.executable}
import socket, sys
open({str(self.root / 'ssh.log')!r}, "a").write(" ".join(sys.argv[1:]) + "\\n")
if sys.argv[-1] == "away": sys.exit(255)
s = socket.create_server(("127.0.0.1", int(sys.argv[sys.argv.index("-L") + 1].split(":")[1])))
while True: s.accept()[0].close()
""")
        ssh.chmod(0o755)

    def tunnel_open(self):
        try:
            socket.create_connection(("127.0.0.1", self.port), 1).close()
            return True
        except OSError:
            return False

    def test_play(self):
        self.fake_ssh()
        self.refused(self.tool("play", "--copy", self.game), "is not a trial copy")
        self.assertEqual(self.prepare().returncode, 0)
        seen = self.root / "seen.json"
        code = ("import json,os,socket; json.dump([os.getcwd(), {k: v for k, v in os.environ.items() if k.startswith('ARC')}],"
                f"open({str(seen)!r}, 'w')); socket.create_connection(('127.0.0.1', {self.port}), 2); raise SystemExit(7)")
        outside = {"ARCANUM_HD_MEDIA_SOURCE": "/elsewhere", "ARC_HD_STORE": "/shared", "ARC_HD_AMBIENT": "1"}
        for store in (None, self.copy / "modern-ui/hd-store"):
            if store:
                store.mkdir(parents=True)
            command, env = self.play("lab-test", code, **outside)
            result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 7, result.stderr)
            folder, variables = json.loads(seen.read_text())
            self.assertEqual(Path(folder), self.copy)
            self.assertNotIn("ARCANUM_HD_MEDIA_SOURCE", variables)
            self.assertEqual({k: v for k, v in variables.items() if k.startswith("ARC_HD_")},
                             {"ARC_HD_STORE": str(store), "ARC_HD_STATIC": "1", "ARC_HD_ACTOR": "1"} if store else {})
            self.assertFalse(self.tunnel_open())
        called = (self.root / "ssh.log").read_text()
        for part in ("-S none", "BatchMode=yes", "ExitOnForwardFailure=yes",
                     f"-L 127.0.0.1:{self.port}:127.0.0.1:{self.port} lab-test"):
            self.assertIn(part, called)

    def test_play_refusals(self):
        self.fake_ssh()
        self.assertEqual(self.prepare().returncode, 0)
        started = self.root / "started"
        command, env = self.play("away", f"open({str(started)!r}, 'w')")
        self.refused(subprocess.run(command, env=env, capture_output=True, text=True, timeout=60), "no connection to away")
        command, env = self.play("lab-test", f"open({str(started)!r}, 'w')")
        with socket.create_server(("127.0.0.1", self.port)):
            self.refused(subprocess.run(command, env=env, capture_output=True, text=True, timeout=60), "already in use")
        # The packaged game is the default, and this dummy has none.
        self.refused(self.tool("play", "--copy", self.copy), "cannot start " + str(self.copy))
        game = self.copy / GAME
        game.parent.mkdir(parents=True, exist_ok=True)
        game.write_text(f"#!{sys.executable}\nimport sys; open({str(started)!r}, 'w').write(repr(sys.argv[1:]))\n")
        game.chmod(0o755)
        result = self.tool("play", "--copy", self.copy)
        self.assertEqual(result.returncode, 0, result.stderr)
        # Without this argument the game would hand over to the launcher and return.
        self.assertEqual(started.read_text(), "['--renaissance-launcher']")
        started.unlink()
        (self.copy / "ArcanumModern/hd/hd-media-helper").write_text("updated")
        self.refused(subprocess.run(command, env=env, capture_output=True, text=True, timeout=60), "was replaced")
        self.assertFalse(started.exists())

    def test_stopping_closes_everything(self):
        self.fake_ssh()
        self.assertEqual(self.prepare().returncode, 0)
        for number, stubborn in ((signal.SIGTERM, False), (signal.SIGHUP, False), (signal.SIGINT, False),
                                 (signal.SIGTERM, True), (signal.SIGINT, True)):
            ready = self.root / f"ready-{number}-{stubborn}"
            # The game may ask "really quit?" instead of leaving, and then a second signal is likely.
            ignore = "signal.signal(signal.SIGTERM, signal.SIG_IGN); " if stubborn else ""
            command, env = self.play("lab-test", f"import os,signal,time; {ignore}open({str(ready)!r}, 'w').write(str(os.getpid())); time.sleep(50)")
            process = subprocess.Popen(command, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            end = time.monotonic() + 20
            while not (ready.exists() and ready.read_text()) and time.monotonic() < end:
                time.sleep(0.05)
            self.assertTrue(self.tunnel_open())
            process.send_signal(number)
            if stubborn:
                time.sleep(1)
                process.send_signal(number)
            self.assertNotEqual(process.wait(20), 0)
            self.assertFalse(self.tunnel_open(), number)
            with self.assertRaises(ProcessLookupError):
                os.kill(int(ready.read_text()), 0)


if __name__ == "__main__":
    unittest.main()
