#include "campaign_repairs.h"
#include "campaign_resources.h"

#include <stdio.h>
#include <string.h>

#include "game/critter.h"
#include "game/gamelib.h"
#include "game/obj.h"
#include "game/script_internal.h"

enum { LOGHAIRE_DEAD = 2690 };

/* The exiled and royal instances share a prototype. Only the royal
 * instance has the broken death-flag reset on SAP_RESURRECT. */
static bool is_loghaire_resurrection(int64_t obj)
{
    static const unsigned char king[16] = {
        0x00, 0xA8, 0x77, 0xC4, 0x8E, 0xE3, 0xF1, 0x44,
        0xA9, 0x96, 0xC6, 0x6B, 0xF9, 0xE2, 0xB3, 0xF2,
    };
    ObjectID id = obj_get_id(obj);
    if (id.type != OID_TYPE_GUID || memcmp(id.d.g.data, king, sizeof(king)) != 0) {
        return false;
    }

    Script script;
    obj_arrayfield_script_get(obj, OBJ_F_SCRIPTS_IDX, SAP_RESURRECT, &script);
    if (script.num != 3054) {
        return false;
    }
    ScriptFile* file = script_lock(script.num);
    if (!file) {
        return false;
    }
    bool matches = file->flags == 0 && file->num_entries == 2
        && campaign_resource_matches(gamelib_current_module_name_get(), file->entries,
            file->num_entries * sizeof(*file->entries),
            "1cc458473daa9e0163a12e2582e039be3e5b53a87a35096c1f833bd422ebc8f6");
    script_unlock(script.num);
    return matches;
}

/* Script 3054 writes 1 even on a failed attempt. Restore the pre-cast
 * state immediately after the callback, before the engine can reject it. */
CampaignResurrection campaign_resurrection_begin(int64_t obj)
{
    CampaignResurrection state = { 0 };
    state.active = is_loghaire_resurrection(obj);
    state.death_flag_was_clear = state.active && !script_global_flag_get(LOGHAIRE_DEAD);
    return state;
}

void campaign_resurrection_after_script(CampaignResurrection state)
{
    if (state.death_flag_was_clear) {
        script_global_flag_set(LOGHAIRE_DEAD, 0);
    }
}

void campaign_resurrection_finish(CampaignResurrection state, int64_t obj, bool reanimated)
{
    if (state.active && !reanimated && !critter_is_dead(obj)) {
        script_global_flag_set(LOGHAIRE_DEAD, 0);
    }
}

/* Read the installed mapping first so an existing replacement at 46 wins. */
int campaign_slide_index(int slide)
{
    return slide == MODERN_SLIDE_SHROUDED_HILLS_UNRESOLVED ? 46 : slide;
}

bool campaign_slide_assets(int slide, char* bmp_path, size_t bmp_path_maxlen, char* speech_path, size_t speech_path_maxlen)
{
    if (slide == MODERN_SLIDE_SHROUDED_HILLS_UNRESOLVED
        && SDL_strcasecmp(bmp_path, "slide\\Credits2.bmp") == 0
        && SDL_strcasecmp(speech_path, "sound\\speech\\slide\\10second.mp3") == 0) {
        /* Lukan hires someone else to destroy the materials. Slide 7
         * depicts the same ruins but its narration blames the player. */
        snprintf(bmp_path, bmp_path_maxlen, "slide\\ShroudedDeath.bmp");
        snprintf(speech_path, speech_path_maxlen, "sound\\speech\\slide\\v42_m.mp3");
        return tig_file_exists(bmp_path, NULL) && tig_file_exists(speech_path, NULL);
    }

    return true;
}
