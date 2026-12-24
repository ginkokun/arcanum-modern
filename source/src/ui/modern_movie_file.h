#ifndef ARCANUM_MODERN_MOVIE_FILE_H
#define ARCANUM_MODERN_MOVIE_FILE_H

#include <stdbool.h>
#include <stdint.h>

struct AVFormatContext;
struct AVPacket;

// An open replacement movie, already checked up to its first picture.
typedef struct MovieFile MovieFile;

// Checks all eligible replacements under one absolute main-thread deadline and
// keeps the accepted open file for the next movie. At the deadline, take DONE
// or abandon RUNNING; never wait for the worker. Before DONE only the worker
// touches the file.
bool movie_file_prepare(const char* path, int sound_track, uint64_t deadline);
int64_t movie_file_packet_count(MovieFile* file);
// The output pixel size captured on main before the worker began.
void movie_file_selection(MovieFile* file, unsigned* variant, int* output_width, int* output_height);

// Hands the prepared file to the player, or returns NULL.
MovieFile* movie_file_take(void);

// Owned by the movie file. Read packets with movie_file_read only: the ones
// used for the check come first.
struct AVFormatContext* movie_file_format(MovieFile* file);
int movie_file_read(MovieFile* file, struct AVPacket* packet);
void movie_file_close(MovieFile* file);

#endif
