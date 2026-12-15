"""H6: private Windows CPU model smoke and exact, receipt-bound uninstall."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from kit import Parser, Problem, digest, emit, encode, inspect, local, require

LOCK = HERE / "requirements-win312.txt"
SCRIPTS = ("fixture.py", "infer.py", "models.py")
RECEIPT = ".h6-receipt.json"


def runner_pin(folder):
    require(inspect(folder), "provide the H4 runner directory")
    for name in SCRIPTS:
        require(not inspect(folder / name), "restore the H4 scripts")
    return hashlib.sha256(encode({s: digest(folder / s) for s in SCRIPTS})).hexdigest()


def inventory(root):
    """Include empty directories. Never trust names read from a receipt as paths."""
    items = {}

    def walk(folder):
        for path in folder.iterdir():
            directory = inspect(path)
            require(not os.path.ismount(path), "unexpected mount in H6 workspace")
            if path == root / RECEIPT:
                continue
            key = path.relative_to(root).as_posix()
            items[key] = None if directory else digest(path)
            if directory:
                walk(path)

    require(inspect(root) and not os.path.ismount(root), "expected private H6 directory")
    walk(root)
    info = root.stat()
    return dict(schema="arcanum-h6-1", root=str(root), identity=[info.st_dev, info.st_ino],
                files=items)


def uninstall(root, pin):
    receipt = root / RECEIPT
    require(inspect(root) and not inspect(receipt) and digest(receipt) == pin,
            "supply the receipt_sha256 from install, not from disk")
    snapshot = inventory(root)
    require(encode(snapshot) == receipt.read_bytes(),
            "workspace changed; inspect it privately, do not force removal")
    entries = snapshot["files"]
    for key in sorted(entries, key=lambda x: x.count("/"), reverse=True):
        target = root / key
        if entries[key] is None:
            target.rmdir()
        else:
            target.unlink()
    receipt.unlink()
    root.rmdir()
    require(not os.path.lexists(root), "workspace remains; inspect locally")
    emit("uninstalled", paths_left=[], receipt_sha256=pin)


def environment(root):
    # No shell, user site, pip config, shared wheel cache or driver probe.
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "COMSPEC",
                                       "PATHEXT", "SystemDrive") if k in os.environ}
    private = root / "temp"
    private.mkdir()
    for name in ("USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "TMP", "TEMP",
                 "TMPDIR", "XDG_CACHE_HOME"):
        env[name] = str(private)
    env.update(PIP_CONFIG_FILE=os.devnull, CUDA_VISIBLE_DEVICES="-1")
    return env


def provision(root, invoke):
    invoke("venv", sys.executable, "-m", "venv", "--copies", root / "env")
    python = root / "env/Scripts/python.exe"
    invoke("wheels", python, "-m", "pip", "--isolated", "--disable-pip-version-check",
           "--no-cache-dir", "--no-input", "install", "--require-virtualenv",
           "--only-binary=:all:", "--require-hashes", "--no-compile", "-r", LOCK)
    return python


def run(root, args):
    env = environment(root)

    def invoke(label, exe, *argv):
        with (root / f"{label}.log").open("xb") as log:
            try:
                subprocess.run([exe, "-I", "-B", *argv], cwd=root, env=env, check=True,
                               stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                               timeout=900)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
                raise Problem(f"inspect {label}.log locally; do not change the driver") from exc

    for name in SCRIPTS:
        shutil.copyfile(args.runner / name, root / name)
    require(runner_pin(root) == args.runner_sha256, "H4 runner changed while copying")
    model = root / "candidate.onnx"
    shutil.copyfile(args.model, model)
    require(digest(model) == args.model_sha256, "model SHA-256 mismatch; restore trusted file")
    weights = root / "weights.json"
    weights.write_bytes(encode({"gameup": {"path": model.name, "sha256": args.model_sha256}}))
    python = provision(root, invoke)
    # Isolated Python omits the script directory; only add the pinned H4 files.
    bootstrap = ("import sys,runpy; sys.path.insert(0,sys.argv[1]); del sys.argv[:2]; "
                 "runpy.run_path(sys.argv[0],run_name='__main__')")
    invoke("fixture", python, "-c", bootstrap, root, root / "fixture.py", root / "input")
    invoke("inference", python, "-c", bootstrap, root, root / "infer.py", "onnx",
           root / "input", root / "out", "--weights", weights, "--device", "cpu")
    require(digest(model) == args.model_sha256 and runner_pin(root) == args.runner_sha256,
            "runner or model drifted during execution")
    invoke("verify", python, HERE / "verify.py", root)
    return json.loads((root / "verify.log").read_bytes())


def install(root, args):
    args.runner = local(args.runner)
    args.model = local(args.model)
    require(not inspect(args.model) and args.model.suffix.lower() == ".onnx",
            "provide one trusted, local self-contained ONNX file")
    require(runner_pin(args.runner) == args.runner_sha256, "H4 script pin mismatch")
    root.mkdir()
    try:
        result = run(root, args)
    finally:
        # Even a failed pip install or model run needs an uninstall receipt.
        receipt = root / RECEIPT
        with receipt.open("xb") as stream:
            stream.write(encode(inventory(root)))
        emit("cleanup_ready", receipt_sha256=digest(receipt))
    emit("sequence_verified", device="cpu", cuda="not_run", runner_sha256=args.runner_sha256,
         model_sha256=args.model_sha256, lock_sha256=digest(LOCK), **result)


def main():
    parser = Parser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True)
    fingerprint = sub.add_parser("fingerprint")
    fingerprint.add_argument("--runner", type=Path, required=True)
    setup = sub.add_parser("install")
    removal = sub.add_parser("uninstall")
    for cmd in (setup, removal):
        cmd.add_argument("--parent", type=Path, required=True)
    for name in ("runner", "model"):
        setup.add_argument("--" + name, type=Path, required=True)
        setup.add_argument("--" + name + "-sha256", required=True)
    removal.add_argument("--receipt-sha256", required=True)
    args = parser.parse_args()
    if args.command == "fingerprint":
        emit("fingerprint", runner_sha256=runner_pin(local(args.runner)))
        return
    root = local(args.parent / "arcanum-h6")
    if args.command == "uninstall":
        uninstall(root, args.receipt_sha256)
    else:
        require(os.name == "nt" and sys.version_info[:2] == (3, 12) and sys.maxsize > 2**32,
                "use full CPython 3.12 x64 on Windows")
        install(root, args)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        message = {FileExistsError: "choose a fresh private parent; never overwrite",
                   FileNotFoundError: "check H4 scripts, weights, parent and receipt",
                   Problem: str(exc)}
        emit("error", kind=type(exc).__name__,
             error=message.get(type(exc), "inspect private workspace; no force cleanup"))
        sys.exit(2)
