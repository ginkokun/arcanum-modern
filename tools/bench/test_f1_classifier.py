"""Authored C7 + A–G/T1–T6/O1–O7 cases, no game/runner execution."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import re
import subprocess
import tempfile
import unittest

import f1_classifier as f


def plan():
    p = dict(engine_sha="1"*40, classifier_sha="2"*40, admission_sha256="3"*64,
             scenario="load\nstill 10\nend\n", digests={k:"4"*64 for k in f.DIGESTS},
             environment_sha256_without_ambient_and_stats="5"*64, display_sha256="6"*64,
             output="display-1", power="AC", window_mode="borderless", s5_sha256="7"*64)
    return p


def mark(prefix, **row):
    return prefix + " " + json.dumps(row) + "\n"


def snapshot(event, **values):
    return mark("ARC_F1_SNAPSHOT", event=event, scene=1, **({k:0 for k in f.COUNTERS} | values))


def boundary(event, step, **values):
    index = ("load", "still", "end").index(step)
    return mark("ARC_SCENARIO", event=event, step=step, index=index,
                generation=0 if event=="step_start" and step=="load" else 1,
                origin=[242860,-3487680], zoom=2, logical=[1720,720], scrolling=0,
                **({k:0 for k in ("requested", "shown", *f.FALLBACKS)} | values))


def identity(p):
    return mark("ARC_SCENARIO", event="identity", build_sha=p["engine_sha"], driver="x11", mode=[3440,1440,60],
                window=[3440,1440], scenario_sha256=hashlib.sha256(p["scenario"].encode()).hexdigest())


def exit_marker(code, reason, **kw):
    return mark("ARC_SCENARIO", event="exit", outcome="scenario_exit" if code==0 else "invalid", reason=reason,
                **(dict(keyboard=0, mouse_buttons=0, player_quit=False) | kw))


def ambient(reasons, *, palette=0, sampled=0, tinted=0):
    rows=[]
    for i,r in enumerate(reasons,1):
        last=i == len(reasons)
        rejects={k:0 for k in ("flags", "override", "palette", "missing", "geometry", "target", "clipped", "masked")}
        rejects["palette"]=palette if last else 0
        samples=sampled if last else 0
        rows.append(json.dumps(dict(event="ambient_world", serial=i, requested=int(r!=0), hd=int(r==1), reason=r,
                    attempts=samples+rejects["palette"], rejected=rejects, sampled=samples,
                    tinted=tinted if last else 0, peak_backing_bytes=0)) + "\n")
    return "".join(rows)


def launch(mode="OFF", *, p=None, code=0, reason="end", reasons=(1,1), palette=None, sampled=None, tinted=None,
           complete=True, started=False, owner="default", group_count=2):
    p = p or plan()
    if palette is None: palette = int(mode=="OFF")
    if sampled is None: sampled = int(mode=="ON")
    if tinted is None: tinted = int(mode=="ON")
    if owner=="default": owner = "visible" if mode=="OFF" else None
    a = dict(mode=mode, exit_code=code, stderr=ambient((1,*reasons) if complete else reasons,
                     palette=palette if complete else 0, sampled=sampled if complete else 0, tinted=tinted if complete else 0), stderr_retained=True,
             environment=dict(zip(f.ENV, ("1","1","/run/bench-scenario","1","1","0" if mode=="OFF" else "1","1",None,None))),
             before=p["digests"].copy(), after=p["digests"].copy(), s5_before=p["s5_sha256"], s5_after=p["s5_sha256"],
             guards={k:True for k in ("isolated","stationary","focus","display_unchanged","no_other_input","no_census","copy_verified")},
             object="obj-1", group_count=group_count, owner_view=owner)
    a.update({k:p[k] for k in ("engine_sha","admission_sha256","environment_sha256_without_ambient_and_stats","display_sha256","output","power","window_mode")})
    prefix=identity(p)+boundary("step_start","load")+snapshot("confirmed_load")
    if complete or started:
        # An ON first world check must have seen HD before the hold. Native
        # generation counts and F1 scene counters are distinct streams.
        initial=dict(requested=1,shown=1)
        prefix += boundary("step_end","load",**initial)+boundary("step_start","still",**initial)+snapshot("hold_start",presents=1,**initial)
    if complete:
        d = dict(presents=1+len(reasons), requested=1+sum(r!=0 for r in reasons), shown=1+reasons.count(1),
                 palette=palette,sampled=sampled,tinted=tinted)
        d.update({k:reasons.count(r) for r,k in f.REASONS.items()})
        prefix += snapshot("hold_end", **d)
        if code==0:
            final={k:d[k] for k in ("requested","shown",*f.FALLBACKS)}
            prefix += boundary("step_end","still",**final)+boundary("step_start","end",**final)+boundary("step_end","end",**final)
    a["stdout"] = prefix + exit_marker(code, reason)
    return a


def run(*launches):
    return f.classify(dict(schema=1, plan=plan(), launches=list(launches)))


class ClassifierTests(unittest.TestCase):
    def expect(self, row, status, *launches, next=None):
        actual=run(*launches)
        self.assertEqual((actual["row"], actual["result"]),(row,status),actual)
        if next: self.assertEqual(actual["next"],next,actual)
        return actual

    def test_A_guard_precedes_missing_logs_and_counters(self):
        for code in (86,87):
            a=launch(); a.update(exit_code=code,stdout=None,stderr=None)
            self.expect("A","FAIL",a,next="code")

    def test_B_all_setup_reasons(self):
        for reason in f.ENTRY:
            a=launch(complete=False,code=1,reason=reason);a["stdout"]=exit_marker(1,reason)
            self.expect("B","NOT_ADMITTED",a,next="fix_then_retry_same_mode")

    def test_C_no_exit_or_crash_retry_once(self):
        a=launch();a["stdout"]=a["stdout"].split("ARC_SCENARIO {\"event\": \"exit\"")[0]; a["exit_code"]=-11
        self.expect("C","INVALID",a,next="retry_same_mode")
        self.expect("C","INVALID",a,a,next="architect")
        b=launch();b["exit_code"]=-11;self.expect("C","INVALID",b)

    def test_D_disturbances_and_complete_changed_not_E(self):
        for reason in f.DISTURBANCE:
            self.expect("D","INVALID",launch(complete=False,code=1,reason=reason),next="fix_then_retry_same_mode")
        self.expect("D","INVALID",launch(),launch("ON",code=1,reason="gameplay_generation_zoom_or_hd_changed"),next="fix_then_retry_same_mode")

    def early(self, mode, reasons, **kw):
        return launch(mode, complete=False, code=1, reason="invalid_gameplay_generation_zoom_or_hd", reasons=reasons, **kw)

    def test_T1_missing_off_invalid_truncated_oversize_or_bad_ambient(self):
        cases=[]
        for text in (None,"",'{"event":"ambient_invalid","reason":-1}\n', ambient((1,))[:-1], ambient((1,))+ambient((1,)), ambient((1,)*8193)):
            a=self.early("ON",(1,));a["stderr"]=text;cases.append(a)
        a=self.early("ON",(1,));a["environment"]["ARC_HD_AMBIENT_STATS"]="0";cases.append(a)
        a=self.early("ON",(1,));a["stderr_retained"]=False;cases.append(a)
        for a in cases:
            self.expect("T1","INCONCLUSIVE",launch(),a,next="retry_same_mode")
        a=cases[0];self.expect("T1","INCONCLUSIVE",launch(),a,a,next="architect")
        self.assertEqual(len(f.ambient(ambient((1,)*8192),True,"1")),8192)
        off=self.early("OFF",(1,));off["stderr"]=None;self.expect("T1","INCONCLUSIVE",off)

    def test_partial_final_ambient_marker_never_passes_or_falsely_fails_early(self):
        tail='{"event":"ambi'
        early=self.early("ON",(3,));early["stderr"]+=tail
        out=self.expect("T1","INCONCLUSIVE",launch(),early,next="retry_same_mode")
        self.assertEqual(out["reason"],"ambient_truncated")
        complete=launch("ON");complete["stderr"]+=tail
        out=self.expect("INVALID_EVIDENCE","INVALID",launch(),complete)
        self.assertIn("ambient_truncated",out["reason"])
        for marker in ('{"event":"ambient_world"','{"event":"ambient_invalid"'):
            for i in range(1,len(marker)+1):
                with self.subTest(marker=marker,i=i):
                    with self.assertRaisesRegex(f.Invalid,"ambient_truncated"):
                        f.ambient(ambient((1,))+marker[:i],True,"1")
        # A supporting log fault cannot erase a complete authoritative failure.
        for row,kw in [("4",dict(reasons=(9,1))),("5",dict(reasons=(3,1))),("6",dict(palette=1))]:
            a=launch("ON",code=1,reason="no_hd_present_in_step",**kw);a["stderr"]+=tail
            self.assertEqual(self.expect(row,"FAIL",launch(),a)["ambient_problem"],"ambient_truncated")

    def test_partial_final_stdout_owned_marker_is_invalid(self):
        for tail in ("ARC_F1_SNAP","ARC_SCENAR"):
            a=launch("ON");a["stdout"]+=tail
            out=self.expect("INVALID_EVIDENCE","INVALID",launch(),a)
            self.assertEqual(out["reason"],"truncated_or_malformed_marker")
        for marker in ("ARC_F1_SNAPSHOT ","ARC_SCENARIO "):
            for i in range(1,len(marker)+1):
                with self.subTest(marker=marker,i=i):
                    with self.assertRaisesRegex(f.Invalid,"truncated_or_malformed_marker"):
                        f.wire(launch()["stdout"]+marker[:i])
        # Unlike supporting stderr, a damaged authoritative stdout sequence
        # does not prove a valid complete C7 failure; the last marker is cut.
        a=launch("ON",code=1,reason="no_hd_present_in_step",reasons=(9,1))
        a["stdout"]+="ARC_SCENAR"
        self.expect("INVALID_EVIDENCE","INVALID",launch(),a)
        # Guard exit has highest precedence even with a partial native marker.
        a=launch();a["exit_code"]=86;a["stdout"]="ARC_F1_SNAP"
        self.expect("A","FAIL",a)

    def test_non_owned_stdout_and_stderr_lines_are_not_marker_tails(self):
        a=launch("ON")
        a["stdout"]+="ARC_TEST_ROUTE_DISPATCH unrelated notice\nordinary engine notice"
        a["stderr"]+='{"event":"ambiguous_input"}\n{"event":"renderer_closed"}'
        self.expect("8","PASS",launch(),a)

    def test_T2_memory_both_modes_even_with_other_early_reasons(self):
        a=self.early("OFF",(9,3));self.expect("T2","FAIL",a)
        self.assertTrue(self.expect("INVALID_EVIDENCE","INVALID",a,launch())["prior_definitive_failure"])
        self.expect("T2","FAIL",launch(),self.early("ON",(9,1)))

    def test_T3_off_setup_on_fail(self):
        for r in (3,4,5,8):
            self.expect("T3","FAIL",launch(),self.early("ON",(2,r)),next="code")
            self.expect("T3","INVALID",self.early("OFF",(r,)),next="fix_then_retry_same_mode")

    def test_T4_incomplete(self):
        self.expect("T4","INCONCLUSIVE",launch(),self.early("ON",(2,2)),next="retry_same_mode")
        self.expect("T4","INVALID",self.early("OFF",(2,)),next="fix_then_retry_same_mode")

    def test_T5_no_requests(self):
        self.expect("T5","INCONCLUSIVE",self.early("OFF",(0,)))
        self.expect("T5","INCONCLUSIVE",launch(),self.early("ON",(0,)))

    def test_T6_view_or_setup_and_changed_reason(self):
        self.expect("T6","INVALID",self.early("OFF",(1,2)))
        self.expect("T6","INCONCLUSIVE",launch(),self.early("ON",(1,2)))
        for reasons,row,status in [((1,2),"T6","INCONCLUSIVE"),((9,),"T2","FAIL"),((3,),"E","INVALID"),((2,),"E","INVALID"),((0,),"E","INVALID")]:
            a=launch("ON",complete=False,started=True,code=1,reason="gameplay_generation_zoom_or_hd_changed",reasons=reasons)
            self.expect(row,status,launch(),a)

    def test_F_coverage_retry_once(self):
        a=launch(complete=False,started=True,code=1,reason="f1_hold_coverage_invalid")
        self.expect("F","INVALID",a,next="retry_same_mode")
        self.expect("F","INVALID",a,a,next="architect")

    def test_O1_to_O7_and_off_owner(self):
        self.expect("O1","INVALID",launch(reasons=(0,1)))
        self.expect("O2","INVALID",launch(reasons=(9,1)),next="stop_setup")
        a=launch(reasons=(2,1)); self.expect("O3","INVALID",a,next="settle_then_retry_same_mode")
        self.expect("O4","INVALID",a,a,next="stop_setup")
        for r in (3,4,5,8): self.expect("O4","INVALID",launch(reasons=(r,1)))
        self.expect("O5","SCENE_NOT_APPLICABLE",launch(palette=0),next="architect")
        a=launch(palette=0);a["stderr"]=None;self.expect("O5","SCENE_NOT_APPLICABLE",a,next="architect")
        self.expect("O6","RE_PICK",launch(sampled=1,group_count=1),next="repick")
        self.expect("O7","OFF_SUITABLE",launch(),next="on_entry_record")
        self.expect("O7","OFF_SUITABLE",launch(sampled=1,group_count=2),next="on_entry_record")
        self.expect("O7","OFF_SUITABLE",launch(owner=None),next="owner_off_look")
        self.expect("O7","RE_PICK",launch(owner="not_visible"),next="repick")
        self.expect("INVALID_EVIDENCE","INVALID",launch(owner=None),launch("ON"))

    def test_G_C7_complete_holds_failure_precedence(self):
        for row,kwargs in [("4",dict(reasons=(9,1),sampled=0,tinted=0)),("5",dict(reasons=(3,1),sampled=0,tinted=0)),("6",dict(palette=1,sampled=0,tinted=0))]:
            a=launch("ON",code=1,reason="no_hd_present_in_step",**kwargs)
            self.expect(row,"FAIL",launch(),a,next="code")
            a["stderr"]='{ "event": "ambient_invalid", "reason": 6 }\n'
            self.assertIsNotNone(self.expect(row,"FAIL",launch(),a)["ambient_problem"])
        for reason in (2,3,4,5,8):
            self.expect("5","FAIL",launch(),launch("ON",code=1,reason="no_hd_present_in_step",reasons=(reason,1),sampled=0,tinted=0))
        self.expect("G","FAIL",launch(),launch("ON",code=1,reason="no_hd_present_in_step",sampled=0,tinted=0))
        self.expect("ON_SETUP","INVALID",launch(),launch("ON",reasons=(0,1)),next="retry_pair")
        self.expect("8","PASS",launch(),launch("ON",reasons=(0,1)),launch(),launch("ON"))

    def test_C7_row7_owner_visible_zero_samples_fails_and_zero_tint_repicks(self):
        self.expect("7","FAIL",launch(),launch("ON",sampled=0,tinted=0),next="code")
        fail=launch("ON",sampled=0,tinted=0);fail["stderr"]=None;self.expect("7","FAIL",launch(),fail,next="code")
        a=launch("ON",sampled=1,tinted=0);self.expect("7","RE_PICK",launch(),a,next="repick")
        off2=launch();on2=launch("ON");off2["object"]=on2["object"]="obj-2"
        self.expect("8","PASS",launch(),a,off2,on2)
        self.expect("INVALID_EVIDENCE","INVALID",launch(),a,launch())
        on2["owner_view"]=None;on2["stdout"]=launch("ON",sampled=1,tinted=0)["stdout"]
        self.expect("7","INCONCLUSIVE",launch(),a,off2,on2,next="architect")
        off2["group_count"]=3;self.expect("INVALID_EVIDENCE","INVALID",launch(),a,off2)

    def test_C7_row8_owner_acceptance_separate_and_support_required(self):
        out=self.expect("8","PASS",launch(),launch("ON"),next="owner_on_look")
        self.assertEqual(out["owner_acceptance"],"pending")
        out=self.expect("8","PASS",launch(),launch("ON",owner="visible_tinted"),next="ingest_and_cleanup")
        self.assertEqual(out["owner_acceptance"],"accepted")
        out=self.expect("8","PASS",launch(),launch("ON",owner="not_accepted"),next="owner_review")
        self.assertEqual(out["owner_acceptance"],"not_accepted")
        for a in (launch(),launch("ON"),launch("ON",tinted=0)):
            a["stderr"]=None
            self.expect("INVALID_EVIDENCE","INVALID",*([launch()] if a["mode"]=="ON" else []),a)
        a=launch("ON");a["stderr"]=ambient((1,))
        self.expect("INVALID_EVIDENCE","INVALID",launch(),a)

    def test_malformed_wrong_mode_pair_and_counters_fail_closed(self):
        faults=[]
        a=launch();a["stdout"]=a["stdout"].replace('"scene": 1','"scene": 1, "scene": 1',1);faults.append(a)
        a=launch();a["stdout"]+=snapshot("hold_end");faults.append(a)
        a=launch();a["stdout"]=a["stdout"].replace('"event": "hold_end", "scene": 1','"event": "hold_end", "scene": 2');faults.append(a)
        a=launch();a["stdout"]=a["stdout"].replace('"presents": 3','"presents": 0');faults.append(a)
        a=launch();a["stdout"]=a["stdout"].replace('"shown": 3','"shown": 1');faults.append(a)
        a=launch();a["stdout"]=a["stdout"].replace('"tinted": 0','"tinted": 1');faults.append(a)
        a=launch();a["environment"]["ARC_HD_AMBIENT"]="1";faults.append(a)
        a=launch();a["after"]["fixture"]="f"*64;faults.append(a)
        a=launch();a["s5_after"]="f"*64;faults.append(a)
        a=launch();a["guards"]["stationary"]=False;faults.append(a)
        a=launch();a["stdout"]=a["stdout"].replace('"origin": [242860, -3487680]','"origin": [0, 0]');faults.append(a)
        a=launch();a["stdout"]=a["stdout"].replace('"keyboard": 0','"keyboard": 1');faults.append(a)
        for a in faults:self.expect("INVALID_EVIDENCE","INVALID",a)
        self.expect("INVALID_EVIDENCE","INVALID",launch("ON"))
        a=launch("ON");a["environment"]["ARC_HD_STATIC"]="0";self.expect("INVALID_EVIDENCE","INVALID",launch(),a)
        self.expect("INVALID_EVIDENCE","INVALID",launch(palette=0),launch("ON"))
        self.expect("INVALID_EVIDENCE","INVALID",launch(complete=False,started=True,code=1,reason="invalid_gameplay_generation_zoom_or_hd"))
        self.expect("INVALID_EVIDENCE","INVALID",launch(complete=False,code=1,reason="gameplay_generation_zoom_or_hd_changed"))
        self.expect("INVALID_EVIDENCE","INVALID",launch(complete=False,code=1,reason="f1_hold_coverage_invalid"))

    def test_global_retry_budget_survives_repick(self):
        bad=launch(reasons=(2,1))
        off2=launch(owner="not_visible")
        replacement=launch(reasons=(2,1));replacement["object"]="obj-2"
        out=self.expect("O3","INVALID",bad,off2,replacement,next="architect")
        self.assertEqual(out["repeat"],"retry_limit")
        self.assertTrue(out["retry_used"]["OFF"])
        illegal=launch();illegal["object"]="obj-2"
        self.expect("INVALID_EVIDENCE","INVALID",bad,off2,replacement,illegal)
        # A later initial launch for a new object is legal, but its retry is not.
        t1=self.early("ON",(1,));t1["stderr"]=None
        repick=launch("ON",tinted=0)
        new_off=launch();new_off["object"]="obj-2"
        new_on=self.early("ON",(2,));new_on["object"]="obj-2"
        self.expect("T4","INCONCLUSIVE",launch(),t1,repick,new_off,new_on,next="architect")
        # ON setup pair-repeat would spend an already consumed OFF retry.
        new_setup=launch("ON",reasons=(0,1));new_setup["object"]="obj-2"
        self.expect("ON_SETUP","INVALID",bad,launch(),repick,new_off,new_setup,next="architect")

    def test_native_refresh_mismatch_and_retry(self):
        def changed(a):
            a["stdout"]=a["stdout"].replace("3440, 1440, 60", "3440, 1440, 75")
            return a
        out=self.expect("INVALID_EVIDENCE","INVALID",launch(),changed(launch("ON")))
        self.assertEqual(out["reason"],"native_refresh_changed")
        self.assertEqual(out["observed_refresh_hz"],75)
        # A corrected second ON can prove the original admitted display.
        self.expect("8","PASS",launch(),changed(launch("ON")),launch("ON"))
        a=self.early("OFF",(2,))
        self.expect("INVALID_EVIDENCE","INVALID",a,changed(launch()),next="architect")

    def test_native_on_world_and_hold_growth_are_required(self):
        def edit(a, event, step, **kw):
            lines=[]
            for line in a["stdout"].splitlines(keepends=True):
                if line.startswith("ARC_SCENARIO "):
                    r=json.loads(line.removeprefix("ARC_SCENARIO "))
                    if (r.get("event"),r.get("step"))==(event,step):
                        r.update(kw);line=mark("ARC_SCENARIO",**r)
                lines.append(line)
            a["stdout"]="".join(lines);return a
        for updates in (dict(shown=0,requested=0),dict(requested=2),dict(memory=1,requested=2)):
            a=edit(launch("ON"),"step_end","load",**updates)
            o=self.expect("INVALID_EVIDENCE","INVALID",launch(),a)
            self.assertEqual(o["reason"],"native_on_world_invalid")
        a=edit(launch("ON"),"step_end","still",requested=1,shown=1)
        o=self.expect("INVALID_EVIDENCE","INVALID",launch(),a)
        self.assertEqual(o["reason"],"native_on_no_hold_growth")
        # Native counters need not equal the F1 snapshot numbers, only satisfy
        # their own world checks and growth constraints.
        a=launch("ON")
        for event,step in (("step_end","load"),("step_start","still")):
            a=edit(a,event,step,requested=6,shown=6)
        for event,step in (("step_end","still"),("step_start","end"),("step_end","end")):
            a=edit(a,event,step,requested=8,shown=8)
        self.expect("8","PASS",launch(),a)

    def test_support_cumulative_draw_increments_required(self):
        for mode,kwargs in [("OFF",{}),("OFF",dict(sampled=1,group_count=1)),("ON",{}),("ON",dict(tinted=0))]:
            a=launch(mode,**kwargs);a["stderr"]=ambient((1,1,1))
            o=self.expect("INVALID_EVIDENCE","INVALID",*([launch()] if mode=="ON" else []),a)
            self.assertIn("ambient_snapshot_conflict",o["reason"])
        # A pre-hold draw is cumulative known evidence, even when the hold
        # delta itself is zero for that counter.
        a=launch("OFF")
        a["stdout"]=a["stdout"].replace('"event": "hold_start", "scene": 1, "presents": 1, "requested": 1, "shown": 1, "incomplete": 0, "rejected": 0, "output": 0, "texture": 0, "pack": 0, "memory": 0, "palette": 0',
                                              '"event": "hold_start", "scene": 1, "presents": 1, "requested": 1, "shown": 1, "incomplete": 0, "rejected": 0, "output": 0, "texture": 0, "pack": 0, "memory": 0, "palette": 1')
        a["stdout"]=a["stdout"].replace('"event": "hold_end", "scene": 1, "presents": 3, "requested": 3, "shown": 3, "incomplete": 0, "rejected": 0, "output": 0, "texture": 0, "pack": 0, "memory": 0, "palette": 1',
                                              '"event": "hold_end", "scene": 1, "presents": 3, "requested": 3, "shown": 3, "incomplete": 0, "rejected": 0, "output": 0, "texture": 0, "pack": 0, "memory": 0, "palette": 2')
        o=self.expect("INVALID_EVIDENCE","INVALID",a);self.assertIn("ambient_snapshot_conflict",o["reason"])
        # Authoritative complete failure remains a failure with contradictory
        # supporting draw totals, and records the contradiction.
        a=launch("ON",code=1,reason="no_hd_present_in_step",palette=1);a["stderr"]=ambient((1,1,1))
        o=self.expect("6","FAIL",launch(),a);self.assertEqual(o["ambient_problem"],"ambient_snapshot_conflict")

    def test_actual_wire_schema_and_reason_numbers(self):
        root=Path(__file__).resolve().parents[2]
        scenario=(root/'source/src/bench_scenario.inc').read_text()
        emitter=scenario.split('static void scenario_f1_snapshot',1)[1].split('names[] = {',1)[1].split('};',1)[0]
        self.assertEqual(tuple(re.findall(r'"([^"]+)"',emitter)),f.COUNTERS)
        header=(root/'source/first_party/tig/include/tig/video.h').read_text()
        reasons=re.search(r'enum \{ (HD_CLASSIC,.*?)\} reason;',header,re.S).group(1)
        self.assertEqual(tuple(x.strip() for x in reasons.split(',') if x.strip()),
                         ('HD_CLASSIC','HD_READY','HD_INCOMPLETE','HD_REJECTED','HD_OUTPUT','HD_TEXTURE','HD_RESET','HD_HELD','HD_PACK','HD_MEMORY'))
        self.assertEqual(f.REASONS,{2:'incomplete',3:'rejected',4:'output',5:'texture',8:'pack',9:'memory'})

    def test_actual_header_consistency_matches_python(self):
        # Same authored delta cases passed to the actual inline native function;
        # no engine or SDL build. Includes uint64 boundary and scene mismatch.
        root=Path(__file__).resolve().parents[2]
        baseline={"scene":1, **{k:0 for k in f.COUNTERS}}
        cases=[]
        for reasons in ((1,1),(0,1),(9,1),(2,3,4,5,8,9),(0,),()):
            end={**baseline,"presents":len(reasons),"requested":sum(r!=0 for r in reasons),"shown":reasons.count(1)}
            end.update({k:reasons.count(r) for r,k in f.REASONS.items()});cases.append((baseline,end))
        good=cases[0][1]
        for updates in ({"scene":2},{"requested":3},{"shown":1},{"tinted":1},{"presents":8192},{"presents":2**64-1}):
            cases.append((baseline,{**good,**updates}))
        cases.append(({**baseline,"presents":2**64-2,"requested":2**64-2,"shown":2**64-2},
                      {**baseline,"presents":2**64-1,"requested":2**64-1,"shown":2**64-1}))
        def native(row): return '{ .scene = '+str(row['scene'])+'ULL, .count = {'+', '.join(str(row[k])+'ULL' for k in f.COUNTERS)+'} }'
        code=['#include <assert.h>','#include "tig/bench_f1_snapshot.h"','int main(void) {']
        for i,(a,b) in enumerate(cases):
            try:f.delta(a,b,hold=True);ok=1
            except f.Invalid:ok=0
            code.append(f'BenchF1Snapshot a{i}={native(a)}, b{i}={native(b)}; assert(bench_f1_delta_valid(&a{i}, &b{i}) == {ok});')
        code.append('}')
        with tempfile.TemporaryDirectory() as td:
            out=str(Path(td)/'test'); subprocess.run(shlex.split(os.environ.get('CC','cc'))+['-std=c17','-Wall','-Wextra','-Werror','-I',str(root/'source/first_party/tig/include'),'-x','c','-','-o',out],input='\n'.join(code),text=True,check=True)
            subprocess.run([out],check=True)

    def test_cli_json_only(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'input.json';p.write_text(json.dumps(dict(schema=1,plan=plan(),launches=[launch(),launch("ON")])))
            cli=Path(f.__file__)
            r=subprocess.run([os.sys.executable,'-B',str(cli),str(p)],capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(json.loads(r.stdout)["result"],"PASS")
            p.write_text('{"schema":1,"schema":1}');r=subprocess.run([os.sys.executable,'-B',str(cli),str(p)],capture_output=True,text=True)
            self.assertEqual(r.returncode,2);self.assertEqual(json.loads(r.stdout)["result"],"INVALID")


if __name__ == '__main__':
    unittest.main()
