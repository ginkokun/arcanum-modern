#include "campaign_repairs.h"

#include <stdio.h>
#include <string.h>

/* Willoughsby's negotiation reward marks quest 1098 complete on the NPC line,
 * but sets the dialogue's local exit flag only on a later player response.
 * Re-entering after interruption must still allow the training dialogue. Skip
 * only the money action when the native quest record already says completed.
 * Exact action matching leaves modified rewards and unrelated campaigns alone.
 * No additional state is serialized, including for existing campaigns. */
const char* campaign_reward_actions(const char* module, int script,
    int line, int quest_state, const char* actions)
{
    if (!module || strcmp(module, "Arcanum") != 0 || script != 1565
        || quest_state != 4 || !actions) {
        return actions;
    }
    if (line == 50 && strcmp(actions, "$$7000, qu1098 4") == 0) {
        return actions + 8;
    }
    if (line == 73 && strcmp(actions, "$$11000, rp 1044, qu1098 4") == 0) {
        return actions + 9;
    }
    return actions;
}

/* One native Tarant sewer instance overrides its mechanical prototype's flags.
 * Restore only the missing mechanical bit. Keep every other instance override
 * and use the existing native flag, which CE can read without this correction.
 * These are the GUID bytes stored in the MOB, not its filename's byte order. */
unsigned campaign_critter_flags(const char* module,
    int prototype, const unsigned char* guid, unsigned flags)
{
    static const unsigned char arachnid[16] = {
        0x47, 0xF7, 0xC5, 0xDE, 0x80, 0x15, 0xD4, 0x11,
        0x8F, 0x1D, 0x00, 0xE0, 0x29, 0x20, 0x22, 0x0C,
    };
    if (module && strcmp(module, "Arcanum") == 0 && prototype == 28343
        && guid && memcmp(guid, arachnid, sizeof(arachnid)) == 0) {
        return flags | 0x20000000u; /* OCF_MECHANICAL */
    }
    return flags;
}

/* Script 1018 adds one to global 1003 whenever it runs; the Black Root
 * mayor's "all the guards are dead" reply needs that count at 6. Five native
 * Tarant guards carry it in their dying slot, but this one carries it in its
 * examine slot, so hovering over or talking to it also counted. Move it to
 * the dying slot. Both are ordinary saved script fields that CE reads. */
bool campaign_guard_death_script(const char* module, int prototype,
    const unsigned char* guid, int examine_script, int dying_script)
{
    static const unsigned char guard[16] = {
        0x93, 0x57, 0x6F, 0x06, 0x58, 0x58, 0x8F, 0x4B,
        0x82, 0x24, 0x93, 0x74, 0x9C, 0x15, 0x29, 0x14,
    };
    return module && strcmp(module, "Arcanum") == 0 && prototype == 17098
        && guid && memcmp(guid, guard, sizeof(guard)) == 0
        && examine_script == 1018 && dying_script == 0;
}

/* Saves made before that correction can hold any count. When a mayor reply's
 * conditions end with the native "gv 1003 6", return the remaining conditions
 * so the caller can test the guards themselves instead. */
bool campaign_blackroot_guard_conditions(const char* conditions, char* rest, size_t size)
{
    static const char test[] = "gv 1003 6";
    size_t length = conditions ? strlen(conditions) : 0;
    size_t prefix = length - (sizeof(test) - 1);
    if (length < sizeof(test) - 1 || strcmp(conditions + prefix, test) != 0) {
        return false;
    }
    if (prefix > 0) {
        if (prefix < 2 || strncmp(conditions + prefix - 2, ", ", 2) != 0) {
            return false;
        }
        prefix -= 2;
    }
    if (!rest || prefix >= size) {
        return false;
    }
    snprintf(rest, size, "%.*s", (int)prefix, conditions);
    return true;
}
