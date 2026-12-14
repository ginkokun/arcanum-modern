#!/usr/bin/env python3
"""Read-only MRV-736 plan. No launch, mount, activation, packaging or installation."""
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

ENGINE = "dc1f001bc14dad13ca4c3f8ab1a8e4cab89dcdc5"
ROUTE = "ae99801be9bb5f4f2047f5ade7b8536999f303e7417383ee59d2b30b839b2286"
SAVE = "5644c3a1afe4f092f05dd1c4036e839162f360f365ecf0fbf7701d375297b768"
SCOPE = "MRV-736/346/route4/1:east/one-classic-hd-pair"
FLAGS = ("ARC_HD_SLICE", "ARC_BENCH", "ARC_HD_ROUTE", "ARC_HD_AMBIENT_POC")
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "GIT_NO_REPLACE_OBJECTS": "1",
       # Even rev-parse HEAD^{commit} can populate a partial clone. No transports,
       # including file://; the second guard also covers Git without NO_LAZY_FETCH.
       "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "", "GIT_TERMINAL_PROMPT": "0",
       "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_OPTIONAL_LOCKS": "0"}


class Stop(Exception):
    pass


def require(ok, why):
    if not ok:
        raise Stop(why)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique(items):
    result = dict(items)
    require(len(items) == len(result), "duplicate receipt fields")
    return result


def nonfinite(_):
    raise Stop("non-finite number in JSON metadata")


def absolute(s):
    p = Path(s)
    require(p.anchor == "/" and p != Path("/") and str(p) == s and ".." not in p.parts
            and not any(ord(c) < 32 for c in s), "use canonical absolute paths")
    return p


def separate(a, b):
    require(not a.is_relative_to(b) and not b.is_relative_to(a), "overlapping or protected roots")


def directory(p):
    require(p.resolve(strict=True) == p and p.is_dir(), "missing or linked input directory")


def regular(p):
    s = p.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_nlink == 1, "need regular, unlinked file")
    return s


def read(p, limit):
    require(regular(p).st_size <= limit, "oversize input")
    with p.open("rb") as f:
        data = f.read(limit + 1)
    require(len(data) <= limit, "oversize input")
    return data


def metadata(args):
    return subprocess.check_output(args, timeout=10, env=ENV, stderr=subprocess.DEVNULL).decode().strip()


def healthy(path):
    device = metadata(["/usr/bin/findmnt", "-rn", "-o", "SOURCE,FSTYPE", "-T", path])
    require(device == "tmpfs tmpfs" or (device.startswith("/dev/") and "mmcblk" not in device and "\n" not in device),
            "unknown storage or direct SD/MMC mount")


def build(tree, receipt, expected):
    require(metadata(["/usr/bin/git", "-C", tree, "rev-parse", "--show-toplevel",
                      "--verify", "HEAD^{commit}"]) == f"{tree}\n{ENGINE}", "use pinned #41 checkout")
    out = tree/"build/linux-x64-route4"
    directory(out)
    healthy(out)
    cache = read(out/"CMakeCache.txt", 2 << 20)
    require(digest(cache) == receipt["cache_sha256"], "cache differs from pinned receipt")
    lines = cache.decode().splitlines()
    settings = {f"{flag}:BOOL": "ON" for flag in FLAGS}
    settings.update({"CMAKE_BUILD_TYPE:STRING": "RelWithDebInfo",
                     "CMAKE_C_FLAGS:STRING": "-ftls-model=initial-exec",
                     "SDL_WAYLAND:BOOL": "OFF", "SDL_OPENGL:BOOL": "OFF",
                     "CMAKE_HOME_DIRECTORY:INTERNAL": str(tree/"source"),
                     "CMAKE_CACHEFILE_DIR:INTERNAL": str(out)})
    for key, value in settings.items():
        name = key.split(":")[0]
        require([line for line in lines if line.startswith(name+":")] == [key+"="+value],
                f"rebuild: wrong or missing {name}")
    exe = out/"arcanum-ce"
    data = read(exe, 256 << 20)
    require(digest(data) == receipt["binary_sha256"] == expected, "wrong executable digest")
    require(os.access(exe, os.X_OK) and data[:6] == b"\x7fELF\x02\x01" and data[18:20] == b">\0"
            and all(tag in data for tag in (b" diagnostic=route4 ", b"ARC_HD_ROUTE_FILE\0",
                    b"ARC_HD_STORE\0", b"ARC_HD_AMBIENT_POC: experiment only",
                    ENGINE[:12].encode()+b"/RelWithDebInfo\0")), "missing pinned route4 Linux build markers")


def plan(private, seal, expected):
    private = absolute(private)
    # Deny roots must come from the trusted host configuration, not the receipt.
    env = os.environ
    forbidden = [absolute(s) for s in (env["ARD_GAME"], env["ARD_BACKUPS"], *env["ARD_PROTECTED"].split(":"))]
    require(all(p.resolve(strict=False) == p for p in forbidden), "supply canonical host deny roots")
    test = absolute(env["ARD_TEST_ROOT"])
    wt = absolute(env["ARD_WT"])
    for p in (private, test, wt):
        for deny in forbidden:
            separate(p, deny)
    separate(wt, test)
    separate(wt, private)
    separate(test, private)
    directory(private)
    healthy(private)
    require(private.stat().st_uid == os.getuid() and stat.S_IMODE(private.stat().st_mode) == 0o700,
            "require an owner-only private directory (0700)")
    raw = read(private/"receipt.json", 16384)
    require(digest(raw) == seal, "receipt differs from independent pin")
    r = json.loads(raw, object_pairs_hook=unique, parse_constant=nonfinite)
    pins = {"binary_sha256", "cache_sha256", "driver_sha256", "install_sha256", "save_sha256", "corners_version"}
    require(isinstance(r, dict) and set(r) == pins | {"worktree","reference","store","scope","engine","route_sha256","test_root"}
            and (r["scope"],r["engine"],r["route_sha256"],r["test_root"]) == (SCOPE,ENGINE,ROUTE,str(test))
            and r["save_sha256"] == SAVE
            and all(re.fullmatch("[0-9a-f]{64}", r[k]) and r[k] != "0"*64 for k in pins), "require exact one-pair receipt and pins")
    tree, reference, store = (absolute(r[k]) for k in ("worktree","reference","store"))
    require(tree.parent == wt, "require dedicated engine worktree under ARD_WT")
    separate(wt, reference)
    separate(wt, store)
    for a, b in itertools.combinations((tree, private, reference, store, test/"install", test/"snapshots"), 2):
        separate(a, b)
    for p in (tree, reference, store):
        for deny in forbidden:
            separate(p, deny)
        directory(p)
        healthy(p)
    directory(tree/"source")
    directory(test/"install")
    healthy(test/"install")
    regular(test/"install/.ard-test-install")
    require(not os.path.lexists(store/"active"), "source store must remain inactive")
    require(regular(store/".arc-hd-store").st_size == 0, "missing private store marker")
    version = r["corners_version"]
    directory(store/version)
    journal = json.loads(read(store/(version+".json"), 65536), object_pairs_hook=unique, parse_constant=nonfinite)
    target = journal["target"]
    require(digest(json.dumps(target, sort_keys=True, separators=(",",":")).encode()) == version
            and target["recipe"] == "corners" and type(target["schema_version"]) is int and target["schema_version"] == 1
            and type(target["scale"]) is int and target["scale"] == 2
            and len(target["groups"]) == 1 and target["groups"][0][1] == 1,
            "require pinned #346 single-group corners journal")
    key, count = target["groups"][0]
    require(type(count) is int and re.fullmatch("[0-9a-f]{64}", key) and set(journal["hashes"]) == {key}
            and isinstance(journal["hashes"][key], list) and len(journal["hashes"][key]) == 1
            and re.fullmatch("[0-9a-f]{64}", journal["hashes"][key][0]) and journal["hashes"][key][0] != "0"*64, "need a complete image journal")
    directory(store/version/"images")
    require(regular(store/version/"manifest.json").st_size and regular(store/version/"images"/(key+"_0.png")).st_size,
            "incomplete local store")
    scratch = private/"scratch"
    directory(scratch)
    require(scratch.stat().st_uid == os.getuid() and stat.S_IMODE(scratch.stat().st_mode) == 0o700
            and os.access(scratch, os.W_OK) and not any(scratch.iterdir()), "need fresh empty owner-only scratch")
    healthy(scratch)
    build(tree, r, expected)
    # Paths below are guest roles, not host paths, shell substitutions or mount instructions.
    def step(mode):
        hd = mode == "hd"
        variables = {"ARC_HD_STATIC": "1" if hd else "0", "ARC_HD_ACTOR": "0", "ARC_BENCH": "1",
                     "ARC_BENCH_FILE": "{output}/trace.csv", "ARC_HD_ROUTE_FILE": "{output}/route.csv"}
        if hd:
            variables["ARC_HD_STORE"] = "{temporary_store}"
        return dict(cwd="{disposable_install}", argv=["./arcanum-modern"], graphics_mode=mode,
                    clear_inherited_arc=True, env=variables, fresh_layer=True)
    return dict(status="plan_only", scope=SCOPE, engine=ENGINE, receipt_sha256=seal,
                binary_sha256=expected, steps=[step("classic"), step("hd")],
                requires=["independent_local_driver_and_isolation_check", "explicit_owner_approval",
                          "verify_private_pins_and_fresh_layers", "discard_and_verify_after_each"])


def main(args):
    try:
        require(len(args) == 3, "usage: route4-plan.py PRIVATE RECEIPT_SHA256 BINARY_SHA256")
        result = plan(*args)
    except Stop as exc:
        result = dict(status="blocked", reason=str(exc))
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, IndexError, subprocess.SubprocessError):
        result = dict(status="blocked", reason="check host metadata, ARD roots, receipt, store and build inputs")
    print(json.dumps(dict(result, launch_authorized=False, isolation_verified=False), sort_keys=True))
    return 0 if result["status"] == "plan_only" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
