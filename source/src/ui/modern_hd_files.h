#ifndef ARCANUM_UI_MODERN_HD_FILES_H_
#define ARCANUM_UI_MODERN_HD_FILES_H_

#include <SDL3/SDL.h>

/* Optional HD files: what is on disk, what can be downloaded, and the helper
 * process that does the work. Drawing and choices live in the startup dialog. */

enum { MODERN_HD_PRESETS = 3 };

typedef enum ModernHdSource {
    MODERN_HD_SOURCE_NONE,
    MODERN_HD_SOURCE_OFFLINE,
    MODERN_HD_SOURCE_CACHED,
    MODERN_HD_SOURCE_READY,
} ModernHdSource;

typedef struct ModernHdPreset {
    int files;
    Uint64 bytes, needed, removable;
    Uint64 received; /* given back by cancelling an unfinished download */
    bool wanted;
} ModernHdPreset;

typedef struct ModernHdFiles {
    bool known;
    ModernHdSource source;
    Uint64 free_bytes, map_bytes;
    ModernHdPreset presets[MODERN_HD_PRESETS];
} ModernHdFiles;

/* Exit codes of hd-media-helper. */
enum {
    MODERN_HD_DISK_FULL = 4,
    MODERN_HD_UNAVAILABLE = 5,
    MODERN_HD_DAMAGED = 6,
    MODERN_HD_UNSAFE_DRIVE = 8,
};

typedef enum ModernHdJobState {
    MODERN_HD_JOB_OFF,
    MODERN_HD_JOB_RUNNING,
    MODERN_HD_JOB_DONE,
    MODERN_HD_JOB_FAILED,
} ModernHdJobState;

/* The one movie download. It outlives the dialog and stops with the game. */
typedef struct ModernHdDownload {
    ModernHdJobState state;
    int code;
    int preset; /* -1 while the file list is being checked */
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
/* Bytes missing on the disk for this choice, or 0 when it fits. While the files
 * are not known it is 0 too, so nothing may start before `known` is set. */
Uint64 modern_hd_space_missing(const ModernHdFiles* files, Uint64 needed);

SDL_Process* modern_hd_status_start(bool refresh);
/* Reads the finished process, then releases it. */
bool modern_hd_status_finish(SDL_Process* process, ModernHdFiles* files);
SDL_Process* modern_hd_remove_start(int preset);

/* True when movie presets the player agreed to may still be waiting. */
bool modern_hd_agreed(void);
/* Gives up one such preset, or all agreed movie presets with -1, and deletes what was received.
 * A preset that was complete before its update stays. */
SDL_Process* modern_hd_cancel_start(int preset);
/* preset -1 continues only movie presets the player already agreed to. */
bool modern_hd_download_start(int preset);
/* The same, but instead of what is unfinished, which is then cancelled. */
bool modern_hd_download_instead(int preset);
const ModernHdDownload* modern_hd_download_poll(void);
void modern_hd_download_stop(void);

#endif /* ARCANUM_UI_MODERN_HD_FILES_H_ */
