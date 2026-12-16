#!/usr/bin/env python3
"""One-command isolated Deck check: load the approved save, run actions, report.

Screenshots, logs and samples stay in --out and are private game-derived data.
Only report.json is free of them. This makes no performance or acceptance claim.

Constraints, checked before anything is written (see deck_guard.py):
--out does not exist, its parent does, no symlink leads to it, and it overlaps no
input, the lock, this checkout or a protected path. Inputs and the lock overlap no
protected path; the test install overlaps no other input and carries its receipt.
An existing report is never overwritten.

report.json has one outcome, and the exit status follows it:
  matched_repeat             two valid runs that agree (exit 0, the only success)
  invalid                    an empty or unreconciled world window, unverified zoom or
                             window size, unsuccessful quit, cleanup error or any
                             other failure (exit 1)
  valid_observation_mismatch two valid runs that differ (exit 3)
  incomplete_one_run         one valid run, so nothing was replayed (exit 4)
  preflight_only             --preflight-only passed, nothing was observed (exit 0)
"""

import argparse
import fcntl
import hashlib
import json
import math
import os
import re
import signal
import subprocess as sp
import sys
import time
from collections import deque
from contextlib import contextmanager
from pathlib import Path

import deck_center_pointer
import deck_ingress
import deck_welcome
import deck_world_log
from deck_guard import (APPROVED_FIXTURE, Blocked, OwnedContainer, attach_podman, check_containers,
                        check_fixture_receipt, check_install_receipt, check_paths, need)

BENCH = Path(__file__).resolve().parent
IMAGE = "localhost/arcanum-deck-route-sdk:b5826da"
CAPTURE = BENCH / "deck_capture.py"
WINDOW = (3440, 1440)
EXIT = {"matched_repeat": 0, "preflight_only": 0, "invalid": 1,
        "valid_observation_mismatch": 3, "incomplete_one_run": 4}
SYMBOLS = ("mainmenu_ui_load_game_window_info", "tutorial_invite", "hrp_iso_window_height",
           "hrp_iso_window_width", "location_origin_y", "location_origin_x", "is_scrolling",
           "mainmenu_ui_window_type", "tig_mouse_state", "world_zoom", "tick_start",
           "SDL_EventLoggingVerbosity", "tig_ping_timestamp", "mainmenu_ui_active")
REFERENCES = ("welcome.reference.png", "single-player.reference.png", "save-picker.reference.png")
# Camera steps reachable with the arrow keys, from the calibrated pan harness.
MOVES = (((-24, -12), ("Right", "Down")), ((24, 12), ("Left", "Up")),
         ((-24, 12), ("Right", "Up")), ((24, -12), ("Left", "Down")),
         ((-20, 0), ("Right",)), ((20, 0), ("Left",)),
         ((0, -10), ("Down",)), ((0, 10), ("Up",)))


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
    need(spec.get("fixture_manifest_sha256") == APPROVED_FIXTURE, "actions name an unapproved save fixture")
    start = spec.get("start_origin")
    need(isinstance(start, list) and len(start) == 2 and all(type(v) is int for v in start),
         "start_origin needs two integers")
    need(isinstance(spec.get("settle_s"), (int, float)) and 0 <= spec["settle_s"] <= 60,
         "settle_s must be 0 to 60")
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
    check_install_receipt(args.install, args.protected)
    check_fixture_receipt(args.fixture)
    spec = load_actions(args.actions)
    desktop_environment()
    need(Path("/sys/class/power_supply/ACAD/online").read_text().strip() == "1", "not on AC power")
    check_containers(IMAGE)
    for pattern in (("-x", "arcanum-modern|arcanum-ce"), ("-f", "SteamLaunch AppId")):
        need(sp.run(["pgrep", *pattern], stdout=sp.DEVNULL).returncode == 1, "a game is running")
    locked = output("busctl", "--user", "call", "org.freedesktop.ScreenSaver", "/ScreenSaver",
                    "org.freedesktop.ScreenSaver", "GetActive")
    need(locked == "b false", "the screen is locked or its state is unknown")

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

    manifest = args.fixture / "SHA256SUMS"
    need(digest(manifest) == spec["fixture_manifest_sha256"], "save fixture manifest is not approved")
    need(sp.run(["sha256sum", "--quiet", "-c", str(manifest.resolve())], cwd=args.fixture,
                stdout=sp.DEVNULL).returncode == 0, "save fixture digest mismatch")
    need(all((args.references / name).is_file() for name in REFERENCES), "screen references are missing")
    identity = {"engine_sha": sha, "engine_binary_sha256": packaged, "package_sha256": digest(package),
                "fixture_manifest_sha256": spec["fixture_manifest_sha256"],
                "pack_store_metadata_sha256": None, "display": display_mode()}
    if args.store:
        need(args.store.is_dir(), "pack store is missing")
        identity["pack_store_metadata_sha256"] = tree_fingerprint(args.store)[1]
    return spec, identity, package, symbol_table(binary), engine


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


class WaitTimeout(Blocked):
    """Normal wait deadline, distinct from loss of focus or capture errors."""


class Session:
    def __init__(self, run, references, engine, deadline):
        self.run, self.references, self.engine, self.deadline = run, references, engine, deadline
        self.log, self.window, self.before = run / "game.private.log", None, set()
        self.zoom, self.cursor = None, 0
        self.welcome = {"outcome": "not_observed"}
        self.require_welcome = False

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

    def wait(self, what, seconds, ready, focused=True, *, raw_clock=False):
        if raw_clock:
            clock = lambda: time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
            end = self.wait_deadline_raw_ns = clock() + int(
                min(seconds, max(0, self.deadline - time.monotonic())) * 1e9)
        else:
            clock = time.monotonic
            end = min(self.deadline, clock() + seconds)
        while clock() < end:
            if focused:
                self.focus()
            result = ready()
            if result:
                return result
            time.sleep(0.15)
        raise WaitTimeout(f"timed out waiting for {what}")

    def window_size(self):
        text = output("xdotool", "getwindowgeometry", "--shell", self.window)
        fields = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
        try:
            return int(fields["WIDTH"]), int(fields["HEIGHT"])
        except (KeyError, ValueError) as error:
            raise Blocked("the game window size is unknown") from error

    def ready(self):
        """Required before each capture and each input: focus and the exact window size."""
        self.focus()
        size = self.window_size()
        need(size == WINDOW, f"the game window is {size[0]}x{size[1]}, not {WINDOW[0]}x{WINDOW[1]}")

    def click(self, x, y):
        self.ready()
        sp.run(["xdotool", "mousemove", "--window", self.window, str(x), str(y), "click", "1"],
               check=True, timeout=3)

    def screen(self, *, deadline_raw_ns=None):
        path = self.run / "screen.private.png"
        path.unlink(missing_ok=True)  # A failed capture must not leave an older image to read.
        self.ready()
        timeout = 10
        if deadline_raw_ns is not None:
            remaining = (deadline_raw_ns - time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)) / 1e9
            if remaining <= 0:
                raise WaitTimeout("menu deadline reached before capture")
            timeout = min(timeout, remaining)
        try:
            done = sp.run([sys.executable, "-I", "-B", str(CAPTURE), self.window, str(path)],
                          stdout=sp.DEVNULL, stderr=sp.PIPE, timeout=timeout)
        except sp.TimeoutExpired as error:
            if deadline_raw_ns is not None and time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW) >= deadline_raw_ns:
                raise WaitTimeout("menu deadline reached during capture") from error
            raise Blocked("window capture timed out") from error
        need(done.returncode == 0 and path.is_file(), "window capture failed")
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
        self.wait("a 3440x1440 game window", 15, lambda: self.window_size() == WINDOW, False)
        self.await_welcome()
        if self.require_welcome:
            rows = deck_world_log.parse(self.log_bytes())
            need(rows, "no verified Graphics generation in the menu; no diagnostic navigation")
            self.menu_generation = rows[-1][1]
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

    def await_welcome(self):
        welcome = pixels(self.references / "welcome.reference.png")
        menu = pixels(self.engine / "game/modern-ui/main-menu.png",
                      "scale=853:480,pad=1147:480:147:0:black")
        baseline, visible_since = None, []

        def history():
            # A writer can be appending the next line. Ignore only that unfinished sample.
            path = self.run / "state.jsonl"
            return [json.loads(line) for line in path.read_bytes().split(b"\n")[:-1]]

        def prepare_escape():
            return deck_welcome.prepare(self.welcome, self.log_bytes(), history())

        def main_menu():
            nonlocal baseline
            deadline = self.wait_deadline_raw_ns
            self.welcome["deadline_raw_ns"] = deadline
            sample = self.state()
            if not sample or sample["menu"] != 2:
                return False
            raw = self.screen(deadline_raw_ns=deadline)
            rendered = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
            if rendered >= deadline:
                raise WaitTimeout("menu deadline reached during capture")
            shown = max(difference(raw, welcome, ((510, 174, 638, 194), (379, 313, 767, 320)))) < 4
            if shown and sample["invite"] == 1 and baseline is None:
                # A key sent as soon as the dialog appears can be lost. Send one, later.
                visible_since.append(time.monotonic())
                if visible_since[-1] - visible_since[0] >= 2:
                    self.ready()
                    baseline = deck_welcome.dismiss(int(self.window), self.welcome, prepare_send=prepare_escape,
                                                    deadline_raw_ns=deadline)
                    (self.run / "welcome-escape.sent").touch()
                return False
            scores = difference(raw, menu, ((169, 38, 330, 444), (817, 38, 978, 444), (421, 10, 725, 131)))
            if shown or sample["invite"] != 0 or sum(scores) / 3 >= 22:
                return False
            if time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW) >= deadline:
                raise WaitTimeout("menu deadline reached during visual confirmation")
            if baseline is None:
                self.welcome["outcome"] = "not_shown"
                need(not visible_since and not self.require_welcome,
                     "welcome not confirmed; no diagnostic navigation")
                return True
            deck_welcome.observe(self.welcome, self.log_bytes(), baseline, history(),
                                 deadline_raw_ns=deadline, rendered_raw_ns=rendered)
            return self.welcome["outcome"] == "received_dismissed"

        try:
            self.wait("the main menu", 25, main_menu, raw_clock=True)
        except WaitTimeout:
            if baseline is not None:
                deck_welcome.observe(self.welcome, self.log_bytes(), baseline, history(),
                                     deadline_raw_ns=self.wait_deadline_raw_ns)
            raise

    def check_world_entry(self, record):
        """One short, no-input observation before the diagnostic's action sequence."""
        gate = record["world_entry"] = {"outcome": "not_observed", "menu_generation": self.menu_generation}
        observed_at = None

        def gameplay():
            nonlocal observed_at
            data = self.log_bytes()
            log_read_at = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
            sample = self.state()
            if not sample or sample.get("menu_active") != 0:
                return False
            gate.update(logical=sample.get("logical"), zoom=sample.get("world_zoom"))
            observed = deck_world_log.gameplay(data, self.menu_generation)
            if observed is None:
                return False
            gate.update(observed)
            if observed_at is None:
                # Verify the observer subsequently sampled the world, not a stale
                # size or menu flag from before the first logged gameplay present.
                observed_at = log_read_at
            now = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
            if now >= self.wait_deadline_raw_ns:
                raise WaitTimeout("world evidence arrived after the deadline")
            if not observed_at < sample.get("raw_ns", 0) <= now:
                return False
            if gate["world"]["memory"]:
                gate["outcome"] = "memory_fallback" if gate["logical"] == [1720, 720] else "zoom_mismatch"
                raise Blocked(f"diagnostic world gate: {gate['outcome']}")
            if (gate["logical"], gate["zoom"]) != ([1720, 720], 2.0):
                gate["outcome"] = "zoom_mismatch"
                raise Blocked("diagnostic world gate: zoom_mismatch")
            if gate["post_load"]["requested"] and gate["post_load"]["shown"]:
                return True
            return False

        try:
            self.wait("diagnostic world evidence", 3, gameplay, raw_clock=True)
        except WaitTimeout as error:
            if "logical" in gate and (gate["logical"], gate["zoom"]) != ([1720, 720], 2.0):
                gate["outcome"] = "zoom_mismatch"
            else:
                gate["outcome"] = "no_hd_present" if "world" in gate else "no_gameplay_generation"
            raise Blocked(f"diagnostic world gate: {gate['outcome']}") from error
        except ValueError as error:
            gate["outcome"] = "invalid_telemetry"
            raise Blocked(f"diagnostic world gate: {error}") from error
        gate["outcome"] = "hd_observed"

    def center_pointer(self):
        self.ready()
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
            self.ready()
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

    def verify_zoom(self, sample):
        """Zoom must be the one in effect: it matches the window and never changes."""
        zoom, logical = sample.get("world_zoom"), sample.get("logical")
        need(type(zoom) in (int, float) and math.isfinite(zoom) and zoom > 0
             and isinstance(logical, list) and len(logical) == 2
             and all(type(v) is int and v > 0 for v in logical), "a sample has no usable zoom")
        need(all(abs(size / side - zoom) <= 0.005 * zoom for size, side in zip(WINDOW, logical)),
             f"zoom {zoom} does not match logical {logical[0]}x{logical[1]}")
        current = (zoom, tuple(logical))
        self.zoom = self.zoom or current
        need(current == self.zoom, "zoom changed")

    def sample_end(self):
        """The offset after the last complete sample line."""
        return (self.run / "state.jsonl").read_bytes().rfind(b"\n") + 1

    def check_samples(self):
        """Verify every sample recorded since the last call, not only the polled ones."""
        end = self.sample_end()
        with (self.run / "state.jsonl").open("rb") as stream:
            stream.seek(self.cursor)
            lines = stream.read(end - self.cursor).splitlines()
        for raw in lines:
            self.verify_zoom(json.loads(raw))
        self.cursor = end
        return len(lines)

    def actions(self, spec, steps):
        start = tuple(spec["start_origin"])
        self.center_pointer()
        self.pan(start)
        settled = time.monotonic() + spec["settle_s"]
        while time.monotonic() < settled:
            self.focus()
            need(tuple(self.live()["origin"]) == start, "camera drifted while settling")
            time.sleep(0.1)
        self.verify_zoom(self.live())
        self.cursor = self.sample_end()
        for action in spec["actions"]:
            self.focus()
            first, offset = self.live(), len(self.log_bytes())
            self.verify_zoom(first)
            if action["op"] == "pan":
                self.pan((start[0] + action["to"][0], start[1] + action["to"][1]))
            else:
                end = time.monotonic() + action["seconds"]
                while time.monotonic() < end:
                    self.focus()
                    need(self.live()["origin"] == first["origin"], "camera moved during a still scene")
                    time.sleep(0.05)
            last = self.live()
            self.verify_zoom(last)
            try:
                samples = self.check_samples()
            except Blocked as error:
                raise Blocked(f"{error} during {action['name']}") from error
            need(samples, f"no engine samples during {action['name']}")
            self.ready()
            zoom, logical = self.zoom
            steps.append({"name": action["name"], "op": action["op"], "origin": last["origin"],
                          "logical": list(logical), "zoom_samples": samples,
                          "zoom": {"engine_world_zoom": zoom, "output_per_logical_x": round(WINDOW[0] / logical[0], 4),
                                   "output_per_logical_y": round(WINDOW[1] / logical[1], 4)},
                          "log": [offset, len(self.log_bytes())]})

    def quit(self):
        self.ready()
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


def launch(args, number, spec, package, symbols, engine, deadline, record):
    """One device run. Fills record as it goes, so that a failure keeps what was seen."""
    run = args.out / f"run-{number}"
    run.mkdir()
    sp.run(["cp", "-a", str(args.fixture / "modules"), str(run)], check=True)
    sp.run(["sha256sum", "--quiet", "-c", str((args.fixture / "SHA256SUMS").resolve())], cwd=run,
           check=True, stdout=sp.DEVNULL)
    (run / "symbols.json").write_text(json.dumps(symbols))
    session = Session(run, args.references, engine, deadline)
    session.require_welcome = args.runs == 1
    record["welcome"] = session.welcome
    session.before = {int(w, 16) for w in re.findall(r"0x[0-9a-f]+", output("xprop", "-root", "_NET_CLIENT_LIST"))}
    script = """unzip -oq /run/candidate.zip -d /game
printf '%s\\n' Width=1720 Height=720 Mode=1 Logos=0 Intro=0 > modern-ui/graphics.ini
printf '%s\\n' SkipMapGeneration=1 graphics.mode=hd > modern-ui/settings.ini
printf '%s' /private/modules > modern-ui/save-directory.txt
exec python3 -B /run/observer.py"""
    options = ["--name", f"mrv796-s5-{os.getpid()}-{number}", "--init", "--pull=never", "--network=none",
               "--cpus", "6", "--memory", "8g", "--hostname", os.uname().nodename,
               "--env", "DISPLAY", "--env", "XAUTHORITY=/run/host-xauth"]
    for item in ("SDL_VIDEO_DRIVER=x11", "SDL_AUDIO_DRIVER=dummy", "SDL_RENDER_DRIVER=software",
                 "SDL_EVENT_LOGGING=1", "SDL_LOGGING=app=verbose,*=info", "LD_LIBRARY_PATH=/game/ArcanumModern/lib"):
        options += ["--env", item]
    mounts = [f"{os.environ['XAUTHORITY']}:/run/host-xauth:ro", "/tmp/.X11-unix:/tmp/.X11-unix:ro",
              f"{args.install}:/game:O", f"{run}:/private", f"{package}:/run/candidate.zip:ro",
              f"{BENCH / 'deck_observer.py'}:/run/observer.py:ro", f"{run / 'symbols.json'}:/run/symbols.json:ro"]
    if args.store:
        mounts.append(f"{args.store}:/store:ro")
        for item in ("ARC_HD_STORE=/store", "ARC_HD_STATIC=1", "ARC_HD_ACTOR=1"):
            options += ["--env", item]
    for mount in mounts:
        options += ["--volume", mount]
    options += ["--workdir", "/game", IMAGE, "bash", "-euc", script]
    steps, problems = record["steps"], record["problems"]
    container, child, ranges = OwnedContainer(), None, []
    with session.log.open("xb") as log:
        try:
            ident = container.create(options)
            record["container_id"] = ident
            child = attach_podman(ident, log)
            session.load_save()
            if args.runs == 1:
                session.check_world_entry(record)
            session.actions(spec, steps)
            time.sleep(0.5)
            record["normal_quit"] = session.quit()
            need(record["normal_quit"], "the game did not quit after the quit request")
            record["exit_code"] = child.wait(timeout=15)
            need(record["exit_code"] == 0, f"the game exited with status {record['exit_code']}")
        except BaseException as error:
            problems.append(describe(error))
            (run / "blocked").touch()
        finally:
            with deferred_signals():
                try:
                    container.cleanup()
                    record["cleanup"] = "verified"
                except Exception as error:
                    record["cleanup"] = "failed"
                    record["container_id"] = container.id
                    problems.append("cleanup: " + describe(error))
                if child:
                    try:
                        child.wait(timeout=30)
                    except sp.TimeoutExpired:
                        child.kill()  # Only the local attach client.
                        child.wait()
                        problems.append("cleanup: the podman attach client did not end")
    ranges = [step.pop("log") for step in steps]
    try:
        rows = deck_world_log.parse(session.log_bytes())
        for step, limits in zip(steps, ranges):
            step["world"] = deck_world_log.window(rows, *limits)
    except (OSError, ValueError) as error:
        problems.append(describe(error))
    problems += validate(record, spec)


def validate(record, spec):
    """Problems visible in the record itself."""
    found = []
    if [s["name"] for s in record["steps"]] != [a["name"] for a in spec["actions"]]:
        found.append("not every action completed")
    for step in record["steps"]:
        if not step.get("world", {}).get("requested"):
            found.append(f"empty world window in {step['name']}")
    if not record["normal_quit"]:
        found.append("no successful quit")
    return found


def classify(report, preflight_only):
    """One outcome, from the evidence in the report. Anything unexpected is invalid."""
    if report["blocker"] or report["problems"]:
        return "invalid"
    runs, found = len(report["runs"]), report["repeat_mismatches"]
    if preflight_only:
        return "preflight_only" if not runs else "invalid"
    if runs == 1 and found is None:
        return "incomplete_one_run"
    if runs == 2 and found is not None:
        return "valid_observation_mismatch" if found else "matched_repeat"
    return "invalid"


def conclude(report, preflight_only):
    outcome = report["outcome"] = classify(report, preflight_only)
    report["observation_valid"] = outcome not in ("invalid", "preflight_only")
    report["success"] = outcome == "matched_repeat"


def describe(error):
    if isinstance(error, Blocked):
        return str(error)
    return f"{type(error).__name__}: {error}"


@contextmanager
def deferred_signals():
    """Let cleanup finish; a second interrupt must not cut it short."""
    names = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    previous = [signal.signal(name, signal.SIG_IGN) for name in names]
    try:
        yield
    finally:
        for name, handler in zip(names, previous):
            signal.signal(name, handler)


def interrupted(number, _frame):
    raise Blocked(f"interrupted by signal {number}")


def show(report):
    identity = report["identity"]
    mode = identity["display"]
    print(f"engine {identity['engine_sha']}")
    print(f"display {mode['width']}x{mode['height']} @ {mode['hz']} Hz")
    for number, run in enumerate(report["runs"], 1):
        print(f"run {number} (normal quit: {'yes' if run['normal_quit'] else 'no'}, cleanup: {run['cleanup']})")
        if "welcome" in run:
            print("  welcome: " + json.dumps(run["welcome"]))
        if "world_entry" in run:
            print("  world entry: " + json.dumps(run["world_entry"]))
        for step in run["steps"]:
            world, zoom = step.get("world"), step["zoom"]
            if world is None:
                print(f"  {step['name']}: no world counts")
                continue
            reasons = " ".join(f"{k}={world[k]}" for k in deck_world_log.FIELDS[2:])
            print(f"  {step['name']}: zoom={zoom['output_per_logical_y']} (engine {zoom['engine_world_zoom']})"
                  f" logical={step['logical'][0]}x{step['logical'][1]} requested={world['requested']}"
                  f" HD={world['shown']} Classic={world['requested'] - world['shown']} {reasons}"
                  " pack_lookups=N/A sampled_draws=N/A")
    found = report["repeat_mismatches"]
    print("repeat mismatches: " + ("N/A" if found is None else str(len(found))))
    for item in found or []:
        print("  " + json.dumps(item))
    for problem in report["problems"]:
        print("INVALID: " + problem)
    if report["blocker"]:
        print("BLOCKED: " + report["blocker"])
    print("outcome: " + report["outcome"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--engine", type=Path, required=True, help="clean checkout holding the bench build")
    parser.add_argument("--sha", required=True, help="full engine SHA that must be checked out")
    parser.add_argument("--fixture", type=Path, required=True, help="approved benchmark save with SHA256SUMS")
    parser.add_argument("--references", type=Path, required=True, help="private menu reference screenshots")
    parser.add_argument("--install", type=Path, required=True, help="isolated test install, layered read-only")
    parser.add_argument("--store", type=Path, help="verified HD pack store, mounted read-only")
    parser.add_argument("--lock", type=Path, required=True, help="the shared heavy-job lock file")
    parser.add_argument("--protected", action="append", default=[],
                        help="path that must not be read or written; repeat (ard adds its own)")
    parser.add_argument("--out", type=Path, required=True, help="new private evidence directory")
    parser.add_argument("--actions", type=Path, default=BENCH / "deck_check_actions.json")
    parser.add_argument("--runs", type=int, choices=(1, 2), default=2)
    parser.add_argument("--budget-s", type=int, default=600, help="limit for all device runs together")
    parser.add_argument("--welcome-probe-only", action="store_true",
                        help="fail-closed device diagnostic; --preflight-only checks symbols without a display")
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args(argv)
    if args.welcome_probe_only:
        # Never route a welcome-only diagnostic through load_save(), global
        # input, or quit(). No private, independently owned device display
        # is wired up for this mode, so refuse before using DISPLAY or Podman.
        result = {"outcome": "blocked", "mode": "welcome_probe_only",
                  "reason": "no independently owned device display",
                  "input_sent": False, "game_started": False, "launch_allowed": False,
                  "cleanup": "not needed", "normal_quit": False, "success": False}
        if args.preflight_only:
            try:
                engine = args.engine.resolve(strict=True)
                sha = output("git", "-C", str(engine), "rev-parse", "HEAD")
                need(sha == args.sha, "mismatched engine checkout")
                # No index refresh or repository-provided fsmonitor hook in static preflight.
                need(not output("git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(engine),
                                "status", "--porcelain", "--untracked-files=no"),
                     "engine checkout has local changes")
                binary = engine / "build/linux-x64-bench/arcanum-ce"
                symbols = deck_ingress.symbol_table(binary)
                result.update(engine_sha=sha, engine_binary_sha256=digest(binary),
                              probe_symbols=sorted(symbols), symbol_status="present")
            except (Blocked, OSError, ValueError, sp.SubprocessError) as error:
                result.update(symbol_status="blocked", symbol_error=describe(error))
        print(json.dumps(result))
        return 1
    os.umask(0o077)
    report = {"identity": None, "runs": [], "repeat_mismatches": None, "pack_lookups": "N/A",
              "sampled_draws": "N/A", "blocker": None, "problems": [], "outcome": "invalid",
              "observation_valid": False, "success": False}
    created = False
    previous = {name: signal.signal(name, interrupted) for name in (signal.SIGTERM, signal.SIGHUP)}
    try:
        need(0 < args.budget_s <= 1500, "--budget-s must be 1 to 1500")
        out, inputs, lock_path = check_paths(
            args.out, {name: getattr(args, name) for name in
                       ("engine", "fixture", "references", "install", "store", "actions")}
            | {"tool": BENCH.parents[1]}, args.lock, args.protected)
        args.out, args.lock = out, lock_path
        for name in ("engine", "fixture", "references", "install", "store", "actions"):
            setattr(args, name, inputs.get(name))
        with args.lock.open("rb") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as error:
                raise Blocked("another heavy job holds the lock") from error
            spec, report["identity"], package, symbols, engine = preflight(args)
            args.out.mkdir(mode=0o700)  # Exclusive: from here on the record is ours.
            created = True
            if args.preflight_only:
                print(json.dumps(report["identity"], indent=2))
            else:
                device_runs(args, report, spec, package, symbols, engine)
    except BaseException as error:
        report["blocker"] = describe(error)
    finally:
        for name, handler in previous.items():
            signal.signal(name, handler)
    conclude(report, args.preflight_only)
    if created:
        try:
            with (args.out / "report.json").open("x") as stream:
                stream.write(json.dumps(report, indent=2) + "\n")
        except OSError as error:
            report["blocker"] = f"cannot write the report: {error}"
            conclude(report, args.preflight_only)
            print(json.dumps(report))
    if report["identity"]:
        show(report)
    elif report["blocker"]:
        print("BLOCKED: " + report["blocker"])
        print("outcome: " + report["outcome"])
    return EXIT[report["outcome"]]


def device_runs(args, report, spec, package, symbols, engine):
    before = tree_fingerprint(args.install)
    deadline = time.monotonic() + args.budget_s
    try:
        for number in range(1, args.runs + 1):
            need(display_mode() == report["identity"]["display"], "display mode changed")
            record = {"steps": [], "normal_quit": False, "exit_code": None, "cleanup": "not needed",
                      "container_id": None, "problems": []}
            report["runs"].append(record)
            try:
                launch(args, number, spec, package, symbols, engine, deadline, record)
            finally:
                report["problems"] += [f"run {number}: {p}" for p in record["problems"]]
            need(not record["problems"], f"run {number} is invalid; no further run")
    finally:
        report["install_unchanged"] = tree_fingerprint(args.install) == before
        if not report["install_unchanged"]:
            report["problems"].append("the test install changed")
    if len(report["runs"]) == 2:
        report["repeat_mismatches"] = deck_world_log.mismatches(
            report["runs"][0]["steps"], report["runs"][1]["steps"])


if __name__ == "__main__":
    sys.exit(main())
