#ifndef ARCANUM_MODERN_MOVIE_FILE_H
#define ARCANUM_MODERN_MOVIE_FILE_H

#include <stdbool.h>

struct AVFormatContext;
struct AVPacket;

#define MODERN_MOVIE_DIR "modern-ui/hd-movies/"

// An open replacement movie, already checked up to its first picture.
typedef struct MovieFile MovieFile;

// Picks the best usable size of a replacement for the current output, checks it
// and keeps it open for the next movie. Returns false within two seconds if
// there is none. Files are only touched on a worker thread until then.
bool movie_file_prepare(const char* path, int sound_track);

// Hands the prepared file to the player, or returns NULL.
MovieFile* movie_file_take(void);

// Owned by the movie file. Read packets with movie_file_read only: the ones
// used for the check come first.
struct AVFormatContext* movie_file_format(MovieFile* file);
int movie_file_read(MovieFile* file, struct AVPacket* packet);
void movie_file_close(MovieFile* file);

#endif
