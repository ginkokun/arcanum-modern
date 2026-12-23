#include "ui/modern_hd_files.h"

#include <stdio.h>

#ifdef _WIN32
#define HD_HELPER "ArcanumModern/hd/hd-media-helper.exe"
#else
#define HD_HELPER "ArcanumModern/hd/hd-media-helper"
#endif
#define HD_PROGRESS "modern-ui/hd-media/progress"
#define HD_WANTED "modern-ui/hd-media/wanted"
/* The helper keeps the same reserve, so both reach the same verdict. */
#define HD_SPACE_MARGIN (64ULL << 20)

static const struct {
    const char* name;
    int width, height;
} hd_presets[MODERN_HD_PRESETS] = {
    { "800", 1600, 800 },
    { "1080", 2160, 1080 },
    { "1440", 2880, 1440 },
};

static struct {
    ModernHdDownload shown;
    SDL_Process* process;
    int rate_preset;
    Uint64 rate_ticks, rate_done;
} hd_download;

const char* modern_hd_preset_name(int preset)
{
    return preset >= 0 && preset < MODERN_HD_PRESETS ? hd_presets[preset].name : "";
}

int modern_hd_preset_for(int width, int height)
{
    for (int i = 0; i < MODERN_HD_PRESETS; i++) {
        /* Letterboxing scales by the smaller ratio. */
        if (hd_presets[i].width >= width || hd_presets[i].height >= height) return i;
    }
    return MODERN_HD_PRESETS - 1;
}

static int hd_preset_index(const char* name)
{
    for (int i = 0; i < MODERN_HD_PRESETS; i++) {
        if (SDL_strcmp(hd_presets[i].name, name) == 0) return i;
    }
    return -1;
}

bool modern_hd_parse_status(const char* text, ModernHdFiles* files)
{
    static const char* const sources[] = { "none", "offline", "cached", "ready" };
    ModernHdFiles result = { 0 };
    bool source = false, space = false;
    while (text && *text) {
        char word[16];
        unsigned long long a, b, c, d;
        int count;
        if (sscanf(text, "source %15s", word) == 1) {
            for (int i = 0; i < (int)SDL_arraysize(sources); i++) {
                if (SDL_strcmp(word, sources[i]) == 0) {
                    result.source = (ModernHdSource)i;
                    source = true;
                }
            }
        } else if (sscanf(text, "free %llu", &a) == 1) {
            result.free_bytes = a;
            space = true;
        } else if (sscanf(text, "maps %llu", &a) == 1) {
            result.map_bytes = a;
        } else if (sscanf(text, "wanted %15s", word) == 1) {
            int preset = hd_preset_index(word);
            if (preset >= 0) result.presets[preset].wanted = true;
        } else if (sscanf(text, "preset %15s %d %llu %llu %llu %llu", word, &count, &a, &b, &c, &d) == 6) {
            int preset = hd_preset_index(word);
            if (preset >= 0) {
                result.presets[preset].files = count;
                result.presets[preset].bytes = a;
                result.presets[preset].needed = b;
                result.presets[preset].removable = c;
                result.presets[preset].received = d;
            }
        }
        text = SDL_strchr(text, '\n');
        if (text) text++;
    }
    result.known = source && space;
    *files = result;
    return result.known;
}

bool modern_hd_preset_ready(const ModernHdPreset* preset)
{
    return preset->files > 0 && preset->needed == 0;
}

bool modern_hd_screen_covered(const ModernHdFiles* files, int preset)
{
    for (int i = preset; i < MODERN_HD_PRESETS; i++) {
        if (modern_hd_preset_ready(&files->presets[i])) return true;
    }
    return false;
}

bool modern_hd_any_installed(const ModernHdFiles* files)
{
    return modern_hd_screen_covered(files, 0);
}

Uint64 modern_hd_space_missing(const ModernHdFiles* files, Uint64 needed)
{
    if (!files->known || !needed) return 0;
    needed += HD_SPACE_MARGIN;
    return needed > files->free_bytes ? needed - files->free_bytes : 0;
}

static SDL_Process* hd_helper(const char* command, const char* option, const char* value, bool instead, bool output, bool input)
{
    SDL_PathInfo info;
    if (!SDL_GetPathInfo(HD_HELPER, &info) || info.type != SDL_PATHTYPE_FILE) return NULL;
    char* game = SDL_GetCurrentDirectory();
    char* path = NULL;
    if (!game || SDL_asprintf(&path, "%s%s", game, HD_HELPER) < 0) {
        SDL_free(game);
        return NULL;
    }
    const char* args[10] = { path, command, "--game", game };
    int count = 4;
    if (input) args[count++] = "--watch-stdin";
    if (option) args[count++] = option;
    if (option && value) args[count++] = value;
    if (instead) args[count++] = "--instead";
    if (SDL_strcmp(command, "install") == 0 || SDL_strcmp(command, "cancel") == 0) args[count++] = "--movies-only";
    SDL_PropertiesID properties = SDL_CreateProperties();
    SDL_SetPointerProperty(properties, SDL_PROP_PROCESS_CREATE_ARGS_POINTER, (void*)args);
    SDL_SetNumberProperty(properties, SDL_PROP_PROCESS_CREATE_STDIN_NUMBER, input ? SDL_PROCESS_STDIO_APP : SDL_PROCESS_STDIO_NULL);
    SDL_SetNumberProperty(properties, SDL_PROP_PROCESS_CREATE_STDOUT_NUMBER, output ? SDL_PROCESS_STDIO_APP : SDL_PROCESS_STDIO_NULL);
    SDL_SetNumberProperty(properties, SDL_PROP_PROCESS_CREATE_STDERR_NUMBER, SDL_PROCESS_STDIO_NULL);
    SDL_Process* process = SDL_CreateProcessWithProperties(properties);
    if (!process) SDL_Log("HD files: cannot start the helper: %s", SDL_GetError());
    SDL_DestroyProperties(properties);
    SDL_free(path);
    SDL_free(game);
    return process;
}

SDL_Process* modern_hd_status_start(bool refresh)
{
    return hd_helper("status", refresh ? "--refresh" : NULL, NULL, false, true, false);
}

bool modern_hd_status_finish(SDL_Process* process, ModernHdFiles* files)
{
    int code = -1;
    char* text = process ? SDL_ReadProcess(process, NULL, &code) : NULL;
    bool ok = text && code == 0 && modern_hd_parse_status(text, files);
    if (!ok) SDL_zerop(files);
    SDL_free(text);
    SDL_DestroyProcess(process);
    return ok;
}

SDL_Process* modern_hd_remove_start(int preset)
{
    return hd_helper("remove", "--preset", modern_hd_preset_name(preset), false, false, false);
}

bool modern_hd_agreed(void)
{
    char* text = SDL_LoadFile(HD_WANTED, NULL);
    if (!text) return false;
    char* rest = NULL;
    bool agreed = false;
    for (char* word = SDL_strtok_r(text, " \t\r\n", &rest); word; word = SDL_strtok_r(NULL, " \t\r\n", &rest)) {
        if (hd_preset_index(word) >= 0) {
            agreed = true;
            break;
        }
    }
    SDL_free(text);
    return agreed;
}

SDL_Process* modern_hd_cancel_start(int preset)
{
    return hd_helper("cancel", preset >= 0 ? "--preset" : NULL, modern_hd_preset_name(preset), false, false, false);
}

void modern_hd_download_stop(void)
{
    if (hd_download.process) {
        /* Finished files and partial ones are both safe to leave as they are. */
        SDL_KillProcess(hd_download.process, true);
        SDL_WaitProcess(hd_download.process, true, NULL);
        SDL_DestroyProcess(hd_download.process);
    }
    SDL_zero(hd_download);
}

static bool hd_download_start(int preset, bool instead)
{
    modern_hd_download_stop();
    SDL_RemovePath(HD_PROGRESS);
    hd_download.process = hd_helper("install", preset >= 0 ? "--preset" : NULL,
        preset >= 0 ? modern_hd_preset_name(preset) : NULL, instead, false, true);
    hd_download.shown.state = hd_download.process ? MODERN_HD_JOB_RUNNING : MODERN_HD_JOB_FAILED;
    hd_download.shown.code = hd_download.process ? 0 : -1;
    hd_download.shown.preset = hd_download.rate_preset = -1;
    return hd_download.process != NULL;
}

bool modern_hd_download_start(int preset)
{
    return hd_download_start(preset, false);
}

bool modern_hd_download_instead(int preset)
{
    return hd_download_start(preset, true);
}

static void hd_download_progress(void)
{
    ModernHdDownload* shown = &hd_download.shown;
    char* text = SDL_LoadFile(HD_PROGRESS, NULL);
    char stage[16], name[16];
    unsigned long long done, total;
    int read = text ? sscanf(text, "%15s %15s %llu %llu", stage, name, &done, &total) : 0;
    SDL_free(text);
    if (read != 4 || SDL_strcmp(stage, "download") != 0) return;
    shown->preset = hd_preset_index(name);
    shown->done = done;
    shown->total = total;
    Uint64 now = SDL_GetTicks();
    if (shown->preset != hd_download.rate_preset || done < hd_download.rate_done) {
        hd_download.rate_preset = shown->preset;
        hd_download.rate_ticks = now;
        hd_download.rate_done = done;
        shown->minutes = 0;
    }
    Uint64 elapsed = now - hd_download.rate_ticks, received = done - hd_download.rate_done;
    if (elapsed >= 4000 && received && total >= done) {
        double left = (double)(total - done) * (double)elapsed / (double)received;
        shown->minutes = (int)SDL_min(left / 60000.0 + 1, 9999.0);
    }
}

const ModernHdDownload* modern_hd_download_poll(void)
{
    if (hd_download.process) {
        int code = 0;
        hd_download_progress();
        if (SDL_WaitProcess(hd_download.process, false, &code)) {
            SDL_DestroyProcess(hd_download.process);
            hd_download.process = NULL;
            hd_download.shown.code = code;
            hd_download.shown.state = code ? MODERN_HD_JOB_FAILED : MODERN_HD_JOB_DONE;
            SDL_Log("HD files: download finished: code %d", code);
        }
    }
    return &hd_download.shown;
}
