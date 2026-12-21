"""Unwired provider proofs for MRV-796. No launch, log creation or host path reads."""
import json
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import PurePosixPath

from s5_movement_admission import M13, MovementAdmission, _hex, _require
from s5_stationary import (M4_NORMALIZED_WORLDUPDATES, NATIVE_DEADLINE_MS, PHASE_LIMIT_MS,
                           BackupProof, Blocked, Result, native_plan, valid_fidget_summary)
from s5_stationary_boundary import locked_state
from s5_stationary_wire import pairs

M13_TREE = "c707fb244acdc73e0d5dc1796548136d649835c1"
LOG_DIRECTORY = "/private/route-diagnostics"
COPY_DIRECTORY = "/private/modules"
LOGS = (LOG_DIRECTORY + "/pathfinding.log", LOG_DIRECTORY + "/pathfinding.previous.log")
# These are existing logger selectors, NOT a mode selection for the new route.
LOG_SELECTORS = ("ARC_BENCH_ROUTE_PROBE", "ARC_BENCH_ROUTE_CONTROL")


def _int(value):
    return type(value) is int


def _approved_backup(report):
    if report.get("copy_same") is True:
        return report.get("copy_outcome") == "unchanged" and "copy_backup" in report and report["copy_backup"] is None
    if report.get("copy_same") is not False or report.get("copy_outcome") != "verified_worldupdates_backup":
        return False
    row = report.get("copy_backup")
    fields = {"pinned_copied", "generated_files", "active_packages", "matched_overlay_members",
              "recorded_operations", "normalized"}
    if type(row) is not dict or set(row) != fields | {"matches_m4"}:
        return False
    proof = BackupProof(**{name: row[name] for name in fields})
    return proof.valid() and row["matches_m4"] is (proof.normalized == M4_NORMALIZED_WORLDUPDATES)


@dataclass(frozen=True)
class ReviewPins:
    """Trusted local handoff only; no reader/issuer for real approvals is provided."""
    m13_report_sha256: str
    m13_plan_sha256: str
    probe_build_sha: str
    probe_plan_sha256: str


@dataclass(frozen=True)
class PathLogMapping:
    container_paths: tuple[PurePosixPath, PurePosixPath]
    owned_paths: tuple[PurePosixPath, PurePosixPath]


def verify_m13_report(raw, pins):
    """Check separately pinned bytes from the known stationary CLI, not an engine log line."""
    _require(type(pins) is ReviewPins and _hex(pins.m13_report_sha256, 64) and _hex(pins.m13_plan_sha256, 64)
             and type(raw) is bytes and 0 < len(raw) <= 16_384
             and sha256(raw).hexdigest() == pins.m13_report_sha256)
    try:
        report = json.loads(raw.decode("ascii"), object_pairs_hook=pairs)
    except (ValueError, RecursionError, Blocked):
        raise Blocked(Result.PREFLIGHT) from None
    _require(type(report) is dict)
    identity = report.get("identity")
    _require(type(identity) is dict and identity.get("m12") == M13 and identity.get("tree") == M13_TREE
             and identity.get("bench") is True and identity.get("hd") is True)
    _require(all(_int(report.get(key)) and report[key] == 0 for key in ("result", "exit_code")))
    _require(all(key in report and report[key] is None for key in ("first_stop", "first_term", "signal")))
    _require(all(report.get(key) is True for key in (
        "launch", "attach_attempted", "reserved", "local_provider_verified", "teardown",
        "native_teardown_observed", "source_same", "live_same", "copy_removed", "owned_process_removed")))
    _require(all(report.get(key) is False for key in ("timed_out", "trailing_protocol_error")))
    requested, elapsed = report.get("requested_ms"), report.get("elapsed_ms")
    _require(_int(requested) and _int(elapsed) and requested == PHASE_LIMIT_MS
             and requested <= elapsed < NATIVE_DEADLINE_MS
             and sha256(native_plan(requested)).hexdigest() == pins.m13_plan_sha256)
    _require(valid_fidget_summary(report.get("fidget_onsets"), report.get("first_fidget_elapsed_ms"))
             and _approved_backup(report))


@contextmanager
def reserved_in_owned_state(deck, args, *, m13_report, read_review_pins):
    """Synthetic integration only. The borrowed state fd expires with the canonical heavy lock.

    The authority reader receives only the locked state fd, not the report,
    and must bring pins from independent reviewed approval. No real approval
    source is wired here and the report cannot supply or update these pins.
    """
    with locked_state(deck, args) as state:
        pins = read_review_pins(state)
        verify_m13_report(m13_report, pins)
        provider = MovementAdmission(state, m13_plan_sha256=pins.m13_plan_sha256,
                                     probe_build_sha=pins.probe_build_sha, probe_plan_sha256=pins.probe_plan_sha256)
        try:
            reservation = provider.reserve_probe()
            confirmed = read_review_pins(state)
            _require(type(confirmed) is ReviewPins and confirmed == pins)
            provider._verify_probe(reservation)
            yield provider, reservation
        finally:
            provider._invalidate()  # Even if the same fd number later names the same state inode.


def _path(raw):
    _require(type(raw) is str and "\0" not in raw and raw.startswith("/"))
    path = PurePosixPath(raw)
    _require(path.anchor == "/" and str(path) == raw and ".." not in path.parts)
    return path


def _overlap(a, b):
    return a.is_relative_to(b) or b.is_relative_to(a)


def verify_stock_log_mapping(inspect, owned_case, real_saves, *, bench_linux_verified):
    """Lexical proof of the existing logger's private destinations; no file/OCI side effects.

    An effective mount/inode proof and the new mode's approved flag binding
    are still required by a future real provider. This verifier never builds
    argv, sets flags, opens logs or chooses a scenario.
    """
    _require(bench_linux_verified is True and type(inspect) is dict)
    case, live = _path(owned_case), _path(real_saves)
    _require(not _overlap(case, live))
    config, mounts = inspect.get("Config"), inspect.get("Mounts")
    _require(type(config) is dict and type(config.get("Env")) is list and type(mounts) is list)
    selectors = {}
    for arg in config["Env"]:
        _require(type(arg) is str)
        key, sep, value = arg.partition("=")
        if key in LOG_SELECTORS:
            _require(sep == "=" and key not in selectors)
            selectors[key] = value
    _require(list(selectors.values()).count("1") == 1)

    diagnostics, modules = _path(LOG_DIRECTORY), _path(COPY_DIRECTORY)
    expected = {diagnostics: case / "diagnostics", modules: case / "modules"}
    seen = set()
    for mount in mounts:
        _require(type(mount) is dict)
        destination = _path(mount.get("Destination"))
        if any(_overlap(destination, root) for root in expected):
            _require(destination in expected and destination not in seen and mount.get("Type") == "bind"
                     and mount.get("RW") is True and _path(mount.get("Source")) == expected[destination])
            seen.add(destination)
    _require(seen == set(expected))

    paths = tuple(diagnostics.joinpath(_path(log).name) for log in LOGS)
    _require(all(path.is_relative_to(diagnostics) and not path.is_relative_to(modules) for path in paths))
    host_paths = tuple(expected[diagnostics] / path.name for path in paths)
    _require(all(not _overlap(path, expected[modules]) and not _overlap(path, live) for path in host_paths))
    return PathLogMapping(paths, host_paths)
