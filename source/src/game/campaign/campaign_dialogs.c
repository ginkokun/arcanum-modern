#include "campaign_repairs.h"
#include "campaign_resources.h"

#include <stdlib.h>
#include <string.h>

#include "game/critter.h"
#include "game/dialog_internal.h"
#include "game/gamelib.h"
#include "game/modern_diagnostic_log.h"
#include "game/obj.h"
#include "game/quest.h"
#include "game/script.h"
#include "game/stat.h"

void campaign_repair_log(const char* line)
{
    static Uint64 window;
    static int entries;
    Uint64 now = SDL_GetTicks();
    if (now - window >= 1000) {
        window = now;
        entries = 0;
    }
    if (entries++ >= 20) {
        return;
    }
    char record[256];
    snprintf(record, sizeof(record), "ticks_ms=%llu %s", (unsigned long long)now, line);
    modern_diagnostic_log_append("ArcanumModern/campaign-repairs.log",
        "ArcanumModern/campaign-repairs.previous.log", record);
}

/* Count the loaded critters carrying the guard death script 1018 in any slot,
 * and how many of them are dead or gone. */
static void campaign_blackroot_guards(int* dead, int* total)
{
    int64_t obj;
    int iter;
    *dead = 0;
    *total = 0;
    if (!obj_inst_first(&obj, &iter)) {
        return;
    }
    do {
        if (obj_field_int32_get(obj, OBJ_F_TYPE) != OBJ_TYPE_NPC) {
            continue;
        }
        /* The array length counts stored scripts, not slots: visit every slot. */
        for (int slot = 0; slot <= SAP_CRITICAL_MISS; slot++) {
            Script script;
            obj_arrayfield_script_get(obj, OBJ_F_SCRIPTS_IDX, slot, &script);
            if (script.num == 1018) {
                (*total)++;
                if ((obj_field_int32_get(obj, OBJ_F_FLAGS) & OF_DESTROYED) != 0 || critter_is_dead(obj)) {
                    (*dead)++;
                }
                break;
            }
        }
    } while (obj_inst_next(&obj, &iter));
}

/* Match the controls of a unique, sorted line independently of its translation. */
static DialogFileEntry* dialog_campaign_entry(DialogFile* dialog, int num, int iq, int gender,
    const char* conditions, int target, const char* actions)
{
    DialogFileEntry key = { .num = num };
    DialogFileEntry* entry = bsearch(&key, dialog->entries, dialog->entries_length,
        sizeof(key), dialog_entry_compare);
    if (!entry || entry->iq != iq || entry->response_val != target
        || (iq != 0 && entry->data.gender != gender)
        || (entry > dialog->entries && entry[-1].num == num)
        || (entry + 1 < dialog->entries + dialog->entries_length && entry[1].num == num)
        || strcmp(entry->conditions ? entry->conditions : "", conditions) != 0
        || strcmp(entry->actions ? entry->actions : "", actions) != 0) {
        return NULL;
    }
    return entry;
}

static DialogFileEntry* dialog_campaign_line(DialogFile* dialog, int num, int iq,
    const char* conditions, int target, const char* actions)
{
    return dialog_campaign_entry(dialog, num, iq, -1, conditions, target, actions);
}

static bool dialog_thorvald_legacy_threat(DialogFile* dialog)
{
    return dialog_campaign_line(dialog, 672, -4, "", 675, "lf4 , re -5")
        && dialog_campaign_line(dialog, 676, -4, "st -14", 0, "co, fl 522")
        && dialog_campaign_line(dialog, 677, -4, "st 15", 681, "");
}

void campaign_repair_dialog(DialogFile* dialog)
{
    const char* module = gamelib_current_module_name_get();
    if (!module || strcmp(module, "Arcanum") != 0) {
        return;
    }

    if (SDL_strcasecmp(dialog->path, "dlg\\01066thorvalddialogue.dlg") == 0) {
        /* Lines 320 and 533 ask Thorvald the same question. The latter
         * requires 1040 both clear and set. Both answers teach the same rumor. */
        const char* effects = "gf1035 1, gf2526 1, ru2027, gf2701 1";
        DialogFileEntry* question = dialog_campaign_line(dialog, 533, 5, "gf1040 0,gf1040 1", 152, "");
        DialogFileEntry* parallel = dialog_campaign_line(dialog, 320, 5, "gf1035 0,gf1040 1", 325, "");
        if (question && parallel
            && dialog_campaign_line(dialog, 123, 5, "gf1040 1,gf1035 0", 142, "")
            && dialog_campaign_line(dialog, 152, 0, "", 0, effects)
            && dialog_campaign_line(dialog, 325, 0, "", 0, effects)
            && dialog_campaign_line(dialog, 526, 0, "", 0, "")) {
            FREE(question->conditions);
            question->conditions = STRDUP(parallel->conditions);
        }

        /* Thorvald gives up his own spectacles when intimidated. Only the
         * separate promise at 674 starts quest 1042. */
        DialogFileEntry* handover = dialog_campaign_line(dialog, 235, 0, "", 0, "in-2806");
        DialogFileEntry* surrender = dialog_campaign_line(dialog, 681, 0, "", 0, "");
        bool hotfix = dialog_campaign_line(dialog, 672, -4, "", 675, "re -5")
            && dialog_campaign_line(dialog, 676, -4, "lf4 1", 0, "co, fl 522")
            && dialog_campaign_line(dialog, 677, -4, "lf4 0", 681, "");
        if (handover && surrender && (hotfix || dialog_thorvald_legacy_threat(dialog))
            && dialog_campaign_line(dialog, 674, -4, "", 0, "in-2806, qu1042 2")
            && dialog_campaign_line(dialog, 675, 0, "", 0, "")
            && dialog_campaign_line(dialog, 682, -4, "", 0, "")) {
            surrender->actions = STRDUP(handover->actions);
        }
    } else if (SDL_strcasecmp(dialog->path, "dlg\\01082qintarra_guards.dlg") == 0) {
        /* Race Mod moved the guard's permission to 45. Leave the local
         * flag, party, race and hostility checks entirely to the dialogue. */
        const char* gate = "lf1 1, pa -6613, gf2002 0";
        DialogFileEntry* normal = dialog_campaign_line(dialog, 16, 5, gate, 46, "");
        DialogFileEntry* simple = dialog_campaign_line(dialog, 17, -4, gate, 46, "");
        if (normal && simple && dialog_campaign_line(dialog, 45, 0, "", 0, "")
            && dialog_campaign_line(dialog, 46, 5, "", -7, "")
            && dialog_campaign_line(dialog, 47, -4, "", -7, "")) {
            normal->response_val = 45;
            simple->response_val = 45;
        }
    } else if (SDL_strcasecmp(dialog->path, "dlg\\01718theo_brightstart.dlg") == 0) {
        /* Expert training takes its own success path to 177. On refusal,
         * return to Theo's question at 72, as in the UAP. */
        DialogFileEntry* request = dialog_campaign_line(dialog, 66, -4, "tr3 -1", 73, "et3 177");
        if (request && dialog_campaign_line(dialog, 65, 5, "tr3 -1", 72, "et3 177")
            && dialog_campaign_line(dialog, 72, 0, "", 0, "")
            && dialog_campaign_line(dialog, 73, 1, "", 72, "")
            && dialog_campaign_line(dialog, 76, -4, "tr3 -1", 72, "et3 177")
            && dialog_campaign_line(dialog, 177, 0, "", 0, "")) {
            request->response_val = 72;
        }
    } else if (SDL_strcasecmp(dialog->path, "dlg\\02025panarii_acolyte.dlg") == 0
        && dialog->entries_length == 21) {
        /* The acolyte has no script instruction 8. Both replies lead to NPC line 8. */
        DialogFileEntry* simple = dialog_campaign_line(dialog, 4, -4, "me 0", -8, "");
        if (simple && dialog_campaign_line(dialog, 2, 5, "me 0", 8, "")
            && dialog_campaign_line(dialog, 8, 0, "", 0, "")
            && dialog_campaign_line(dialog, 11, -4, "", 14, "")) {
            simple->response_val = 8;
        }
    }
}

bool campaign_reply_available(DialogState* state, DialogFile* dialog, DialogFileEntry* entry)
{
    if (entry->conditions == NULL) {
        return true;
    }

    /* The original "st" checks are unsupported. Script 1066 in the hotfix
     * instead records strength <= 14 in local flag 4. */
    if (state->field_17EC == 675 && (entry->num == 676 || entry->num == 677)
        && SDL_strcasecmp(dialog->path, "dlg\\01066thorvalddialogue.dlg") == 0
        && dialog_thorvald_legacy_threat(dialog)
        && dialog_campaign_line(dialog, 681, 0, "", 0, "in-2806")) {
        const char* module = gamelib_current_module_name_get();
        if (module && strcmp(module, "Arcanum") == 0) {
            int strength = stat_level_get(dialog_speaker_get(state->pc_obj), STAT_STRENGTH);
            return entry->num == 677 ? strength >= 15 : strength <= 14;
        }
    }

    /* Myrth's original reply uses an unsupported beauty check. The hotfix
     * tests beauty <= 13 in script 1076 and uses lf8 instead. Keep that
     * variant intact and evaluate the original threshold on the speaker. */
    if (entry->num == 270 && state->field_17EC == 267
        && SDL_strcasecmp(dialog->path, "dlg\\01076myrthdialogue.dlg") == 0
        && entry == dialog_campaign_entry(dialog, 270, 5, GENDER_FEMALE, "re 60, be 14, ch 10", 279, "")
        && dialog_campaign_line(dialog, 279, 0, "", 0, "mm17,mm 6,qu1018 4,ss 9")) {
        const char* module = gamelib_current_module_name_get();
        if (module && strcmp(module, "Arcanum") == 0) {
            return stat_level_get(dialog_speaker_get(state->pc_obj), STAT_BEAUTY) >= 14
                && dialog_conditions_met(state, "re 60, ch 10");
        }
    }
    /* The mayor of Black Root accepts "all the guards are dead" only when
     * global 1003 is exactly 6. Saves made before the examine-slot correction
     * can hold any count there, so check the guards themselves. */
    if (entry->response_val == 200
        && SDL_strcasecmp(dialog->path, "dlg\\01009mayor_blackroot.dlg") == 0) {
        const char* module = gamelib_current_module_name_get();
        char rest[128];
        if (module && strcmp(module, "Arcanum") == 0
            && campaign_blackroot_guard_conditions(entry->conditions, rest, sizeof(rest))) {
            int dead;
            int total;
            campaign_blackroot_guards(&dead, &total);
            bool available = total > 0 && dead == total && dialog_conditions_met(state, rest);
            char line[160];
            snprintf(line, sizeof(line), "event=blackroot_guards reply=%d counter=%d dead=%d total=%d available=%d",
                entry->num, script_global_var_get(1003), dead, total, available);
            campaign_repair_log(line);
            return available;
        }
    }
    return dialog_conditions_met(state, entry->conditions);
}

const char* campaign_dialog_actions(DialogState* state, const DialogFileEntry* entry)
{
    return campaign_reward_actions(gamelib_current_module_name_get(), state->script_num, entry->num,
        state->script_num == 1565 ? quest_state_get(state->pc_obj, 1098) : QUEST_STATE_UNKNOWN,
        entry->actions);
}

/* The original French DLG lacks an opening brace on line 58. Restore the
 * last three fields before tokenization, retaining both texts and IQ.
 * The native script opens Guido's cell at 2 and Jerrold's at 7. */
static bool dialog_repair_warden(char* data, size_t capacity)
{
    static const struct {
        const char* line;
        const char* fields;
    } repairs[] = {
        { "\n{36}", "{gf2678 0, gf2679 1}{52}{}" },
        { "\n{37}", "{gf2677 0, gf2680 1}{62}{}" },
        { "\n{38}", "{gf2678 0, gf2679 1}{52}{}" },
        { "\n{39}", "{gf2677 0, gf2680 1}{62}{}" },
        { "\n{58}", "{}{-2}{$$-500, gf2678 1}" },
        { "\n{59}", "{}{-2}{$$-500, gf2678 1}" },
        { "\n{68}", "{}{-7}{$$-500, gf2677 1}" },
        { "\n{69}", "{}{-7}{$$-500, gf2677 1}" },
    };
    for (size_t i = 0; i < sizeof(repairs) / sizeof(repairs[0]); ++i) {
        char* field = strstr(data, repairs[i].line);
        if (!field) return false;
        char* end = strchr(field, '\r');
        if (!end) return false;
        for (int j = 0; j < 4; ++j) {
            field = strchr(field, '}');
            if (!field || field >= end) return false;
            ++field;
        }
        size_t length = strlen(repairs[i].fields);
        size_t tail = strlen(end) + 1;
        if ((size_t)(field - data) + length + tail > capacity) return false;
        memmove(field + length, end, tail);
        memcpy(field, repairs[i].fields, length);
    }
    return true;
}

size_t campaign_prepare_dialog(TigFile* stream, const char* path, char* buffer, size_t capacity)
{
    const size_t size = 4588;
    if (capacity <= size || SDL_strcasecmp(path, "dlg\\02900prison_warden.dlg") != 0
        || tig_file_source(stream).kind != TIG_FILE_SOURCE_DATABASE
        || tig_file_filelength(stream) != (int)size) {
        return 0;
    }
    if (tig_file_fread(buffer, 1, size, stream) == size
        && campaign_resource_matches(gamelib_current_module_name_get(), buffer, size,
            "f3a11587d72e495d43b2e1815f6b862d8c3fbd931148766a73ba1882a5acb949")) {
        buffer[size] = '\0';
        if (dialog_repair_warden(buffer, capacity)) {
            return strlen(buffer);
        }
    }
    tig_file_rewind(stream);
    return 0;
}
