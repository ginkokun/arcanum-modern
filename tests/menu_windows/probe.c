/* Draws every window of the menu with the game's own code and writes down where
 * each picture, control and text goes. check.py builds and reads it.
 *
 * probe SCREEN...   SCREEN is WIDTHxHEIGHT:TEXT_SCALE:BUTTON_SCALE
 *
 * PROBE_WITHOUT names the pictures that this installation lacks. PROBE_FRENCH is
 * set for a French game. check.py adds the four probe_* calls to the drawing code.
 *
 * One line per item, in the units of the 900 lines high canvas:
 *   W window screen canvas_w canvas_h     a window begins
 *   R                                     the background: what was drawn before is hidden
 *   D x y w h picture                     a picture of the menu
 *   F x y w h kind                        a plaque (P), a well (L) or a row of a list (R)
 *   B x y w h enabled action              a control and its hit area
 *   T x y w h text                        the letters of a text
 *   C x y w h rows text                   a paragraph that lacks rows
 *   S x y w h text                        a label that was shortened
 */
#undef NDEBUG
#include <SDL3/SDL.h>
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void probe_text(int font, const char* text, float x, float y, float scale);
static void probe_paragraph(SDL_FRect rect, int missing, const char* text);
static void probe_shortened(SDL_FRect rect, const char* text);
static void probe_face(SDL_FRect rect, char kind);
#include "modern_ui.c"

/* ---- A screen that only remembers ---------------------------------------- */

typedef struct Picture {
    SDL_Texture base;
    char name[64];
} Picture;

static int screen_w, screen_h;
static float zoom_x = 1, zoom_y = 1;
static bool clip_on;
static SDL_Rect clip_rect;
static SDL_BlendMode draw_blend = SDL_BLENDMODE_BLEND;

static void probe_line(char kind, SDL_FRect r)
{
    printf("%c\t%.2f\t%.2f\t%.2f\t%.2f\t", kind, r.x * zoom_x, r.y * zoom_y, r.w * zoom_x, r.h * zoom_y);
}

static void probe_words(const char* text)
{
    for (; *text; text++) putchar((unsigned char)*text < ' ' ? ' ' : *text);
    putchar('\n');
}

static SDL_Texture* picture(const char* name, int w, int h)
{
    Picture* made = calloc(1, sizeof(*made));
    made->base.w = w;
    made->base.h = h;
    made->base.refcount = 1;
    snprintf(made->name, sizeof(made->name), "%s", name);
    return &made->base;
}

SDL_Surface* SDL_LoadPNG(const char* file)
{
    unsigned char head[24];
    const char* without = getenv("PROBE_WITHOUT");
    if (without && strstr(without, file)) return NULL;
    FILE* f = fopen(file, "rb");
    if (!f) return NULL;
    bool ok = fread(head, 1, sizeof(head), f) == sizeof(head);
    fclose(f);
    if (!ok) return NULL;
    SDL_Surface* made = calloc(1, sizeof(*made));
    made->w = head[16] << 24 | head[17] << 16 | head[18] << 8 | head[19];
    made->h = head[20] << 24 | head[21] << 16 | head[22] << 8 | head[23];
    made->reserved = strdup(file);
    return made;
}

SDL_Surface* SDL_CreateSurface(int w, int h, SDL_PixelFormat format)
{
    SDL_Surface* made = calloc(1, sizeof(*made));
    made->format = format;
    made->w = w;
    made->h = h;
    return made;
}

SDL_Surface* SDL_CreateSurfaceFrom(int w, int h, SDL_PixelFormat format, void* pixels, int pitch)
{
    (void)pixels;
    (void)pitch;
    return SDL_CreateSurface(w, h, format);
}

void SDL_DestroySurface(SDL_Surface* surface)
{
    if (!surface) return;
    free(surface->reserved);
    free(surface);
}

SDL_Texture* SDL_CreateTexture(SDL_Renderer* r, SDL_PixelFormat format, SDL_TextureAccess access, int w, int h)
{
    (void)r;
    (void)format;
    (void)access;
    return picture("", w, h);
}

SDL_Texture* SDL_CreateTextureFromSurface(SDL_Renderer* r, SDL_Surface* surface)
{
    (void)r;
    return surface ? picture(surface->reserved ? surface->reserved : "", surface->w, surface->h) : NULL;
}

void SDL_DestroyTexture(SDL_Texture* texture)
{
    free(texture);
}

bool SDL_UpdateTexture(SDL_Texture* texture, const SDL_Rect* rect, const void* pixels, int pitch)
{
    (void)rect;
    (void)pixels;
    (void)pitch;
    return texture != NULL;
}

bool SDL_GetTextureSize(SDL_Texture* texture, float* w, float* h)
{
    if (!texture) return false;
    if (w) *w = (float)texture->w;
    if (h) *h = (float)texture->h;
    return true;
}

bool SDL_SetTextureColorMod(SDL_Texture* texture, Uint8 r, Uint8 g, Uint8 b)
{
    (void)r;
    (void)g;
    (void)b;
    return texture != NULL;
}

bool SDL_SetTextureAlphaMod(SDL_Texture* texture, Uint8 alpha)
{
    (void)alpha;
    return texture != NULL;
}

bool SDL_SetTextureAlphaModFloat(SDL_Texture* texture, float alpha)
{
    (void)alpha;
    return texture != NULL;
}

bool SDL_SetTextureBlendMode(SDL_Texture* texture, SDL_BlendMode mode)
{
    (void)mode;
    return texture != NULL;
}

bool SDL_GetTextureBlendMode(SDL_Texture* texture, SDL_BlendMode* mode)
{
    *mode = SDL_BLENDMODE_BLEND;
    return texture != NULL;
}

bool SDL_SetTextureScaleMode(SDL_Texture* texture, SDL_ScaleMode mode)
{
    (void)mode;
    return texture != NULL;
}

bool SDL_RenderTexture(SDL_Renderer* r, SDL_Texture* texture, const SDL_FRect* from, const SDL_FRect* to)
{
    (void)r;
    if (!texture) return false;
    const char* name = ((Picture*)texture)->name;
    if (!*name) return true;
    /* Only pixels that the picture has. */
    if (from)
        assert(from->x > -0.01f && from->y > -0.01f && from->x + from->w < texture->w + 0.01f && from->y + from->h < texture->h + 0.01f);
    /* The table, or without it one of the old whole backgrounds. */
    if (strstr(name, "/menu-scene") || (!from && !strstr(name, "/menu-"))) printf("R\n");
    probe_line('D', to ? *to : (SDL_FRect) { 0, 0, canvas_w, canvas_h });
    probe_words(name);
    return true;
}

bool SDL_RenderTextureRotated(SDL_Renderer* r, SDL_Texture* texture, const SDL_FRect* from, const SDL_FRect* to, double angle,
    const SDL_FPoint* center, SDL_FlipMode flip)
{
    (void)angle;
    (void)center;
    (void)flip;
    return SDL_RenderTexture(r, texture, from, to);
}

bool SDL_RenderGeometry(SDL_Renderer* r, SDL_Texture* texture, const SDL_Vertex* vertices, int count, const int* order, int orders)
{
    (void)r;
    (void)texture;
    for (int i = 0; order && i < orders; i++) assert(order[i] >= 0 && order[i] < count);
    return vertices != NULL;
}

bool SDL_RenderFillRect(SDL_Renderer* r, const SDL_FRect* rect)
{
    (void)r;
    (void)rect;
    return true;
}

bool SDL_RenderRect(SDL_Renderer* r, const SDL_FRect* rect)
{
    (void)r;
    (void)rect;
    return true;
}

bool SDL_RenderLine(SDL_Renderer* r, float x1, float y1, float x2, float y2)
{
    (void)r;
    (void)x1;
    (void)y1;
    (void)x2;
    (void)y2;
    return true;
}

bool SDL_RenderLines(SDL_Renderer* r, const SDL_FPoint* points, int count)
{
    (void)r;
    (void)points;
    (void)count;
    return true;
}

bool SDL_SetRenderDrawColor(SDL_Renderer* r, Uint8 red, Uint8 green, Uint8 blue, Uint8 alpha)
{
    (void)r;
    (void)red;
    (void)green;
    (void)blue;
    (void)alpha;
    return true;
}

bool SDL_SetRenderDrawBlendMode(SDL_Renderer* r, SDL_BlendMode mode)
{
    (void)r;
    draw_blend = mode;
    return true;
}

bool SDL_GetRenderDrawBlendMode(SDL_Renderer* r, SDL_BlendMode* mode)
{
    (void)r;
    *mode = draw_blend;
    return true;
}

bool SDL_SetRenderClipRect(SDL_Renderer* r, const SDL_Rect* rect)
{
    (void)r;
    clip_on = rect != NULL;
    if (rect) clip_rect = *rect;
    return true;
}

bool SDL_GetRenderClipRect(SDL_Renderer* r, SDL_Rect* rect)
{
    (void)r;
    *rect = clip_on ? clip_rect : (SDL_Rect) { 0, 0, 0, 0 };
    return true;
}

bool SDL_RenderClipEnabled(SDL_Renderer* r)
{
    (void)r;
    return clip_on;
}

bool SDL_GetRectIntersection(const SDL_Rect* a, const SDL_Rect* b, SDL_Rect* result)
{
    int left = a->x > b->x ? a->x : b->x, top = a->y > b->y ? a->y : b->y;
    int right = a->x + a->w < b->x + b->w ? a->x + a->w : b->x + b->w;
    int bottom = a->y + a->h < b->y + b->h ? a->y + a->h : b->y + b->h;
    *result = (SDL_Rect) { left, top, right > left ? right - left : 0, bottom > top ? bottom - top : 0 };
    return right > left && bottom > top;
}

bool SDL_SetRenderScale(SDL_Renderer* r, float x, float y)
{
    (void)r;
    zoom_x = x;
    zoom_y = y;
    return true;
}

bool SDL_GetRenderScale(SDL_Renderer* r, float* x, float* y)
{
    (void)r;
    *x = zoom_x;
    *y = zoom_y;
    return true;
}

bool SDL_GetCurrentRenderOutputSize(SDL_Renderer* r, int* w, int* h)
{
    (void)r;
    *w = screen_w;
    *h = screen_h;
    return true;
}

bool SDL_SetRenderLogicalPresentation(SDL_Renderer* r, int w, int h, SDL_RendererLogicalPresentation mode)
{
    (void)r;
    (void)w;
    (void)h;
    (void)mode;
    return true;
}

bool SDL_GetRenderLogicalPresentation(SDL_Renderer* r, int* w, int* h, SDL_RendererLogicalPresentation* mode)
{
    (void)r;
    *w = (int)canvas_w;
    *h = (int)canvas_h;
    if (mode) *mode = SDL_LOGICAL_PRESENTATION_LETTERBOX;
    return true;
}

bool SDL_GetRenderLogicalPresentationRect(SDL_Renderer* r, SDL_FRect* rect)
{
    (void)r;
    *rect = (SDL_FRect) { 0, 0, (float)screen_w, (float)screen_h };
    return true;
}

bool SDL_GetWindowSize(SDL_Window* w, int* width, int* height)
{
    (void)w;
    *width = screen_w;
    *height = screen_h;
    return true;
}

/* ---- A computer with a mouse far away and no controller ------------------ */

static Uint64 probe_ticks = 100000;
Uint64 SDL_GetTicks(void) { return probe_ticks; }

SDL_MouseButtonFlags SDL_GetMouseState(float* x, float* y)
{
    if (x) *x = -100;
    if (y) *y = -100;
    return 0;
}

SDL_Window* SDL_GetMouseFocus(void)
{
    static int elsewhere;
    return (SDL_Window*)&elsewhere;
}

/* The watch of the menu's clockwork shows 10:08:42. */
bool SDL_GetCurrentTime(SDL_Time* ticks)
{
    *ticks = 0;
    return true;
}

bool SDL_TimeToDateTime(SDL_Time ticks, SDL_DateTime* time, bool local)
{
    (void)ticks;
    (void)local;
    *time = (SDL_DateTime) { .year = 2026, .month = 1, .day = 1, .hour = 10, .minute = 8, .second = 42 };
    return true;
}

const char* SDL_GetGamepadName(SDL_Gamepad* pad)
{
    (void)pad;
    return "Controller of a long name";
}

SDL_GamepadType SDL_GetGamepadType(SDL_Gamepad* pad)
{
    (void)pad;
    return SDL_GAMEPAD_TYPE_STANDARD;
}

SDL_GamepadType SDL_GetRealGamepadType(SDL_Gamepad* pad)
{
    (void)pad;
    return SDL_GAMEPAD_TYPE_STANDARD;
}

SDL_GamepadButtonLabel SDL_GetGamepadButtonLabel(SDL_Gamepad* pad, SDL_GamepadButton button)
{
    (void)pad;
    (void)button;
    return SDL_GAMEPAD_BUTTON_LABEL_UNKNOWN;
}

SDL_Keycode SDL_GetKeyFromScancode(SDL_Scancode code, SDL_Keymod mods, bool event)
{
    (void)mods;
    (void)event;
    return (SDL_Keycode)code;
}

const char* SDL_GetKeyName(SDL_Keycode key)
{
    static char name[2] = "A";
    name[0] = (char)('A' + key % 26);
    return name;
}

int SDL_GetAtomicInt(SDL_AtomicInt* a)
{
    return a->value;
}

int SDL_SetAtomicInt(SDL_AtomicInt* a, int value)
{
    int before = a->value;
    a->value = value;
    return before;
}

/* ---- The part of the C library that SDL has under its own names ----------- */

void* SDL_malloc(size_t size) { return malloc(size); }
void* SDL_calloc(size_t count, size_t size) { return calloc(count, size); }
void SDL_free(void* mem) { free(mem); }
const char* SDL_getenv(const char* name) { return getenv(name); }
size_t SDL_strlen(const char* s) { return strlen(s); }
int SDL_strcmp(const char* a, const char* b) { return strcmp(a, b); }
int SDL_strncmp(const char* a, const char* b, size_t n) { return strncmp(a, b, n); }
char* SDL_strchr(const char* s, int c) { return (char*)strchr(s, c); }
char* SDL_strrchr(const char* s, int c) { return (char*)strrchr(s, c); }
int SDL_isalnum(int c) { return (c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z'); }
int SDL_tolower(int c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; }
void SDL_qsort(void* base, size_t count, size_t size, SDL_CompareCallback compare) { qsort(base, count, size, compare); }

void* SDL_bsearch(const void* key, const void* base, size_t count, size_t size, SDL_CompareCallback compare)
{
    return bsearch(key, base, count, size, compare);
}

int SDL_strcasecmp(const char* a, const char* b)
{
    while (*a && SDL_tolower((unsigned char)*a) == SDL_tolower((unsigned char)*b)) {
        a++;
        b++;
    }
    return SDL_tolower((unsigned char)*a) - SDL_tolower((unsigned char)*b);
}

char* SDL_strcasestr(const char* text, const char* part)
{
    for (; *text; text++) {
        size_t i = 0;
        while (part[i] && SDL_tolower((unsigned char)text[i]) == SDL_tolower((unsigned char)part[i])) i++;
        if (!part[i]) return (char*)text;
    }
    return NULL;
}

size_t SDL_strlcpy(char* to, const char* from, size_t size)
{
    size_t length = strlen(from);
    if (size) {
        size_t kept = length < size - 1 ? length : size - 1;
        memmove(to, from, kept);
        to[kept] = '\0';
    }
    return length;
}

bool SDL_HasRectIntersectionFloat(const SDL_FRect* a, const SDL_FRect* b)
{
    return a->x <= b->x + b->w && b->x <= a->x + a->w && a->y <= b->y + b->h && b->y <= a->y + a->h;
}

char* SDL_UCS4ToUTF8(Uint32 c, char* to)
{
    const int more = c < 0x80 ? 0 : c < 0x800 ? 1 : c < 0x10000 ? 2 : 3;
    static const int first[] = { 0, 0xC0, 0xE0, 0xF0 };
    *to++ = (char)(first[more] | c >> 6 * more);
    for (int i = more - 1; i >= 0; i--) *to++ = (char)(0x80 | (c >> 6 * i & 0x3F));
    return to;
}

size_t SDL_strlcat(char* to, const char* from, size_t size)
{
    size_t used = strlen(to);
    return used + (used < size ? SDL_strlcpy(to + used, from, size - used) : strlen(from));
}

int SDL_vsnprintf(char* text, size_t size, const char* format, va_list args)
{
    return vsnprintf(text, size, format, args);
}

int SDL_snprintf(char* text, size_t size, const char* format, ...)
{
    va_list args;
    va_start(args, format);
    int length = vsnprintf(text, size, format, args);
    va_end(args);
    return length;
}

bool SDL_GetPathInfo(const char* path, SDL_PathInfo* info)
{
    FILE* f = fopen(path, "rb");
    if (!f) return false;
    fseek(f, 0, SEEK_END);
    memset(info, 0, sizeof(*info));
    info->type = SDL_PATHTYPE_FILE;
    info->size = (Uint64)ftell(f);
    fclose(f);
    return true;
}

void* SDL_LoadFile(const char* path, size_t* size)
{
    SDL_PathInfo info;
    if (!SDL_GetPathInfo(path, &info)) return NULL;
    char* data = calloc(1, (size_t)info.size + 1);
    FILE* f = fopen(path, "rb");
    assert(f && fread(data, 1, (size_t)info.size, f) == info.size);
    fclose(f);
    if (size) *size = (size_t)info.size;
    return data;
}

/* ---- What check.py hooks into the drawing code ---------------------------- */

static void probe_text(int font, const char* text, float x, float y, float scale)
{
    SDL_FRect ink = button_text_bounds(font, text);
    if (ink.h <= 0) return;
    probe_line('T', (SDL_FRect) { x + ink.x * scale, y + ink.y * scale, ink.w * scale, ink.h * scale });
    probe_words(text);
}

static void probe_paragraph(SDL_FRect rect, int missing, const char* text)
{
    if (missing <= 0) return;
    probe_line('C', rect);
    printf("%d\t", missing);
    probe_words(text);
}

static void probe_shortened(SDL_FRect rect, const char* text)
{
    probe_line('S', rect);
    probe_words(text);
}

static void probe_face(SDL_FRect rect, char kind)
{
    probe_line('F', rect);
    printf("%c\n", kind);
}

static void probe_control(SDL_FRect rect, bool enabled, const char* group, int action)
{
    probe_line('B', rect);
    printf("%d\t%s%d\n", enabled, group, action);
}

/* ---- A game with made-up names, saves and settings ------------------------ */

/* The longest length that each label of the menu has in any published language. */
static const struct {
    int number, length;
} labels[] = { { 10, 14 }, { 12, 12 }, { 34, 16 }, { 50, 16 }, { 54, 9 }, { 260, 11 }, { 420, 18 }, { 421, 15 }, { 500, 4 },
    { 739, 10 }, { 745, 5 }, { 800, 12 }, { 1000, 14 }, { 1001, 12 }, { 1002, 11 }, { 1003, 7 }, { 1100, 15 }, { 1101, 15 },
    { 1102, 12 }, { 1103, 13 }, { 1200, 11 }, { 1201, 15 }, { 1202, 20 }, { 1203, 21 }, { 1204, 6 }, { 1300, 15 }, { 1301, 24 },
    { 1302, 6 }, { 2210, 20 }, { 4000, 5 }, { 4001, 5 }, { 4002, 6 }, { 4003, 6 }, { 5004, 25 }, { 5005, 20 }, { 7002, 6 },
    { 7003, 8 }, { 7020, 15 }, { 7021, 15 }, { 7022, 19 }, { 10005, 10 }, { 10007, 17 } };

/* Words of the given length, different for every number. */
static char* words(int number, int length)
{
    static char texts[64][256];
    static unsigned next;
    static const char lorem[] = "lorem ipsum dolor sit amet consectetur adipiscing elit sed eiusmod tempor incididunt ut labore et "
                                "dolore magna aliqua enim ad minim veniam quis nostrud exercitation ullamco laboris nisi ut aliquip";
    char* text = texts[next++ % 64];
    int from = number * 7 % 60;
    while (from && lorem[from - 1] != ' ') from--;
    snprintf(text, 256, "%.*s", length, lorem + from);
    text[0] = (char)(text[0] - 32);
    if (text[length - 1] == ' ') text[length - 1] = 'm';
    return text;
}

static const char story[] = "Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor incididunt ut labore et dolore "
                            "magna aliqua.\n\nUt enim ad minim veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea "
                            "commodo consequat. Duis aute irure dolor in reprehenderit in voluptate velit esse cillum dolore eu fugiat.";

ModernGraphics modern_graphics;
Settings settings;
static MainMenuWindowType shown;
static MainMenuWindowInfo menu_info;
static MainMenuButtonInfo menu_buttons[8];
static int tab_shown;
static GameSaveInfo saved = { .version = 25, .pc_level = 24, .pc_name = "Lorem Ipsum" };
static ModernHdDownload download;

/* tests/game_windows has a world of its own. */
#ifndef PROBE_WORLD
bool mainmenu_ui_is_active(void) { return true; }
MainMenuWindowType mainmenu_ui_window_type_get(void) { return shown; }
IntgameMode intgame_mode_get(void) { return 0; }
void object_examine_display(int64_t object, int64_t pc, char* text, size_t size)
{
    (void)object;
    (void)pc;
    snprintf(text, size, "Lorem Ipsum");
}

int stat_level_get(int64_t object, int stat)
{
    (void)object;
    return 8 + stat % 13;
}

int obj_field_int32_get(int64_t object, int field)
{
    (void)field;
    return (int)object;
}
#endif

mes_file_handle_t mainmenu_ui_mes_file(void) { return 1; }
bool slide_ui_is_active(void) { return false; }
int tig_button_is_hidden(tig_button_handle_t handle, bool* hidden)
{
    (void)handle;
    *hidden = false;
    return TIG_OK;
}

MainMenuWindowInfo* sub_5496C0(int index)
{
    (void)index;
    return &menu_info;
}

void mes_get_msg(mes_file_handle_t file, MesFileEntry* entry)
{
    (void)file;
    int number = entry->num == 1104 ? 34 : entry->num;
    for (size_t i = 0; i < SDL_arraysize(labels); i++)
        if (labels[i].number == number) {
            entry->str = words(number, labels[i].length);
            return;
        }
    fprintf(stderr, "a window asks for label %d, which the probe does not know\n", number);
    exit(1);
}

bool mes_search(mes_file_handle_t file, MesFileEntry* entry)
{
    (void)file;
    (void)entry;
    return false;
}

const char* modern_intgame_text(int number)
{
    if (!number) return getenv("PROBE_FRENCH") ? "Niveau" : "Level";
    /* The name of the log book is short enough for its largest letters, which the painted one must keep. */
    return words(number, number == 1004 ? 8 : 14);
}

const char* modern_charedit_text(int number)
{
    static char helps[15][1100]; /* what the derived stats and the resistances are: long, and each between its numbers */
    if (number < 117 || number > 131) return words(10000 + number, number == 5 ? 10 : 17);
    snprintf(helps[number - 117], sizeof(helps[0]), "%d %s %s %s %d", number, story, story, story, number);
    return helps[number - 117];
}
void tig_debug_printf(const char* format, ...) { (void)format; }
bool gamelib_in_load(void) { return false; }
bool gamelib_in_reset(void) { return false; }
bool objid_id_from_str(ObjectID* id, const char* text)
{
    (void)id;
    (void)text;
    return false;
}

int settings_get_value(Settings* from, const char* key)
{
    (void)from;
    (void)key;
    return 1;
}

static bool dialogue_transparent;
const char* settings_get_str_value(Settings* from, const char* key)
{
    (void)from;
    return !strcmp(key, MODERN_TRANSPARENT_DIALOGUE_KEY) && dialogue_transparent ? "1" : NULL;
}

bool modern_media_enabled(void) { return true; }
bool modern_options_in_play(void) { return true; }
int scroll_edge_speed_get(void) { return 100; }
const char* modern_save_directory_get(void) { return ""; }
const char* modern_save_directory_default(void) { return "D:\\Games\\Arcanum\\modules\\Arcanum\\Save"; }
ProgressionRules modern_progression_rules(bool defaults)
{
    (void)defaults;
    return (ProgressionRules) { 0, 100 };
}

bool modern_options_state(int index, ModernOption* option)
{
    static const int rows[] = { 8, 5, 3 };
    if (tab_shown < 0 || tab_shown > 2 || index >= rows[tab_shown]) return false;
    bool level = tab_shown == 2 || (tab_shown == 1 && index != 2 && index != 4);
    *option = (ModernOption) { .label = words(20 * tab_shown + index, 24), .text = level ? NULL : words(index, 16), .value = 6, .maximum = level ? 10 : 0, .enabled = index != 0 || tab_shown != 0, .numeric = level };
    return true;
}

char* sub_57A700(int index) { return words(70 + index, 14); }

const char* modern_mainmenu_save_name(int index) { return words(index, 12 + index * 5 % 24); }
const char* modern_mainmenu_save_description(void) { return "Lorem ipsum"; }
const char* modern_mainmenu_save_location(void) { return words(5, 30); }
const GameSaveInfo* modern_mainmenu_save_info(void)
{
    if (menu_info.selected_index < 0 || (shown == MM_WINDOW_SAVE_GAME && !menu_info.selected_index)) return NULL;
    snprintf(saved.description, sizeof(saved.description), "%s", words(4, 36));
    return &saved;
}

void datetime_format_date(DateTime* time, char* text, size_t size)
{
    (void)time;
    snprintf(text, size, "14 septembre 1885");
}

void datetime_format_time(DateTime* time, char* text, size_t size)
{
    (void)time;
    snprintf(text, size, "17:42");
}

int64_t player_get_local_pc_obj(void) { return 1; }
int tig_video_buffer_data(TigVideoBuffer* buffer, TigVideoBufferData* data)
{
    (void)buffer;
    (void)data;
    return TIG_OK + 1;
}

int tig_video_buffer_lock(TigVideoBuffer* buffer)
{
    (void)buffer;
    return TIG_OK + 1;
}

int tig_video_buffer_unlock(TigVideoBuffer* buffer)
{
    (void)buffer;
    return TIG_OK;
}

int tig_video_buffer_destroy(TigVideoBuffer* buffer)
{
    (void)buffer;
    return TIG_OK;
}

int tig_video_buffer_load_from_bmp(const char* path, TigVideoBuffer** buffer, unsigned int flags)
{
    (void)path;
    (void)flags;
    *buffer = NULL;
    return TIG_OK + 1;
}

int portrait_get(int64_t object)
{
    (void)object;
    return 1;
}

void portrait_path(int number, char* path, size_t size, int side)
{
    (void)number;
    (void)side;
    if (size) *path = '\0';
}

bool portrait_find_next(int64_t object, int* number)
{
    (void)object;
    (void)number;
    return true;
}

bool portrait_find_prev(int64_t object, int* number)
{
    (void)object;
    (void)number;
    return true;
}

bool modern_mainmenu_character(ModernCharacter* character, int description)
{
    *character = (ModernCharacter) { .object = 1, .portrait = 3, .index = 4, .count = 16, .description_kind = description,
        .editable = shown == MM_WINDOW_NEW_CHAR, .gender_editable = true, .name = "Lorem Ipsum", .gender = "Consectetur",
        .race = "Adipiscing", .description = story, .background_text = "Lorem ipsum dolor sit" };
    return true;
}

bool obj_handle_is_valid(int64_t object) { return object != 0; }
ObjectID obj_get_id(int64_t object)
{
    (void)object;
    return (ObjectID) { 0 };
}

void objid_id_to_str(char* text, ObjectID id)
{
    (void)id;
    strcpy(text, "none");
}

int stat_base_get(int64_t object, int stat)
{
    (void)object;
    (void)stat;
    return 8;
}

int stat_level_min(int64_t object, int stat)
{
    (void)object;
    (void)stat;
    return 1;
}

int stat_level_max(int64_t object, int stat)
{
    (void)object;
    (void)stat;
    return 20;
}

const char* stat_name(int stat) { return words(40 + stat, 15); }
char* basic_skill_name(int skill) { return words(60 + skill, 14); }
char* tech_skill_name(int skill) { return words(80 + skill, 14); }
char* tech_discipline_name_get(int discipline) { return words(90 + discipline, 16); }
bool item_is_item(int64_t object) { return object != 0; }
int64_t sub_4685A0(int number) { return number; }
const char* description_get(int number) { return words(number, 10 + number % 14); }
bool background_rules_validate(const char* text, char* error, size_t size)
{
    (void)text;
    if (size) *error = '\0';
    return true;
}

int background_rules_adjustment(const char* text, const char* key)
{
    (void)text;
    return (int)strlen(key) % 7 - 3;
}

bool background_rules_describe(int effect, char* text, size_t size)
{
    (void)effect;
    snprintf(text, size, "reaction -20, alignment max -200");
    return true;
}

bool background_rules_preview_begin(int64_t object, int effect, const BackgroundRules* before, const char* text, bool inherit)
{
    (void)object;
    (void)effect;
    (void)before;
    (void)text;
    (void)inherit;
    return true;
}

void background_rules_preview_end(int64_t object) { (void)object; }
int background_effect_get(int number) { return number; }
int background_get(int64_t object)
{
    (void)object;
    return 0;
}

bool effect_is_single_stat_adjustment(int effect, int stat, int adjustment)
{
    (void)effect;
    (void)stat;
    (void)adjustment;
    return true;
}

int obj_arrayfield_length_get(int64_t object, int field)
{
    (void)object;
    (void)field;
    return 0;
}

int obj_arrayfield_int32_get(int64_t object, int field, int index)
{
    (void)object;
    (void)field;
    (void)index;
    return 8;
}

unsigned int obj_arrayfield_uint32_get(int64_t object, int field, int index)
{
    (void)object;
    (void)field;
    (void)index;
    return 0;
}

void obj_arrayfield_int32_set(int64_t object, int field, int index, int value)
{
    (void)object;
    (void)field;
    (void)index;
    (void)value;
}

void obj_arrayfield_uint32_set(int64_t object, int field, int index, unsigned int value)
{
    (void)object;
    (void)field;
    (void)index;
    (void)value;
}

void obj_arrayfield_length_set(int64_t object, int field, int length)
{
    (void)object;
    (void)field;
    (void)length;
}

bool modern_pad_detect_swap_confirm(const ModernPadState* pad)
{
    (void)pad;
    return false;
}

const ModernHdDownload* modern_hd_download_poll(void) { return &download; }
bool modern_hd_helper_blocked(void) { return false; }
const char* modern_hd_preset_name(int preset)
{
    static const char* const names[] = { "1080p", "1440p", "4K" };
    return names[preset];
}

bool modern_hd_preset_ready(const ModernHdPreset* preset) { return preset->files && !preset->needed; }
Uint64 modern_hd_space_missing(const ModernHdFiles* files, Uint64 needed)
{
    return files->known && needed > files->free_bytes ? needed - files->free_bytes : 0;
}

ModernHdPreset modern_hd_pictures(const ModernHdFiles* files)
{
    ModernHdPreset sum = files->pictures[0];
    sum.files += files->pictures[1].files;
    sum.bytes += files->pictures[1].bytes;
    sum.needed += files->pictures[1].needed;
    sum.removable += files->pictures[1].removable;
    return sum;
}

/* ---- The windows ---------------------------------------------------------- */

#define MB 1000000ull

static HdDialog* hd_window(HdScreen screen)
{
    static HdDialog dialog;
    ModernHdPreset part = { .files = 20, .bytes = 3600 * MB, .needed = 3600 * MB, .source = MODERN_HD_SOURCE_READY };
    dialog = (HdDialog) { .screen = screen, .media_on = true, .suggested = 1, .preset = 1, .confirm = -1, .movies_offered = true, .pictures_offered = true, .take_movies = true };
    dialog.files = (ModernHdFiles) { .known = true, .source = MODERN_HD_SOURCE_READY, .free_bytes = 212000 * MB, .map_bytes = 8100 * MB, .presets = { part, part, part }, .pictures = { part, part } };
    dialog.manual = screen == HD_MANAGE;
    dialog.map_job = dialog.media_job = screen == HD_PROGRESS;
    dialog.maps = screen == HD_PROGRESS ? MODERN_HD_JOB_RUNNING : MODERN_HD_JOB_OFF;
    dialog.map_progress = (ModernMapProgress) { .done = 212, .total = 640 };
    download = (ModernHdDownload) { .state = screen == HD_PROGRESS ? MODERN_HD_JOB_RUNNING : MODERN_HD_JOB_OFF, .preset = 1, .done = 1400 * MB, .total = 4100 * MB, .minutes = 12 };
    return &dialog;
}

static void hd_show(HdDialog* dialog)
{
    hd_draw(dialog);
    for (int i = 0; i < dialog->item_count; i++)
        probe_control(dialog->items[i].rect, dialog->items[i].available, "hd", dialog->items[i].action);
}

static void menu_show(MainMenuWindowType type, int first, int count)
{
    shown = type;
    menu_info.num = first;
    menu_info.num_buttons = count;
    draw_menu();
}

static void options_show(int tab, int page)
{
    options_tab = tab_shown = tab;
    options_page = page;
    menu_show(MM_WINDOW_OPTIONS, 0, 0);
}

static void saves_show(MainMenuWindowType type, int count, int selected)
{
    menu_info.cnt = count;
    menu_info.selected_index = selected;
    menu_show(type, 0, 0);
}

static void question_show(const char* question)
{
    confirming_menu = true;
    SDL_strlcpy(confirmation_text, question, sizeof(confirmation_text));
    menu_show(MM_WINDOW_MAINMENU_IN_PLAY, 1100, 5);
}

static void background_show(int mode, bool equipment)
{
    background_editor = true;
    background_rules_mode = mode;
    background_equipment = equipment;
    SDL_strlcpy(background_title, "Lorem ipsum dolor", sizeof(background_title));
    SDL_strlcpy(background_story, story, sizeof(background_story));
    SDL_strlcpy(background_rules_draft.text, "reaction -20, alignment max -200", sizeof(background_rules_draft.text));
    menu_show(MM_WINDOW_NEW_CHAR, 0, 0);
}

/* The character sheet opens the same windows during the game. */
static void portrait_show(bool choosing, bool in_game)
{
    static SDL_Texture* face;
    if (!face) face = picture("", 256, 256);
    memset(&portrait_editor, 0, sizeof(portrait_editor));
    portrait_editor.active = true;
    portrait_editor.choosing = choosing;
    portrait_editor.object = 1;
    portrait_editor.selected = 3;
    if (!choosing) {
        static unsigned char pixels[4];
        portrait_editor.pixels = pixels;
        portrait_editor.width = portrait_editor.height = 256;
        portrait_editor.cx = portrait_editor.cy = 128;
        portrait_editor.zoom = 1;
        portrait_editor.source = portrait_editor.preview_large = portrait_editor.preview_small = face;
        SDL_strlcpy(portrait_editor.filename, "lorem-ipsum.png", sizeof(portrait_editor.filename));
    }
    if (in_game) {
        drawing_play_panel = true;
        draw_portrait_editor();
        drawing_play_panel = false;
    } else
        menu_show(MM_WINDOW_NEW_CHAR, 0, 0);
    memset(&portrait_editor, 0, sizeof(portrait_editor));
}

static void save_directory_show(int phase, int result)
{
    save_directory_phase = phase;
    save_directory_job.result = result;
    SDL_strlcpy(save_directory_job.target, phase ? "E:\\Backup\\Arcanum saves" : "", sizeof(save_directory_job.target));
    save_directory_draw();
}

static void local_map_show(bool failed)
{
    SDL_FRect choices[3] = { { 0 } };
    draw_local_map_dialog(failed, failed ? "Lorem ipsum: 1 (0x00000001)" : "Lorem ipsum dolor sit: 34 %", .34f, false, -1, choices);
    probe_control(choices[0], true, "map", 0);
}

static void credits_show(void)
{
    static CreditPage pages[3];
    for (int i = 0; i < 3; i++) pages[i].slide = 45+i;
    album.pages = pages;
    album.index = 1;
    album.count = album.original_count = 3;
    menu_info.num = 1000;
    draw_credits(renderer);
    for (int i = CREDIT_PREVIOUS; i <= CREDIT_RETURN; i++) probe_control(credit_button(i), credit_available(i), "credit", i);
}

static const char* const windows[] = {
    "main", "pause", "single", "single-tutorial", "pick", "options-graphics", "options-files", "options-files-transparent", "options-keep",
    "options-game", "options-game-2", "options-video", "options-audio", "options-keys", "options-pad",
    "options-pad-2", "load", "load-empty", "save", "save-over", "question", "question-long", "controls", "character",
    "ready-character", "portrait", "portrait-import", "expert", "tutorial", "save-directory", "save-directory-move",
    "save-directory-done", "hd-offer", "hd-advanced", "hd-space", "hd-maps", "hd-maps-unknown", "hd-progress",
    "hd-failed", "hd-manage", "hd-delete", "hd-wait", "local-map", "local-map-failed", "credits",
    "background-primary", "background-effects", "background-advanced", "background-original", "background-items",
    "game-portrait", "game-portrait-import",
};

static void draw_window(const char* name)
{
    HdDialog* hd;
#define IS(title) (!strcmp(name, title))
    if (IS("main"))
        menu_show(MM_WINDOW_MAINMENU, 1000, 4);
    else if (IS("pause"))
        menu_show(MM_WINDOW_MAINMENU_IN_PLAY, 1100, 5);
    else if (IS("single"))
        menu_show(MM_WINDOW_SINGLE_PLAYER, 1200, 5);
    else if (IS("single-tutorial")) {
        tutorial_available = true;
        menu_show(MM_WINDOW_SINGLE_PLAYER, 1200, 4);
    } else if (IS("pick"))
        menu_show(MM_WINDOW_PICK_NEW_OR_PREGEN, 1300, 3);
    else if (IS("options-graphics"))
        options_show(-1, 0);
    else if (IS("options-files"))
        options_show(-1, 1);
    else if (IS("options-files-transparent")) {
        dialogue_transparent = true;
        options_show(-1, 1);
    } else if (IS("options-keep")) {
        modern_graphics.deadline = SDL_GetTicks() + 9000;
        options_show(-1, 0);
    } else if (IS("options-game"))
        options_show(0, 0);
    else if (IS("options-game-2"))
        options_show(0, 1);
    else if (IS("options-video"))
        options_show(1, 0);
    else if (IS("options-audio"))
        options_show(2, 0);
    else if (IS("options-keys"))
        options_show(3, 0);
    else if (IS("options-pad")) {
        key_gamepad = true;
        options_show(3, 0);
    } else if (IS("options-pad-2")) {
        key_gamepad = true;
        pad_options_page = 1;
        options_show(3, 0);
    } else if (IS("load"))
        saves_show(MM_WINDOW_LOAD_GAME, 41, 1);
    else if (IS("load-empty"))
        saves_show(MM_WINDOW_LOAD_GAME, 0, -1);
    else if (IS("save"))
        saves_show(MM_WINDOW_SAVE_GAME, 41, 0);
    else if (IS("save-over"))
        saves_show(MM_WINDOW_SAVE_GAME, 41, 2);
    else if (IS("question"))
        question_show("Lorem ipsum dolor?");
    else if (IS("question-long"))
        question_show("Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor. Incididunt ut labore et dolore magna aliqua?");
    else if (IS("controls")) {
        tutorial_choosing = true;
        menu_show(MM_WINDOW_MAINMENU_IN_PLAY, 1100, 5);
    } else if (IS("character"))
        menu_show(MM_WINDOW_NEW_CHAR, 0, 0);
    else if (IS("ready-character"))
        menu_show(MM_WINDOW_PREGEN_CHAR, 0, 0);
    else if (IS("portrait"))
        portrait_show(true, false);
    else if (IS("portrait-import"))
        portrait_show(false, false);
    else if (IS("game-portrait"))
        portrait_show(true, true);
    else if (IS("game-portrait-import"))
        portrait_show(false, true);
    else if (IS("expert")) {
        expert_invite = true;
        menu_show(MM_WINDOW_MAINMENU, 1000, 4);
    } else if (IS("tutorial")) {
        tutorial_invite = true;
        menu_show(MM_WINDOW_MAINMENU, 1000, 4);
    } else if (IS("save-directory"))
        save_directory_show(0, 0);
    else if (IS("save-directory-move"))
        save_directory_show(1, 0);
    else if (IS("save-directory-done"))
        save_directory_show(3, 3);
    else if (IS("hd-offer"))
        hd_show(hd_window(HD_OFFER));
    else if (IS("hd-advanced")) {
        hd = hd_window(HD_OFFER);
        hd->advanced = true;
        hd_show(hd);
    } else if (IS("hd-space")) {
        hd = hd_window(HD_OFFER);
        hd->advanced = true;
        hd->files.free_bytes = 1200 * MB;
        hd->files.presets[1].received = 1400 * MB;
        hd->files.presets[1].wanted = true;
        hd_show(hd);
    } else if (IS("hd-maps")) {
        hd = hd_window(HD_OFFER);
        hd->maps_offered = true;
        hd_show(hd);
    } else if (IS("hd-maps-unknown")) {
        hd = hd_window(HD_OFFER);
        hd->maps_offered = hd->no_helper = true;
        hd->files.known = false;
        hd_show(hd);
    } else if (IS("hd-progress"))
        hd_show(hd_window(HD_PROGRESS));
    else if (IS("hd-failed")) {
        hd = hd_window(HD_PROGRESS);
        hd->maps = download.state = MODERN_HD_JOB_FAILED;
        hd->map_code = 1;
        hd_show(hd);
    } else if (IS("hd-manage")) {
        hd = hd_window(HD_MANAGE);
        hd->maps_ready = true;
        hd->files.presets[1].needed = 0;
        hd->files.presets[1].removable = 3600 * MB;
        hd_show(hd);
    } else if (IS("hd-delete")) {
        hd = hd_window(HD_MANAGE);
        hd->confirm = 1;
        hd->files.presets[1].needed = 0;
        hd->files.presets[1].removable = 3600 * MB;
        hd_show(hd);
    } else if (IS("hd-wait"))
        hd_draw_wait(tr("Suppression…", "Deleting…"));
    else if (IS("local-map"))
        local_map_show(false);
    else if (IS("local-map-failed"))
        local_map_show(true);
    else if (IS("credits"))
        credits_show();
    else if (IS("background-primary"))
        background_show(0, false);
    else if (IS("background-effects"))
        background_show(1, false);
    else if (IS("background-advanced"))
        background_show(2, false);
    else if (IS("background-original"))
        background_show(3, false);
    else if (IS("background-items"))
        background_show(0, true);
#undef IS
}

static void reset(void)
{
    button_count = 0;
    pressed_action = -1;
    mouse_x = mouse_y = -100;
    button_overflow_hint[0] = '\0';
    zoom_x = zoom_y = 1;
    clip_on = false;
    drawing_menu_window = false;
    menu_choice_size = 0;
    tutorial_available = tutorial_choosing = tutorial_invite = expert_invite = false;
    confirming_menu = false;
    background_editor = false;
    key_gamepad = false;
    dialogue_transparent = false;
    pad_options_page = key_page = save_page = 0;
    memset(&menu_info, 0, sizeof(menu_info));
    menu_info.buttons = menu_buttons;
    menu_info.selected_index = -1;
    modern_graphics = (ModernGraphics) { .selected = { 1, screen_w, screen_h }, .count = 6 };
}

int main(int argc, char** argv)
{
    size_t size;
    enabled = true;
    book_font_data = SDL_LoadFile("modern-ui/Book.ttf", &size);
    assert(book_font_data);
    main_menu_texture = picture("modern-ui/main-menu.png", 1672, 941);
    single_player_texture = picture("modern-ui/single-player.png", 1672, 941);
    main_menu_width = single_player_width = menu_background_width = 1672;
    main_menu_height = single_player_height = menu_background_height = 941;
    menu_background = picture("modern-ui/old-background", 1672, 941);
    glow_texture = picture("", GLOW_SIZE, GLOW_SIZE);
    hud_atlas = picture("modern-ui/hud-atlas.png", 1536, 1024);
    hud_atlas_width = 1536;
    hud_atlas_height = 1024;
    play_panel_texture = picture("modern-ui/play-panel.png", 1536, 1024);
    menu_scene_load();
    menu_windows_load();
    for (int i = 0; i < KB_COUNT; i++) key_binding[i] = key_defaults[i];
    for (int i = 1; i < argc; i++) {
        if (sscanf(argv[i], "%dx%d:%d:%d", &screen_w, &screen_h, &text_scale, &button_scale) != 4) return 2;
        update_geometry();
        assert(fonts[4].texture && fabsf(canvas_h - 900) < 1);
        for (size_t w = 0; w < SDL_arraysize(windows); w++) {
            reset();
            printf("W\t%s\t%s\t%.2f\t%.2f\n", windows[w], argv[i], canvas_w, canvas_h);
            draw_window(windows[w]);
            for (int b = 0; b < button_count; b++) probe_control(buttons[b].rect, buttons[b].enabled, "", buttons[b].action);
            assert(!clip_on && zoom_x == 1 && zoom_y == 1);
        }
    }
    menu_windows_release();
    menu_scene_release();
    return 0;
}
