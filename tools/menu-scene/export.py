#!/usr/bin/env python3
"""Rebuild the pictures of the wide main menu from upstream's own menu pictures.

    python3 tools/menu-scene/export.py [--browser PATH] [--output DIR]

scene.js calculates the table, layers.js cuts it into files, and a headless Chrome,
Chromium or Edge runs both. The numerals of the watch need the Georgia font, which
Windows and macOS have; without it the dial looks different. A run takes about a minute.
"""
import argparse
import base64
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
PICTURES = {"background": "menu-background.png", "main": "main-menu.png", "plain": "single-player.png"}
BROWSERS = ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "C:/Program Files/Google/Chrome/Application/chrome.exe",
            "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
PAGE = """<!DOCTYPE html><meta charset="utf-8"><body><script>
%s
%s
%s
(async()=>{
  const add=(name,text)=>{const p=document.createElement("pre");p.id=name;p.textContent=text;document.body.append(p);};
  try{const o=await layers(%s);for(const name in o)add(name,o[name].toDataURL("image/png"));}
  catch(e){add("error",e.stack);}
})();
</script></body>"""


def picture(name):
    return "data:image/png;base64," + base64.b64encode((ROOT / "game/modern-ui" / name).read_bytes()).decode("ascii")


def export(browser, output):
    pictures = json.dumps({key: picture(name) for key, name in PICTURES.items()})
    scripts = [(HERE / name).read_text(encoding="utf-8") for name in ("scene.js", "motion.js", "layers.js")]
    with tempfile.TemporaryDirectory(prefix="menu-scene-", ignore_cleanup_errors=True) as directory:
        page = Path(directory, "page.html")
        page.write_text(PAGE % (*scripts, pictures), encoding="utf-8")
        result = subprocess.run([
            browser, "--headless=new", "--disable-gpu", "--no-first-run", "--force-device-scale-factor=1",
            f"--user-data-dir={Path(directory, 'profile')}", "--virtual-time-budget=4000", "--dump-dom", page.as_uri(),
        ], capture_output=True, timeout=300, check=True)
    found = dict(re.findall(r'<pre id="([^"]+)">(.*?)</pre>', result.stdout.decode("utf-8"), re.S))
    if not found or "error" in found:
        raise SystemExit(found.get("error", "The browser returned no pictures"))
    for name, url in found.items():
        data = base64.b64decode(url.removeprefix("data:image/png;base64,"), validate=True)
        (output / name).write_bytes(data)
        print(name, "%dx%d" % struct.unpack(">II", data[16:24]), len(data), "bytes")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--browser", default=next(filter(None, map(shutil.which, BROWSERS)), None))
    cli.add_argument("--output", type=Path, default=ROOT / "game/modern-ui")
    args = cli.parse_args()
    if not args.browser:
        raise SystemExit("No Chrome, Chromium or Edge found; name one with --browser")
    export(args.browser, args.output)
