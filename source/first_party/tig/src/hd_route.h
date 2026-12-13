#ifndef TIG_HD_ROUTE_H
#define TIG_HD_ROUTE_H
#include "hd_provenance.h"
extern bool hd_route_world, hd_route_sample;
void hd_route_start(uint64_t sdl, uint64_t mono);
void hd_route_stop(void);
void hd_route_candidate(const char *winner, const HdStamp stamp, bool actor, int palette,
    int rotations, int frames, int direction, int frame, int width, int height);
uint64_t hd_route_last_return(void);
void hd_route_present(bool loaded, int reason);
#endif
