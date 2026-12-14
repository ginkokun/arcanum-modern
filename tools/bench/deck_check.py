#!/usr/bin/env python3
"""One-command isolated Deck check: load the approved save, run actions, report.

Screenshots, logs and samples stay in --out and are private game-derived data.
Only report.json is free of them. This makes no performance or acceptance claim.
"""

import argparse
import fcntl
import hashlib
import json
import os
import re
import struct
import subprocess as sp
import sys
import time
import zlib
from collections import deque
from pathlib import Path

import deck_center_pointer
import deck_welcome
import deck_world_log

BENCH = Path(__file__).resolve().parent
IMAGE = "localhost/arcanum-deck-route-sdk:b5826da"
SYMBOLS = ("mainmenu_ui_load_game_window_info", "tutorial_invite", "hrp_iso_window_height",
           "hrp_iso_window_width", "location_origin_y", "location_origin_x", "is_scrolling",
           "mainmenu_ui_window_type", "tig_mouse_state", "world_zoom")
REFERENCES = ("welcome.reference.png", "single-player.reference.png", "save-picker.reference.png")
# Camera steps reachable with the arrow keys, from the calibrated pan harness.
MOVES = (((-24, -12), ("Right", "Down")), ((24, 12), ("Left", "Up")),
         ((-24, 12), ("Right", "Up")), ((24, -12), ("Left", "Down")),
         ((-20, 0), ("Right",)), ((20, 0), ("Left",)),
         ((0, -10), ("Down",)), ((0, 10), ("Up",)))


class Blocked(RuntimeError):
    """A precondition or observation failed. Stop; do not retry."""


def need(condition, message):
    if not condition:
        raise Blocked(message)


def output(*command, timeout=5):
    return sp.check_output(command, text=True, stderr=sp.DEVNULL, timeout=timeout).strip()


def digest(path):
    hasher = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            hasher.update(block)
    return hasher.hexdigest()


def tree_fingerprint(root):
    """Metadata only, so that no game file content is read."""
    rows = []
    for path in sorted(Path(root).rglob("*")):
        info = path.lstat()
        rows.append(f"{path.relative_to(root)}\0{info.st_mode}\0{info.st_size}\0{info.st_mtime_ns}")
    return len(rows), hashlib.sha256("\n".join(rows).encode("utf-8", "surrogateescape")).hexdigest()


def load_actions(path):
    spec = json.loads(Path(path).read_text())
    need(spec.get("version") == 1 and spec.get("actions"), "unsupported actions file")
    names = [a.get("name") for a in spec["actions"]]
    need(len(set(names)) == len(names) and all(names), "action names must be unique")
    for action in spec["actions"]:
        if action.get("op") == "still":
            need(0 < action.get("seconds", 0) <= 30, "still needs 0 < seconds <= 30")
        else:
            need(action.get("op") == "pan" and len(action.get("to", ())) == 2,
                 "an action is still/seconds or pan/to")
            camera_path(tuple(action["to"]))
    need(any(a["op"] == "still" for a in spec["actions"]), "a still scene is required")
    return spec


def camera_path(delta):
    queue, parent = deque([(0, 0)]), {(0, 0): None}
    while queue:
        point = queue.popleft()
        if point == delta:
            steps = []
            while parent[point] is not None:
                point, index = parent[point]
                steps.append(index)
            return steps[::-1]
        for index, ((x, y), _) in enumerate(MOVES):
            nxt = (point[0] + x, point[1] + y)
            if nxt not in parent and abs(nxt[0]) <= abs(delta[0]) + 120 and abs(nxt[1]) <= abs(delta[1]) + 60:
                parent[nxt] = (point, index)
                queue.append(nxt)
    raise Blocked(f"camera offset {delta} is not reachable with the arrow keys")


def symbol_table(binary):
    found = {}
    for line in output("nm", str(binary), timeout=30).splitlines():
        fields = line.split()
        if len(fields) == 3 and fields[2] in SYMBOLS:
            found.setdefault(fields[2], []).append(int(fields[0], 16))
    bad = [name for name in SYMBOLS if len(found.get(name, ())) != 1]
    need(not bad, "engine symbols missing or ambiguous: " + ", ".join(bad))
    return {name: found[name][0] for name in SYMBOLS}


def display_mode():
    """The enabled 3440x1440 output's current mode. The Deck panel may stay enabled."""
    text = re.sub(r"\x1b\[[0-9;]*[mK]", "", output("kscreen-doctor", "-o"))
    modes = []
    for block in re.split(r"(?m)^(?=Output:)", text):
        if re.search(r"\benabled\b", block):
            modes += re.findall(r"\b(3440)x(1440)@([\d.]+)!?\*", block)
    need(len(modes) == 1, "expected exactly one enabled 3440x1440 output")
    width, height, hz = modes[0]
    return {"width": int(width), "height": int(height), "hz": float(hz)}


def desktop_environment():
    pid = output("pgrep", "-u", str(os.getuid()), "-x", "plasmashell").split()[0]
    for item in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0"):
        key, _, value = item.decode().partition("=")
        if key in ("DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS"):
            os.environ[key] = value


def preflight(args):
    desktop_environment()
    need(Path("/sys/class/power_supply/ACAD/online").read_text().strip() == "1", "not on AC power")
    need(not output("podman", "ps", "-q"), "a container is already running")
    for pattern in (("-x", "arcanum-modern|arcanum-ce"), ("-f", "SteamLaunch AppId")):
        need(sp.run(["pgrep", *pattern], stdout=sp.DEVNULL).returncode == 1, "a game is running")
    locked = output("busctl", "--user", "call", "org.freedesktop.ScreenSaver", "/ScreenSaver",
                    "org.freedesktop.ScreenSaver", "GetActive")
    need(locked == "b false", "the screen is locked or its state is unknown")
    need(sp.run(["podman", "image", "exists", IMAGE]).returncode == 0, "SDK image is missing")

    engine = args.engine.resolve()
    sha = output("git", "-C", str(engine), "rev-parse", "HEAD")
    need(sha == args.sha, f"engine checkout is {sha}, expected {args.sha}")
    need(not output("git", "-C", str(engine), "status", "--porcelain", "--untracked-files=no"),
         "engine checkout has local changes")
    package = engine / "dist/bench" / sha / "ArcanumModern-linux-x64.zip"
    binary = engine / "build/linux-x64-bench/arcanum-ce"
    need(package.is_file() and binary.is_file(), "exact build is missing")
    with sp.Popen(["unzip", "-p", str(package), "arcanum-modern"], stdout=sp.PIPE) as unzip:
        packaged = hashlib.sha256(unzip.stdout.read()).hexdigest()
    need(unzip.returncode == 0 and packaged == digest(binary), "packaged engine differs from the build")

    spec = load_actions(args.actions)
    manifest = args.fixture / "SHA256SUMS"
    need(digest(manifest) == spec["fixture_manifest_sha256"], "save fixture manifest is not approved")
    need(sp.run(["sha256sum", "--quiet", "-c", str(manifest.resolve())], cwd=args.fixture,
                stdout=sp.DEVNULL).returncode == 0, "save fixture digest mismatch")
    need(all((args.references / name).is_file() for name in REFERENCES), "screen references are missing")
    need(args.install.is_dir(), "isolated test install is missing")
    identity = {"engine_sha": sha, "engine_binary_sha256": packaged, "package_sha256": digest(package),
                "fixture_manifest_sha256": spec["fixture_manifest_sha256"],
                "pack_store_metadata_sha256": None, "display": display_mode()}
    if args.store:
        need(args.store.is_dir(), "pack store is missing")
        identity["pack_store_metadata_sha256"] = tree_fingerprint(args.store)[1]
    return spec, identity, package, symbol_table(binary), engine


def capture(window, path):
    """Save the game window as a PNG. Private: it shows game art."""
    import ctypes as c

    class XImage(c.Structure):
        _fields_ = ([(k, c.c_int) for k in ("width", "height", "xoffset", "format")] + [("data", c.c_void_p)]
                    + [(k, c.c_int) for k in ("byte_order", "bitmap_unit", "bitmap_bit_order",
                                              "bitmap_pad", "depth", "bytes_per_line", "bits_per_pixel")]
                    + [(k, c.c_ulong) for k in ("red_mask", "green_mask", "blue_mask")])

    x = c.CDLL("libX11.so.6")
    x.XOpenDisplay.restype = c.c_void_p
    x.XOpenDisplay.argtypes = [c.c_char_p]
    x.XCloseDisplay.argtypes = [c.c_void_p]
    x.XGetImage.restype = c.POINTER(XImage)
    x.XGetImage.argtypes = [c.c_void_p, c.c_ulong, c.c_int, c.c_int, c.c_uint, c.c_uint, c.c_ulong, c.c_int]
    x.XDestroyImage.argtypes = [c.POINTER(XImage)]
    display = x.XOpenDisplay(None)
    need(display, "cannot open the X display")
    try:
        image = x.XGetImage(display, int(window), 0, 0, 3440, 1440, c.c_ulong(-1).value, 2)
        need(image, "window capture failed")
        v = image.contents
        need((v.bits_per_pixel, v.byte_order, v.red_mask) == (32, 0, 0xFF0000), "unexpected pixel format")
        buffer = c.string_at(v.data, v.bytes_per_line * 1440)
        rows = []
        for y in range(0, 1440, 3):  # Every third pixel: the 1147x480 reference grid.
            pixels = buffer[y * v.bytes_per_line:y * v.bytes_per_line + 4 * 3440]
            rgb = bytearray(3 * 1147)
            rgb[0::3], rgb[1::3], rgb[2::3] = pixels[2::12], pixels[1::12], pixels[0::12]
            rows.append(b"\0" + rgb)
        x.XDestroyImage(image)
    finally:
        x.XCloseDisplay(display)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1147, 480, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(b"".join(rows), 1)) + chunk(b"IEND", b""))


def pixels(image, filters=None):
    command = ["ffmpeg", "-v", "error", "-i", str(image)] + (["-vf", filters] if filters else [])
    return sp.check_output(command + ["-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], timeout=5)


def patch(raw, box):
    x0, y0, x1, y1 = box  # Coordinates on the 1147x480 reference grid.
    return [raw[3 * (y * 1147 + x) + k] for y in range(y0, y1, 3) for x in range(x0, x1, 3) for k in range(3)]


def difference(raw, reference, boxes):
    scores = []
    for box in boxes:
        a, b = patch(raw, box), patch(reference, box)
        scores.append(sum(abs(p - q) for p, q in zip(a, b, strict=True)) / len(a))
    return scores


class Session:
    def __init__(self, run, references, engine, deadline):
        self.run, self.references, self.engine, self.deadline = run, references, engine, deadline
        self.log, self.window, self.before = run / "game.private.log", None, set()

    def state(self, fresh=0.5):
        path = self.run / "state.jsonl"
        if not path.exists():
            return None
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - 1024))
            lines = stream.read().split(b"\n")[:-1]
        if not lines:
            return None
        sample = json.loads(lines[-1])
        return sample if time.monotonic_ns() - sample["ns"] < fresh * 1e9 else None

    def live(self):
        sample = self.state()
        need(sample, "engine state samples are stale")
        return sample

    def log_bytes(self):
        return self.log.read_bytes() if self.log.exists() else b""

    def focus(self):
        need(time.monotonic() < self.deadline, "device time budget exhausted")
        need(output("xdotool", "getactivewindow") == self.window, "the test window lost focus")

    def find_window(self):
        pid = self.run / "app.pid"
        if not pid.exists():
            return None
        try:
            found = [w for w in output("xdotool", "search", "--onlyvisible", "--pid",
                                       pid.read_text().strip()).split() if int(w) not in self.before]
        except sp.SubprocessError:
            return None
        return found[0] if len(found) == 1 else None

    def wait(self, what, seconds, ready, focused=True):
        end = min(self.deadline, time.monotonic() + seconds)
        while time.monotonic() < end:
            if focused:
                self.focus()
            result = ready()
            if result:
                return result
            time.sleep(0.15)
        raise Blocked(f"timed out waiting for {what}")

    def click(self, x, y):
        self.focus()
        sp.run(["xdotool", "mousemove", "--window", self.window, str(x), str(y), "click", "1"],
               check=True, timeout=3)

    def screen(self):
        path = self.run / "screen.private.png"
        capture(self.window, path)
        return pixels(path)

    def await_panel(self, label, filename, boxes, matches):
        reference = pixels(self.references / filename)

        def ready():
            sample = self.state()
            return bool(sample and matches(sample)) and max(difference(self.screen(), reference, boxes)) < 8

        self.wait(label, 20, ready)

    def load_save(self):
        self.window = self.wait("the game window", 30, self.find_window, focused=False)
        self.wait("engine startup", 30, lambda: b"Arcanum Modern: startup complete" in self.log_bytes(), False)
        welcome = pixels(self.references / "welcome.reference.png")
        menu = pixels(self.engine / "game/modern-ui/main-menu.png",
                      "scale=853:480,pad=1147:480:147:0:black")
        dismissed, visible_since = [], []

        def main_menu():
            sample = self.state()
            if not sample or sample["menu"] != 2:
                return False
            raw = self.screen()
            shown = max(difference(raw, welcome, ((510, 174, 638, 194), (379, 313, 767, 320)))) < 4
            if shown and sample["invite"] == 1 and not dismissed:
                # A key sent as soon as the dialog appears can be lost. Send one, later.
                visible_since.append(time.monotonic())
                if visible_since[-1] - visible_since[0] >= 2:
                    self.focus()
                    deck_welcome.dismiss(int(self.window))
                    dismissed.append(True)
                    (self.run / "welcome-escape.sent").touch()
                return False
            scores = difference(raw, menu, ((169, 38, 330, 444), (817, 38, 978, 444), (421, 10, 725, 131)))
            return not shown and sample["invite"] == 0 and sum(scores) / 3 < 22

        self.wait("the main menu", 25, main_menu)
        self.click(1720, 573)
        self.await_panel("single player menu", "single-player.reference.png",
                         ((485, 82, 662, 117), (493, 220, 524, 247)),
                         lambda s: s["menu"] == 5 and s["invite"] == 0)
        self.click(1720, 701)
        self.await_panel("the only save", "save-picker.reference.png",
                         ((342, 88, 397, 106), (628, 122, 775, 200)),
                         lambda s: s["menu"] == 7 and s["saves"] == 1)
        self.click(1100, 290)
        self.await_panel("the selected save", "save-picker.reference.png",
                         ((515, 39, 632, 63), (628, 122, 775, 200)),
                         lambda s: s["menu"] == 7 and (s["saves"], s["selected"]) == (1, 0))
        self.click(2576, 1269)
        self.wait("the loaded game", 25, lambda: b"[Beginning Game]" in self.log_bytes())

    def center_pointer(self):
        self.focus()
        start = time.monotonic_ns()
        deck_center_pointer.center(int(self.window))

        def inside():
            s = self.live()
            (x, y), (width, height) = s["mouse"], s["logical"]
            return s["ns"] > start and 8 <= x < width - 8 and 8 <= y < height - 8 and not s["scrolling"]

        self.wait("the centered pointer", 3, inside)

    def pan(self, target):
        end = time.monotonic() + 8
        while time.monotonic() < end:
            self.focus()
            now = tuple(self.live()["origin"])
            if now == target:
                time.sleep(0.3)
                need(tuple(self.live()["origin"]) == target, "camera moved after reaching its target")
                return
            plan = camera_path((target[0] - now[0], target[1] - now[1]))
            count = next((i for i, step in enumerate(plan) if step != plan[0]), len(plan))
            (dx, dy), keys = MOVES[plan[0]]
            try:
                sp.run(["xdotool", "keydown", "--delay", "0", *keys], check=True, timeout=2)
                until = min(end, time.monotonic() + 0.5)
                while time.monotonic() < until:
                    self.focus()
                    x, y = self.live()["origin"]
                    mx, my = x - now[0], y - now[1]
                    if mx * dy != my * dx or mx * dx + my * dy >= count * (dx * dx + dy * dy):
                        break
                    time.sleep(0.007)
            finally:
                sp.run(["xdotool", "keyup", "--delay", "0", *keys], check=True, timeout=2)
            time.sleep(0.08)
        raise Blocked("camera did not reach its target")

    def actions(self, spec):
        start = tuple(spec["start_origin"])
        self.center_pointer()
        self.pan(start)
        settled = time.monotonic() + spec["settle_s"]
        while time.monotonic() < settled:
            self.focus()
            need(tuple(self.live()["origin"]) == start, "camera drifted while settling")
            time.sleep(0.1)
        steps = []
        for action in spec["actions"]:
            self.focus()
            first, offset = self.live(), len(self.log_bytes())
            zooms = {(first["world_zoom"], tuple(first["logical"]))}
            if action["op"] == "pan":
                self.pan((start[0] + action["to"][0], start[1] + action["to"][1]))
            else:
                end = time.monotonic() + action["seconds"]
                while time.monotonic() < end:
                    self.focus()
                    sample = self.live()
                    need(sample["origin"] == first["origin"], "camera moved during a still scene")
                    zooms.add((sample["world_zoom"], tuple(sample["logical"])))
                    time.sleep(0.05)
            last = self.live()
            zooms.add((last["world_zoom"], tuple(last["logical"])))
            need(len(zooms) == 1, f"zoom changed during {action['name']}")
            zoom, logical = zooms.pop()
            steps.append({"name": action["name"], "op": action["op"], "origin": last["origin"],
                          "logical": list(logical),
                          "zoom": {"engine_world_zoom": zoom, "output_per_logical_x": round(3440 / logical[0], 4),
                                   "output_per_logical_y": round(1440 / logical[1], 4)},
                          "log": [offset, len(self.log_bytes())]})
        return steps

    def quit(self):
        self.focus()
        sp.run(["xdotool", "key", "alt+F4"], check=True, timeout=2)
        time.sleep(1)
        if self.find_window():
            self.click(1404, 892)
        end = time.monotonic() + 15
        while time.monotonic() < end:
            if not self.find_window():
                return True
            time.sleep(0.25)
        return False


def launch(args, number, spec, package, symbols, engine, deadline):
    run = args.out / f"run-{number}"
    run.mkdir(parents=True)
    sp.run(["cp", "-a", str(args.fixture / "modules"), str(run)], check=True)
    sp.run(["sha256sum", "--quiet", "-c", str((args.fixture / "SHA256SUMS").resolve())], cwd=run,
           check=True, stdout=sp.DEVNULL)
    (run / "symbols.json").write_text(json.dumps(symbols))
    session = Session(run, args.references, engine, deadline)
    session.before = {int(w, 16) for w in re.findall(r"0x[0-9a-f]+", output("xprop", "-root", "_NET_CLIENT_LIST"))}
    name = f"mrv796-s5-{os.getpid()}-{number}"
    script = """unzip -oq /run/candidate.zip -d /game
printf '%s\\n' Width=1720 Height=720 Mode=1 Logos=0 Intro=0 > modern-ui/graphics.ini
printf '%s\\n' SkipMapGeneration=1 graphics.mode=hd > modern-ui/settings.ini
printf '%s' /private/modules > modern-ui/save-directory.txt
exec python3 -B /run/observer.py"""
    command = ["podman", "run", "--name", name, "--init", "--pull=never", "--network=none",
               "--cpus", "6", "--memory", "8g", "--hostname", os.uname().nodename,
               "--env", "DISPLAY", "--env", "XAUTHORITY=/run/host-xauth"]
    for item in ("SDL_VIDEO_DRIVER=x11", "SDL_AUDIO_DRIVER=dummy", "SDL_RENDER_DRIVER=software",
                 "SDL_LOGGING=app=verbose,*=info", "LD_LIBRARY_PATH=/game/ArcanumModern/lib"):
        command += ["--env", item]
    mounts = [f"{os.environ['XAUTHORITY']}:/run/host-xauth:ro", "/tmp/.X11-unix:/tmp/.X11-unix:ro",
              f"{args.install}:/game:O", f"{run}:/private", f"{package}:/run/candidate.zip:ro",
              f"{BENCH / 'deck_observer.py'}:/run/observer.py:ro", f"{run / 'symbols.json'}:/run/symbols.json:ro"]
    if args.store:
        mounts.append(f"{args.store}:/store:ro")
        for item in ("ARC_HD_STORE=/store", "ARC_HD_STATIC=1", "ARC_HD_ACTOR=1"):
            command += ["--env", item]
    for mount in mounts:
        command += ["--volume", mount]
    command += ["--workdir", "/game", IMAGE, "bash", "-euc", script]
    with session.log.open("wb") as log:
        child = sp.Popen(command, stdout=log, stderr=log)
        try:
            session.load_save()
            steps = session.actions(spec)
            time.sleep(0.5)
            normal_quit = session.quit()
        except BaseException:
            (run / "blocked").touch()
            raise
        finally:
            # Only the container started here is ever stopped or removed.
            sp.run(["podman", "stop", "--time", "3", "--ignore", name], stdout=sp.DEVNULL, timeout=30)
            sp.run(["podman", "rm", "--force", "--ignore", name], stdout=sp.DEVNULL, timeout=30)
            child.wait(timeout=30)
    rows = deck_world_log.parse(session.log_bytes())
    for step in steps:
        step["world"] = deck_world_log.window(rows, *step.pop("log"))
    return {"steps": steps, "normal_quit": normal_quit}


def show(report):
    identity = report["identity"]
    mode = identity["display"]
    print(f"engine {identity['engine_sha']}")
    print(f"display {mode['width']}x{mode['height']} @ {mode['hz']} Hz")
    for number, run in enumerate(report["runs"], 1):
        print(f"run {number} (normal quit: {'yes' if run['normal_quit'] else 'no'})")
        for step in run["steps"]:
            world, zoom = step["world"], step["zoom"]
            reasons = " ".join(f"{k}={world[k]}" for k in deck_world_log.FIELDS[2:])
            print(f"  {step['name']}: zoom={zoom['output_per_logical_y']} (engine {zoom['engine_world_zoom']})"
                  f" logical={step['logical'][0]}x{step['logical'][1]} requested={world['requested']}"
                  f" HD={world['shown']} Classic={world['requested'] - world['shown']} {reasons}"
                  " pack_lookups=N/A sampled_draws=N/A")
    found = report["repeat_mismatches"]
    print("repeat mismatches: " + ("N/A" if found is None else str(len(found))))
    for item in found or []:
        print("  " + json.dumps(item))
    if report["blocker"]:
        print("BLOCKED: " + report["blocker"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, required=True, help="clean checkout holding the bench build")
    parser.add_argument("--sha", required=True, help="full engine SHA that must be checked out")
    parser.add_argument("--fixture", type=Path, required=True, help="approved benchmark save with SHA256SUMS")
    parser.add_argument("--references", type=Path, required=True, help="private menu reference screenshots")
    parser.add_argument("--install", type=Path, required=True, help="isolated test install, layered read-only")
    parser.add_argument("--store", type=Path, help="verified HD pack store, mounted read-only")
    parser.add_argument("--lock", type=Path, required=True, help="the shared heavy-job lock file")
    parser.add_argument("--out", type=Path, required=True, help="new private evidence directory")
    parser.add_argument("--actions", type=Path, default=BENCH / "deck_check_actions.json")
    parser.add_argument("--runs", type=int, choices=(1, 2), default=2)
    parser.add_argument("--budget-s", type=int, default=600, help="limit for all device runs together")
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args(argv)
    for name in ("engine", "fixture", "references", "install", "store", "out", "actions", "lock"):
        if getattr(args, name) is not None:
            setattr(args, name, getattr(args, name).resolve())
    os.umask(0o077)
    report = {"identity": None, "runs": [], "repeat_mismatches": None, "pack_lookups": "N/A",
              "sampled_draws": "N/A", "blocker": None}
    try:
        need(not args.out.exists(), "--out already exists; a blocked run is not retried in place")
        with args.lock.open("rb") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as error:
                raise Blocked("another heavy job holds the lock") from error
            spec, report["identity"], package, symbols, engine = preflight(args)
            args.out.mkdir(parents=True)
            if args.preflight_only:
                print(json.dumps(report["identity"], indent=2))
                return 0
            before = tree_fingerprint(args.install)
            deadline = time.monotonic() + args.budget_s
            try:
                for number in range(1, args.runs + 1):
                    need(display_mode() == report["identity"]["display"], "display mode changed")
                    report["runs"].append(launch(args, number, spec, package, symbols, engine, deadline))
            finally:
                report["install_unchanged"] = tree_fingerprint(args.install) == before
            need(report["install_unchanged"], "the test install changed")
            if len(report["runs"]) == 2:
                report["repeat_mismatches"] = deck_world_log.mismatches(
                    report["runs"][0]["steps"], report["runs"][1]["steps"])
    except (Blocked, OSError, ValueError, RuntimeError, sp.SubprocessError) as error:
        report["blocker"] = f"{type(error).__name__}: {error}" if not isinstance(error, Blocked) else str(error)
    if args.out.is_dir():
        (args.out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    if report["identity"]:
        show(report)
    elif report["blocker"]:
        print("BLOCKED: " + report["blocker"])
    return 1 if report["blocker"] or report["repeat_mismatches"] else 0


if __name__ == "__main__":
    sys.exit(main())
