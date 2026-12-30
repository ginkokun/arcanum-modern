"""Authored §8 outcomes and exact source inventory; no game/SDL linkage."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
TIG = ROOT / "source/first_party/tig"
CC = os.environ.get("CC", "cc")


class F1SnapshotTests(unittest.TestCase):
    def test_present_inventory(self):
        found = {}
        for path in (ROOT / "source").rglob("*"):
            if path.suffix not in {".c", ".cpp", ".inc", ".h", ".hpp", ".m", ".mm"}:
                continue
            hits = [line.strip() for line in path.read_text(errors="replace").splitlines()
                    if re.search(r"\bSDL_RenderPresent\s*\(", line)]
            if hits:
                found[str(path.relative_to(ROOT))] = hits
        self.assertEqual(found, {
            "source/first_party/tig/src/video.c": [
                "if (!hd_current(&next) || !BENCH_PRESENT(BENCH_PATH_TIG, SDL_RenderPresent(tig_video_state.renderer))) {",
                "BENCH_PRESENT(BENCH_PATH_TIG, SDL_RenderPresent(tig_video_state.renderer));",
            ],
            "source/src/ui/mainmenu_ui.c": ["&& BENCH_F1_ALTERNATE(SDL_RenderPresent(renderer));"],
            "source/src/ui/modern_map_startup.inc": [
                "BENCH_PRESENT(BENCH_PATH_MAP, BENCH_F1_ALTERNATE(SDL_RenderPresent(renderer)));"],
            "source/src/ui/modern_movie.c": [
                "if (!MOVIE_PRESENT(BENCH_PATH_MOVIE, SDL_RenderPresent(movie->renderer))) return false;",
                "MOVIE_PRESENT(BENCH_PATH_MOVIE_END, SDL_RenderPresent(movie.renderer));",
            ],
        })
        movie = (ROOT / "source/src/ui/modern_movie.c").read_text()
        self.assertIn("#define MOVIE_PRESENT(path, call) BENCH_PRESENT(path, BENCH_F1_ALTERNATE(call))", movie)
        self.assertIn("#define MOVIE_PRESENT(path, call) BENCH_F1_ALTERNATE(call)", movie)
        video = (TIG / "src/video.c").read_text()
        self.assertEqual(video.count("bench_f1_publication(false,"), 2)
        self.assertEqual(video.count("bench_f1_publication(true,"), 1)
        flip = video.split("published = next;", 1)[1]
        self.assertIn("bench_f1_publication(true,", flip)
        self.assertIn("slide_overlay || tig_fade_state.enabled", flip)
        self.assertEqual(sum(p.read_text(errors="replace").count("BENCH_DO(BS_MAIN,")
                             for p in (ROOT / "source/src").rglob("*.c")), 1)

    def test_hd_window_frames_are_counted_once(self):
        window = (ROOT / "source/src/ui/modern_map_startup.inc").read_text()

        def body(signature):
            return window.split(signature + "\n{\n", 1)[1].split("\n}\n", 1)[0]

        # Exact lines, with the indentation of a loop body: no repeat or unlisted caller.
        uses = {}
        for path in (ROOT / "source").rglob("*"):
            if path.suffix in {".c", ".cpp", ".inc", ".h", ".hpp", ".m", ".mm"}:
                hits = [line for line in path.read_text(errors="replace").splitlines()
                        if re.search(r"\bhd_present\b", line)]
                if hits:
                    uses[str(path.relative_to(ROOT))] = hits
        self.assertEqual(uses, {"source/src/ui/modern_map_startup.inc": [
            "static void hd_present(void)", "        hd_present();", "        hd_present();",
            "        hd_present();"]})
        for loop, drawn in (("static bool hd_wait(SDL_Process* process, Uint64 timeout, const char* text)", "button_label("),
                            ("static bool hd_dialog(HdDialog* d, const char* executable)", "hd_draw(d);"),
                            ("static bool prepare_local_map_for(const char* executable, const ModernMap* target)",
                             "draw_local_map_dialog(")):
            before, after = body(loop).split("hd_present();")
            self.assertIn(drawn, before)
            self.assertNotIn(drawn, after)
        local = body("static bool prepare_local_map_for(const char* executable, const ModernMap* target)")
        frame = """        SDL_FRect choices[1];
        modern_map_dialog_clear_frame(renderer);
        draw_local_map_dialog(failed, status, fraction, !progress.total, clicked, choices);

        tig_video_apply_gamma(renderer);
        hd_present();
        int count = 1;"""
        self.assertIn("    while (!finished) {", local)
        self.assertEqual(local.count(frame), 1)
        loop_start = local.index("    while (!finished) {")
        prefix = local[loop_start:local.index(frame)]
        self.assertEqual(prefix.count("{") - prefix.count("}"), 1)
        source = '''
#include <assert.h>
#include "tig/bench_trace.h"
static int renderer, calls, entered, recorded, counted, lost;
static bool shown;
static bool SDL_RenderPresent(int target) { assert(target == renderer); ++calls; return shown; }
#ifdef ARC_BENCH
void bench_present_enter(void) { assert(entered == calls); ++entered; }
bool bench_present(unsigned path, bool success)
{
    assert(path == BENCH_PATH_MAP && success == shown && calls == entered && lost == (F1 ? calls : 0));
    ++recorded;
    return success;
}
#endif
#ifdef ARC_BENCH_SCENARIO_LINUX
bool bench_f1_alternate(bool result) { assert(result == shown); counted += result; ++lost; return result; }
#endif
static void hd_present(void)
{
''' + body("static void hd_present(void)") + '''
}
int main(void)
{
    hd_present();
    shown = true;
    hd_present();
    assert(calls == 2 && entered == TRACED && recorded == TRACED && lost == F1 && counted == F1 / 2);
}
'''
        with tempfile.TemporaryDirectory() as td:
            trace = ["-DARC_BENCH"]
            f1 = ["-DARC_BENCH_SCENARIO_LINUX", "-DARC_HD_SLICE"]
            for flags in (["-DTRACED=0", "-DF1=0"], ["-DTRACED=2", "-DF1=0", *trace],
                          ["-DTRACED=0", "-DF1=2", *f1], ["-DTRACED=2", "-DF1=2", *trace, *f1]):
                out = str(Path(td) / "present")
                subprocess.run([CC, "-std=c17", "-Wall", "-Wextra", "-Werror", *flags, "-I", str(TIG / "include"),
                                "-x", "c", "-", "-o", out], input=source, text=True, check=True)
                subprocess.run([out], check=True)

            # Execute the production local-map frame, including the same present
            # wrapper, and reject a frame that skips, repeats or reorders a step.
            local_source = r'''
#include <assert.h>
#include "tig/bench_trace.h"
typedef struct { int unused; } SDL_FRect;
static int renderer, stage, frames, entered, recorded, alternate;
static int failed, clicked; static char status[1]; static float fraction; static struct { int total; } progress;
static void modern_map_dialog_clear_frame(int r) { assert(r == renderer && stage++ == 0); }
static void draw_local_map_dialog(int f, const char* s, float n, bool w, int c, SDL_FRect* rect)
{ (void)f; (void)s; (void)n; (void)w; (void)c; (void)rect; assert(stage++ == 1); }
static void tig_video_apply_gamma(int r) { assert(r == renderer && stage++ == 2); }
static bool SDL_RenderPresent(int r) { assert(r == renderer && stage++ == 3); ++frames; return true; }
#ifdef ARC_BENCH
void bench_present_enter(void) { ++entered; }
bool bench_present(unsigned path, bool success)
{ assert(path == BENCH_PATH_MAP && success); ++recorded; return success; }
#endif
#ifdef ARC_BENCH_SCENARIO_LINUX
bool bench_f1_alternate(bool result) { assert(result); ++alternate; return result; }
#endif
static void hd_present(void)
{
''' + body("static void hd_present(void)") + r'''
}
int main(void)
{
    for (int i = 0; i < 3; ++i) {
        stage = 0;
''' + frame + r'''
        (void)count;
        assert(stage == 4 && frames == i + 1);
    }
    assert(entered == EXPECT_TRACE && recorded == EXPECT_TRACE && alternate == EXPECT_F1);
}
'''
            for flags in (["-DEXPECT_TRACE=0", "-DEXPECT_F1=0"],
                          ["-DEXPECT_TRACE=3", "-DEXPECT_F1=0", *trace],
                          ["-DEXPECT_TRACE=0", "-DEXPECT_F1=3", *f1],
                          ["-DEXPECT_TRACE=3", "-DEXPECT_F1=3", *trace, *f1]):
                out = str(Path(td) / "local-present")
                subprocess.run([CC, "-std=c17", "-Wall", "-Wextra", "-Werror", *flags, "-I", str(TIG / "include"),
                                "-x", "c", "-", "-o", out], input=local_source, text=True, check=True)
                subprocess.run([out], check=True)

    def test_actual_counter_code_with_authored_results(self):
        trace = (TIG / "src/bench_trace.c").read_text()
        center = trace.split("static BenchF1Snapshot f1_snapshot;\n", 1)[1].split("#endif", 1)[0]
        video = (TIG / "src/video.c").read_text()
        hook = video.split("static void bench_f1_publication", 1)[1].split("\n#endif", 1)[0]
        hd = (TIG / "include/tig/video.h").read_text()
        reasons = re.search(r"enum \{ HD_CLASSIC,.*?\} reason;", hd, re.S).group(0).replace("} reason;", "};")
        test = '''
int main(void) {
    bench_f1_publication(true, false, false, HD_CLASSIC);
    bench_f1_loaded();
    assert(bench_f1_alternate(true));
    assert(!bench_f1_snapshot().scene && !bench_f1_snapshot().count[F1_PRESENTS]
        && !bench_f1_snapshot().invalid);
    bench_f1_enable();
    assert(!bench_f1_trace_active());
    trace_live = true;
    s.before_present = BS_MAIN;
    assert(bench_f1_trace_active());
    assert(bench_f1_alternate(true));
    bench_f1_publication(true, true, true, HD_READY);
    assert(!bench_f1_snapshot().scene && bench_f1_snapshot().count[F1_PRESENTS] == 2);
    assert(!bench_f1_snapshot().count[F1_SHOWN]);
    bench_f1_loaded();
    BenchF1Snapshot start = bench_f1_snapshot();
    assert(start.scene && start.count[F1_PRESENTS] == 2);
    bench_f1_publication(true, false, false, HD_CLASSIC);
    bench_f1_publication(true, true, true, HD_READY);
    bench_f1_publication(true, true, false, HD_MEMORY);
    bench_f1_count(F1_PALETTE);
    bench_f1_count(F1_SAMPLED);
    bench_f1_count(F1_TINTED);
    BenchF1Snapshot end = bench_f1_snapshot();
    assert(bench_f1_delta_valid(&start, &end));
    assert(end.count[F1_PRESENTS] == 5 && end.count[F1_REQUESTED] == 2
        && end.count[F1_SHOWN] == 1 && end.count[F1_MEMORY] == 1
        && end.count[F1_PALETTE] == 1 && end.count[F1_SAMPLED] == 1 && end.count[F1_TINTED] == 1);
    assert(!bench_f1_still_growth(true, 1, 0, 2, 0));
    assert(bench_f1_still_growth(true, 1, 0, 2, 1));
    assert(bench_f1_still_growth(false, 1, 0, 2, 0));
    BenchF1Snapshot changed = end;
    ++changed.scene;
    assert(!bench_f1_delta_valid(&start, &changed));
    changed = end;
    changed.count[F1_PRESENTS] = 0;
    assert(!bench_f1_delta_valid(&start, &changed));
    changed.count[F1_PRESENTS] = start.count[F1_PRESENTS] + F1_PRESENT_LIMIT;
    assert(!bench_f1_delta_valid(&start, &changed));
    changed.count[F1_PRESENTS] = UINT64_MAX;
    bench_f1_increment(&changed, F1_PRESENTS);
    assert(changed.invalid && changed.count[F1_PRESENTS] == UINT64_MAX);
    assert(bench_f1_alternate(true));
    assert(bench_f1_snapshot().count[F1_PRESENTS] == 6 && bench_f1_snapshot().invalid);
    f1_snapshot = end;
    bench_f1_publication(false, true, false, HD_HELD);
    assert(bench_f1_snapshot().count[F1_PRESENTS] == 5 && bench_f1_snapshot().invalid);
    f1_snapshot = end;
    bench_f1_publication(true, false, false, HD_MEMORY);
    assert(bench_f1_snapshot().invalid);
    f1_snapshot = end;
    s.before_present = BS_WINDOW;
    bench_f1_publication(true, true, true, HD_READY);
    assert(bench_f1_snapshot().invalid && bench_f1_snapshot().count[F1_PRESENTS] == 6);
    f1_snapshot = end;
    s.before_present = BS_MAIN;
    trace_live = false;
    bench_f1_publication(true, true, true, HD_READY);
    assert(bench_f1_snapshot().invalid);
    f1_snapshot = end;
    bench_f1_scene_lost();
    assert(bench_f1_snapshot().invalid);
}
'''
        source = ('#include <assert.h>\n#include "tig/bench_trace.h"\n' + reasons
                  + "\nstatic bool trace_live; static bool active(void) { return trace_live; }\n"
                  + "static struct { int before_present; } s;\n"
                  + "static BenchF1Snapshot f1_snapshot;\n" + center
                  + "static void bench_f1_publication" + hook + test)
        with tempfile.TemporaryDirectory() as td:
            out = str(Path(td) / "snapshot")
            subprocess.run([CC, "-std=c17", "-Wall", "-Wextra", "-Werror",
                            "-DARC_HD_SLICE", "-DARC_BENCH_SCENARIO_LINUX", "-I", str(TIG / "include"),
                            "-x", "c", "-", "-o", out], input=source, text=True, check=True)
            subprocess.run([out], check=True)

    def test_marker_wire_uses_exact_counter_order(self):
        scenario = (ROOT / "source/src/bench_scenario.inc").read_text()
        body = scenario.split("static void scenario_f1_snapshot", 1)[1].split("#endif", 1)[0]
        names = body.split("names[] = {", 1)[1].split("};", 1)[0]
        self.assertEqual(re.findall(r'"([^"]+)"', names), [
            "presents", "requested", "shown", "incomplete", "rejected", "output", "texture",
            "pack", "memory", "palette", "sampled", "tinted",
        ])
        self.assertIn("scenario_f1_snapshot(\"hold_start\", &f1_now);", scenario)
        self.assertIn("scenario_f1_snapshot(\"hold_end\", after);", scenario)
        main = (ROOT / "source/src/main.c").read_text()
        self.assertIn("scenario_f1_snapshot(\"confirmed_load\", &snapshot);", main)

    def test_actual_complete_hold_emits_failure_evidence_but_not_partial(self):
        import json
        scenario = (ROOT / "source/src/bench_scenario.inc").read_text()
        emit = scenario.split("static void scenario_f1_snapshot", 1)[1].split("#endif", 1)[0]
        driver = r'''
int main(void) {
    BenchF1Snapshot start = { .scene = 1 };
    BenchF1Snapshot end = { .scene = 1 };
    assert(!strcmp(scenario_f1_complete_hold(&start, &end, true, false), "f1_hold_coverage_invalid"));
    end.count[F1_PRESENTS] = 4;
    end.count[F1_REQUESTED] = 4;
    end.count[F1_REJECTED] = 4;
    end.count[F1_SAMPLED] = 2;
    assert(!strcmp(scenario_f1_complete_hold(&start, &end, true, false), "no_hd_present_in_step"));
    end.scene = 2;
    assert(!strcmp(scenario_f1_complete_hold(&start, &end, true, true), "f1_hold_coverage_invalid"));
}
'''
        source = ('#include <inttypes.h>\n#include <assert.h>\n#include <stdio.h>\n#include <string.h>\n'
                  '#include "tig/bench_f1_snapshot.h"\nstatic void scenario_f1_snapshot' + emit + driver)
        with tempfile.TemporaryDirectory() as td:
            out = str(Path(td) / "hold")
            subprocess.run([CC, "-std=c17", "-Wall", "-Wextra", "-Werror", "-I", str(TIG / "include"),
                            "-x", "c", "-", "-o", out], input=source, text=True, check=True)
            rows = subprocess.check_output([out], text=True).splitlines()
        self.assertEqual(len(rows), 1)
        row = json.loads(rows[0].removeprefix("ARC_F1_SNAPSHOT "))
        self.assertEqual((row["event"], row["scene"], row["presents"], row["shown"], row["rejected"]),
                         ("hold_end", 1, 4, 0, 4))

    def test_non_bench_present_preprocesses_as_original_call(self):
        source = '#include "tig/bench_trace.h"\nbool draw(void) { return BENCH_F1_ALTERNATE(existing_call()); }\n'
        output = subprocess.check_output([CC, "-E", "-P", "-I", str(TIG / "include"), "-x",
                                          "c", "-"], input=source, text=True)
        self.assertNotIn("bench_f1_", output)
        self.assertIn("return (existing_call());", output)


if __name__ == "__main__":
    unittest.main()
