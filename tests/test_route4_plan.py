"""Synthetic-only contract tests. Optional argument: clean #41 worktree with its real build."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from unittest.mock import patch

cli = Path(__file__).resolve().parents[1]/"tools/deck/route4-plan.py"
api = runpy.run_path(str(cli))
sha = lambda data: hashlib.sha256(data).hexdigest()
encode = lambda data: json.dumps(data, sort_keys=True, separators=(",",":")).encode()
real = len(sys.argv) == 2

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    private, reference, store, test = (root/name for name in ("private","reference","store","test"))
    for p in (private, private/"scratch", reference, store, test/"install"):
        p.mkdir(mode=0o700,parents=True)
    (test/"install/.ard-test-install").touch()
    (store/".arc-hd-store").touch()
    target = dict(recipe="corners",schema_version=1,scale=2,groups=[["a"*64,1]])
    version = sha(encode(target))
    (store/version/"images").mkdir(parents=True)
    (store/version/"manifest.json").write_text("{}")
    image = store/version/"images"/("a"*64+"_0.png")
    image.write_bytes(b"fixture presence only, never opened or loaded")
    (store/(version+".json")).write_bytes(encode(dict(target=target, hashes={"a"*64:["f"*64]})))
    tree = Path(sys.argv[1]).resolve(strict=True) if real else root/"wt/check"
    out = tree/"build/linux-x64-route4"
    binary, cache = out/"arcanum-ce", out/"CMakeCache.txt"
    if not real:
        out.mkdir(parents=True)
        (tree/"source").mkdir()
        binary.write_bytes(b"\x7fELF\x02\x01" + bytes(12) + b">\0 diagnostic=route4 ARC_HD_ROUTE_FILE\0"
                           b"ARC_HD_STORE\0ARC_HD_AMBIENT_POC: experiment only dc1f001bc14d/RelWithDebInfo\0")
        binary.chmod(0o700)
        cache.write_text("".join(f"{k}:BOOL=ON\n" for k in api["FLAGS"])+
                         "CMAKE_BUILD_TYPE:STRING=RelWithDebInfo\nCMAKE_C_FLAGS:STRING=-ftls-model=initial-exec\n"
                         f"SDL_WAYLAND:BOOL=OFF\nSDL_OPENGL:BOOL=OFF\nCMAKE_HOME_DIRECTORY:INTERNAL={tree}/source\n"
                         f"CMAKE_CACHEFILE_DIR:INTERNAL={out}\n")
    receipt = dict(worktree=str(tree), reference=str(reference), store=str(store), test_root=str(test),
                   scope=api["SCOPE"],engine=api["ENGINE"],route_sha256=api["ROUTE"],corners_version=version,
                   driver_sha256="b"*64,install_sha256="c"*64,save_sha256=api["SAVE"],
                   binary_sha256=sha(binary.read_bytes()),cache_sha256=sha(cache.read_bytes()))
    cfg = dict(ARD_WT=str(tree.parent),ARD_GAME=str(root/"player"),ARD_BACKUPS=str(root/"backups"),
               ARD_TEST_ROOT=str(test),ARD_PROTECTED=str(root/"denied"))

    def check(ok=False, *, config=cfg, seal=None, pin=None, src=api["ENGINE"], device="/dev/nvme0n1", **changes):
        doc = dict(receipt,**changes)
        raw = encode(doc)
        (private/"receipt.json").write_bytes(raw)
        args = [str(private),seal or sha(raw),pin or doc["binary_sha256"]]
        if real:
            proc = subprocess.run([sys.executable,"-IB",cli,*args],env=config,capture_output=True,text=True)
            assert not proc.stderr, proc.stderr
            code, output = proc.returncode, proc.stdout
        else:
            def command(argv):
                if argv[0] == "/usr/bin/git":
                    return f"{tree}\n{src}"
                assert argv[0] == "/usr/bin/findmnt"
                return device
            buf = io.StringIO()
            with patch.dict(os.environ,config,clear=True), patch.dict(api["main"].__globals__, metadata=command), \
                    contextlib.redirect_stdout(buf):
                code = api["main"](args)
            output = buf.getvalue()
        data = json.loads(output)
        assert code == (0 if ok else 1) and data["status"] == ("plan_only" if ok else "blocked"), data
        assert not data["launch_authorized"] and not data["isolation_verified"]
        assert str(root) not in output and str(tree) not in output and version not in output
        assert ("steps" in data) == ok
        return data

    plan = check(True)
    assert plan == check(True)
    a, b = plan["steps"]
    assert a["graphics_mode"] == "classic" and "ARC_HD_STORE" not in a["env"]
    assert b["graphics_mode"] == "hd" and b["env"]["ARC_HD_STORE"] == "{temporary_store}"
    assert a["env"]["ARC_HD_STATIC"] == "0" and b["env"]["ARC_HD_STATIC"] == "1"
    for step in (a,b):
        assert step["argv"] == ["./arcanum-modern"] and step["env"]["ARC_HD_ACTOR"] == "0"
        assert step["fresh_layer"] and step["clear_inherited_arc"]
    check(seal="1"*64)
    check(pin="2"*64)
    check(engine="a"*40)
    check(cache_sha256="3"*64)
    check(scope="full-route")
    check(save_sha256="d"*64)
    check(route_sha256="e"*64)
    check(command="never")
    check(reference=str(private/"scratch"))
    check(store=str(test/"install"))
    check(config=dict(cfg,ARD_PROTECTED=str(private)))
    check(config=dict(cfg,ARD_BACKUPS=str(store)))
    check(config=dict(cfg,ARD_GAME=str(test)))
    check(config=dict(cfg,ARD_PROTECTED=""))
    (root/"alias").symlink_to(private)
    check(config=dict(cfg,ARD_GAME=str(root/"alias")))
    image.rename(store/"removed")
    check()
    (store/"removed").rename(image)
    for field in (dict(schema_version=True), dict(scale=2.0), dict(scale=float("nan")), {}):
        bad = dict(target,**field)
        tag = sha(encode(bad))
        # Never change an input tree outside this synthetic store.
        if tag != version:
            (store/version).rename(store/tag)
        journal = store/(tag+".json")
        before = journal.read_bytes() if journal.exists() else None
        journal.write_bytes(encode(dict(target=bad,hashes={"a"*64:["0"*64 if not field else "f"*64]})))
        check(corners_version=tag)
        if tag != version:
            (store/tag).rename(store/version)
        if before is not None:
            journal.write_bytes(before)
    (store/"active").touch()
    check()
    (store/"active").unlink()
    (private/"scratch").rmdir()
    (private/"scratch").symlink_to(reference)
    check()
    (private/"scratch").unlink()
    (private/"scratch").mkdir(mode=0o700)
    assert not list((private/"scratch").iterdir())
    # Real Git regression: peeling a missing commit must not populate a partial clone.
    # Only the disposable file:// origin below exists; no host remotes or network.
    origin, peer = root/"origin", root/"partial"
    def git(path, *args):
        return subprocess.check_output(["/usr/bin/git", "-C", path, "-c", "user.name=probe",
                                        "-c", "user.email=probe@example.invalid", *args],
                                       env=api["ENV"], text=True).strip()
    for repo in (origin, peer):
        repo.mkdir()
        git(repo, "init", "-q")
    git(origin, "config", "uploadpack.allowFilter", "true")
    git(origin, "commit", "-qm", "test", "--allow-empty")
    git(peer, "remote", "add", "origin", origin.as_uri())
    git(peer, "config", "remote.origin.promisor", "true")
    git(peer, "config", "remote.origin.partialclonefilter", "blob:none")
    (peer/".git/HEAD").write_text(git(origin,"rev-parse","HEAD")+"\n")
    def snapshot():
        return {p: sha(p.read_bytes()) if p.is_file() else None for p in peer.rglob("*")}
    before = snapshot()
    try:
        api["build"](peer,receipt,receipt["binary_sha256"])
    except subprocess.CalledProcessError:
        pass
    else:
        raise AssertionError("missing commit accepted")
    assert snapshot() == before
    if not real:
        check(src="0"*40)
        check(device="/dev/mmcblk0p1")
        original = cache.read_bytes()
        for flag in api["FLAGS"]:
            cache.write_bytes(original.replace(f"{flag}:BOOL=ON".encode(),f"{flag}:BOOL=OFF".encode()))
            check(cache_sha256=sha(cache.read_bytes()))
        cache.write_bytes(original)
        binary.write_bytes(binary.read_bytes().replace(b"route4",b"route3"))
        check(binary_sha256=sha(binary.read_bytes()))
    assert not list((private/"scratch").iterdir()) and not (store/"active").exists()
    print(json.dumps(dict(event="route4_plan_test_pass",real_engine_build=real,launched=False)))
