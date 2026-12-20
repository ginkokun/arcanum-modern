"""Read-only admission check for the already verified invoking X11 session."""

from decimal import Decimal
import re
import subprocess

from s5_stationary import Blocked, Result

QUERY = ("/usr/bin/xrandr", "--query", "--current")
XWAYLAND_WARNING = b"WARNING: running xrandr against an Xwayland server. See the xrandr man page for details.\n"
SCREEN = re.compile(r"Screen 0: minimum [0-9]+ x [0-9]+, current 3440 x 1440, maximum [0-9]+ x [0-9]+")
OUTPUT = re.compile(
    r"(?P<name>[A-Za-z0-9_.-]+) (?P<status>connected|disconnected)"
    r"(?: primary)?(?: (?P<geometry>[0-9]+x[0-9]+[+-][0-9]+[+-][0-9]+))?"
    r" \([A-Za-z ]+\)(?: [0-9]+mm x [0-9]+mm)?")
MODE = re.compile(r"[A-Za-z0-9_.+-]+")
RATE = re.compile(r"(?P<hz>[0-9]{1,3}\.[0-9]{2})(?P<current>\*)?\+?")


def require(ok):
    if not ok:
        raise Blocked(Result.PREFLIGHT)


def verify_display_query(raw, approved_refresh):
    require(type(raw) is bytes and 0 < len(raw) <= 64 * 1024 and raw.endswith(b"\n")
            and all(c in (9, 10) or 32 <= c <= 126 for c in raw)
            and type(approved_refresh) in (int, float) and 0 < approved_refresh < 1000)
    header, *lines = raw.decode("ascii").splitlines()
    require(SCREEN.fullmatch(header))
    active = {}
    seen = set()
    starred = []
    output = None
    for line in lines:
        if line.startswith((" ", "\t")):
            require(output is not None and output["status"] == "connected")
            tokens = line.split()
            require(len(tokens) >= 2 and MODE.fullmatch(tokens[0]))
            for rate in tokens[1:]:
                found = RATE.fullmatch(rate)
                require(found)
                if found["current"]:
                    starred.append((output["name"], tokens[0], found["hz"]))
            continue
        output = OUTPUT.fullmatch(line)
        require(output and output["name"] not in seen)
        seen.add(output["name"])
        if output["geometry"] is not None:
            require(output["status"] == "connected")
            active[output["name"]] = output["geometry"]
    require(len(active) == len(starred) == 1)
    name, mode, rate = starred[0]
    # xrandr --query only prints hundredths; compare at that exact precision,
    # leaving the existing native SDL display receipt check at full precision.
    expected = Decimal(str(approved_refresh)).quantize(Decimal("0.01"))
    require(active.get(name) == "3440x1440+0+0" and mode == "3440x1440" and Decimal(rate) == expected > 0)


def require_display(connection, approved_refresh, *, timeout):
    display, _, authority, _ = connection
    try:
        # --current avoids hardware re-probing, and no display selection is
        # taken from caller options or discovered by scanning other sessions.
        query = subprocess.run(QUERY, stdin=subprocess.DEVNULL, capture_output=True,
                               env={"LC_ALL": "C", "DISPLAY": display, "XAUTHORITY": str(authority)},
                               timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        raise Blocked(Result.PREFLIGHT) from None
    xwayland_warning = query.stderr == XWAYLAND_WARNING
    require(query.returncode == 0 and (query.stderr == b"" or xwayland_warning))
    verify_display_query(query.stdout, approved_refresh)
    return xwayland_warning
