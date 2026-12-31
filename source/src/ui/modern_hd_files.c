#include "ui/modern_hd_files.h"

#include <stdio.h>

#ifdef _WIN32
#define HD_HELPER "ArcanumModern/hd/hd-media-helper.exe"
#else
#define HD_HELPER "ArcanumModern/hd/hd-media-helper"
#endif
#define HD_PROGRESS "modern-ui/hd-media/progress"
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

static const char* const hd_pictures[MODERN_HD_PICTURES] = { "portraits", "slides" };
/* What the player agreed to, one list for each component. */
static const char* const hd_wanted[] = { "modern-ui/hd-media/wanted", "modern-ui/hd-media/portraits/wanted",
    "modern-ui/hd-media/slides/wanted" };
static bool hd_blocked;

static struct {
    ModernHdDownload shown;
    SDL_Process* process;
    int rate_part;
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

/* A movie size, or MODERN_HD_PRESETS and up for a kind of picture. */
static int hd_part_index(const char* name)
{
    for (int i = 0; i < MODERN_HD_PRESETS; i++) {
        if (SDL_strcmp(hd_presets[i].name, name) == 0) return i;
    }
    for (int i = 0; i < MODERN_HD_PICTURES; i++) {
        if (SDL_strcmp(hd_pictures[i], name) == 0) return MODERN_HD_PRESETS + i;
    }
    return -1;
}

static ModernHdPreset* hd_part(ModernHdFiles* files, const char* name)
{
    int part = hd_part_index(name);
    return part < 0 ? NULL : part < MODERN_HD_PRESETS ? &files->presets[part]
                                                      : &files->pictures[part - MODERN_HD_PRESETS];
}

static bool hd_source(const char* word, ModernHdSource* source)
{
    static const char* const sources[] = { "none", "offline", "busy", "cached", "ready" };
    for (int i = 0; i < (int)SDL_arraysize(sources); i++) {
        if (SDL_strcmp(word, sources[i]) != 0) continue;
        *source = (ModernHdSource)i;
        return true;
    }
    return false;
}

/* Each part gets the source of its own component, if the answer names one. */
static void hd_part_sources(ModernHdFiles* files, const ModernHdSource* sources, const bool* named)
{
    for (int i = 0; i < MODERN_HD_PRESETS + MODERN_HD_PICTURES; i++) {
        ModernHdPreset* part = i < MODERN_HD_PRESETS ? &files->presets[i] : &files->pictures[i - MODERN_HD_PRESETS];
        int component = i < MODERN_HD_PRESETS ? 0 : i - MODERN_HD_PRESETS + 1;
        part->source = named[component] ? sources[component] : files->source;
        /* Stopped by the project: it is neither offered nor waited for, only deleted. */
        if (part->source == MODERN_HD_SOURCE_NONE && files->source != MODERN_HD_SOURCE_NONE && part->needed) {
            part->files = 0;
            part->bytes = part->needed = 0;
            part->wanted = false;
        }
    }
}

bool modern_hd_parse_status(const char* text, ModernHdFiles* files)
{
    ModernHdFiles result = { 0 };
    ModernHdSource components[1 + MODERN_HD_PICTURES] = { 0 };
    bool named[1 + MODERN_HD_PICTURES] = { 0 };
    bool source = false, space = false;
    while (text && *text) {
        char word[16], state[16];
        unsigned long long a, b, c, d;
        int count;
        if (sscanf(text, "source %15s", word) == 1) {
            source = hd_source(word, &result.source) || source;
        } else if (sscanf(text, "component %15s %15s", word, state) == 2) {
            int part = hd_part_index(word), component = SDL_strcmp(word, "movies") == 0 ? 0 : part - MODERN_HD_PRESETS + 1;
            if (component == 0 || part >= MODERN_HD_PRESETS) named[component] = hd_source(state, &components[component]);
        } else if (sscanf(text, "free %llu", &a) == 1) {
            result.free_bytes = a;
            space = true;
        } else if (sscanf(text, "maps %llu", &a) == 1) {
            result.map_bytes = a;
        } else if (sscanf(text, "wanted %15s", word) == 1) {
            ModernHdPreset* part = hd_part(&result, word);
            if (part) part->wanted = true;
        } else if (sscanf(text, "preset %15s %d %llu %llu %llu %llu", word, &count, &a, &b, &c, &d) == 6) {
            ModernHdPreset* part = hd_part(&result, word);
            if (part) *part = (ModernHdPreset) { count, a, b, c, d, part->wanted, MODERN_HD_SOURCE_NONE };
        }
        text = SDL_strchr(text, '\n');
        if (text) text++;
    }
    hd_part_sources(&result, components, named);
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

ModernHdPreset modern_hd_pictures(const ModernHdFiles* files)
{
    ModernHdPreset sum = { 0 };
    bool busy = false, obtainable = false;
    Uint64 obtainable_bytes = 0;
    for (int i = 0; i < MODERN_HD_PICTURES; i++) {
        const ModernHdPreset* part = &files->pictures[i];
        sum.files += part->files;
        sum.bytes += part->bytes;
        sum.needed += part->needed;
        sum.removable += part->removable;
        sum.received += part->received;
        sum.wanted = sum.wanted || part->wanted;
        if (part->files && part->source > sum.source) sum.source = part->source;
        busy |= part->source == MODERN_HD_SOURCE_BUSY;
        if (part->files && part->needed && part->source >= MODERN_HD_SOURCE_CACHED) {
            obtainable = true;
            obtainable_bytes += part->needed;
        }
    }
    /* A complete healthy component does not make an overloaded unlisted one ready.
     * Keep a healthy downloadable component available, however. */
    if (busy) {
        if (!obtainable)
            sum.source = MODERN_HD_SOURCE_BUSY;
        else
            sum.needed = obtainable_bytes; /* Do not reserve space for unavailable work. */
    }
    return sum;
}

void modern_hd_drop_unreachable(ModernHdFiles* files)
{
    for (int i = 0; i < MODERN_HD_PRESETS + MODERN_HD_PICTURES; i++) {
        ModernHdPreset* part = i < MODERN_HD_PRESETS ? &files->presets[i] : &files->pictures[i - MODERN_HD_PRESETS];
        if (part->source == MODERN_HD_SOURCE_READY || !part->needed) continue;
        part->files = 0;
        part->needed = 0;
    }
}

Uint64 modern_hd_space_missing(const ModernHdFiles* files, Uint64 needed)
{
    if (!files->known || !needed) return 0;
    needed += HD_SPACE_MARGIN;
    return needed > files->free_bytes ? needed - files->free_bytes : 0;
}

typedef struct HdRequest {
    const char* command;
    const ModernHdFiles* files;
    bool pictures;
    int preset;
    bool instead, refresh, output, input;
} HdRequest;

bool modern_hd_helper_present(void)
{
    SDL_PathInfo info;
    return SDL_GetPathInfo(HD_HELPER, &info) && info.type == SDL_PATHTYPE_FILE;
}

/* A kind that is no longer listed can still have files to delete. While the files are not
 * known every kind is named, since a request that names nothing means everything. */
static bool hd_names(const HdRequest* request, const ModernHdPreset* part)
{
    if (!request->files->known) return SDL_strcmp(request->command, "install") != 0;
    return part->files || (SDL_strcmp(request->command, "install") != 0 && (part->removable || part->received));
}

/* A helper that is replaced may not have recorded its own request yet, so the next one
 * repeats what else was agreed to. */
static bool hd_repeats(const HdRequest* request, const ModernHdPreset* part)
{
    return part->wanted && part->files && !request->instead && SDL_strcmp(request->command, "install") == 0;
}

static SDL_Process* hd_helper(HdRequest request)
{
    if (!modern_hd_helper_present()) return NULL;
    char* game = SDL_GetCurrentDirectory();
    char* path = NULL;
    if (!game || SDL_asprintf(&path, "%s%s", game, HD_HELPER) < 0) {
        SDL_free(game);
        return NULL;
    }
    const char* args[10 + 2 * (MODERN_HD_PICTURES + MODERN_HD_PRESETS) + 1] = { path, request.command, "--game", game, "--component", "media" };
    int count = 6;
    if (request.input) args[count++] = "--watch-stdin";
    if (request.refresh) args[count++] = "--refresh";
    for (int i = 0; request.files && i < MODERN_HD_PICTURES; i++) {
        const ModernHdPreset* part = &request.files->pictures[i];
        if (!(request.pictures && hd_names(&request, part)) && !hd_repeats(&request, part)) continue;
        args[count++] = "--preset";
        args[count++] = hd_pictures[i];
    }
    if (request.preset >= 0) {
        args[count++] = "--preset";
        args[count++] = modern_hd_preset_name(request.preset);
    }
    for (int i = 0; request.files && request.preset != MODERN_HD_NO_MOVIES && i < MODERN_HD_PRESETS; i++) {
        if (i == request.preset || !hd_repeats(&request, &request.files->presets[i])) continue;
        args[count++] = "--preset";
        args[count++] = modern_hd_preset_name(i);
    }
    if (request.preset == MODERN_HD_NO_MOVIES) args[count++] = "--pictures-only";
    if (request.instead) args[count++] = "--instead";
    SDL_PropertiesID properties = SDL_CreateProperties();
    SDL_SetPointerProperty(properties, SDL_PROP_PROCESS_CREATE_ARGS_POINTER, (void*)args);
    SDL_SetNumberProperty(properties, SDL_PROP_PROCESS_CREATE_STDIN_NUMBER, request.input ? SDL_PROCESS_STDIO_APP : SDL_PROCESS_STDIO_NULL);
    SDL_SetNumberProperty(properties, SDL_PROP_PROCESS_CREATE_STDOUT_NUMBER, request.output ? SDL_PROCESS_STDIO_APP : SDL_PROCESS_STDIO_NULL);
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
    SDL_Process* process = hd_helper((HdRequest) { .command = "status", .preset = -1, .refresh = refresh, .output = true });
    hd_blocked = !process && modern_hd_helper_present();
    return process;
}

bool modern_hd_status_finish(SDL_Process* process, ModernHdFiles* files)
{
    int code = -1;
    char* text = process ? SDL_ReadProcess(process, NULL, &code) : NULL;
    bool ok = text && code == 0 && modern_hd_parse_status(text, files);
    if (!ok) SDL_zerop(files);
    /* The helper's own failures have small codes; anything else comes from the system. */
    if (process) hd_blocked = !ok && (code < 0 || code > MODERN_HD_OVERLOADED);
    SDL_free(text);
    SDL_DestroyProcess(process);
    return ok;
}

bool modern_hd_helper_blocked(void)
{
    return hd_blocked;
}

SDL_Process* modern_hd_remove_start(const ModernHdFiles* files, bool pictures, int preset)
{
    return hd_helper((HdRequest) { .command = "remove", .files = files, .pictures = pictures, .preset = preset });
}

SDL_Process* modern_hd_cancel_start(const ModernHdFiles* files, bool pictures, int preset)
{
    return hd_helper((HdRequest) { .command = "cancel", .files = files, .pictures = pictures, .preset = preset });
}

static bool hd_agreed_in(const char* path)
{
    char* text = SDL_LoadFile(path, NULL);
    if (!text) return false;
    char* rest = NULL;
    bool agreed = false;
    for (char* word = SDL_strtok_r(text, " \t\r\n", &rest); word && !agreed; word = SDL_strtok_r(NULL, " \t\r\n", &rest))
        agreed = hd_part_index(word) >= 0;
    SDL_free(text);
    return agreed;
}

bool modern_hd_agreed(void)
{
    for (int i = 0; i < (int)SDL_arraysize(hd_wanted); i++) {
        if (hd_agreed_in(hd_wanted[i])) return true;
    }
    return false;
}

void modern_hd_forget(void)
{
    for (int i = 0; i < (int)SDL_arraysize(hd_wanted); i++) {
        if (!SDL_RemovePath(hd_wanted[i])) SDL_Log("HD files: cannot forget %s: %s", hd_wanted[i], SDL_GetError());
    }
}

static bool hd_pictures_due; /* a download began that may bring pictures, not yet reported */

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

bool modern_hd_download_start(const ModernHdFiles* files, bool pictures, int preset, bool instead)
{
    modern_hd_download_stop();
    SDL_RemovePath(HD_PROGRESS);
    hd_pictures_due = true; /* also pictures that were agreed to earlier and are not named here */
    hd_download.process = hd_helper((HdRequest) { .command = "install", .files = files, .pictures = pictures, .preset = preset, .instead = instead, .input = true });
    hd_download.shown.state = hd_download.process ? MODERN_HD_JOB_RUNNING : MODERN_HD_JOB_FAILED;
    hd_download.shown.code = hd_download.process ? 0 : -1;
    hd_download.shown.preset = hd_download.rate_part = -1;
    return hd_download.process != NULL;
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
    int part = hd_part_index(name);
    if (part < 0) return;
    shown->pictures = part >= MODERN_HD_PRESETS;
    shown->preset = shown->pictures ? -1 : part;
    shown->done = done;
    shown->total = total;
    Uint64 now = SDL_GetTicks();
    if (part != hd_download.rate_part || done < hd_download.rate_done) {
        hd_download.rate_part = part;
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

bool modern_hd_pictures_arrived(void)
{
    if (!hd_pictures_due) return false;
    const ModernHdDownload* shown = modern_hd_download_poll();
    if (shown->state == MODERN_HD_JOB_RUNNING && shown->preset < 0) return false;
    hd_pictures_due = false;
    return true;
}
