#ifndef ARCANUM_MODERN_MOVIE_FILE_H
#define ARCANUM_MODERN_MOVIE_FILE_H

#include <stdbool.h>

struct AVFormatContext;
struct AVPacket;
struct SDL_Renderer;

#define MODERN_MOVIE_DIR "modern-ui/hd-movies/"

// An open replacement movie, already checked up to its first picture.
typedef struct MovieFile MovieFile;

bool movie_file_is_replacement(const char* path);

// Picks the best usable size of a replacement for the renderer's output, or
// returns NULL within two seconds. Files are only opened on a worker thread.
MovieFile* movie_file_open(const char* path, int sound_track, struct SDL_Renderer* renderer);

// Owned by the movie file. Read packets with movie_file_read only: the ones
// used for the check come first.
struct AVFormatContext* movie_file_format(MovieFile* file);
int movie_file_read(MovieFile* file, struct AVPacket* packet);
void movie_file_close(MovieFile* file);

#endif
