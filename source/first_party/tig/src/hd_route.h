#ifndef TIG_HD_ROUTE_H
#define TIG_HD_ROUTE_H
#include "hd_provenance.h"
enum HdRouteDrop {
    HR_NOT_VISITED, HR_OTHER_TYPE, HR_TARGET, HR_OVERRIDE, HR_COLOR, HR_BLEND, HR_FLAGS,
    HR_NO_PALETTE, HR_CHANGED, HR_SURFACE, HR_SCALE, HR_SHAPE, HR_CACHE, HR_CLIP,
    HR_SEQUENCE, HR_TIMING, HR_OWNER, HR_PATH, HR_BADART, HR_FAILED, HR_SHAPE_PASS, HR_LIMIT
};
enum HdRouteShadow { HS_NONE, HS_SOURCE, HS_AMBIENT, HS_LIMIT };
extern enum HdRouteShadow hd_route_shadow;
extern enum HdRouteDrop hd_route_reason;
extern bool hd_route_world, hd_route_sample;
void hd_route_start(uint64_t sdl, uint64_t mono);
void hd_route_stop(void);
void hd_route_candidate(const char *winner, const HdStamp stamp, bool actor, int palette,
    int rotations, int frames, int direction, int frame, int width, int height);
uint64_t hd_route_last_return(void);
#ifdef ARC_HD_AMBIENT_POC
#include "hd_target.h"
extern bool hd_route_lit;
void hd_route_present(bool loaded, int reason, bool hd, const HdTarget *target);
#else
void hd_route_present(bool loaded, int reason);
#endif
#endif
