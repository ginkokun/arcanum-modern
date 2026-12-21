#ifndef TIG_BENCH_TRACE_H
#define TIG_BENCH_TRACE_H

#include <stdbool.h>

// Main-thread probes. Keep all rendering calls (including their result) in non-bench builds.
enum { BENCH_PATH_LOOP, BENCH_PATH_TIG, BENCH_PATH_MAIN, BENCH_PATH_MAP, BENCH_PATH_MOVIE, BENCH_PATH_MOVIE_END };
enum BenchWorld { BW_CLEAN, BW_LOCKED, BW_DRAWN };
enum BenchStage { BS_OTHER, BS_UI, BS_SERVICES, BS_SIM, BS_AUTOSAVE, BS_CAMERA, BS_ISO, BS_MAIN,
    BS_LATE, BS_WORLD, BS_WINDOW, BS_SCROLL, BS_MOVE, BS_UPLOAD, BS_FINAL, BS_PRESENT, BS_COUNT };
#ifdef ARC_BENCH
void bench_start(int width, int height, unsigned flags);
void bench_loop(void);
void bench_leave_loop(void);
void bench_stop(void);
enum BenchStage bench_stage(enum BenchStage stage);
void bench_tick(unsigned engine_time);
void bench_world(enum BenchWorld result);
void bench_rect(bool window, int width, int height);
void bench_upload(int width, int height, int pitch, unsigned format, bool ok);
void bench_present_enter(void);
bool bench_present(unsigned path, bool success);
#define BENCH_BEGIN(name, stage) enum BenchStage name = bench_stage(stage)
#define BENCH_END(name) ((void)bench_stage(name))
#define BENCH_PRESENT(path, call) (bench_present_enter(), bench_present(path, (call)))
#else
#define bench_start(w, h, flags) ((void)0)
#define bench_loop() ((void)0)
#define bench_leave_loop() ((void)0)
#define bench_stop() ((void)0)
#define bench_stage(stage) ((void)0)
#define bench_tick(tick) ((void)0)
#define bench_world(result) ((void)0)
#define bench_rect(win, w, h) ((void)0)
#define bench_upload(w, h, p, f, ok) ((void)(ok))
#define BENCH_BEGIN(name, stage) ((void)0)
#define BENCH_END(name) ((void)0)
#define BENCH_PRESENT(path, call) (call)
#endif
#ifdef ARC_BENCH_SCENARIO_LINUX
#include <stdint.h>
typedef struct {
    uint64_t generation, requested, shown, incomplete, rejected, output, texture, pack, memory;
} BenchScenarioCounts;

void bench_scenario_arm(bool (*before_load)(void));
bool bench_scenario_active(void);
bool bench_scenario_menu_ready(void);
bool bench_scenario_interrupted(void);
bool bench_scenario_focus_lost(void);
bool bench_scenario_event(uint32_t type, bool owned_window);
void bench_scenario_inputs(uint64_t* keys, uint64_t* buttons);
void bench_scenario_graphics(BenchScenarioCounts* counts);
#endif
#if defined(ARC_BENCH_SCENARIO_LINUX) && defined(ARC_HD_SLICE)
#include "tig/bench_f1_snapshot.h"
void bench_f1_enable(void);
bool bench_f1_trace_active(void);
bool bench_f1_tig_in_gameplay(void);
void bench_f1_loaded(void);
void bench_f1_scene_lost(void);
BenchF1Snapshot bench_f1_snapshot(void);
void bench_f1_count(enum F1Counter counter);
bool bench_f1_alternate(bool result);
#define BENCH_F1_ALTERNATE(call) bench_f1_alternate((call))
#else
#define BENCH_F1_ALTERNATE(call) (call)
#endif
#define BENCH_DO(stage, call) do { BENCH_BEGIN(parent_stage, stage); call; BENCH_END(parent_stage); } while (0)
#endif
