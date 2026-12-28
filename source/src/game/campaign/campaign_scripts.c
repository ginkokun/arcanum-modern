#include "campaign_repairs.h"
#include "campaign_resources.h"

#include "game/gamelib.h"
#include "game/script.h"

/* Match the complete instruction array, independent of the localized header.
 * The UAP already repairs 1539, 1164 and 2922. Never migrate saved flags. */
void campaign_repair_script(int id, ScriptFile* file)
{
    static const struct {
        int id;
        int count;
        int index;
        int value;
        const char* digest;
    } repairs[] = {
        /* Repeat bribe attempts must reach FLOAT_LINE 25, like script 1538. */
        { 1537, 14, 3, 6, "4fa481e943ee31cd4634a33f3e925ecdaf43b095521ccb8eb28bac22cb71e3ca" },
        { 1539, 19, 3, 6, "961cb187a894af1eeeaa4e4a4881c6b9d6ab12d38da57c903169cc1a4e462877" },
        /* Alexander's death must not set Lianna's death flag (2685). */
        { 1164, 3, 0, 2688, "2f2d4c440572bfc54b8ac3c5704dd140d35871da9b2384b4a1ab40cecb4a4a9d" },
        /* The dwarven ending tests Magnus's discovery, not Brehgo (2642). */
        { 2922, 20, 14, 2462, "2189296bed7dd701a5f2cce9beb109dcedaa3a264a31c1e7293fe6eb30e03da3" },
        /* Only the unresolved bridge branch requests the second credits page. */
        { 2928, 19, 8, MODERN_SLIDE_SHROUDED_HILLS_UNRESOLVED, "2eee8f7fbeae264b6277429d7e1afe019432359ae86c87d75f44f679e6d8b047" },
    };

    for (size_t i = 0; i < sizeof(repairs) / sizeof(repairs[0]); ++i) {
        if (repairs[i].id == id && repairs[i].count == file->num_entries
            && campaign_resource_matches(gamelib_current_module_name_get(), file->entries,
                file->num_entries * sizeof(*file->entries), repairs[i].digest)) {
            ScriptCondition* entry = &file->entries[repairs[i].index];
            if (id == 2922) {
                entry->op_value[0] = repairs[i].value;
            } else {
                entry->action.op_value[0] = repairs[i].value;
            }
            return;
        }
    }
}
