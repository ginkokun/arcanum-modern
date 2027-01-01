"""The hour that the clock of the sleep window promises is the hour at which the engine ends the sleep."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ENGINE = (ROOT / 'source/src/ui/sleep_ui.c').read_text(encoding='utf-8')


def piece(first, last):
    start = ENGINE.index(first)
    return ENGINE[start:ENGINE.index(last, start) + len(last)]


CODE = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stddef.h>
enum { TIMEEVENT_TYPE_SLEEPING };
typedef struct DateTime { int milliseconds; } DateTime;
typedef struct TimeEvent { int type; struct { int integer_value; } params[4]; } TimeEvent;
typedef struct ObjectNode { int64_t obj; struct ObjectNode* next; } ObjectNode;
typedef struct ObjectList { ObjectNode* head; } ObjectList;

static int64_t sleep_ui_obj = 1;
static bool sleep_ui_wait_mode, sleep_ui_using_bed, awake;
static int now, slept, wounds;
static TimeEvent next;

static void sub_45A950(DateTime* time, int milliseconds) { time->milliseconds = milliseconds; }
static void timeevent_inc_datetime(DateTime* time) { now += time->milliseconds / 60000; slept++; }
static void timeevent_add_delay(TimeEvent* event, DateTime* time) { (void)time; next = *event; }
static int datetime_current_hour(void) { return now / 60 % 24; }
static void critter_resting_heal(int64_t critter, int hours) { (void)critter; wounds -= hours; }
static void object_list_all_followers(int64_t critter, ObjectList* list) { (void)critter; list->head = NULL; }
static void object_list_destroy(ObjectList* list) { (void)list; }
static bool critter_is_dead(int64_t critter) { return !critter; }
static int object_hp_damage_get(int64_t critter) { (void)critter; return wounds > 0 ? wounds : 0; }
static void sleep_ui_wake_up(void) { awake = true; }
''' + '\n'.join((
    piece('typedef enum SleepUiOption {', '} SleepUiOption;'),
    piece('#define UNTIL_MORNING_VAL', '\n'), piece('#define UNTIL_EVENING_VAL', '\n'), piece('#define UNTIL_HEALED_VAL', '\n'),
    piece('static int sleep_ui_hours[', '};'),
    piece('bool sleep_ui_process_callback(TimeEvent* timeevent)\n{', '\n}'),
    piece('int modern_sleep_hours(int option)\n{', '\n}'))) + r'''

int main(void)
{
    for (int option = 0; option < SLEEP_UI_OPTION_COUNT; option++) {
        for (int minute = 0; minute < 24 * 60; minute += 13) {
            now = minute;
            slept = 0;
            wounds = 9;
            awake = false;
            next.params[0].integer_value = sleep_ui_hours[option];
            int promised = modern_sleep_hours(option);
            while (!awake) {
                TimeEvent event = next;
                assert(slept < 48);
                sleep_ui_process_callback(&event);
            }
            if (option == SLEEP_UI_OPTION_UNTIL_HEALED) assert(!promised);
            else if (promised != slept) return printf("option %d at %02d:%02d promises %d hours and takes %d\n", option, minute / 60, minute % 60, promised, slept), 1;
        }
    }
    return 0;
}
'''

with tempfile.TemporaryDirectory(prefix='arcanum-sleep-') as folder:
    path = Path(folder) / 'test'
    path.with_suffix('.c').write_text(CODE, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra', str(path.with_suffix('.c')), '-o', str(path)], check=True)
    subprocess.run([str(path)], check=True)
print('PASS: the clock of the sleep window')
