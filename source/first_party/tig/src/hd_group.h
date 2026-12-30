#ifndef TIG_HD_GROUP_H
#define TIG_HD_GROUP_H
#include "hd_manifest.h"
#include "hd_provenance.h"
#include "hd_store.h"
typedef struct HdSource HdSource;
typedef struct { int w, h; unsigned char *rgba; } HdImage;
/* Caller owns w*h*4 bytes; scratch caps cumulative libpng allocations. No world state. */
bool hd_decode_rgba(HdImage *image, const unsigned char *bytes, size_t n, size_t scratch, int axis);
/* Opens, reads, checks and decodes one image of a validated manifest row. Without
 * out->rgba the pixels are checked and dropped. staging caps the file and libpng's
 * memory together; running over that cap is damage, not a shortage. */
HdReadResult hd_image_read(const HdManifest* root, json_t* frame, HdImage* out, size_t staging, int axis);
typedef struct HdGroup HdGroup;

/* Main-thread generation boundary (also on source changes). Roots borrowed until reconfigure; pins survive. */
void hd_groups_configure(HdManifest *roots, size_t count, size_t resident, size_t staging, int renderer_axis);
/* The same boundary for an opened set (HD_STORE_SET), also borrowed. Its index
 * and open parts belong to the store and survive. */
void hd_groups_configure_set(HdStore* store, size_t resident, size_t staging, int renderer_axis);
bool hd_groups_enabled(void);
/* Changes when a listing may have changed what a source without HD was refused
 * for. Always the same for v1 roots. */
uint32_t hd_source_round(void);
/* Only a live mode boundary retires old action pins for drawing. A set was read
 * once at the start of the process; a v1 store is read again every time. */
bool hd_live_pack(bool enable, int axis);
/* A resize drops the HD targets, not the art. A healthy set stays as it is for
 * the next hd_live_pack(true) with the same axis; anything else is closed now. */
void hd_live_hold(void);
bool hd_live_failed(void);
/* Once after a part was quarantined: what is on the screen may show it still. */
bool hd_live_dropped(void);
size_t hd_live_bytes(void);
extern size_t hd_live_limit; /* bytes of decoded images; a test sets a smaller one */
bool hd_static_enabled(void);
bool hd_ambient_enabled(void);
void hd_ambient_stats_begin(void);
void hd_ambient_present(uint64_t serial, int reason, bool requested, bool shown);
bool hd_actor_enabled(void);
void hd_action_pin(int64_t owner, HdSource* source, const char* winner, int palette);
void hd_action_release(int64_t owner);
void hd_action_clear(void);
const HdImage* hd_action_frame(const char* path, const HdStamp stamp, int palette, int direction, int frame);
const HdImage* hd_static_frame(HdSource* source, int palette, int direction, int frame);
HdSource* hd_source_prepare(const char* winner, const HdStamp stamp, int palette, size_t* wait_bytes);
bool hd_source_room_ready(size_t wait_bytes);
/* A decisive cached action returns its borrowed verified source or NULL for original. */
bool hd_action_cached(int64_t owner, const char* winner, const HdStamp stamp, int palette, HdSource** result);
void hd_static_hold(HdGroup* group);
void hd_static_cancel(void);
void hd_source_release(HdSource *source);
/* Before paint only: pin the result (NULL = original) for the action. Pass -1 for custom/unknown palettes. */
HdGroup *tig_art_hd_begin(tig_art_id_t id, int palette);
HdGroup *hd_group_pin(HdSource *source, int effective_palette);
const HdImage *hd_group_frame(const HdGroup *group, int rotation, int frame);
void hd_group_release(HdGroup *group);
#endif
