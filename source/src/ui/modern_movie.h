#ifndef ARCANUM_MODERN_MOVIE_H
#define ARCANUM_MODERN_MOVIE_H

#include <stdbool.h>
#include <stdint.h>

void modern_movie_init(void);
int modern_movie_check(void);
// Opens and checks replacement candidates for the next movie. A running worker
// is abandoned at the first main-thread check at/after the two-second deadline.
// Presses made meanwhile count for whichever movie follows. Cancel if none does.
bool modern_movie_prepare(const char* path, int sound_track);
bool modern_movie_prepare_at(const char* path, int sound_track, uint64_t deadline);
void modern_movie_cancel(void);

#endif
