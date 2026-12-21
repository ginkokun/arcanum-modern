"""Run native lifecycle doubles against a separately pinned test-only collector."""
import json
import os
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import shlex
import subprocess as sp
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
# Exact transitive Python dependencies of the independent collector and its
# authored closure fixture, read from reviewed 0833e8d36e3f88294c70657a315739115b6ef927.
COLLECTOR_FILES = {
    "deck_check.py": "fd7ae0db37ea5384178ce37dd1307d9ce1483736ab1f5a2e9d7280435209d640",
    "deck_copy_tree.py": "33331f029ac4b0791f80360c5256c1a93bfd701489a5ad05a1028610c058dec7",
    "deck_guard.py": "530838eab95d0eadcf74d0604445a698897c8c37472bbc49982dd776441a5312",
    "deck_ingress.py": "7e0aa62de178b99e0a4083318b2a818a166dcace238536123d510069fa44b1f7",
    "deck_scenario.py": "aa2590825ea84033b3b2ac41534864f7f83bb41c206dea62bf9eb3ad020a6cca",
    "deck_welcome_evidence.py": "38465290e553691eb2673e81a8d16c492188411cfac77137fcb5cf7c40e3dcca",
    "deck_world_log.py": "cb31ffdfb963b4c50499e28a9c3026031b6a313551ebd7892b0a2648e4946508",
    "s5_movement_admission.py": "751975098ad3ec446401f764055fbb924ce87205a0dc6bd3a5210b8e471074e8",
    "s5_movement_collect.py": "f9381c8ecaa7fa4317bbfe27068ae1609897db17c5f605e908d0ef3c5485c19f",
    "s5_movement_provider_proof.py": "6846cde90b67a89a353116dab30050e6a1bffe0c53e06df5da5b8ca4d84051dc",
    "s5_movement_wire.py": "390455af073b3c6c3d88fe2d17fc2b9da0ee9ed9565e3d85c3270a1839f3c23a",
    "s5_stationary.py": "1f56ea93d20adc0ef2702b376353a3ed8d3088ef83cdec1bfc3f1cc66011d9f0",
    "s5_stationary_boundary.py": "cfaf7220e9e7d585d535fc9a34e8c6b7ef0c7510b98daf553b2bde8be409e295",
    "s5_stationary_wire.py": "603b1c4ef5f60b953a3c5066b81e02360dc4c19540386f4b434b24dca74b03a6",
    "test_s5_movement_admission.py": "f71ca42e14c9f1d4c6795a2a2bf34d0dc849438a3d99d0a33dca2e1ffc01d262",
    "test_s5_movement_integration.py": "7edac69f4bb6b4c1541957a8d69c9038221bd358b9b5e161c3dd060bccdc7597",
}
MS = 1_000_000
SEED = (90226, 84176)
TARGET = (90229, 84143)
TEST_BUILD = "900f573c0f94d3994d87338350b27ffb63f8636b"
TEST_PLAN = b"load\nstill 3\nsurvey\nstill 3\nend\n"
TEST_PLAN_SHA = sha256(TEST_PLAN).hexdigest()
# scenario_mode prints the fixture SDL 59.94f as a promoted float with %.9g.
TEST_MODE = [3440, 1440, 59.9399986]




def native_records(work):
    fixture = Path(__file__).with_name("check_route_dispatch.py").read_text()
    scope = {"__file__": str(Path(__file__).with_name("check_route_dispatch.py"))}
    exec(compile(fixture.split("with tempfile.TemporaryDirectory() as work:")[0],
                 "dispatcher harness setup", "exec"), scope)
    harness = scope["harness"].replace("int main(void)", "static int ordinary_dispatch_test(void)")
    doubles = scope["doubles"]
    hook = "    interrupt_survey();"
    assert doubles.count(hook) == 1
    doubles = doubles.replace(hook, hook + "\n    RouteSurveyGuardResult guarded;\n"
                              "    if (callback_survey(&guarded)) return guarded;")
    declaration = "static void interrupt_survey(void);"
    assert doubles.count(declaration) == 1
    doubles = doubles.replace(declaration, declaration +
                              "\nstatic bool callback_survey(RouteSurveyGuardResult* result);")
    start = doubles.index("static bool route_walk_sector_delta(")
    end = doubles.index("\n}", start) + len("\n}")
    doubles = doubles[:start] + '#include "bench_scenario_route_window.inc"' + doubles[end:]
    # Bind the authored dispatcher build and exact plan bytes. The engine's
    # hash function is a test double; the independent digest is precomputed
    # only for this exact fixture and is never a runtime build attestation.
    build_define = '#define ARC_BENCH_SCENARIO_SHA "0000000000000000000000000000000000000000"'
    assert harness.count(build_define) == 1
    harness = harness.replace(build_define, f'#define ARC_BENCH_SCENARIO_SHA "{TEST_BUILD}"')
    digest_stub = "memset(digest, 77, 32);"
    assert harness.count(digest_stub) == 1
    payload = ", ".join(str(byte) for byte in TEST_PLAN)
    digest = ", ".join(str(byte) for byte in bytes.fromhex(TEST_PLAN_SHA))
    harness = harness.replace(digest_stub,
        f"const unsigned char expected[] = {{ {payload} }};\n"
        f"    const unsigned char expected_sha[] = {{ {digest} }};\n"
        "    assert(n == sizeof(expected) && !memcmp(text, expected, n));\n"
        "    memcpy(digest, expected_sha, sizeof(expected_sha));")
    extras = Path(__file__).with_name("route_lifecycle_callbacks.c").read_text()
    src, exe = work / "lifecycle.c", work / "lifecycle"
    src.write_text(doubles + harness.replace("/* REAL DISPATCHER */", scope["body"]) + extras)
    sp.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c17", "-Wall", "-Wextra", "-Werror",
            "-Wno-unused-function", "-I", ROOT / "source/src", src, "-o", exe], check=True)

    transcript = sp.check_output([exe])
    runs = decode_transcript(transcript)
    for malformed in (transcript[:-1], transcript + b"\xff\n", transcript.replace(b"\n", b"\r\n", 1)):
        try:
            decode_transcript(malformed)
        except (AssertionError, UnicodeDecodeError):
            pass
        else:
            raise AssertionError("invalid fixture transcript framing accepted")
    return runs


def decode_transcript(transcript):
    assert isinstance(transcript, bytes) and transcript.endswith(b"\n") and b"\r" not in transcript
    result = {}
    guards_passed = False
    for line in transcript[:-1].split(b"\n"):
        prefix, payload = line.decode("ascii").split(" ", 1)
        if prefix == "GUARD":
            assert not guards_passed and payload == "six blocked selections"
            guards_passed = True
        elif prefix == "TEST":
            assert payload not in result
            run = result[payload] = []
        else:
            assert prefix in {"CALL", "ARC_TEST_ROUTE_DISPATCH", "ARC_ROUTE_SURVEY", "STATUS"}
            run.append((prefix, payload))
    assert guards_passed
    drill = result.pop("guard_drill")
    assert len(drill) == 6 and all(prefix == "ARC_TEST_ROUTE_DISPATCH"
                                   and json.loads(payload)["event"] == "identity" for prefix, payload in drill)
    assert set(result) == {"A", "none", "concealed", "timeout", "ready", "deadline"}
    return result


def import_independent_collector(work):
    # Verify and import only the local reviewed bytes. A shallow hosted
    # checkout needs no independent commit object or private ref.
    dependencies = work / "collector"
    dependencies.mkdir()
    contents = {}
    for name, digest in COLLECTOR_FILES.items():
        data = (ROOT / "tools/bench" / name).read_bytes()
        assert sha256(data).hexdigest() == digest, f"independent collector dependency changed: {name}"
        contents[name] = data
    for name, data in contents.items():
        (dependencies / name).write_bytes(data)
    sys.path.insert(0, str(dependencies))


def receipt_pairs(values):
    result = {}
    for key, value in values:
        assert key not in result, "duplicate fixture receipt field"
        result[key] = value
    return result


def adapt(rows, wire, *, expected_build, expected_plan):
    """Authored callback boundary. No raw proof, phase or timestamp accepted
    from the production wire. Survey DTO is derived from these fixed doubles;
    this says nothing about runtime survey eligibility or completeness."""
    Event, Step, Survey, Stop = wire.Event, wire.Step, wire.Survey, wire.Stop
    init = last = phase_ns = order_ns = None
    packet = teardown = exit_record = None
    seen = []
    end_ns = status = expected_reason = identity = None
    phase = "init"
    for prefix, payload in rows:
        assert status is None, "record after native status"
        if prefix == "STATUS":
            assert exit_record is not None
            status = int(payload)
            assert status >= 0
            continue
        if prefix == "ARC_ROUTE_SURVEY":
            # The actual dispatcher can flush an outer-stop observation
            # from teardown, after the harness samples semantic End but
            # before the real teardown receipt. Buffer only that boundary.
            assert packet is None
            packet = (prefix + " " + payload + "\n").encode()
            if phase == "end":
                assert teardown is None and exit_record is None
                assert seen[-1].step is Step.STOP and seen[-1].data is Stop.READY_TERM
                assert order_ns is not None and not completed
                seen.append(packet)
            else:
                assert phase == "walk"
            continue
        if prefix == "ARC_TEST_ROUTE_DISPATCH":
            msg = json.loads(payload, object_pairs_hook=receipt_pairs)
            if msg["event"] == "identity":
                assert phase == "init" and identity is None
                assert msg["build_sha"] == expected_build and msg["scenario_sha256"] == expected_plan
                assert msg["driver"] == "x11" and msg["window"] == TEST_MODE[:2]
                assert msg["mode"] == TEST_MODE and all(type(v) is int for v in msg["mode"][:2])
                identity = (msg["build_sha"], msg["scenario_sha256"])
            elif msg["event"] == "teardown":
                assert phase == "end" and teardown is None
                teardown = msg
            else:
                assert msg["event"] == "exit" and teardown is not None and exit_record is None
                exit_record = msg
            continue
        label, stamp, x, y = payload.split()
        stamp, tile = int(stamp), (int(x), int(y))
        assert last is None or stamp >= last
        last = stamp
        if label == "init":
            assert phase == "init" and stamp > 0 and identity is not None
            phase, init = "load", stamp
            continue
        assert init is not None
        elapsed = (stamp - init) // MS
        if label == "load" and phase == "load":
            assert tile == SEED
            phase, phase_ns = "initial_still", stamp
            seen.append(Event(Step.LOAD, elapsed, tile))
        elif label == "still" and phase in {"initial_still", "final_still"}:
            assert stamp - phase_ns >= 3_000 * MS
            phase = "survey" if phase == "initial_still" else "finished"
            seen.append(Event(Step.STILL, elapsed, 3))
        elif label in {"selected", "none", "concealed"} and phase == "survey":
            assert tile == SEED
            reason = {"none": "route_survey_no_candidate", "concealed": "route_survey_hero_concealed"}.get(label)
            phase, phase_ns = ("final_still" if reason else "order"), stamp
            seen.append(Event(Step.SURVEY, elapsed, Survey(True, 0 if label == "concealed" else 1,
                                                          None if reason else TARGET, reason)))
        elif label == "order" and phase == "order":
            assert tile == SEED and stamp - init < 120_000 * MS
            phase, order_ns = "walk", stamp
            seen.append(Event(Step.ORDER, elapsed, (TARGET, True)))
        elif label == "progress" and phase == "walk":
            seen.append(Event(Step.PROGRESS, elapsed, tile))
        elif label == "arrival" and phase == "walk":
            assert stamp - order_ns < 60_000 * MS and tile == TARGET and packet
            seen.extend((Event(Step.ARRIVAL, elapsed, wire.Arrival(tile, (0, 0), False)), packet))
            phase, phase_ns = "final_still", stamp
        elif label in {"walk_timeout", "ready_stop", "deadline_stop"}:
            assert phase == ("final_still" if label == "deadline_stop" else "walk")
            if label == "deadline_stop":
                assert elapsed >= 120_000
                return None  # Out of range terminal is never a clean transcript.
            if label == "walk_timeout":
                assert stamp - order_ns >= 60_000 * MS
            stop = Stop.WALK_TIMEOUT if label == "walk_timeout" else Stop.READY_TERM
            expected_reason = "route_survey_walk_timeout" if label == "walk_timeout" else "own_window_lost_focus"
            seen.append(Event(Step.STOP, elapsed, stop))
            if packet:
                seen.append(packet)
            phase = "stopped"
        else:
            assert label == "end" and phase in {"finished", "stopped"}
            assert stamp - init < 120_000 * MS
            completed = phase == "finished"
            if completed:
                expected_reason = "end"
            phase, end_ns = "end", stamp
    assert phase == "end" and teardown is not None and exit_record is not None and status is not None
    assert teardown["completed"] is completed and exit_record["completed"] is completed
    assert teardown["reason"] == exit_record["reason"] == expected_reason
    assert (status == 0) is completed
    assert exit_record["keyboard"] == exit_record["mouse_buttons"] == 0 and exit_record["save_invoked"] is False
    seen.append(Event(Step.END, (end_ns - init) // MS, wire.NativeEnd(
        exit_record["completed"], exit_record["reason"] == "end", exit_record["keyboard"],
        exit_record["mouse_buttons"], exit_record["save_invoked"])))
    return tuple(seen), wire.ScenarioClock(init, end_ns), status, identity


def verify(runs, wire, fixture_module):
    def fixture_adapt(rows):
        return adapt(rows, wire, expected_build=TEST_BUILD, expected_plan=TEST_PLAN_SHA)

    def bound_collect(provider, ticket, adapted, closure, *, closure_identity):
        # The closure fixture supplies an independent expected identity.
        # This wrapper is a negative-test seam, not a production binding.
        events, clock, status, native_identity = adapted
        if closure_identity != native_identity or closure.scenario_clock != clock or closure.terminal.exit_code != status:
            return wire.Collected("F", wire.Stop.INVALID)
        return wire.collect(provider, ticket, events, closure)

    ready_identity = (TEST_BUILD, TEST_PLAN_SHA)
    for label in ("A", "none", "concealed"):
        rows = runs[label]
        prefix, identity_line = rows[0]
        identity = json.loads(identity_line)
        for malformed in (
            rows[1:],
            [rows[0], *rows],
            [(prefix, json.dumps(identity | {"build_sha": "e" * 40})), *rows[1:]],
            [(prefix, json.dumps(identity | {"scenario_sha256": "f" * 64})), *rows[1:]],
            [(prefix, '{"build_sha":"' + "e" * 40 + '",' + identity_line[1:]), *rows[1:]],
            [(prefix, '{"scenario_sha256":"' + "f" * 64 + '",' + identity_line[1:]), *rows[1:]],
            [(prefix, json.dumps(identity | {"mode": [1280, 720, 30]})), *rows[1:]],
        ):
            try:
                fixture_adapt(malformed)
            except AssertionError:
                pass
            else:
                raise AssertionError(f"{label}: bad native identity accepted")

    ready_rows = runs["ready"]
    packet_index = next(i for i, row in enumerate(ready_rows) if row[0] == "ARC_ROUTE_SURVEY")
    packet = ready_rows[packet_index]
    assert ready_rows[packet_index-1][1].startswith("end ")
    assert json.loads(ready_rows[packet_index+1][1])["event"] == "teardown"
    for malformed in (
        ready_rows[:packet_index] + [packet] + ready_rows[packet_index:],
        ready_rows[:packet_index] + [ready_rows[packet_index+1], packet] + ready_rows[packet_index+2:],
        runs["none"][:-2] + [packet] + runs["none"][-2:],
        runs["concealed"][:-2] + [packet] + runs["concealed"][-2:],
    ):
        try:
            fixture_adapt(malformed)
        except AssertionError:
            pass
        else:
            raise AssertionError("malformed walk packet placement was accepted")

    def wrong_receipts(rows, reason):
        result = []
        for prefix, payload in rows:
            if prefix == "ARC_TEST_ROUTE_DISPATCH":
                receipt = json.loads(payload)
                if receipt["event"] in {"teardown", "exit"}:
                    payload = json.dumps(receipt | {"reason": reason})
            result.append((prefix, payload))
        return result

    for label, wrong_reason in (("A", "own_window_lost_focus"), ("none", "own_window_lost_focus"),
                                ("concealed", "own_window_lost_focus"), ("timeout", "own_window_lost_focus"),
                                ("ready", "route_survey_walk_timeout")):
        try:
            fixture_adapt(wrong_receipts(runs[label], wrong_reason))
        except AssertionError:
            pass
        else:
            raise AssertionError(f"{label}: agreeing but wrong receipts were accepted")

    fixture = fixture_module.CollectorTests()
    fixture.setUp()
    try:
        with fixture.reserved() as (provider, ticket):
            expected = {"A": "A", "none": "C", "concealed": "C", "timeout": "E", "ready": "D"}
            for label, code in expected.items():
                adapted = fixture_adapt(runs[label])
                events, clock, status, _ = adapted
                closure = fixture.closure(ticket, scenario_clock=clock,
                                          terminal=wire.Terminal(status, teardown_observed=True))
                assert (status == 0) == (code in {"A", "C"})
                result = bound_collect(provider, ticket, adapted, closure, closure_identity=ready_identity)
                assert result.outcome == code, (label, result)
                assert (result.final is not None) == (code == "A")
                if label == "ready":
                    assert result.reason is wire.Stop.READY_TERM
                if label == "A":
                    for wrong_identity in (("e" * 40, TEST_PLAN_SHA), (TEST_BUILD, "f" * 64)):
                        assert bound_collect(provider, ticket, adapted, closure,
                                             closure_identity=wrong_identity).outcome == "F"
                    for wrong_closure in (
                        replace(closure, scenario_clock=replace(clock, scenario_begin_ns=clock.scenario_begin_ns-1)),
                        replace(closure, scenario_clock=replace(clock, script_end_ns=clock.script_end_ns+1)),
                        replace(closure, terminal=replace(closure.terminal, exit_code=1)),
                        replace(closure, cleanup=replace(closure.cleanup, copy_same=False)),
                    ):
                        assert bound_collect(provider, ticket, adapted, wrong_closure,
                                             closure_identity=ready_identity).outcome == "F"
                    for wrong in (events[:3] + events[4:], events[:4] + (events[3],) + events[4:],
                                  events[:4] + (events[6],) + events[4:]):
                        assert wire.collect(provider, ticket, wrong, closure).outcome == "F"
                    for contradiction in (
                        replace(closure, terminal=replace(closure.terminal, teardown_observed=False)),
                        replace(closure, terminal=replace(closure.terminal, exit_code=1)),
                        replace(closure, cleanup=replace(closure.cleanup, copy_same=False)),
                    ):
                        assert wire.collect(provider, ticket, events, contradiction).outcome == "F"
            assert fixture_adapt(runs["deadline"]) is None
    finally:
        fixture.doCleanups()


with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    runs = native_records(work)
    import_independent_collector(work)
    import s5_movement_collect as wire
    import test_s5_movement_integration as fixture_module

    verify(runs, wire, fixture_module)
print("trusted authored callbacks: A, both C, strict 3/60/120 native boundaries, first stop and closure")
