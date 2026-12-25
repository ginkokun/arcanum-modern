"""Capture one X11 window and read its labels. Errors keep stderr, never what a tool printed."""
import os
import re
import shutil
import subprocess
import time

LANGUAGE = "afr"  # Latin-script data present on the Deck; Tesseract's default "eng" is not installed there
# mode: (zoom, darkest ink level, gain, confidence). "dim" is for grey text on a plain dark plate.
# "prompt" goes lower because one startup button is always red, which is darker than ivory.
# Measured on synthetic screens; see README.md.
MODES = {"slot": (3, 80, 4, 60), "plate": (2, 50, 4, 30), "dim": (3, 20, 3, 30), "block": (3, 80, 4, 60), "prompt": (3, 60, 4, 60)}
LAYOUT = {"slot": 7}  # one line; every other mode reads sparse text, which ignores button corners
GOLD = (210, 178, 105)  # modern_ui.c; drawn opaque
TOOLS = ("xdotool", "xprop", "xwininfo", "ffmpeg", "tesseract", "fc-match")
private_path = None  # replaced in kept stderr


class ToolError(RuntimeError):
    """Tool name, exit code and bounded stderr. Never stdout: it can hold text read from the game."""

    def __init__(self, cmd, rc, stderr):
        text = stderr.decode(errors="replace") if isinstance(stderr, bytes) else (stderr or "")
        if private_path:
            text = text.replace(str(private_path), "<tmp>")
        self.detail = {"tool": os.path.basename(cmd[0]), "rc": rc, "stderr": " ".join(text.split())[:600]}
        super().__init__("tool_failed_" + self.detail["tool"])


def run_bytes(cmd, timeout=10, env=None, data=None):
    stdin = None if data is not None else subprocess.DEVNULL
    try:
        p = subprocess.run(cmd, input=data, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, env=env)
    except subprocess.TimeoutExpired as x:
        raise ToolError(cmd, "timeout", x.stderr) from None
    except OSError as x:
        raise ToolError(cmd, "not_started", x.strerror) from None
    if p.returncode:
        raise ToolError(cmd, p.returncode, p.stderr)
    return p.stdout


def run(cmd, timeout=10, env=None, data=None):
    return run_bytes(cmd, timeout, env, data).decode(errors="replace")


def tesseract(source, mode=11):
    return ["tesseract", source, "stdout", "-l", LANGUAGE, "--psm", str(mode), "tsv"]


def boxes(tsv, confidence=35):
    """Lines of words as (lower-case text, (left, top, right, bottom))."""
    lines = {}
    for row in tsv.splitlines()[1:]:
        f = row.split("\t")
        if len(f) == 12 and f[0] == "5" and f[11].strip() and float(f[10]) >= confidence:
            lines.setdefault(tuple(f[1:5]), []).append((f[11], *map(int, f[6:10])))
    return [(" ".join(w[0] for w in words).lower(),
             (min(w[1] for w in words), min(w[2] for w in words), max(w[1] + w[3] for w in words), max(w[2] + w[4] for w in words)))
            for words in lines.values()]


def read_ppm(path):
    with open(path, "rb") as f:
        if f.readline().strip() != b"P6":
            raise RuntimeError("unexpected_raw_format")
        w, h = map(int, f.readline().split())
        if f.readline().strip() != b"255":
            raise RuntimeError("unexpected_raw_depth")
        data = f.read()
    if len(data) != w * h * 3:
        raise RuntimeError("raw_size_mismatch")
    return w, h, data


class Reader:
    """Read text inside one rectangle of a captured PPM, in the engine's own canvas units.

    The engine writes light text on dark plates. Each slot is enlarged and darker pixels are
    dropped first: over the full window its background art turns OCR into noise.
    """

    def __init__(self, path, density, env=None):
        self.path, self.density = str(path), density
        self.env = dict(os.environ if env is None else env, OMP_THREAD_LIMIT="1")
        self.width, self.height, self.data = read_ppm(path)
        self.seen = {}

    def __call__(self, rect, mode="slot"):
        """[(text, centre x, centre y)] for each line of confident words."""
        key = (*(round(v, 1) for v in rect), mode)
        if key not in self.seen:
            d, (zoom, floor, gain, confidence) = self.density, MODES[mode]
            left, top = max(0, round(rect[0] * d)), max(0, round(rect[1] * d))
            w, h = min(self.width - left, round(rect[2] * d)), min(self.height - top, round(rect[3] * d))
            image = run_bytes(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", self.path, "-vf",
                               f"crop={w}:{h}:{left}:{top},format=gray,scale=iw*{zoom}:ih*{zoom}:flags=lanczos,"
                               f"lut=y='255-clip((val-{floor})*{gain},0,255)',pad=iw+40:ih+40:20:20:white",
                               "-frames:v", "1", "-vcodec", "pgm", "-f", "image2pipe", "-"], env=self.env)
            found = boxes(run(tesseract("stdin", LAYOUT.get(mode, 11)), 20, self.env, image), confidence)
            self.seen[key] = [(t, (left + ((b[0] + b[2]) / 2 - 20) / zoom) / d, (top + ((b[1] + b[3]) / 2 - 20) / zoom) / d) for t, b in found]
        return self.seen[key]


    def outlined(self, rect):
        """The engine's gold outline, 2 units inside `rect`: left, top and right sides, each nearly whole."""
        d = self.density
        left, top = round((rect[0] + 2) * d), round((rect[1] + 2) * d)
        right, bottom = round((rect[0] + rect[2] - 2) * d), round((rect[1] + rect[3] - 2) * d)
        if left < 2 or top < 2 or right + 2 >= self.width or bottom >= self.height:
            return False

        def gold(x, y):
            at = (y * self.width + x) * 3
            return all(abs(a - b) <= 24 for a, b in zip(self.data[at:at + 3], GOLD))
        near = (-1, 0, 1)
        ys, xs = range(top + 3, bottom - 2), range(left + 3, right - 2)
        sides = [[any(gold(x + n, y) for n in near) for y in ys] for x in (left, right)] + [[any(gold(x, top + n) for n in near) for x in xs]]
        return all(sum(side) >= .9 * len(side) for side in sides)


def size(window, env=None):
    text = run(["xwininfo", "-id", str(window)], env=env)
    if "IsViewable" not in text:
        raise RuntimeError("window_not_viewable")
    return tuple(int(re.search(rf"{k}:\s*(\d+)", text)[1]) for k in ("Width", "Height"))


def capture(window, path, env=None):
    display = (os.environ if env is None else env)["DISPLAY"]
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "x11grab", "-draw_mouse", "0", "-window_id", str(window), "-i", display,
         "-frames:v", "1", "-pix_fmt", "rgb24", "-vcodec", "ppm", "-y", str(path)], env=env)


def move(window, x, y, env=None):
    run(["xdotool", "mousemove", "--window", str(window), str(x), str(y)], env=env)
    time.sleep(.5)  # a press sent together with the first move into a window is lost


def click(window, x, y, env=None):
    move(window, x, y, env)
    run(["xdotool", "click", "1"], env=env)
    time.sleep(.8)


def self_test():
    """The tools exist, and OCR reads one generated label. No window, file or game data."""
    for tool in TOOLS:
        if not shutil.which(tool):
            raise RuntimeError("tool_missing_" + tool)
    font = run(["fc-match", "-f", "%{file}", "DejaVu Sans"])
    image = run_bytes(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=0x201810:s=640x120:d=1", "-vf",
                       f"drawtext=fontfile={font}:text='New Game':fontcolor=0xe8d8b0:fontsize=26:x=60:y=40", "-frames:v", "1",
                       "-pix_fmt", "rgb24", "-vcodec", "ppm", "-f", "image2pipe", "-"])
    if [t for t, _ in boxes(run(tesseract("stdin"), data=image))] != ["new game"]:
        raise RuntimeError("ocr_self_test_failed")
