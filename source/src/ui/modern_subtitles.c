#include "ui/modern_subtitles.h"
#include "ui/modern_japanese_text.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <tig/tig.h>

#include "game/gamelib.h"
#include "game/modern_diagnostic_log.h"
#include "game/settings.h"
#include "ui/modern_subtitle_cues.h"
#include "../../third_party/stb/stb_truetype.h"

#define SUBTITLE_LINES 6

struct ModernSubtitles {
    ModernSubtitleTrack track;
    int cue;
    SDL_Texture* texture;
    SDL_Renderer* texture_renderer;
    int texture_cue;
    int texture_height; // Output height the texture was rasterized for.
    float texture_w, texture_h;
};

static ModernSubtitles* prepared_movie;
static unsigned char* font_data;
static stbtt_fontinfo font;
static int font_state; // 0 unknown, 1 ready, -1 unavailable.

/* ArcanumModern/subtitles.log: which subtitle file a movie or slide used,
 * cue counts and failures. Media file names and counts only, never the
 * subtitle text; at most 20 records per second. */
static void subtitles_log(const char* line)
{
    static Uint64 window;
    static int entries;
    Uint64 now = SDL_GetTicks();
    if (now - window >= 1000) {
        window = now;
        entries = 0;
    }
    if (entries++ >= 20) return;
    char record[400];
    snprintf(record, sizeof(record), "ticks_ms=%llu %s", (unsigned long long)now, line);
    modern_diagnostic_log_append("ArcanumModern/subtitles.log",
        "ArcanumModern/subtitles.previous.log", record);
}

static const char* base_name(const char* path)
{
    const char* name = path;
    for (const char* c = path; *c; c++) {
        if (*c == '/' || *c == '\\') name = c + 1;
    }
    return name;
}

static bool subtitle_path(const char* media_path, int track, char* out, size_t size)
{
    const char* name = base_name(media_path);
    const char* dot = strrchr(name, '.');
    size_t stem = dot ? (size_t)(dot - media_path) : strlen(media_path);
    int written = track > 0
        ? snprintf(out, size, "%.*s.%d.srt", (int)stem, media_path, track)
        : snprintf(out, size, "%.*s.srt", (int)stem, media_path);
    return written > 0 && (size_t)written < size;
}

/* A file on disk under `root`, lowercase as packs and the bundled set store it. */
static bool disk_file(const char* root, const char* path, char out[TIG_MAX_PATH])
{
    int n = snprintf(out, TIG_MAX_PATH, "%s/%s", root, path);
    if (n <= 0 || n >= TIG_MAX_PATH) return false;
    for (char* c = out; *c; c++) {
        *c = *c == '\\' ? '/' : (char)SDL_tolower((unsigned char)*c);
    }
    SDL_PathInfo info;
    return SDL_GetPathInfo(out, &info) && info.type == SDL_PATHTYPE_FILE;
}

/* The selected language pack's own file. The campaign directory is mounted
 * after the pack and would otherwise shadow it, so the pack file is read
 * directly. */
static bool pack_file(const char* path, char pack[TIG_MAX_PATH])
{
    const char* language = SDL_getenv("ARCANUM_UI_LANGUAGE");
    if (!language || !*language || strcmp(language, "off") == 0 || strlen(language) > 15
        || strspn(language, "abcdefghijklmnopqrstuvwxyz-") != strlen(language)) {
        return false;
    }
    char root[64];
    snprintf(root, sizeof(root), "modern-ui/language-packs/%s/module", language);
    return disk_file(root, path, pack);
}

/* Reads the campaign's file through the game file system. Returns false
 * when it does not exist; `data` stays NULL when it cannot be read whole. */
static bool base_file(char* path, char** data, size_t* size)
{
    if (!tig_file_exists(path, NULL)) {
        // movies.mes names may differ in case from the files.
        for (char* c = path; *c; c++) *c = (char)SDL_tolower((unsigned char)*c);
        if (!tig_file_exists(path, NULL)) return false;
    }
    TigFile* file = tig_file_fopen(path, "rb");
    int length = file ? tig_file_filelength(file) : -1;
    *size = length > 0 ? (size_t)length : 0;
    if (length > 0 && length <= MODERN_SUBTITLE_MAX_BYTES && (*data = SDL_malloc((size_t)length)) != NULL
        && tig_file_fread(*data, 1, (size_t)length, file) != (size_t)length) {
        SDL_free(*data);
        *data = NULL;
    }
    if (file) tig_file_fclose(file);
    return true;
}

ModernSubtitles* modern_subtitles_open(const char* media_path, int track, const char* kind)
{
    if (!media_path || !*media_path) return NULL;
    char path[TIG_MAX_PATH];
    char pack[TIG_MAX_PATH];
    char line[TIG_MAX_PATH + 160];
    const char* name = base_name(media_path);
    if (!settings_get_value(&settings, MODERN_SUBTITLES_KEY)) return NULL;
    if (!subtitle_path(media_path, track, path, sizeof(path))) return NULL;

    size_t size = 0;
    char* data = NULL;
    const char* source = "pack";
    bool found = pack_file(path, pack);
    if (found) {
        data = SDL_LoadFile(pack, &size);
    } else {
        source = "base";
        found = base_file(path, &data, &size);
    }
    if (!found && disk_file(MODERN_SUBTITLES_BUNDLED, path, pack)) {
        // English captions shipped with Renaissance, used when neither the
        // language pack nor the campaign has its own file.
        source = "bundled";
        found = true;
        data = SDL_LoadFile(pack, &size);
    }
    if (!found) {
        snprintf(line, sizeof(line), "event=missing kind=%s media=%s track=%d", kind, name, track);
        subtitles_log(line);
        return NULL;
    }

    ModernSubtitles* subtitles = data && size > 0 && size <= MODERN_SUBTITLE_MAX_BYTES ? calloc(1, sizeof(*subtitles)) : NULL;
    bool parsed = subtitles && modern_subtitle_parse(data, size, &subtitles->track);
    SDL_free(data);
    if (!parsed) {
        snprintf(line, sizeof(line), "event=unusable kind=%s media=%s track=%d source=%s bytes=%zu skipped=%d",
            kind, name, track, source, size, subtitles ? subtitles->track.skipped : 0);
        subtitles_log(line);
        free(subtitles);
        return NULL;
    }
    subtitles->cue = -1;
    subtitles->texture_cue = -1;
    snprintf(line, sizeof(line), "event=loaded kind=%s media=%s track=%d source=%s cues=%d skipped=%d",
        kind, name, track, source, subtitles->track.count, subtitles->track.skipped);
    subtitles_log(line);
    return subtitles;
}

bool modern_subtitles_update(ModernSubtitles* subtitles, Uint64 ms)
{
    if (!subtitles) return false;
    unsigned position = ms > 0xFFFFFFFFu ? 0xFFFFFFFFu : (unsigned)ms;
    int cue = modern_subtitle_find(&subtitles->track, position);
    if (cue == subtitles->cue) return false;
    subtitles->cue = cue;
    return true;
}

static bool font_ready(void)
{
    if (font_state == 0) {
        size_t size;
        font_data = SDL_LoadFile("modern-ui/Book.ttf", &size);
        font_state = font_data && stbtt_InitFont(&font, font_data, stbtt_GetFontOffsetForIndex(font_data, 0)) ? 1 : -1;
        if (font_state < 0) {
            SDL_free(font_data);
            font_data = NULL;
            subtitles_log("event=font_unavailable");
        }
    }
    return font_state > 0;
}

static int next_codepoint(const char** text)
{
    const unsigned char* p = (const unsigned char*)*text;
    int c = *p++;
    int extra = c >= 0xF0 ? 3 : c >= 0xE0 ? 2 : c >= 0xC0 ? 1 : 0;
    if (extra) c &= 0x3F >> extra;
    while (extra-- > 0 && (*p & 0xC0) == 0x80) c = (c << 6) | (*p++ & 0x3F);
    *text = (const char*)p;
    return c;
}

static float measure(const char* text, size_t length, float scale)
{
    float width = 0;
    const char* end = text + length;
    while (text < end) {
        int advance, bearing;
        stbtt_GetCodepointHMetrics(&font, next_codepoint(&text), &advance, &bearing);
        width += advance * scale;
    }
    return width;
}

typedef struct Line {
    const char* text;
    size_t length;
} Line;

// Word-wraps the cue's own lines to `limit` pixels.
static int wrap(const char* text, float scale, float limit, Line* lines, int capacity)
{
    int count = 0;
    while (*text && count < capacity) {
        const char* end = strchr(text, '\n');
        size_t paragraph = end ? (size_t)(end - text) : strlen(text);
        const char* p = text;
        const char* stop = text + paragraph;
        while (p < stop && count < capacity) {
            while (p < stop && *p == ' ') p++;
            const char* fit = NULL;
            const char* q = p;
            while (q < stop) {
                const char* word = q;
                int previous = 0;
                while (q < stop && *q != ' ') {
                    const char* next = q;
                    int c = next_codepoint(&next);
                    if (japanese_break(previous, c)) break;
                    previous = c;
                    q = next;
                }
                if (fit && measure(p, (size_t)(q - p), scale) > limit) {
                    q = word;
                    break;
                }
                fit = q;
                while (q < stop && *q == ' ') q++;
            }
            if (!fit) break;
            const char* line_end = q < stop ? fit : stop;
            while (line_end > p && line_end[-1] == ' ') line_end--;
            lines[count].text = p;
            lines[count].length = (size_t)(line_end - p);
            count++;
            p = q < stop ? q : stop;
        }
        text = end ? end + 1 : stop;
    }
    return count;
}

static void stamp(unsigned char* target, int width, int height, const unsigned char* glyph,
    int gw, int gh, int x0, int y0)
{
    for (int y = 0; y < gh; y++) {
        int ty = y0 + y;
        if (ty < 0 || ty >= height) continue;
        for (int x = 0; x < gw; x++) {
            int tx = x0 + x;
            if (tx < 0 || tx >= width) continue;
            unsigned char a = glyph[y * gw + x];
            unsigned char* t = &target[ty * width + tx];
            if (a > *t) *t = a;
        }
    }
}

static bool rasterize(ModernSubtitles* subtitles, SDL_Renderer* renderer, int output_w, int output_h)
{
    if (subtitles->texture) SDL_DestroyTexture(subtitles->texture);
    subtitles->texture = NULL;
    subtitles->texture_cue = subtitles->cue;
    subtitles->texture_height = output_h;
    subtitles->texture_renderer = renderer;
    if (subtitles->cue < 0 || !font_ready()) return false;

    float pixels = SDL_clamp(output_h / 24.0f, 16.0f, 72.0f);
    float scale = stbtt_ScaleForPixelHeight(&font, pixels);
    int ascent, descent, gap;
    stbtt_GetFontVMetrics(&font, &ascent, &descent, &gap);
    int line_height = (int)ceilf((ascent - descent + gap) * scale);
    int outline = SDL_max(1, (int)lroundf(pixels / 16));
    int pad_x = (int)lroundf(pixels * 0.6f), pad_y = (int)lroundf(pixels * 0.25f);

    Line lines[SUBTITLE_LINES];
    const char* text = subtitles->track.cues[subtitles->cue].text;
    int count = wrap(text, scale, output_w * 0.8f - 2 * pad_x, lines, SUBTITLE_LINES);
    if (count == 0) return false;
    float widest = 0;
    for (int i = 0; i < count; i++) widest = SDL_max(widest, measure(lines[i].text, lines[i].length, scale));

    int width = (int)ceilf(widest) + 2 * (pad_x + outline);
    int height = count * line_height + 2 * (pad_y + outline);
    unsigned char* fill = calloc((size_t)width * height, 1);
    unsigned char* edge = calloc((size_t)width * height, 1);
    SDL_Surface* surface = SDL_CreateSurface(width, height, SDL_PIXELFORMAT_RGBA32);
    if (!fill || !edge || !surface) {
        free(fill);
        free(edge);
        SDL_DestroySurface(surface);
        return false;
    }

    for (int i = 0; i < count; i++) {
        float line_width = measure(lines[i].text, lines[i].length, scale);
        float pen = (width - line_width) / 2;
        int baseline = pad_y + outline + i * line_height + (int)ceilf(ascent * scale);
        const char* p = lines[i].text;
        const char* end = p + lines[i].length;
        while (p < end) {
            int c = next_codepoint(&p);
            int gw, gh, xoff, yoff, advance, bearing;
            unsigned char* glyph = stbtt_GetCodepointBitmap(&font, scale, scale, c, &gw, &gh, &xoff, &yoff);
            if (glyph) {
                int x0 = (int)lroundf(pen) + xoff;
                int y0 = baseline + yoff;
                stamp(fill, width, height, glyph, gw, gh, x0, y0);
                for (int dy = -outline; dy <= outline; dy++) {
                    for (int dx = -outline; dx <= outline; dx++) {
                        if (dx * dx + dy * dy <= outline * outline) stamp(edge, width, height, glyph, gw, gh, x0 + dx, y0 + dy);
                    }
                }
                stbtt_FreeBitmap(glyph, NULL);
            }
            stbtt_GetCodepointHMetrics(&font, c, &advance, &bearing);
            pen += advance * scale;
        }
    }

    // White text with a black edge over a translucent band.
    const float band = 0.55f;
    for (int y = 0; y < height; y++) {
        unsigned char* row = (unsigned char*)surface->pixels + y * surface->pitch;
        for (int x = 0; x < width; x++) {
            float f = fill[y * width + x] / 255.0f;
            float e = edge[y * width + x] / 255.0f;
            float under = SDL_max(e, band);
            float alpha = f + under * (1 - f);
            unsigned char value = alpha > 0 ? (unsigned char)lroundf(255 * f / alpha) : 0;
            row[x * 4 + 0] = row[x * 4 + 1] = row[x * 4 + 2] = value;
            row[x * 4 + 3] = (unsigned char)lroundf(255 * alpha);
        }
    }
    free(fill);
    free(edge);
    subtitles->texture = SDL_CreateTextureFromSurface(renderer, surface);
    SDL_DestroySurface(surface);
    if (!subtitles->texture) return false;
    SDL_SetTextureBlendMode(subtitles->texture, SDL_BLENDMODE_BLEND);
    subtitles->texture_w = (float)width;
    subtitles->texture_h = (float)height;
    return true;
}

void modern_subtitles_draw(ModernSubtitles* subtitles, SDL_Renderer* renderer)
{
    if (!subtitles || subtitles->cue < 0 || !renderer) return;
    int output_w, output_h;
    if (!SDL_GetRenderOutputSize(renderer, &output_w, &output_h) || output_w <= 0 || output_h <= 0) return;
    if (subtitles->texture_cue != subtitles->cue || subtitles->texture_height != output_h
        || subtitles->texture_renderer != renderer) {
        rasterize(subtitles, renderer, output_w, output_h);
    }
    if (!subtitles->texture) return;

    int logical_w, logical_h;
    SDL_RendererLogicalPresentation mode;
    SDL_GetRenderLogicalPresentation(renderer, &logical_w, &logical_h, &mode);
    SDL_SetRenderLogicalPresentation(renderer, 0, 0, SDL_LOGICAL_PRESENTATION_DISABLED);
    SDL_FRect rect = {
        floorf((output_w - subtitles->texture_w) / 2),
        floorf(output_h - subtitles->texture_h - output_h * 0.04f),
        subtitles->texture_w,
        subtitles->texture_h,
    };
    SDL_RenderTexture(renderer, subtitles->texture, NULL, &rect);
    SDL_SetRenderLogicalPresentation(renderer, logical_w, logical_h, mode);
}

void modern_subtitles_close(ModernSubtitles* subtitles)
{
    if (!subtitles) return;
    if (subtitles->texture) SDL_DestroyTexture(subtitles->texture);
    modern_subtitle_free(&subtitles->track);
    free(subtitles);
}

void modern_subtitles_prepare_movie(const char* media_path, int track)
{
    modern_subtitles_close(prepared_movie);
    prepared_movie = modern_subtitles_open(media_path, track, "movie");
}

ModernSubtitles* modern_subtitles_take_movie(void)
{
    ModernSubtitles* subtitles = prepared_movie;
    prepared_movie = NULL;
    return subtitles;
}
