#ifndef ARCANUM_UI_MODERN_HD_FILES_H_
#define ARCANUM_UI_MODERN_HD_FILES_H_

#include <SDL3/SDL.h>

/* Optional HD files: what is on disk, what can be downloaded, and the helper
 * process that does the work. Drawing and choices live in the startup dialog. */

enum {
    MODERN_HD_PRESETS = 3, /* movie sizes */
    MODERN_HD_PICTURES = 2, /* portraits, story slides */
    MODERN_HD_NO_MOVIES = -2, /* instead of a movie size: leave also agreed movies alone */
};

typedef enum ModernHdSource {
    MODERN_HD_SOURCE_NONE,
    MODERN_HD_SOURCE_OFFLINE,
    MODERN_HD_SOURCE_BUSY, /* it answered, but has too much to do */
    MODERN_HD_SOURCE_CACHED,
    MODERN_HD_SOURCE_READY,
} ModernHdSource;

typedef struct ModernHdPreset {
    int files;
    Uint64 bytes, needed, removable;
    Uint64 received; /* given back by cancelling an unfinished download */
    bool wanted;
    ModernHdSource source;
} ModernHdPreset;

typedef struct ModernHdFiles {
    bool known;
    ModernHdSource source;
    Uint64 free_bytes, map_bytes;
    ModernHdPreset presets[MODERN_HD_PRESETS];
    ModernHdPreset pictures[MODERN_HD_PICTURES];
} ModernHdFiles;

/* Exit codes of hd-media-helper. */
enum {
    MODERN_HD_DISK_FULL = 4,
    MODERN_HD_UNAVAILABLE = 5,
    MODERN_HD_DAMAGED = 6,
    MODERN_HD_UNSAFE_DRIVE = 8,
    MODERN_HD_OVERLOADED = 9,
};

typedef enum ModernHdJobState {
    MODERN_HD_JOB_OFF,
    MODERN_HD_JOB_RUNNING,
    MODERN_HD_JOB_DONE,
    MODERN_HD_JOB_FAILED,
} ModernHdJobState;

/* The one download, pictures first. It outlives the dialog and stops with the game. */
typedef struct ModernHdDownload {
    ModernHdJobState state;
    int code;
    int preset; /* the movie size, or -1 while a list is checked or pictures arrive */
    bool pictures;
    Uint64 done, total;
    int minutes; /* estimate, or 0 while unknown */
} ModernHdDownload;

const char* modern_hd_preset_name(int preset);
/* Smallest preset whose 2:1 picture fills this output without enlargement. */
int modern_hd_preset_for(int width, int height);
bool modern_hd_parse_status(const char* text, ModernHdFiles* files);
bool modern_hd_preset_ready(const ModernHdPreset* preset);
/* A ready preset already suits the screen, so nothing needs to be offered. */
bool modern_hd_screen_covered(const ModernHdFiles* files, int preset);
bool modern_hd_any_installed(const ModernHdFiles* files);
/* The pictures are one choice for the player. This adds their parts up. */
ModernHdPreset modern_hd_pictures(const ModernHdFiles* files);
/* Leaves out what cannot be downloaded now, although something else can. */
void modern_hd_drop_unreachable(ModernHdFiles* files);
/* Bytes missing on the disk for this choice, or 0 when it fits. While the files
 * are not known it is 0 too, so nothing may start before `known` is set. */
Uint64 modern_hd_space_missing(const ModernHdFiles* files, Uint64 needed);

bool modern_hd_helper_present(void);
SDL_Process* modern_hd_status_start(bool refresh);
/* Reads the finished process, then releases it. */
bool modern_hd_status_finish(SDL_Process* process, ModernHdFiles* files);
/* The helper is there, but the system did not run it the last time it was asked for the status. */
bool modern_hd_helper_blocked(void);
/* True when something the player agreed to may still be waiting. */
bool modern_hd_agreed(void);
/* Forgets every agreement without the helper, for when it cannot run. */
void modern_hd_forget(void);
/* The requests below name a movie size or -1, and with `pictures` also all pictures that `files` lists. */
SDL_Process* modern_hd_remove_start(const ModernHdFiles* files, bool pictures, int preset);
/* Gives up what is unfinished and deletes what was received; naming nothing gives up everything.
 * What was complete before its update stays. */
SDL_Process* modern_hd_cancel_start(const ModernHdFiles* files, bool pictures, int preset);
/* Also continues everything agreed to before, except movies with MODERN_HD_NO_MOVIES. With `instead`, unfinished movies other than
 * `preset` are cancelled. */
bool modern_hd_download_start(const ModernHdFiles* files, bool pictures, int preset, bool instead);
const ModernHdDownload* modern_hd_download_poll(void);
void modern_hd_download_stop(void);
/* True once for each download, when it is past any pictures, however short it was. */
bool modern_hd_pictures_arrived(void);

#endif /* ARCANUM_UI_MODERN_HD_FILES_H_ */
