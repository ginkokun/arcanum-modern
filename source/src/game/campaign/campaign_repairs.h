#ifndef ARCANUM_GAME_CAMPAIGN_REPAIRS_H_
#define ARCANUM_GAME_CAMPAIGN_REPAIRS_H_

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

struct DialogFile;
struct DialogFileEntry;
struct DialogState;
struct ScriptFile;
struct TigFile;

/* Resource loading. The engine retains ownership of the stream and buffers. */
size_t campaign_prepare_dialog(struct TigFile* stream, const char* path, char* buffer, size_t capacity);
void campaign_repair_dialog(struct DialogFile* dialog);
void campaign_repair_script(int id, struct ScriptFile* file);

bool campaign_reply_available(struct DialogState* state, struct DialogFile* dialog, struct DialogFileEntry* entry);
const char* campaign_dialog_actions(struct DialogState* state, const struct DialogFileEntry* entry);
const char* campaign_reward_actions(const char* module, int script, int line, int quest_state, const char* actions);
unsigned campaign_critter_flags(const char* module, int prototype, const unsigned char* guid, unsigned flags);
bool campaign_guard_death_script(const char* module, int prototype, const unsigned char* guid,
    int examine_script, int dying_script);
bool campaign_blackroot_guard_conditions(const char* conditions, char* rest, size_t size);

/* ArcanumModern/campaign-repairs.log: at most 20 records per second. */
void campaign_repair_log(const char* line);

/* Only valid for the duration of a resurrection attempt. */
typedef struct CampaignResurrection {
    bool active;
    bool death_flag_was_clear;
} CampaignResurrection;

CampaignResurrection campaign_resurrection_begin(int64_t obj);
void campaign_resurrection_after_script(CampaignResurrection state);
void campaign_resurrection_finish(CampaignResurrection state, int64_t obj, bool reanimated);

int campaign_slide_index(int slide);
bool campaign_slide_assets(int slide, char* image, size_t image_size, char* speech, size_t speech_size);

#endif
