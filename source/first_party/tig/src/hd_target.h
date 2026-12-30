#ifndef TIG_HD_TARGET_H
#define TIG_HD_TARGET_H

#ifndef ARC_HD_SLICE
#define hd_targets_configure(bytes, axis) ((void)0)
#define hd_write(src, dst, ok, overwrite) ((void)0)
#define hd_target_release(s) ((void)0)
#define hd_targets_window(on) ((void)0)
#define hd_original_begin(src, dst, rect) ((void)0)
#define hd_original_end(dst) ((void)0)
#else
#include "tig/rect.h"

typedef struct {
    uint32_t *pixels;
    int w, h, pitch; /* physical XRGB8888, byte stride */
    SDL_Rect clip;
    uint64_t generation, order;
    bool valid;
} HdTarget;

/* Main thread only. Zero disables; a fresh configuration discards all backings.
 * Views are borrowed until the next mutation. Never sample an invalid target. */
enum {
    HD_TARGETS_SCREENS = 4,
    HD_TARGETS_MIN = 64 * 1024 * 1024,
    HD_TARGETS_MAX = 448 * 1024 * 1024,
};
size_t hd_targets_budget(const SDL_Surface* screen);
void hd_targets_configure(size_t bytes, int renderer_axis);
size_t hd_targets_bytes(void);
size_t hd_targets_peak_bytes(void); /* process high-water, backing pool only */
bool hd_targets_enabled(void);
bool hd_targets_paused(void);
void hd_targets_pause(bool pause);
bool hd_targets_pending(void);
bool hd_targets_exhausted(void);
extern bool hd_front_incomplete;
void hd_seed_front(void);
bool hd_rebuilding_front(void);
extern bool hd_transition;
extern size_t hd_transition_peak;
extern unsigned hd_failed_count;
bool hd_inputs_ready(SDL_Surface *front);
bool hd_covers(TigVideoBuffer *src, const TigRect *r);
void hd_write(SDL_Surface *src, SDL_Surface *dst, bool ok, bool overwrite);
const HdTarget *hd_target_get(SDL_Surface *logical);
void hd_target_release(SDL_Surface *logical);
/* What the renderer's copy needs since the last take: move the old picture,
 * then replace the regions, which can overlap. No regions and no move mean
 * that the copy is still the same picture. */
enum { HD_CHANGED_MAX = 12 };
typedef struct {
    const uint32_t* pixels; /* whole picture, with the pitch of the target */
    SDL_Point moved;
    SDL_Rect regions[HD_CHANGED_MAX];
    int count;
} HdTargetUpdate;
bool hd_target_take_update(SDL_Surface* logical, HdTargetUpdate* out);
/* Call before the write it describes. A window that alone fills the screen is
 * not copied: true means that the screen's target reads its pixels instead. */
bool hd_target_share(SDL_Surface* dst, SDL_Surface* src, const SDL_Rect* rect);
/* Before the pixels of a target that is only a source are read. */
void hd_target_unshare(SDL_Surface* logical);
/* Call before a target is copied onto itself, moved by logical pixels. */
void hd_target_move(SDL_Surface* logical, int dx, int dy);
bool hd_target_seed_original(SDL_Surface* logical);
void hd_targets_window(bool composing);
SDL_Surface *hd_art_surface(TigVideoBuffer *buffer);
extern SDL_Surface *hd_art_destination;
bool hd_targets_follow(SDL_Surface *src, SDL_Surface *dst);
void hd_targets_reject(void);
uint64_t hd_targets_rejections(void); /* diagnostic total since configuration */
bool hd_targets_rejected(void); /* current candidate only */
void hd_targets_classic_presented(void);
/* Around a write that HD cannot repeat: raw pixel access or a scaled copy. The
 * changed pixels show the original art, doubled; everything else stays HD.
 * One unsupported draw used to turn the whole picture to Classic, and every
 * retry then redrew the map. */
void hd_original_begin(SDL_Surface* src, SDL_Surface* dst, const SDL_Rect* rect);
void hd_original_end(SDL_Surface* dst);
/* After such a write, when its old pixels were not kept: the region becomes
 * the original. `valid` tells whether HD was complete before the write. */
void hd_original_region(SDL_Surface* dst, const SDL_Rect* rect, bool valid);

/* Begin only a participating physical write. On success acknowledge its saved
 * order; 'overwrite' means every sample in the returned clip was defined. */
const HdTarget *hd_target_begin(SDL_Surface *logical, const TigRect *rect);
void hd_target_finish(SDL_Surface *logical, uint64_t order, bool overwrite);
#endif
#endif
