#include "game/map.h"
#include "game/modern_weapons.h"
#include "game/modern_companions.h"
#include "game/modern_progression.h"
#include "game/area.h"
#include "ui/modern_map_generator.h"
/* Arcanum Renaissance: native-resolution presentation, independent of world pixels.
 * Original artwork is read from the user's DAT files; gameplay remains upstream.
 */
#include "game/modern_save_directory.h"
#include "ui/modern_gamepad.h"
#include "ui/modern_graphics.h"
#include "ui/modern_hd_files.h"
#include "ui/modern_media.h"
#include "ui/modern_subtitles.h"
#include "ui/modern_ui.h"
#include "ui/modern_ui_images.h"
#include "ui/modern_version.h"

#include <math.h>
#include <limits.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <SDL3/SDL.h>

#include "game/modern_diagnostic_log.h"
#include "game/text_encoding_selection.h"
#define STB_TRUETYPE_IMPLEMENTATION
#include "../../third_party/stb/stb_truetype.h"
#include "modern_portrait_image.inc"

#include "game/ai.h"
#include "game/anim.h"
#include "game/background.h"
#include "game/combat.h"
#include "game/critter.h"
#include "game/description.h"
#include "game/descriptions.h"
#include "game/dialog.h"
#include "game/dialog_presentation.h"
#include "game/effect.h"
#include "game/gamelib.h"
#include "game/gsound.h"
#include "game/hrp.h"
#include "game/item.h"
#include "game/level.h"
#include "game/location.h"
#include "game/mes.h"
#include "game/modern_autosave.h"
#include "game/modern_background_effects.h"
#include "game/modern_background_rules.h"
#include "game/modern_compat.h"
#include "game/mt_item.h"
#include "game/name.h"
#include "game/obj_pool.h"
#include "game/object.h"
#include "game/player.h"
#include "game/portrait.h"
#include "game/proto.h"
#include "game/quest.h"
#include "game/resistance.h"
#include "game/roof.h"
#include "game/scroll.h"
#include "game/skill.h"
#include "game/snd.h"
#include "game/spell.h"
#include "game/stat.h"
#include "game/tech.h"
#include "game/tile_block.h"
#include "game/timeevent.h"
#include "game/townmap.h"
#include "ui/charedit_ui.h"
#include "ui/dialog_ui.h"
#include "ui/follower_ui.h"
#include "ui/hotkey_ui.h"
#include "ui/intgame.h"
#include "ui/inven_ui.h"
#include "ui/iso.h"
#include "ui/item_ui.h"
#include "ui/logbook_ui.h"
#include "ui/mainmenu_ui.h"
#include "ui/schematic_ui.h"
#include "ui/skill_ui.h"
#include "ui/slide_ui.h"
#include "ui/spell_ui.h"
#include "ui/tb_ui.h"
#include "ui/wmap_ui.h"
#include "ui/written_ui.h"
#include <tig/tig.h>

#include "modern_glyphs.h"

#define FONT_COUNT 7
#define BUTTON_FONT 5
#define MENU_BUTTON_FONT 6
#define MAX_BUTTONS 256

typedef struct NativeFont {
    SDL_Texture* texture;
    stbtt_packedchar glyphs[GLYPH_COUNT];
    float density;
    float size;
} NativeFont;

typedef struct ArtTexture {
    tig_art_id_t id;
    SDL_Texture* texture;
    int width, height;
    size_t png_bytes; /* share of art_png_bytes; 0 for Classic art */
    Uint64 used; /* art_frame of the last lookup */
    size_t png_retry; /* HD charge awaited by a Classic stand-in; 0 if none */
} ArtTexture;

/* Whose brass shines around a focused control. */
typedef enum { BRASS_NONE,
    BRASS_MENU,
    BRASS_MAIN_MENU,
    BRASS_HUD } Brass;

typedef struct Button {
    SDL_FRect rect;
    int action;
    bool enabled;
    Brass brass;
} Button;

typedef struct BookLine {
    char text[512];
    int style;
    bool heading,entry_start;
    int entry;
} BookLine;

static const SDL_Color GOLD = {210, 178, 105, 255};
static const SDL_Color MENU_IVORY = {236, 216, 177, 255};
static const SDL_Color INK = {47, 35, 25, 255};
static const SDL_Color MUTED = {163, 145, 111, 255};
static const SDL_Color UI_RED = {240, 55, 40, 255};
static const SDL_Color TAB_GOLD = { 255, 214, 120, 255 };
static const SDL_Color UI_RED_BORDER = {180, 40, 29, 255};
static const SDL_Color FOCUS_IVORY = { 255, 240, 206, 255 };
enum { GLOW_SIZE = 48 };
static const SDL_Color UI_RED_WASH = {104, 24, 18, 170};

static const int chapter_art[] = {265, 267, 271, 266, 270, 268, 269};
static SDL_Renderer* renderer;
static SDL_Window* window;
static NativeFont fonts[FONT_COUNT];
static unsigned char* book_font_data;
static size_t book_font_size;
static ArtTexture arts[512];
static int art_count;
static size_t art_png_bytes;
static Uint64 art_frame = 1;
static size_t art_png_staging_bytes; /* decoded pixels (CPU) not yet uploaded */
static unsigned art_png_texture_failures;
static unsigned art_reclaim_logs;
static SDL_Texture *wood_texture, *paper_texture;
static SDL_Texture* glow_texture;
static SDL_Texture* menu_background;
static SDL_Texture* main_menu_texture;
static SDL_Texture* confirmation_texture;
static float main_menu_width, main_menu_height;
static SDL_Texture* single_player_texture;
static float single_player_width, single_player_height;
static SDL_Texture* hud_atlas;
static float hud_atlas_width,hud_atlas_height;
static bool drawing_hud;
static bool drawing_play_panel;
static SDL_Texture* play_panel_texture;
static SDL_Texture* skill_icons_texture;
static SDL_Texture* control_icons_texture;
static float menu_background_width, menu_background_height;
static Button buttons[MAX_BUTTONS];
static int button_count;
static BookLine* lines;
static size_t line_count, line_capacity;
static bool enabled, in_game, hud, journal, searching, dirty;
/* Keep the modern input layer active and classic bars suppressed while hidden. */
static bool hud_hidden;
static bool click_captured;
static bool menu_suspended;
static const int options_actions[]={407,406,408,409,418};
static int options_tab=-1;
static bool key_gamepad;
static mes_file_handle_t option_boolean_file=MES_FILE_HANDLE_INVALID;
static mes_file_handle_t combat_mode_file=MES_FILE_HANDLE_INVALID;
static int menu_previous_type = -1;
static int menu_hovered_action = -1;
static bool confirming_menu;
static int confirmation_choice;
static char confirmation_text[512];
static int pressed_action = -1, pressed_button, pending_action = -1;
static bool pointer_outside;
static int chapter, quest_filter, spread, lines_per_page, spread_count;
static int entry_count, matched_count;
static int output_width, output_height;
static float canvas_w = 1600, canvas_h = 900, density = 1;
static float mouse_x, mouse_y, text_width;
static int text_scale = 100;
static int button_scale = 100;
/* One reading font and one scale for controls, descriptions and the HUD. */
static float text_size(void) { return 20*text_scale/100.0f; }
static float text_line_height(void) { return 27*text_scale/100.0f; }
static bool follow_camera;
static bool view_sliding; /* The middle button is pulling the world view. */
static ModernPadState gamepad;
static bool pad_pause_request;
static bool save_directory_open;
static int save_directory_phase;
static void save_directory_tick(void);
static void save_directory_draw(void);
static void save_directory_action(int action);
static void save_directory_cancel(void);
static void save_directory_shutdown(void);
static bool save_directory_event(SDL_Event* event);
static void follow_walk_stop(void);
static bool follow_walk_steered_by_stick(int64_t actor);
static void pad_ui_tick(void);
static void pad_draw(void);
static void quickslot_hint(int slot,char* hint,size_t capacity,bool show_key);
static void draw_pad_options(float x,float y,float w);
static bool pad_options_action(int action);
static bool pad_world_ready(void);
static bool pad_target_locked(void);
static int64_t pad_locked_portrait(void);
static bool pad_combat_preview(ModernCombatPreview* preview);
static void pad_draw_silhouette(int64_t obj,TigRect rect,float sx,float sy,SDL_Color tint);
static void portrait_target_reset(void);
static void portrait_target_tick(void);
static bool portrait_target_preview(ModernCombatPreview* preview);
static bool portrait_target_press(int button,int action);
static bool portrait_target_click(int64_t obj);
static void draw_portrait_target(void);
/* The selected page is transient; deferred actions carry an absolute slot. */
static SDL_Keymod hotbar_mods;
static int hotbar_offset(void) { return (hotbar_mods & SDL_KMOD_SHIFT) ? 10 : 0; }
static void hotbar_event(const SDL_Event* event)
{
    if(event->type==SDL_EVENT_WINDOW_FOCUS_LOST)hotbar_mods=SDL_KMOD_NONE;
    else if(event->type==SDL_EVENT_WINDOW_FOCUS_GAINED)hotbar_mods=SDL_GetModState();
    else if(event->type==SDL_EVENT_KEY_DOWN || event->type==SDL_EVENT_KEY_UP) {
        hotbar_mods=event->key.mod;
        SDL_Keymod bit=event->key.scancode==SDL_SCANCODE_LSHIFT?SDL_KMOD_LSHIFT:
            event->key.scancode==SDL_SCANCODE_RSHIFT?SDL_KMOD_RSHIFT:SDL_KMOD_NONE;
        if(event->type==SDL_EVENT_KEY_DOWN)hotbar_mods|=bit;else hotbar_mods&=~bit;
    }
}

static bool skip_map_generation, skip_hd_offer;
static int hd_presets_offered;
static char graphics_map_status[160];
static bool prepare_maps(const char* executable, bool manual);
static void prepare_maps_manual(const ModernMap* target);
static void save_settings(void);
static void load_settings(void);
static bool settings_loaded;
static char configured_encoding[GAME_TEXT_ENCODING_NAME_CAPACITY];
static const char* encoding_source;
static char search[128];
static char message_text[1024];
static Uint64 message_time;
static SDL_FRect panel, book;

static void render_overlay(SDL_Renderer* target);
static int native_panel(void);
static bool panels_event(SDL_Event* event);
static bool panels_action(int action);
static bool tactical_active(void);
static bool maintained_region(float x,float y);
static bool party_region(float x,float y);
static int hit(float x,float y);
static void draw_tactical_spells(void);
static bool selector_item_binding(int action,int64_t* item,int* spell);
static const char* character_text(int number);
static void panels_tick(void);
static void panel_backdrop(void);
static void draw_play_panels(void);
static bool play_sheet(void);
static const char* game_text(const char* source);
static const char* tr(const char* fr,const char* en);

static bool handle_event(SDL_Event* event);
static bool handle_ui_event(SDL_Event* event);
static void rebuild_book(void);
static void capture_reviews(void);
static void verify_text_layout(void);
static bool capturing, captured;

#include "game/modern_uap.h"

typedef struct UiTranslation {
    const char* english;
    const char* localized;
} UiTranslation;

static UiTranslation ui_translations[4096];
static size_t ui_translation_count;
static char* ui_translation_data;
static bool ui_translation_loaded;

static int ui_translation_compare(const void* lhs, const void* rhs)
{
    return SDL_strcmp(((const UiTranslation*)lhs)->english,
        ((const UiTranslation*)rhs)->english);
}

/* Some translated labels are printf formats. Only accept the original
 * conversion sequences, in order, and never permit a write conversion. */
static bool ui_translation_format_matches(const char* english, const char* localized)
{
    while ((english = SDL_strchr(english, '%')) != NULL) {
        localized = SDL_strchr(localized, '%');
        if (!localized) return false;
        size_t length = 1;
        while (english[length] && SDL_strchr("-+ #0'123456789.*$hljztL", english[length])) length++;
        if (english[length] && SDL_strchr("diuoxXfFeEgGaAcsp%", english[length])) length++;
        else length = 1;
        if (SDL_strncmp(english, localized, length) != 0) return false;
        if (length == 1) {
            size_t end = 1;
            while (localized[end] && SDL_strchr("-+ #0'123456789.*$hljztL", localized[end])) end++;
            if (localized[end] && SDL_strchr("diuoxXfFeEgGaAcspn%", localized[end])) return false;
        }
        english += length;
        localized += length;
    }
    return SDL_strchr(localized, '%') == NULL;
}

static bool ui_aid_literal_key(const char* english)
{
    static const char* const keys[] = {
#define AID_LITERAL(key) key,
#include "modern_aid_literal_keys.inc"
#undef AID_LITERAL
    };
    for (size_t i = 0; i < SDL_arraysize(keys); i++) {
        if (SDL_strcmp(english, keys[i]) == 0) return true;
    }
    return false;
}

static bool ui_aid_literal_matches(const char* english, const char* localized)
{
    size_t english_percents = 0, localized_percents = 0;
    for (const char* p = english; *p; p++) {
        if (*p == '%') english_percents++;
    }
    for (const char* p = localized; *p; p++) {
        if (*p == '%') localized_percents++;
    }
    if (english_percents != localized_percents) return false;

    // AID text expands the original ordered @ tokens, never printf arguments.
    while ((english = SDL_strchr(english, '@')) != NULL) {
        localized = SDL_strchr(localized, '@');
        const char* end = SDL_strchr(english + 1, '@');
        if (!localized || !end) return false;
        size_t length = (size_t)(end - english + 1);
        if (SDL_strncmp(english, localized, length) != 0) return false;
        english += length;
        localized += length;
    }
    return SDL_strchr(localized, '@') == NULL;
}

static void ui_translation_load(void)
{
    ui_translation_loaded = true;
    const char* locale = SDL_getenv("ARCANUM_UI_LANGUAGE");
    if (!locale || !strcmp(locale,"off")) return;
    size_t length = SDL_strlen(locale);
    if (length < 2 || length > 15) return;
    for (size_t i = 0; i < length; i++) {
        if ((locale[i] < 'a' || locale[i] > 'z') && locale[i] != '-') return;
    }

    char path[64];
    SDL_snprintf(path, sizeof(path), "modern-ui/language-packs/%s/interface.tsv", locale);
    SDL_PathInfo info;
    if (!SDL_GetPathInfo(path, &info) || info.type != SDL_PATHTYPE_FILE || info.size > 1024 * 1024) return;

    size_t size;
    ui_translation_data = SDL_LoadFile(path, &size);
    if (!ui_translation_data) return;
    if (size > 1024 * 1024) {
        SDL_free(ui_translation_data);
        ui_translation_data = NULL;
        return;
    }

    char* next = ui_translation_data;
    while (*next && ui_translation_count < SDL_arraysize(ui_translations)) {
        char* line = next;
        char* end = SDL_strchr(line, '\n');
        if (end) {
            *end = '\0';
            next = end + 1;
        } else {
            end = line + SDL_strlen(line);
            next = end;
        }
        if (end > line && end[-1] == '\r') end[-1] = '\0';
        if (*line == '#' || *line == '\0') continue;
        char* value = SDL_strchr(line, '\t');
        if (!value || value == line) continue;
        *value++ = '\0';
        if (!*value || SDL_strchr(value, '\t')) continue;
        if (ui_aid_literal_key(line)) {
            if (!ui_aid_literal_matches(line, value)) continue;
        } else if (!ui_translation_format_matches(line, value)) {
            continue;
        }

        ui_translations[ui_translation_count++] = (UiTranslation){line, value};
    }

    SDL_qsort(ui_translations, ui_translation_count, sizeof(ui_translations[0]), ui_translation_compare);
    tig_debug_printf("Arcanum Modern: loaded %d interface translations from %s\n",
        (int)ui_translation_count, path);
}

static const char* ui_translation_for(const char* fr, const char* en, bool aid_literal)
{
    if (!ui_translation_loaded) ui_translation_load();
    UiTranslation key = {en, NULL};
    const UiTranslation* match = SDL_bsearch(&key, ui_translations, ui_translation_count,
        sizeof(ui_translations[0]), ui_translation_compare);
    if (match && (aid_literal || !ui_aid_literal_key(en))) return match->localized;
    return strcmp(modern_intgame_text(0),"Niveau")==0?fr:en;
}

const char* modern_ui_translate(const char* fr, const char* en)
{
    return ui_translation_for(fr, en, false);
}

#include "modern_encoding.h"
#include "modern_floating_text.inc"
#include "modern_classic_text.inc"
#include "modern_player_text.inc"

/* Both the classic message line and the intgame accessor expect game encoding. */
char* modern_ui_character_sheet_title(void)
{
    static char title[128];
    to_encoding(floating_text_encoding(), modern_ui_translate("Fiche de personnage", "Character sheet"), title, sizeof(title));
    return title;
}

/* The engine's message line carries text in the game's encoding; Modern
 * decodes it again for the HUD. Classic shows it too, so like floating text
 * this reads only the encoding and never reloads the other settings. */
const char* modern_ui_progression_recovered_notice(char* buffer, size_t capacity)
{
    const char* text = modern_ui_translate(
        "Sauvegarde chargée. Niveau sans limite, gains d'XP à 100 %. Réglages : Options > Jeu.",
        "Save loaded. Level cap reset to uncapped and XP gain to 100%. Change them in Options > Game.");
    to_encoding(floating_text_encoding(), text, buffer, capacity);
    return buffer;
}

static SDL_Texture* rgba_texture(int w, int h, Uint32* pixels)
{
    SDL_Texture* t = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_ARGB8888,
        SDL_TEXTUREACCESS_STATIC, w, h);
    if (t) {
        SDL_UpdateTexture(t, NULL, pixels, w * 4);
        SDL_SetTextureBlendMode(t, SDL_BLENDMODE_BLEND);
        SDL_SetTextureScaleMode(t, SDL_SCALEMODE_LINEAR);
    }
    return t;
}

/* Startup precedes UI initialization: rasterize this localized label without
 * touching the HUD's renderer, fonts or geometry. */
SDL_Texture* modern_ui_loading_label(SDL_Renderer* target,const char* source,float size)
{
    size_t length;
    unsigned char* data=SDL_LoadFile("modern-ui/Book.ttf",&length);
    if(!data)return NULL;
    stbtt_fontinfo font;
    if(!stbtt_InitFont(&font,data,stbtt_GetFontOffsetForIndex(data,0))){SDL_free(data);return NULL;}
    if (!settings_loaded) load_settings();
    char text[2048];from_game(source,text,sizeof(text));
    float scale=stbtt_ScaleForPixelHeight(&font,size),width=0;
    int ascent,descent,gap;
    stbtt_GetFontVMetrics(&font,&ascent,&descent,&gap);
    const char* p=text;
    while(*p){int advance,bearing;stbtt_GetCodepointHMetrics(&font,codepoint(&p),&advance,&bearing);width+=advance*scale;}
    SDL_Surface* surface=SDL_CreateSurface((int)ceilf(width)+8,(int)ceilf((ascent-descent)*scale)+8,SDL_PIXELFORMAT_RGBA32);
    if(!surface){SDL_free(data);return NULL;}
    SDL_FillSurfaceRect(surface,NULL,0);
    float pen=4;int baseline=(int)ceilf(ascent*scale)+4;
    p=text;
    while(*p) {
        int c=codepoint(&p),w,h,xoff,yoff,advance,bearing;
        unsigned char* bitmap=stbtt_GetCodepointBitmap(&font,scale,scale,c,&w,&h,&xoff,&yoff);
        if(bitmap)for(int y=0;y<h;y++)for(int x=0;x<w;x++) {
            int dx=(int)roundf(pen)+xoff+x,dy=baseline+yoff+y;
            if(dx<0 || dx>=surface->w || dy<0 || dy>=surface->h)continue;
            unsigned char* pixel=(unsigned char*)surface->pixels+dy*surface->pitch+dx*4;
            unsigned a=bitmap[y*w+x];
            pixel[0]=pixel[1]=pixel[2]=255;pixel[3]=(unsigned char)(a+pixel[3]*(255-a)/255);
        }
        stbtt_FreeBitmap(bitmap,NULL);
        stbtt_GetCodepointHMetrics(&font,c,&advance,&bearing);pen+=advance*scale;
    }
    SDL_Texture* texture=SDL_CreateTextureFromSurface(target,surface);
    SDL_DestroySurface(surface);SDL_free(data);
    return texture;
}

#include "modern_pad_icons.inc"

static void glyph_points(int* points)
{
    for (int i = 0; i < LATIN_COUNT; i++) points[i] = GLYPH_FIRST + i;
    for (int i = 0; i < CYRILLIC_COUNT; i++) points[LATIN_COUNT + i] = CYRILLIC_FIRST + i;
    points[TEXT_GLYPHS - 1] = 0x2116;
}

static bool make_font(NativeFont* font, unsigned char* data, float size)
{
    const int side = 2048;
    unsigned char* bitmap = calloc(side * side, 1);
    Uint32* pixels = malloc(side * side * sizeof(*pixels));
    if (!bitmap || !pixels) { free(bitmap); free(pixels); return false; }
    int points[TEXT_GLYPHS];
    glyph_points(points);

    NativeFont next = {0};
    next.size = size;
    next.density = density;
    stbtt_pack_range range = {0};
    range.array_of_unicode_codepoints = points;
    range.num_chars = TEXT_GLYPHS;
    range.chardata_for_range = next.glyphs;

    /* Keep the same logical text size when a high-DPI atlas is full. */
    bool ok = false;
    for (int attempt = 0; attempt < 2; attempt++) {
        stbtt_pack_context pack;
        if (!stbtt_PackBegin(&pack, bitmap, side, side, 0, 1, NULL)) break;
        range.font_size = size * next.density;
        ok = stbtt_PackFontRanges(&pack, data, 0, &range, 1);
        stbtt_PackEnd(&pack);
        if (ok || range.font_size <= 128.0f) break;
        next.density = 128.0f / size;
    }
    if (ok) {
        for (int i = 0; i < side * side; i++) pixels[i] = ((Uint32)bitmap[i] << 24) | 0xFFFFFF;
        next.texture = rgba_texture(side, side, pixels);
        ok = next.texture != NULL;
        if (ok) {
            SDL_DestroyTexture(font->texture);
            for (int i = 0; i < PAD_MARK_COUNT; i++) {
                float h = fmaxf(size * 1.12f, 27.0f) * next.density;
                float w = h * pad_mark_aspect(i);
                next.glyphs[TEXT_GLYPHS + i] = (stbtt_packedchar){
                    .x1 = 1, .y1 = 1, .xoff = .05f*h, .yoff = -.79f*h,
                    .xoff2 = .05f*h + w, .yoff2 = .21f*h, .xadvance = w + .1f*h };
            }
            *font = next;
        }
    }
    free(bitmap); free(pixels);
    return ok;
}

static float text_measure(int font_id, const char* text)
{
    NativeFont* font = &fonts[font_id];
    float width = 0;
    while (*text) {
        int c = codepoint(&text);
        width += font->glyphs[glyph_index(c)].xadvance / font->density;
    }
    return width;
}

static void text_draw_scaled(int font_id, const char* text, float x, float y, SDL_Color color, float scale)
{
    NativeFont* font = &fonts[font_id];
    if (!font->texture) return;
    SDL_SetTextureColorMod(font->texture, color.r, color.g, color.b);
    SDL_SetTextureAlphaMod(font->texture, color.a);
    float pen = x;
    while (*text) {
        int c = codepoint(&text);
        stbtt_packedchar* g = &font->glyphs[glyph_index(c)];
        SDL_FRect src = {g->x0, g->y0, g->x1 - g->x0, g->y1 - g->y0};
        SDL_FRect dst = {pen + scale * g->xoff / font->density,
            y + scale * (font->size + g->yoff / font->density),
            scale * (g->xoff2 - g->xoff) / font->density,
            scale * (g->yoff2 - g->yoff) / font->density};
        if (c >= PAD_MARK_FIRST && c < PAD_MARK_FIRST + PAD_MARK_COUNT)
            pad_mark_draw(c - PAD_MARK_FIRST, dst, color);
        else SDL_RenderTexture(renderer, font->texture, &src, &dst);
        pen += scale * g->xadvance / font->density;
    }
}

static void text_draw(int font_id, const char* text, float x, float y, SDL_Color color)
{
    text_draw_scaled(font_id,text,x,y,color,1);
}

/* Callers supply the usable width, including any padding they already removed. */
static void text_compact(const char* text,float x,float y,float width,bool center,SDL_Color color)
{
    if(width<=0)return;
    char label[1024];
    /* Reserve room for the suffix and never split a UTF-8 character. */
    const char* end=text;
    while(*end) {
        const char* next=end;codepoint(&next);
        if(next-text>=(int)sizeof(label)-3)break;
        end=next;
    }
    memcpy(label,text,end-text);label[end-text]=0;
    /* Padding arithmetic can round an exact fit down by a fraction of a pixel. */
    if(*end || text_measure(0,label)>width+0.01f) {
        float suffix_width=text_measure(0,"...");
        while(*label && text_measure(0,label)+suffix_width>width) {
            size_t n=strlen(label);do {n--;}while(n>0 && ((unsigned char)label[n]&0xc0)==0x80);
            label[n]=0;
        }
        /* Three supported glyphs: the font atlas maps U+2026 to one dot. */
        if(suffix_width<=width)SDL_strlcat(label,"...",sizeof(label));
        else label[0]=0;
    }
    text_draw(0,label,x+(center?(width-text_measure(0,label))/2:0),y,color);
}

static void centered(int font_id, const char* text, float center, float y, SDL_Color color)
{
    text_draw(font_id, text, center - text_measure(font_id, text) / 2, y, color);
}

static void fill(SDL_FRect r, SDL_Color c)
{
    SDL_SetRenderDrawColor(renderer, c.r, c.g, c.b, c.a);
    SDL_RenderFillRect(renderer, &r);
}

/* Below 900 lines one canvas unit is thinner than a pixel, so thin lines are
 * placed on whole pixels there. The canvas has a whole number of units, so its
 * real scale differs slightly from density; ask SDL for it. SDL rounds the
 * margins beside the canvas to whole pixels, so they do not matter here. */
static SDL_FPoint canvas_scale(void)
{
    int w = 0, h = 0;
    SDL_RendererLogicalPresentation mode;
    SDL_FRect area = { 0, 0, 0, 0 };
    SDL_GetRenderLogicalPresentation(renderer, &w, &h, &mode);
    SDL_GetRenderLogicalPresentationRect(renderer, &area);
    if (w <= 0 || h <= 0 || area.w <= 0 || area.h <= 0) return (SDL_FPoint) { density, density };
    return (SDL_FPoint) { area.w / w, area.h / h };
}

/* The pixels a filled r covers: those whose centres lie inside it. */
static SDL_Rect covered_pixels(SDL_FRect r, SDL_FPoint scale)
{
    int x = (int)ceilf(r.x * scale.x - 0.5f);
    int y = (int)ceilf(r.y * scale.y - 0.5f);
    return (SDL_Rect) { x, y, (int)ceilf((r.x + r.w) * scale.x - 0.5f) - x, (int)ceilf((r.y + r.h) * scale.y - 0.5f) - y };
}

/* The bar starts just inside its first pixel and is a little longer than its
 * pixel count: SDL's GPU renderers light the pixels whose centres are covered,
 * its software renderer truncates position and size, and both then light
 * exactly these pixels. */
static void pixel_bar(SDL_Rect r, SDL_FPoint scale, SDL_Color c)
{
    if (r.w > 0 && r.h > 0) {
        fill((SDL_FRect) { (r.x + 0.1f) / scale.x, (r.y + 0.1f) / scale.y, (r.w + 0.1f) / scale.x, (r.h + 0.1f) / scale.y }, c);
    }
}

static void outline(SDL_FRect r, SDL_Color c)
{
    if (density < 1) {
        SDL_FPoint scale = canvas_scale();
        SDL_Rect p = covered_pixels(r, scale);
        if (p.w < 1 || p.h < 1) return;
        pixel_bar((SDL_Rect) { p.x, p.y, p.w, 1 }, scale, c);
        if (p.h > 1) pixel_bar((SDL_Rect) { p.x, p.y + p.h - 1, p.w, 1 }, scale, c);
        pixel_bar((SDL_Rect) { p.x, p.y + 1, 1, p.h - 2 }, scale, c);
        if (p.w > 1) pixel_bar((SDL_Rect) { p.x + p.w - 1, p.y + 1, 1, p.h - 2 }, scale, c);
        return;
    }
    SDL_SetRenderDrawColor(renderer, c.r, c.g, c.b, c.a);
    SDL_RenderRect(renderer, &r);
}

static void rule(float x, float y, float w, SDL_Color c)
{
    if (density < 1) {
        SDL_FPoint scale = canvas_scale();
        SDL_Rect p = covered_pixels((SDL_FRect) { x, y, w, 0 }, scale);
        p.h = 1;
        pixel_bar(p, scale, c);
        return;
    }
    SDL_SetRenderDrawColor(renderer, c.r, c.g, c.b, c.a);
    SDL_RenderLine(renderer, x, y, x + w, y);
}

static bool inside(SDL_FRect r, float x, float y)
{
    return x >= r.x && x < r.x + r.w && y >= r.y && y < r.y + r.h;
}

#include "modern_button_text.inc"

static void material(SDL_Texture* texture, SDL_FRect rect)
{
    SDL_RenderTexture(renderer, texture, NULL, &rect);
}

static bool native_menu(void);
static bool pad_focus_shown(void);
static void main_menu_label(SDL_FRect rect,const char* label,SDL_Color color,bool pressed,bool title);

static bool ornate_menu_style(void)
{
    if(!single_player_texture || !main_menu_texture || !fonts[4].texture || !native_menu())return false;
    switch(mainmenu_ui_window_type_get()) {
    case MM_WINDOW_SINGLE_PLAYER:case MM_WINDOW_PICK_NEW_OR_PREGEN:
    case MM_WINDOW_MAINMENU_IN_PLAY:case MM_WINDOW_MAINMENU_IN_PLAY_LOCKED:
    case MM_WINDOW_OPTIONS:
    case MM_WINDOW_LOAD_GAME:case MM_WINDOW_SAVE_GAME:
    case MM_WINDOW_NEW_CHAR:case MM_WINDOW_PREGEN_CHAR:case MM_WINDOW_CHAREDIT:return true;
    default:return false;
    }
}

static void texture_frame(SDL_Texture* texture,SDL_FRect src,SDL_FRect dst,float sx,float sy,float edge)
{
    float dx=fminf(edge,dst.w/2),dy=fminf(edge,dst.h/2);
    float xs[]={src.x,src.x+sx,src.x+src.w-sx,src.x+src.w};
    float ys[]={src.y,src.y+sy,src.y+src.h-sy,src.y+src.h};
    float xd[]={dst.x,dst.x+dx,dst.x+dst.w-dx,dst.x+dst.w};
    float yd[]={dst.y,dst.y+dy,dst.y+dst.h-dy,dst.y+dst.h};
    for(int y=0;y<3;y++)for(int x=0;x<3;x++) {
        SDL_FRect s={xs[x],ys[y],xs[x+1]-xs[x],ys[y+1]-ys[y]};
        SDL_FRect d={xd[x],yd[y],xd[x+1]-xd[x],yd[y+1]-yd[y]};
        SDL_RenderTexture(renderer,texture,&s,&d);
    }
}

static void menu_plaque_texture(SDL_FRect rect, bool whole)
{
    float sx = main_menu_width / 1672, sy = main_menu_height / 941;
    SDL_FRect src = { 662 * sx, 432 * sy, 348 * sx, 83 * sy };
    if (whole)
        SDL_RenderTexture(renderer, main_menu_texture, &src, &rect);
    else
        texture_frame(main_menu_texture, src, rect, 24 * sx, 20 * sy, fminf(16, rect.h * .24f));
}

static void menu_plaque(SDL_FRect rect,bool available,bool pressed)
{
    Uint8 shade=!available?115:pressed?185:255;
    SDL_SetTextureColorMod(main_menu_texture,shade,shade,shade);
    menu_plaque_texture(rect, false);
    SDL_SetTextureColorMod(main_menu_texture,255,255,255);
}

static void hud_panel(SDL_FRect rect)
{
    if(play_panel_texture) {
        float width,height;SDL_GetTextureSize(play_panel_texture,&width,&height);
        float edge=fminf(10,rect.h*.2f);
        texture_frame(play_panel_texture,(SDL_FRect){0,0,width,height},rect,120*width/1536,120*height/1024,edge);
        fill((SDL_FRect){rect.x+edge,rect.y+edge,rect.w-2*edge,rect.h-2*edge},(SDL_Color){8,5,3,100});
    } else {
        material(wood_texture,rect);outline(rect,MUTED);
    }
}

/* Size short HUD hints from the visible glyphs, not a fixed-height plaque. */
static void hud_control_hint(const char* label,SDL_FRect anchor,float center_x,float max_width)
{
    float width=fminf(fminf(max_width,canvas_w-16),ceilf(button_text_bounds(0,label).w)+24);
    ButtonTextLayout layout=button_text_layout(0,label,width-24,2*text_line_height());
    float height=ceilf(layout.height)+20;
    float y=anchor.y>canvas_h/2?anchor.y-height-6:anchor.y+anchor.h+6;
    SDL_FRect tip={fmaxf(8,fminf(canvas_w-width-8,center_x-width/2)),
        fmaxf(8,fminf(canvas_h-height-8,y)),width,height};
    hud_panel(tip);
    button_label(0,label,(SDL_FRect){tip.x+12,tip.y+10,tip.w-24,tip.h-20},true,GOLD);
}

static SDL_Color menu_control_color(SDL_FRect rect,bool selected,bool available)
{
    if(!available)return MUTED;
    if (selected) return UI_RED;
    if (inside(rect, mouse_x, mouse_y)) return pad_focus_shown() ? FOCUS_IVORY : UI_RED;
    if(drawing_play_panel || drawing_hud || ornate_menu_style())return MENU_IVORY;
    return GOLD;
}

static void frame(SDL_FRect rect)
{
    if(drawing_play_panel && play_panel_texture) {
        float width,height;SDL_GetTextureSize(play_panel_texture,&width,&height);
        texture_frame(play_panel_texture,(SDL_FRect){0,0,width,height},rect,120*width/1536,120*height/1024,24);
        return;
    }
    if(ornate_menu_style()) {
        float sx=single_player_width/1672,sy=single_player_height/941;
        texture_frame(single_player_texture,(SDL_FRect){522*sx,14*sy,633*sx,790*sy},rect,132*sx,150*sy,24);
        SDL_BlendMode blend;SDL_GetRenderDrawBlendMode(renderer,&blend);
        SDL_SetRenderDrawBlendMode(renderer,SDL_BLENDMODE_BLEND);
        fill((SDL_FRect){rect.x+24,rect.y+24,rect.w-48,rect.h-48},(SDL_Color){8,5,3,165});
        SDL_SetRenderDrawBlendMode(renderer,blend);
        return;
    }
    fill((SDL_FRect){rect.x + 6, rect.y + 9, rect.w, rect.h}, (SDL_Color){0,0,0,135});
    material(wood_texture, rect);
    outline(rect, (SDL_Color){14,9,6,255});
    outline((SDL_FRect){rect.x+2,rect.y+2,rect.w-4,rect.h-4}, (SDL_Color){126,94,48,255});
    outline((SDL_FRect){rect.x+5,rect.y+5,rect.w-10,rect.h-10}, (SDL_Color){48,30,19,255});
    for (int i=0;i<4;i++) {
        float x=rect.x+(i%2 ? rect.w-12 : 12), y=rect.y+(i/2 ? rect.h-12 : 12);
        fill((SDL_FRect){x-2,y-2,5,5}, (SDL_Color){32,20,10,255});
        fill((SDL_FRect){x-1,y-2,3,3}, GOLD);
    }
}

static void hud_sprite(SDL_FRect src,SDL_FRect dst,float corner_x,float corner_y)
{
    float sx=hud_atlas_width/1536,sy=hud_atlas_height/1024;
    src.x*=sx;src.w*=sx;src.y*=sy;src.h*=sy;
    SDL_FRect middle_src={src.x,src.y+src.h*corner_y,src.w,src.h*(1-2*corner_y)};
    SDL_FRect middle_dst={dst.x,dst.y+dst.h*corner_y,dst.w,dst.h*(1-2*corner_y)};
    SDL_RenderTexture(renderer,hud_atlas,&middle_src,&middle_dst);
    int rows=(int)ceilf(dst.h*corner_y);
    if(rows<1)rows=1;
    for(int i=0;i<rows;i++)for(int bottom=0;bottom<2;bottom++) {
        float inset=corner_x*(1-(i+.5f)/rows);
        float y=bottom?1-corner_y*(i+1)/rows:corner_y*i/rows;
        float height=fminf(1-y,corner_y/rows+1/dst.h);
        SDL_FRect s={src.x+src.w*inset,src.y+src.h*y,src.w*(1-2*inset),src.h*height};
        SDL_FRect d={dst.x+dst.w*inset,dst.y+dst.h*y,dst.w*(1-2*inset),dst.h*height};
        SDL_RenderTexture(renderer,hud_atlas,&s,&d);
    }
}

static void hud_frame(SDL_FRect rect,bool footer)
{
    if(!hud_atlas){frame(rect);return;}
    hud_sprite(footer?(SDL_FRect){15,366,1508,282}:(SDL_FRect){14,148,1510,126},rect,
        footer?40/1508.f:44/1510.f,footer?40/282.f:44/126.f);
}

static void hud_button_texture(SDL_FRect rect)
{
    SDL_FRect src = rect.w > rect.h * 1.8f ? (SDL_FRect) { 385, 790, 465, 138 } : (SDL_FRect) { 924, 751, 195, 193 };
    float sx = hud_atlas_width / 1536, sy = hud_atlas_height / 1024;
    src.x *= sx;
    src.w *= sx;
    src.y *= sy;
    src.h *= sy;
    texture_frame(hud_atlas, src, rect, 22 * sx, 22 * sy, 6);
}

/* A selected plaque has redder wood inside its brass; nothing is drawn over the
 * brass itself. */
static void redden_wood(SDL_FRect rect, float edge)
{
    SDL_BlendMode blend;
    SDL_GetRenderDrawBlendMode(renderer, &blend);
    SDL_SetRenderDrawBlendMode(renderer, SDL_BLENDMODE_BLEND);
    fill((SDL_FRect) { rect.x + edge, rect.y + edge, rect.w - 2 * edge, rect.h - 2 * edge }, (SDL_Color) { 110, 12, 5, 52 });
    SDL_SetRenderDrawBlendMode(renderer, blend);
}

/* Adds the whole plaque once more. */
static void brighten_plaque(SDL_FRect rect, Brass brass)
{
    SDL_Texture* plaque = brass == BRASS_HUD ? hud_atlas : main_menu_texture;
    if (brass == BRASS_NONE || !plaque) return;
    SDL_BlendMode blend;
    SDL_GetTextureBlendMode(plaque, &blend);
    SDL_SetTextureBlendMode(plaque, SDL_BLENDMODE_ADD);
    if (brass == BRASS_HUD)
        hud_button_texture(rect);
    else
        menu_plaque_texture(rect, brass == BRASS_MAIN_MENU);
    SDL_SetTextureBlendMode(plaque, blend);
}

/* The controller's focus is light around the control, in the control's own
 * shape. A plaque brightens as well: all of it is added once more, because a
 * brighter border alone left the wood in the middle as a darker rectangle. */
static void focus_glow(SDL_FRect rect, Brass brass)
{
    const float spread = 10;
    if (!glow_texture) {
        outline(rect, GOLD);
        return;
    }
    texture_frame(glow_texture, (SDL_FRect) { 0, 0, GLOW_SIZE, GLOW_SIZE },
        (SDL_FRect) { rect.x - spread, rect.y - spread, rect.w + 2 * spread, rect.h + 2 * spread }, GLOW_SIZE / 2 - 1, GLOW_SIZE / 2 - 1, 2 * spread);
    brighten_plaque(rect, brass);
}

static void hud_button_surface(SDL_FRect rect,bool selected,bool available,bool pressed)
{
    Uint8 shade=!available?110:pressed?165:255;
    SDL_SetTextureColorMod(hud_atlas,shade,shade,shade);
    hud_button_texture(rect);
    SDL_SetTextureColorMod(hud_atlas,255,255,255);
    if (selected || (available && !pad_focus_shown() && inside(rect, mouse_x, mouse_y))) redden_wood(rect, 5);
}

static bool art_can_use_inventory_png(tig_art_id_t id)
{
    return tig_art_type(id) == TIG_ART_TYPE_ITEM
        && tig_art_item_id_disposition_get(id) == TIG_ART_ITEM_DISPOSITION_INVENTORY
        && tig_art_id_frame_get(id) == 0 && tig_art_id_rotation_get(id) == 0;
}

/* Entries looked up since this call may be in the pending render batch. */
static void art_frame_begin(void)
{
    art_frame++;
}

/* Release the least recently used entry not used in the current frame. With
 * png_only, release only an HD replacement also unused in the previous frame:
 * replacing a visible HD icon would make it reload, and so on. Pointers into
 * arts[] are only valid until the next art_get(). */
static bool art_evict(bool png_only)
{
    Uint64 keep = png_only ? art_frame - 1 : art_frame;
    int victim = -1;
    for (int i = 0; i < art_count; i++) {
        if (arts[i].used >= keep || (png_only && !arts[i].png_bytes)) continue;
        bool better = victim < 0 || arts[i].used < arts[victim].used;
        /* A table slot comes from stale Classic art before any HD replacement. */
        if (victim >= 0 && !arts[i].png_bytes != !arts[victim].png_bytes) better = !arts[i].png_bytes;
        if (better) victim = i;
    }
    if (victim < 0) {
        if (art_reclaim_logs < 8) {
            art_reclaim_logs++;
            tig_debug_printf("UI art cache: %s full, all entries in frame %llu; deferred (entries=%d, hd_bytes=%zu)\n",
                png_only ? "HD budget" : "table", (unsigned long long)art_frame, art_count, art_png_bytes);
        }
        return false;
    }
    if (art_reclaim_logs < 8) {
        art_reclaim_logs++;
        tig_debug_printf("UI art cache: reclaim %s entry id=0x%08x last_frame=%llu frame=%llu (entries=%d, hd_bytes=%zu)\n",
            arts[victim].png_bytes ? "HD" : "Classic", (unsigned)arts[victim].id,
            (unsigned long long)arts[victim].used, (unsigned long long)art_frame, art_count, art_png_bytes);
    }
    SDL_DestroyTexture(arts[victim].texture);
    art_png_bytes -= arts[victim].png_bytes;
    arts[victim] = arts[--art_count];
    return true;
}

/* Whether bytes of HD replacement fit once releasable residents are released. */
static bool art_png_room(size_t bytes)
{
    size_t available = 16 * 1024 * 1024 - art_png_bytes;
    for (int i = 0; i < art_count && available < bytes; i++)
        if (arts[i].png_bytes && arts[i].used < art_frame - 1) available += arts[i].png_bytes;
    return available >= bytes;
}

/* PNG replacements keep the inventory ART palette and frame identity.
 * Returns decoded RGBA pixels for an icon whose charge can be admitted. */
static unsigned char* art_inventory_png(tig_art_id_t id, int* width, int* height, size_t* deferred)
{
    if (!art_can_use_inventory_png(id) || !modern_media_enabled()) {
        return NULL;
    }

    char resource[260];
    if (name_resolve_path(id, resource, sizeof(resource)) != TIG_OK) return NULL;
    const char* name = SDL_strrchr(resource, '\\');
    char path[300];
    if (!name || !modern_media_path(MODERN_MEDIA_ICON, name + 1, tig_art_id_palette_get(id), path, sizeof(path)))
        return NULL;

    size_t size;
    void* bytes = SDL_LoadFile(path, &size);
    if (!bytes) return NULL;
    static const unsigned char png_signature[] = {137, 'P', 'N', 'G', 13, 10, 26, 10};
    int channels;
    unsigned char* pixels = NULL;
    if (size >= sizeof(png_signature) && size <= 1024 * 1024
        && SDL_memcmp(bytes, png_signature, sizeof(png_signature)) == 0
        && stbi_info_from_memory(bytes, (int)size, width, height, &channels)
        && *width > 0 && *height > 0 && *width <= 256 && *height <= 256) {
        /* Decode only what can be admitted; residents stay until art_get(). */
        if (art_png_room((size_t)*width * *height * 4))
            pixels = stbi_load_from_memory(bytes, (int)size, width, height, &channels, 4);
        else
            *deferred = (size_t)*width * *height * 4;
    }
    SDL_free(bytes);
    if (pixels) art_png_staging_bytes += (size_t)*width * *height * 4;
    return pixels;
}

/* Classic slot covers include a black backing and two shades of grid lines.
 * The modern rack already supplies its own grid at a different scale. */
static Uint32 equipment_cover_pixel(Uint32 rgb)
{
    if (rgb == 0x000102 || rgb == 0x2e333c) return 0;
    if (rgb == 0x50545b) rgb = 0x292a2b; /* grid crossing the silhouette */
    return rgb | 0xff000000;
}

static ArtTexture* art_get(tig_art_id_t id)
{
    for (int i = 0; i < art_count; i++)
        if (arts[i].id == id) {
            /* Retry HD for a budget stand-in not drawn this frame, once the
             * budget has room or an HD entry can be released. */
            if (!arts[i].png_retry || arts[i].used == art_frame || !art_png_room(arts[i].png_retry)) {
                arts[i].used = art_frame;
                return &arts[i];
            }
            SDL_DestroyTexture(arts[i].texture);
            arts[i] = arts[--art_count];
            break;
        }
    TigArtFrameData fd;
    if (tig_art_frame_data(id,&fd)!=TIG_OK || fd.width<=0 || fd.height<=0) return NULL;
    if (art_count >= (int)SDL_arraysize(arts) && !art_evict(false)) return NULL;
    int png_width, png_height;
    size_t png_deferred = 0;
    unsigned char* png_pixels = art_inventory_png(id, &png_width, &png_height, &png_deferred);
    if (png_pixels) {
        /* The image is decoded: release just enough residents, then upload,
         * so live HD textures never exceed the budget. */
        size_t png_bytes = (size_t)png_width * png_height * 4;
        while (art_png_bytes + png_bytes > 16 * 1024 * 1024 && art_evict(true)) { }
        SDL_Texture* png = NULL;
        if (art_png_bytes + png_bytes <= 16 * 1024 * 1024) {
            SDL_Surface* surface = SDL_CreateSurfaceFrom(png_width, png_height, SDL_PIXELFORMAT_RGBA32, png_pixels, png_width * 4);
            if (surface) {
                png = SDL_CreateTextureFromSurface(renderer, surface);
                SDL_DestroySurface(surface);
            }
            if (!png && art_png_texture_failures++ < 8)
                tig_debug_printf("UI art cache: HD texture failed id=0x%08x %dx%d: %s; Classic shown (hd_bytes=%zu)\n",
                    (unsigned)id, png_width, png_height, SDL_GetError(), art_png_bytes);
        } else {
            png_deferred = png_bytes;
        }
        stbi_image_free(png_pixels);
        art_png_staging_bytes -= png_bytes;
        if (png) {
            SDL_SetTextureBlendMode(png, SDL_BLENDMODE_BLEND);
            SDL_SetTextureScaleMode(png, SDL_SCALEMODE_LINEAR);
            art_png_bytes += png_bytes;
            ArtTexture* art = &arts[art_count++];
            *art = (ArtTexture) { .id = id, .texture = png, .width = png_width, .height = png_height, .png_bytes = png_bytes, .used = art_frame };
            return art;
        }
    }

    TigVideoBufferCreateInfo ci = {0};
    ci.width=fd.width; ci.height=fd.height;
    ci.background_color=tig_color_make(255,0,255);
    TigVideoBuffer* vb;
    if (tig_video_buffer_create(&ci,&vb)!=TIG_OK) return NULL;
    TigRect rect={0,0,fd.width,fd.height};
    TigArtBlitInfo bi={0};
    bi.art_id=id; bi.src_rect=&rect; bi.dst_rect=&rect; bi.dst_video_buffer=vb;
    if (tig_art_blit(&bi)!=TIG_OK) {tig_video_buffer_destroy(vb);return NULL;}
    TigVideoBufferData bd;
    tig_video_buffer_lock(vb);
    tig_video_buffer_data(vb,&bd);
    Uint32* pixels=malloc(fd.width*fd.height*4);
    if (!pixels) {tig_video_buffer_unlock(vb);tig_video_buffer_destroy(vb);return NULL;}
    unsigned int ui_art = tig_art_type(id) == TIG_ART_TYPE_INTERFACE ? tig_art_num_get(id) : 0;
    bool cover = ui_art >= 241 && ui_art <= 249;
    for (int y = 0; y < fd.height; y++) {
        for (int x = 0; x < fd.width; x++) {
            Uint32 p = ((Uint32*)((unsigned char*)bd.pixels + y * bd.pitch))[x] & 0xFFFFFF;
            if (p == (ci.background_color & 0xFFFFFF))
                pixels[y * fd.width + x] = 0;
            else
                pixels[y * fd.width + x] = cover ? equipment_cover_pixel(p) : (p | 0xFF000000);
        }
    }
    ArtTexture* art=&arts[art_count++];
    *art = (ArtTexture) { .id = id, .width = fd.width, .height = fd.height, .used = art_frame, .png_retry = png_deferred };
    art->texture=rgba_texture(fd.width,fd.height,pixels);
    free(pixels);tig_video_buffer_unlock(vb);tig_video_buffer_destroy(vb);
    return art;
}

typedef enum {
    ART_DRAW_SUBMITTED,
    ART_DRAW_ARTWORK_UNAVAILABLE,
    ART_DRAW_SUBMISSION_REFUSED,
} ArtDrawResult;

static ArtDrawResult draw_art_id(tig_art_id_t id, SDL_FRect rect, bool fit)
{
    if(skill_icons_texture && tig_art_type(id)==TIG_ART_TYPE_INTERFACE) {
        const int icons[]={279,280,282,278};
        /* Sample the supplied atlas directly: retain its alpha and silver frames. */
        const SDL_FRect cells[]={{62,63,539,523},{655,63,539,523},{62,656,539,526},{655,656,539,526}};
        for(int i=0;i<4;i++)if(tig_art_num_get(id)==icons[i]) {
            SDL_FRect src=cells[i];
            if(fit){float scale=fminf(rect.w/src.w,rect.h/src.h);rect.x+=(rect.w-src.w*scale)/2;rect.y+=(rect.h-src.h*scale)/2;rect.w=src.w*scale;rect.h=src.h*scale;}
            return SDL_RenderTexture(renderer, skill_icons_texture, &src, &rect)
                ? ART_DRAW_SUBMITTED
                : ART_DRAW_SUBMISSION_REFUSED;
        }
    }
    ArtTexture* art=art_get(id);
    if (!art || !art->texture) return ART_DRAW_ARTWORK_UNAVAILABLE;
    if (fit) {
        float s=fminf(rect.w/art->width,rect.h/art->height);
        rect.x+=(rect.w-art->width*s)/2;rect.y+=(rect.h-art->height*s)/2;
        rect.w=art->width*s;rect.h=art->height*s;
    }
    return SDL_RenderTexture(renderer, art->texture, NULL, &rect)
        ? ART_DRAW_SUBMITTED
        : ART_DRAW_SUBMISSION_REFUSED;
}

static void draw_art(int number, SDL_FRect rect, bool fit)
{
    tig_art_id_t id;
    if(tig_art_interface_id_create(number,0,0,0,&id)==TIG_OK) draw_art_id(id,rect,fit);
}

/* Generated brass atlas: source bounds exclude transparent cell padding. */
static bool control_symbol(SDL_FRect rect,const char* label,bool available,bool highlighted)
{
    /* Party grouping marks are icons: they must fit the 22 px control even
     * when the reading font is enlarged, and must not create overflow hints. */
    if(label && (!strcmp(label,"=") || !strcmp(label,"/"))) {
        SDL_Color color=available?(highlighted?UI_RED:GOLD):MUTED;
        /* Use the interface typeface, with a fixed optical size and enough
         * clearance from the brass bevel. Center the visible glyph itself. */
        NativeFont* font=&fonts[BUTTON_FONT];
        if(!font->texture)return true;
        stbtt_packedchar* g=&font->glyphs[(unsigned char)*label-GLYPH_FIRST];
        float scale=16/(font->size*font->density);
        float w=(g->xoff2-g->xoff)*scale,h=(g->yoff2-g->yoff)*scale;
        float fit=fminf(1,fminf(rect.w*.45f/w,rect.h*.45f/h));
        w*=fit;h*=fit;
        SDL_FRect src={g->x0,g->y0,g->x1-g->x0,g->y1-g->y0};
        SDL_FRect dst={rect.x+(rect.w-w)/2,rect.y+(rect.h-h)/2,w,h};
        SDL_SetTextureColorMod(font->texture,color.r,color.g,color.b);
        SDL_SetTextureAlphaMod(font->texture,color.a);
        SDL_RenderTexture(renderer,font->texture,&src,&dst);
        return true;
    }
    static const char* labels[]={"<","^","v",">","+","-","<<",">>"};
    static const SDL_FRect cells[]={
        {93,98,236,310},{527,105,305,268},{948,141,320,245},{1447,97,233,311},
        {88,507,294,292},{512,599,315,112},{924,524,324,260},{1411,524,303,256}
    };
    if(!control_icons_texture || !label)return false;
    int index=-1;
    for(int i=0;i<8;i++)if(strcmp(label,labels[i])==0){index=i;break;}
    if(index<0)return false;
    SDL_FRect src=cells[index];
    float side=fminf(28,fminf(rect.w,rect.h)*.62f);
    float scale=side/fmaxf(src.w,src.h);
    SDL_FRect dst={rect.x+(rect.w-src.w*scale)/2,rect.y+(rect.h-src.h*scale)/2,src.w*scale,src.h*scale};
    Uint8 brightness=available?(highlighted?255:215):145;
    SDL_Color tint=available && highlighted?UI_RED:(SDL_Color){brightness,brightness,brightness,255};
    SDL_SetTextureColorMod(control_icons_texture,tint.r,tint.g,tint.b);
    SDL_SetTextureAlphaMod(control_icons_texture,available?255:140);
    SDL_RenderTexture(renderer,control_icons_texture,&src,&dst);
    return true;
}

static void menu_button_surface(SDL_FRect rect, bool available, bool pressed, bool highlighted)
{
    menu_plaque(rect, available, pressed);
    if (highlighted) redden_wood(rect, fminf(5, rect.h * .12f));
}

static void button(SDL_FRect rect, int action, const char* label, int icon, bool active, bool available)
{
    bool hover=available && inside(rect,mouse_x,mouse_y);
    /* The controller's focus moves the pointer too, but has its own light. */
    bool reddened = active || (hover && !pad_focus_shown());
    Brass brass = (drawing_hud || drawing_play_panel) && hud_atlas ? BRASS_HUD : ornate_menu_style() ? BRASS_MENU
                                                                                                     : BRASS_NONE;
    if((drawing_hud || drawing_play_panel) && hud_atlas) {
        hud_button_surface(rect,active,available,hover && pressed_action==action);
    } else if(ornate_menu_style()) {
        menu_button_surface(rect, available, hover && pressed_action == action, reddened);
    } else {
        fill(rect,(SDL_Color){35,25,18,245});
        if (reddened) fill(rect, UI_RED_WASH);
        outline(rect, (SDL_Color) { 112, 83, 45, 255 });
        rule(rect.x+1,rect.y+1,rect.w-2,(SDL_Color){145,111,62,100});
    }
    if(icon>=0) draw_art(icon,(SDL_FRect){rect.x+9,rect.y+6,rect.h-12,rect.h-12},true);
    if (label && *label && !(icon < 0 && control_symbol(rect, label, available, reddened))) {
        SDL_Color color=menu_control_color(rect,active,available);
        SDL_FRect text_rect=icon>=0
            ? (SDL_FRect){rect.x+rect.h+3,rect.y+3,rect.w-rect.h-9,rect.h-6}
            : (SDL_FRect){rect.x+8,rect.y+3,rect.w-16,rect.h-6};
        button_label(BUTTON_FONT,label,text_rect,icon<0,color);
    }
    if(!available && !ornate_menu_style() && !((drawing_hud || drawing_play_panel) && hud_atlas)) fill(rect,(SDL_Color){0,0,0,85});
    if (button_count < MAX_BUTTONS) buttons[button_count++] = (Button) { rect, action, available, brass };
}

#include "modern_notebook.inc"
#include "modern_background_profile.inc"

static void add_line(const char* text,int style,bool heading)
{
    if(line_count==line_capacity) {
        size_t capacity=line_capacity?line_capacity*2:256;
        BookLine* grown=realloc(lines,capacity*sizeof(*lines));
        if(!grown) return;
        lines=grown;line_capacity=capacity;
    }
    SDL_strlcpy(lines[line_count].text,text,sizeof(lines[line_count].text));
    lines[line_count].style=style;lines[line_count].heading=heading;
    lines[line_count].entry=current_entry;lines[line_count].entry_start=false;line_count++;
}

static void wrap_text(const char* input, int style, bool is_entry)
{
    const char *p=input;
    bool first = is_entry;
    while(*p) {
        while(*p==' ' || *p=='\r' || *p=='\t') p++;
        if(*p=='\n') {p++;first=false;continue;}
        if(!*p) break;
        const char *start=p,*scan=p,*last_space=NULL,*end=p;
        float width=0;
        int f=(first && chapter<4)?0:1;
        while(*scan && *scan!='\n' && *scan!='\r') {
            const char* prev=scan;
            int c=codepoint(&scan);
            float advance=fonts[f].glyphs[glyph_index(c)].xadvance/fonts[f].density;
            if(width+advance>text_width || scan-start>=500) {
                end=last_space?last_space:prev;
                if(end==start) end=scan;
                break;
            }
            if(*prev==' ' || *prev=='\t') last_space=prev;
            width+=advance;end=scan;
        }
        if(end==start) {p++;continue;}
        char row[512];size_t length=(size_t)(end-start);
        memcpy(row,start,length);row[length]=0;
        add_line(row,style,f==0);
        p=end;
        while(*p==' ' || *p=='\t') p++;
        if(*p=='\n' || *p=='\r') {p++;first=false;}
    }
    if (is_entry) add_line("", style, false);
}

static void fold_search(const char* src, char* dst, size_t size)
{
    /* Letters of the journal font by combining mark, for canonically equivalent
     * decomposed text. Accents that search ignores give the bare Latin letter. */
    static const struct {
        int mark;
        const char* letters;
    } latin_marks[] = {
        { 0x300, "aeiou" }, { 0x301, "aceilnorsuyz" }, { 0x302, "aceghijosuwy" },
        { 0x303, "aiou" }, { 0x304, "aeiou" }, { 0x306, "aegiou" }, { 0x307, "cegz" },
        { 0x308, "aeiouy" }, { 0x30A, "au" }, { 0x30B, "ou" }, { 0x30C, "cdelnrstz" },
        { 0x327, "cgklnrst" }, { 0x328, "aeiu" }
    };
    static const struct {
        int letter, mark, composed;
    } composed_letters[] = {
        { 'I', 0x307, 'i' }, { 'n', 0x303, 0xF1 },
        { 0x0435, 0x300, 0x0450 }, { 0x0435, 0x308, 0x0451 }, { 0x0433, 0x301, 0x0453 },
        { 0x0456, 0x308, 0x0457 }, { 0x043A, 0x301, 0x045C }, { 0x0438, 0x300, 0x045D },
        { 0x0443, 0x306, 0x045E }, { 0x0438, 0x306, 0x0439 }
    };
    if (!size) return;
    size_t remaining = strlen(src);
    while (*src && size > 1) {
        // Matching uses Unicode text, not the glyph atlas's '?' fallback.
        // SDL replaces malformed UTF-8 with U+FFFD rather than a question mark.
        int c = (int)SDL_StepUTF8(&src, &remaining);
        switch (c) {
        case 0x2018:
        case 0x2019:
            c = '\'';
            break;
        case 0x201C:
        case 0x201D:
            c = '"';
            break;
        case 0x2013:
        case 0x2014:
            c = '-';
            break;
        case 0x2026:
            c = '.';
            break;
        }
        // Look ahead only for combining marks in U+0300..U+037F.
        if (remaining
            && ((unsigned char)*src == 0xCC || (unsigned char)*src == 0xCD)) {
            const char* next = src;
            size_t after_mark = remaining;
            int mark = (int)SDL_StepUTF8(&next, &after_mark), lower = c, composed = 0;
            if (mark == 0x0340) mark = 0x0300; // Canonical grave accent.
            if (mark == 0x0341) mark = 0x0301; // Canonical acute accent.
            if ((c >= 'A' && c <= 'Z') || (c >= 0x0410 && c <= 0x042F))
                lower += 32;
            else if (c == 0x0406)
                lower = 0x0456;
            for (size_t i = 0; i < sizeof(composed_letters) / sizeof(*composed_letters); i++)
                if (composed_letters[i].mark == mark
                    && (composed_letters[i].letter == c || composed_letters[i].letter == lower))
                    composed = composed_letters[i].composed;
            for (size_t i = 0; i < sizeof(latin_marks) / sizeof(*latin_marks); i++)
                if (latin_marks[i].mark == mark && lower >= 'a' && lower <= 'z'
                    && strchr(latin_marks[i].letters, lower)) composed = lower;
            if (composed) {
                c = composed;
                src = next;
                remaining = after_mark;
            }
        }
        if(c>='A' && c<='Z') c+=32;
        if (c >= 0xC0 && c <= 0xDF && c != 0xD7) c += 32;
        if(c>=0xE0 && c<=0xE5) c='a';
        if(c>=0xE8 && c<=0xEB) c='e';
        if(c>=0xEC && c<=0xEF) c='i';
        if(c>=0xF2 && c<=0xF6) c='o';
        if(c>=0xF9 && c<=0xFC) c='u';
        if(c==0xE7) c='c';
        if(c==0xFD || c==0xFF) c='y';
        if (c >= 0x0100 && c <= 0x017F) {
            /* Latin Extended-A, indexed by Unicode code point. */
            static const char latin[] =
                "aaaaaaccccccccddddeeeeeeeeeegggg" // U+0100
                "gggghhhhiiiiiiiiiiiijjkkklllllll" // U+0120
                "lllnnnnnn?nnoooooooorrrrrrssssss" // U+0140
                "ssttttttuuuuuuuuuuuuwwyyyzzzzzzs"; // U+0160
            int base = latin[c - 0x0100];
            if (base != '?') c = base;
        }
        if (c >= 0x0410 && c <= 0x042F) c += 32;
        else if (c >= 0x0400 && c <= 0x040F) c += 80;
        else if (c == 0x0490) c++;
        if (c < 0x80) {
            *dst++ = (char)c;
            size--;
        } else if (!append_utf8(&dst, &size, (Uint32)c)) {
            break;
        }
    }
    *dst = 0;
}

static bool quest_filter_matches(int filter,int state)
{
    switch(filter) {
    case 1:return state==QUEST_STATE_ACCEPTED || state==QUEST_STATE_ACHIEVED;
    case 2:return state==QUEST_STATE_COMPLETED;
    case 3:return state==QUEST_STATE_BOTCHED || state==QUEST_STATE_OTHER_COMPLETED;
    case 4:return state==QUEST_STATE_MENTIONED;
    default:return state!=QUEST_STATE_UNKNOWN;
    }
}

#include "modern_companion_journal.inc"

static void rebuild_book(void)
{
    char raw[32768],utf8[65536],haystack[65536],needle[256];
    notebook_sync();
    line_count=0;matched_count=0;
    if(chapter==7)modern_companions_refresh();
    entry_count=chapter==7?modern_companions_count():modern_logbook_select(chapter);
    char profile_title[96],profile_story[1024];
    bool personal_background=chapter==5 && background_profile_read(player_get_local_pc_obj(),profile_title,sizeof(profile_title),profile_story,sizeof(profile_story));
    if(personal_background && entry_count==0)entry_count=1;
    fold_search(search, needle, sizeof(needle));
    for(int i=0;i<entry_count;i++) {
        int style=chapter==7?0:modern_logbook_entry(i,raw,sizeof(raw));
        current_entry=chapter==7?-1:modern_logbook_id(i);
        if(chapter!=7 && journal_favorites && journal_mark_index(chapter,current_entry)<0)continue;
        if(chapter==1 && !quest_filter_matches(quest_filter,quest_state_get(player_get_local_pc_obj(),current_entry)))continue;
        if(chapter==7)companion_journal_entry(i,utf8,sizeof(utf8));
        else from_game(raw,utf8,sizeof(utf8));
        if(personal_background)snprintf(utf8,sizeof(utf8),"%s\n%s",profile_title,profile_story);
        fold_search(utf8, haystack, sizeof(haystack));
        if(*needle && !strstr(haystack,needle)) continue;
        if(!*utf8) continue;
        matched_count++;
        size_t first = line_count;
        wrap_text(utf8, style, true);
        if(line_count>first){lines[first].entry_start=true;if(chapter==7)lines[first].heading=true;}
    }
    current_entry=-1;
    if (line_count == 0) {
        const char* empty = *search
            ? tr("Aucune entrée ne correspond à la recherche.", "No entries match your search.")
            : tr("Aucune entrée dans cette rubrique.", "No entries in this section.");
        wrap_text(empty, 0, false);
    }
    /* Keep a date heading with its following line, including on narrow screens. */
    BookLine* unpaged=lines;
    size_t unpaged_count=line_count;
    lines=NULL;line_count=0;line_capacity=0;
    for(size_t i=0;i<unpaged_count;i++) {
        if(chapter==7 && unpaged[i].entry_start) {
            size_t end=i+1;
            while(end<unpaged_count && !unpaged[end].entry_start)end++;
            while(end>i && !unpaged[end-1].text[0])end--;
            size_t length=end-i,remaining=lines_per_page-line_count%lines_per_page;
            if(length<=(size_t)lines_per_page && length>remaining)
                while(line_count%lines_per_page)add_line("",0,false);
        }
        if(unpaged[i].heading && i+1<unpaged_count
            && line_count % lines_per_page == (size_t)(lines_per_page-1)) add_line("",0,false);
        if(!unpaged[i].text[0] && line_count % lines_per_page == 0) continue;
        add_line(unpaged[i].text,unpaged[i].style,unpaged[i].heading);
        lines[line_count-1].entry=unpaged[i].entry;lines[line_count-1].entry_start=unpaged[i].entry_start;
    }
    free(unpaged);
    spread_count=(int)((line_count+2*lines_per_page-1)/(2*lines_per_page));
    if(spread_count<1) spread_count=1;
    if(journal_jump>=0){
        for(size_t i=0;i<line_count;i++)if(lines[i].entry==journal_jump){spread=(int)i/(2*lines_per_page);break;}
        journal_jump=-1;
    }
    if(spread>=spread_count) spread=spread_count-1;
    if(spread<0) spread=0;
    dirty=false;
}

/* One snapshot per rebuild, without any text from the game or save names. */
static void log_font_build(Uint64 started, int failed, int reduced)
{
    static const char* names[] = {"windows-1252", "windows-1250", "windows-1251", "utf-8"};
    FILE* log = fopen("ArcanumModern/text-rendering.log", "w");
    if (!log) return;
    fprintf(log, "encoding=%s source=%s legacy=%s output=%dx%d scale=%d button_scale=%d fonts_failed=%d "
                 "fonts_resampled=%d elapsed_ms=%llu\n",
        names[game_encoding], encoding_source, legacy_encoding_known ? names[legacy_encoding] : "none",
        output_width, output_height, text_scale, button_scale,
        failed, reduced, (unsigned long long)(SDL_GetTicks() - started));
    fclose(log);
}

static void update_geometry(void)
{
    int w,h;
    SDL_GetCurrentRenderOutputSize(renderer,&w,&h);
    float next_density=(float)h/900.0f;
    if(next_density<0.5f) next_density=0.5f;
    bool rebuild=w!=output_width || h!=output_height || fonts[1].size!=text_size()
        || fonts[BUTTON_FONT].size!=20*button_scale/100.0f;
    if(rebuild) {
        output_width=w;output_height=h;density=next_density;
        canvas_w=w/density;canvas_h=h/density;
        Uint64 started = SDL_GetTicks();
        int failed = 0, reduced = 0;
        const float sizes[FONT_COUNT] = {20, 20, 24, 30, 42, 20, 20};
        for (int i = 0; i < FONT_COUNT; i++) {
            int scale = i == 4 || i == BUTTON_FONT || i == MENU_BUTTON_FONT ? button_scale : text_scale;
            if (!make_font(&fonts[i], book_font_data, sizes[i] * scale / 100.0f)) failed++;
            else if (fonts[i].density < density) reduced++;
        }
        log_font_build(started, failed, reduced);
        dirty=true;
    }
    float width=fminf(1270,canvas_w-56);
    panel=(SDL_FRect){(canvas_w-width)/2,90,width,650};
    book=(SDL_FRect){panel.x+219,panel.y+65,panel.w-251,panel.h-118};
    text_width=(book.w-104)/2-70;
    lines_per_page=(int)((book.h-115)/(text_line_height()));
    if(lines_per_page<1) lines_per_page=1;
}

/* Small journal symbols rendered at output resolution, independent of fonts. */
static void journal_symbol(SDL_FRect r,bool pin,bool active,bool available)
{
    SDL_FPoint points[18];int count=pin?16:10;
    float cx=r.x+r.w/2,cy=r.y+r.h/2,scale=fminf(r.w,r.h)*.43f;
    if(pin) {
        for(int i=0;i<15;i++) {
            float a=(150+i*(240.0f/14))*.017453293f;
            points[i]=(SDL_FPoint){cx+cosf(a)*scale*.72f,cy-scale*.32f+sinf(a)*scale*.72f};
        }
        points[15]=(SDL_FPoint){cx,cy+scale};
    } else {
        for(int i=0;i<10;i++) {
            float a=(-90+i*36)*.017453293f,rad=scale*(i%2?.45f:1);
            points[i]=(SDL_FPoint){cx+cosf(a)*rad,cy+sinf(a)*rad};
        }
    }
    SDL_Vertex vertices[19];int indices[54];
    bool highlighted = available && (active || (!pad_focus_shown() && inside(r, mouse_x, mouse_y)));
    SDL_FColor face=highlighted?(SDL_FColor){.78f,.12f,.08f,1}:(SDL_FColor){.23f,.17f,.09f,1};
    if(!available)face=(SDL_FColor){.22f,.20f,.16f,.7f};
    vertices[0]=(SDL_Vertex){{cx,cy-scale*.2f},face,{0,0}};
    for(int i=0;i<count;i++) {
        SDL_FColor edge=face;float shade=points[i].y<cy?1.15f:.72f;
        edge.r=fminf(1,edge.r*shade);edge.g=fminf(1,edge.g*shade);edge.b=fminf(1,edge.b*shade);
        vertices[i+1]=(SDL_Vertex){points[i],edge,{0,0}};
        indices[i*3]=0;indices[i*3+1]=i+1;indices[i*3+2]=(i+1)%count+1;
    }
    SDL_RenderGeometry(renderer,NULL,vertices,count+1,indices,count*3);
    points[count]=points[0];SDL_Color border=highlighted?UI_RED:available?GOLD:MUTED;
    SDL_SetRenderDrawColor(renderer,border.r,border.g,border.b,available?255:110);
    SDL_RenderLines(renderer,points,count+1);
    if(pin) {
        SDL_FPoint hole[13];
        for(int i=0;i<=12;i++){float a=i*.523598776f;hole[i]=(SDL_FPoint){cx+cosf(a)*scale*.25f,cy-scale*.32f+sinf(a)*scale*.25f};}
        SDL_SetRenderDrawColor(renderer,37,26,15,255);SDL_RenderLines(renderer,hole,13);
    }
}

static void draw_journal(void)
{
    const char* symbol_hint=NULL;SDL_FRect symbol_hover={0};
    notebook_sync();journal_target_count=0;
    fill((SDL_FRect){0,0,canvas_w,canvas_h},(SDL_Color){8,6,4,160});
    SDL_FRect journal_frame=panel;
    if(chapter==7)journal_frame.h+=58;
    frame(journal_frame);
    button_label(3,game_text(modern_intgame_text(1004)),(SDL_FRect){panel.x+26,panel.y+12,174,42},false,GOLD);
    button_label(0,tr("CARNET DE VOYAGE","TRAVEL JOURNAL"),(SDL_FRect){panel.x+27,panel.y+56,174,34},false,MUTED);
    for(int i=0;i<8;i++) {
        SDL_FRect r={panel.x+21,panel.y+100+i*51,180,44};
        button(r,100+i,journal_chapter_label(i),i<7?chapter_art[i]:-1,chapter==i,true);
    }
    rule(panel.x+27,panel.y+520,163,(SDL_Color){121,86,44,255});
    button_label(0,tr("Taille du texte","Text size"),(SDL_FRect){panel.x+28,panel.y+529,165,34},false,MUTED);
    button((SDL_FRect){panel.x+28,panel.y+565,64,34},202,"A-",-1,false,text_scale>75);
    button((SDL_FRect){panel.x+103,panel.y+565,64,34},203,"A+",-1,false,text_scale<150);
    button((SDL_FRect){panel.x+panel.w-49,panel.y+16,30,30},200,"X",-1,false,true);
    SDL_FRect sr={book.x+18,panel.y+20,book.w-80,33};
    fill(sr, (SDL_Color) { 19, 14, 10, 255 });
    outline(sr, searching || inside(sr, mouse_x, mouse_y) ? GOLD : (SDL_Color) { 113, 85, 47, 255 });
    button_label(0,*search?search:tr("Rechercher dans cette rubrique...","Search this section..."),(SDL_FRect){sr.x+12,sr.y+2,sr.w-24,sr.h-4},false,*search?GOLD:MUTED);
    if(searching) {
        float caret=fminf(sr.x+sr.w-6,sr.x+12+text_measure(0,search));
        if((SDL_GetTicks()/450)%2==0) fill((SDL_FRect){caret,sr.y+7,1,18},GOLD);
    }
    buttons[button_count++]=(Button){sr,201,true};
    /* The original blank spread supplies its binding and worn parchment edges. */
    draw_art(261,book,false);
    float gutter=book.x+book.w/2;
    SDL_FRect pages[2]={{book.x+30,book.y+22,book.w/2-35,book.h-40},
        {gutter+5,book.y+22,book.w/2-35,book.h-40}};
    for(int i=0;i<2;i++) {
        material(paper_texture,pages[i]);
        for(int j=0;j<25;j++) {
            float gx = i == 0 ? pages[i].x+pages[i].w-25+j : pages[i].x+j;
            fill((SDL_FRect){gx,pages[i].y,1,pages[i].h},
                (SDL_Color){60,39,21,(Uint8)((i==0?j:24-j)*2)});
        }
        for(int j=0;j<6;j++) {
            rule(pages[i].x,pages[i].y+j,pages[i].w,(SDL_Color){87,62,30,(Uint8)(35-j*5)});
            rule(pages[i].x,pages[i].y+pages[i].h-j,pages[i].w,(SDL_Color){87,62,30,(Uint8)(35-j*5)});
        }
    }
    centered(2,journal_chapter_label(chapter),pages[0].x+pages[0].w/2,book.y+31,INK);
    centered(2,journal_chapter_label(chapter),pages[1].x+pages[1].w/2,book.y+31,INK);
    rule(pages[0].x+24,book.y+65,pages[0].w-48,(SDL_Color){137,115,75,150});
    rule(pages[1].x+24,book.y+65,pages[1].w-48,(SDL_Color){137,115,75,150});
    if(dirty) rebuild_book();
    for(int side=0;side<2;side++) {
        int start=(spread*2+side)*lines_per_page;
        for(int row=0;row<lines_per_page && start+row<(int)line_count;row++) {
            BookLine* l=&lines[start+row];
            SDL_Color c=INK;
            if(l->heading) c=(SDL_Color){114,76,37,255};
            else if(l->style==1) c=(SDL_Color){34,63,78,255};
            else if(l->style==2) c=(SDL_Color){49,84,47,255};
            else if(l->style==3) c=(SDL_Color){121,44,36,255};
            float x=pages[side].x+22,y=book.y+80+row*text_line_height();
            text_draw(l->heading?0:1,l->text,x,y,c);
            if(l->entry_start && l->entry>=0 && journal_target_count<64){
                int index=journal_target_count++;journal_targets[index]=(JournalMark){chapter,l->entry};
                float bx=pages[side].x+pages[side].w-63;
                bool favorite=journal_mark_index(chapter,l->entry)>=0,tracked=tracked_quest==l->entry;
                SDL_FRect star={bx,y,27,27},pin={bx+30,y,27,27};
                button(star,2000+index*2,"",-1,favorite,true);journal_symbol(star,false,favorite,true);
                if(inside(star,mouse_x,mouse_y)){symbol_hover=star;symbol_hint=favorite?tr("Retirer des favoris","Remove favorite"):tr("Ajouter aux favoris","Add favorite");}
                if(chapter==1){
                    bool can_track=l->style==1 || tracked;
                    button(pin,2001+index*2,"",-1,tracked,can_track);journal_symbol(pin,true,tracked,can_track);
                    if(inside(pin,mouse_x,mouse_y)){symbol_hover=pin;symbol_hint=tracked?tr("Ne plus suivre cette quête","Stop tracking quest"):can_track?tr("Suivre cette quête","Track quest"):tr("Cette quête n’est pas en cours","This quest is not in progress");}
                }
            }
            if(l->style==4 && !l->heading) rule(x,y+text_size()*.65f,text_measure(1,l->text),c);
        }
        char number[32];snprintf(number,sizeof(number),"- %d -",spread*2+side+1);
        button_label(0,number,(SDL_FRect){pages[side].x,book.y+book.h-43,pages[side].w,27},true,INK);
    }
    const char* previous_label=tr("< Précédent","< Previous");
    const char* next_label=tr("Suivant >","Next >");
    /* Reserve the same space for navigation at every reading size. */
    float nav_width=180;
    float nav_y=panel.y+panel.h-48;
    button((SDL_FRect){book.x+20,nav_y,nav_width,40},204,previous_label,-1,false,spread>0);
    button((SDL_FRect){book.x+book.w-20-nav_width,nav_y,nav_width,40},205,next_label,-1,false,spread+1<spread_count);
    char footer[100];snprintf(footer,sizeof(footer),"%d %s   ·   %d / %d",matched_count,matched_count==1?tr("entrée","entry"):tr("entrées","entries"),spread+1,spread_count);
    button_label(0,footer,(SDL_FRect){book.x+30+nav_width,nav_y,book.w-60-2*nav_width,40},true,GOLD);
    float filter_y=panel.y+panel.h+14;
    if(chapter==7) {
        rule(book.x+20,panel.y+panel.h+2,book.w-40,(SDL_Color){121,86,44,180});
        button_label(0,tr("Derniers lieux connus. Certaines séparations anciennes restent inconnues.","Last known locations. Some earlier separations cannot be recovered."),
            (SDL_FRect){book.x+20,panel.y+panel.h+8,book.w-40,40},true,MUTED);
    }
    SDL_FRect favorites={book.x+book.w-155,filter_y,140,30};
    if(chapter!=7) {
    button(favorites,2300,"",-1,journal_favorites,true);
    journal_symbol((SDL_FRect){favorites.x+5,favorites.y+2,26,26},false,journal_favorites,true);
    button_label(BUTTON_FONT,tr("Favoris","Favorites"),(SDL_FRect){favorites.x+36,favorites.y+2,favorites.w-42,favorites.h-4},false,menu_control_color(favorites,journal_favorites,true));
    }
    if(chapter==1) {
        const char* filters[]={tr("Toutes","All"),tr("En cours","In progress"),game_text(modern_logbook_state_label(QUEST_STATE_COMPLETED)),game_text(modern_logbook_state_label(QUEST_STATE_BOTCHED)),game_text(modern_logbook_state_label(QUEST_STATE_MENTIONED))};
        float width=(book.w-190)/5;
        for(int i=0;i<5;i++)button((SDL_FRect){book.x+15+i*width,filter_y,width-6,30},210+i,filters[i],-1,quest_filter==i,true);
    }
    if(symbol_hint){
        float width=fminf(canvas_w-16,text_measure(0,symbol_hint)+36);
        SDL_FRect tip={fmaxf(8,fminf(canvas_w-width-8,symbol_hover.x)),symbol_hover.y+32,width,text_line_height()+12};
        hud_panel(tip);
        button_label(0,symbol_hint,(SDL_FRect){tip.x+12,tip.y+4,tip.w-24,tip.h-8},false,GOLD);
    }
}

static void ellipse(float cx,float cy,float rx,float ry,SDL_Color color)
{
    const int segments=64;
    SDL_Vertex vertices[66];int indices[192];
    SDL_FColor c={color.r/255.f,color.g/255.f,color.b/255.f,color.a/255.f};
    vertices[0]=(SDL_Vertex){{cx,cy},c,{0,0}};
    for(int i=0;i<=segments;i++) {
        float t=i*6.2831853f/segments;
        vertices[i+1]=(SDL_Vertex){{cx+cosf(t)*rx,cy+sinf(t)*ry},c,{0,0}};
        if(i<segments){indices[i*3]=0;indices[i*3+1]=i+1;indices[i*3+2]=i+2;}
    }
    SDL_RenderGeometry(renderer,NULL,vertices,segments+2,indices,segments*3);
}
/* Numeric resources stay complete even at large text sizes. */
static void gauge_value(float x,float y,int value,int maximum,bool fatigue)
{
    char number[64];snprintf(number,sizeof(number),"%d / %d",value,maximum);
    SDL_FRect plaque={x,y,94,24};
    fill(plaque,(SDL_Color){19,14,10,255});outline(plaque,(SDL_Color){119,89,45,255});
    float scale=fminf(1,fminf(88/fmaxf(1,text_measure(0,number)),20/fonts[0].size));
    float old_x,old_y;SDL_GetRenderScale(renderer,&old_x,&old_y);
    SDL_SetRenderScale(renderer,old_x*scale,old_y*scale);
    text_draw(0,number,(x+(94-text_measure(0,number)*scale)/2)/scale,
        (y+(24-fonts[0].size*scale)/2)/scale,GOLD);
    SDL_SetRenderScale(renderer,old_x,old_y);
    if(inside((SDL_FRect){x,y-88,94,112},mouse_x,mouse_y)) {
        char hint[256];snprintf(hint,sizeof(hint),"%s : %d / %d",character_text(fatigue?107:106),value,maximum);
        hud_control_hint(hint,(SDL_FRect){x,y-88,94,112},x+47,540);
    }
}

static void gauge(float x,float y,int value,int maximum,bool fatigue)
{
    if(drawing_hud && hud_atlas) {
        float left=x-(fatigue?915:27),base=y-9;
        float gx=left+((fatigue?1432:59)-15)*980.f/1508;
        float gy=base+(418-366)*116.f/282,gw=44*980.f/1508,gh=156*116.f/282;
        float amount=fmaxf(0,fminf(1,maximum>0?(float)value/maximum:0));
        fill((SDL_FRect){gx,gy,gw,gh},(SDL_Color){16,20,24,255});
        fill((SDL_FRect){gx,gy+gh*(1-amount),gw,gh*amount},fatigue?(SDL_Color){22,65,160,255}:(SDL_Color){150,25,30,255});
        for(int i=0;i<16;i++) {
            float sheen=powf(sinf(i/15.f*3.14159f),.65f);
            SDL_Color c=fatigue?(SDL_Color){(Uint8)(13+18*sheen),(Uint8)(38+60*sheen),(Uint8)(90+110*sheen),255}:
                (SDL_Color){(Uint8)(65+125*sheen),(Uint8)(10+26*sheen),(Uint8)(17+25*sheen),255};
            fill((SDL_FRect){gx+i*gw/16,gy+gh*(1-amount),gw/16+.1f,gh*amount},c);
        }
        if(amount>0)ellipse(gx+gw/2,gy+gh*(1-amount),gw/2,1.5f,fatigue?(SDL_Color){96,164,226,255}:(SDL_Color){227,100,97,255});
        fill((SDL_FRect){gx+3,gy+2,1.5f,gh-4},(SDL_Color){237,241,230,75});
        gauge_value(left+(fatigue?884:2),base+88,value,maximum,fatigue);
        return;
    }
    float cx=x+20,top=y+9,h=68;
    float amount=fmaxf(0,fminf(1,maximum>0?(float)value/maximum:0));
    ellipse(cx,top+h+8,26,7,(SDL_Color){0,0,0,150});
    /* Turned brass shoulders, a dark glass cavity and slender retaining rods. */
    fill((SDL_FRect){cx-22,top-1,44,h+3},(SDL_Color){25,19,15,255});
    for(int i=0;i<40;i++) {
        float sheen=sinf(i/39.f*3.14159f);
        fill((SDL_FRect){cx-20+i,top,1,h},(SDL_Color){(Uint8)(14+sheen*10),(Uint8)(17+sheen*12),(Uint8)(21+sheen*16),255});
    }
    float liquid=top+h-h*amount;
    for(int i=0;i<36;i++) {
        float sheen=powf(sinf(i/35.f*3.14159f),.65f);
        SDL_Color color=fatigue?(SDL_Color){(Uint8)(13+18*sheen),(Uint8)(38+60*sheen),(Uint8)(90+110*sheen),255}:
            (SDL_Color){(Uint8)(65+125*sheen),(Uint8)(10+26*sheen),(Uint8)(17+25*sheen),255};
        fill((SDL_FRect){cx-18+i,liquid,1,h*amount},color);
    }
    if(amount>0)ellipse(cx,liquid,18,2,fatigue?(SDL_Color){96,164,226,255}:(SDL_Color){227,100,97,255});
    fill((SDL_FRect){cx-13,top+3,2,h-6},(SDL_Color){237,241,230,95});
    fill((SDL_FRect){cx-9,top+3,1,h-6},(SDL_Color){237,241,230,35});
    for(int side=-1;side<=1;side+=2) {
        fill((SDL_FRect){cx+side*22-2,top,4,h},(SDL_Color){78,56,29,255});
        fill((SDL_FRect){cx+side*22-1,top,1,h},(SDL_Color){215,185,111,255});
    }
    for(int end=0;end<2;end++) {
        float yy=end?top+h-1:top-7;
        for(int i=0;i<8;i++) {
            int light=i<3?160+i*24:220-(i-3)*32;
            fill((SDL_FRect){cx-24,yy+i,48,1},(SDL_Color){(Uint8)light,(Uint8)(light*.78f),(Uint8)(light*.41f),255});
        }
        ellipse(cx,yy,24,3,(SDL_Color){178,141,73,255});
    }
    ellipse(cx,top-10,12,3,(SDL_Color){125,91,44,255});
    fill((SDL_FRect){cx-10,top-14,20,4},(SDL_Color){175,140,73,255});
    gauge_value(cx-47,y+87,value,maximum,fatigue);
}

static void draw_experience_gauge(int64_t actor,SDL_FRect rect)
{
    bool capped=stat_level_get(actor,STAT_LEVEL)>=modern_progression_limit();
    int progress=capped?1000:level_progress_towards_next_level(actor);
    if(progress<0)progress=0;
    if(progress>1000)progress=1000;
    if(hud_atlas) {
        float sx=hud_atlas_width/1536,sy=hud_atlas_height/1024;
        texture_frame(hud_atlas,(SDL_FRect){385*sx,790*sy,465*sx,138*sy},rect,22*sx,22*sy,3);
    } else {
        fill(rect,(SDL_Color){65,46,25,255});outline(rect,MUTED);
    }
    SDL_FRect track={rect.x+5,rect.y+4,rect.w-10,rect.h-8};
    fill(track,(SDL_Color){19,12,10,255});
    float cell_width=track.w/10;
    for(int i=0;i<10;i++) {
        float amount=fmaxf(0,fminf(1,progress/100.f-i));
        SDL_FRect cell={track.x+i*cell_width+1,track.y,cell_width-2,track.h};
        fill(cell,(SDL_Color){42,23,19,255});
        if(amount>0) {
            cell.w*=amount;
            int rows=SDL_max(1,(int)floorf(cell.h*density));
            for(int row=0;row<rows;row++) {
                float sheen=sinf((row+.5f)/rows*3.14159f);
                SDL_Color color={(Uint8)(75+115*sheen),(Uint8)(12+24*sheen),(Uint8)(17+25*sheen),255};
                fill((SDL_FRect){cell.x,cell.y+row*cell.h/rows,cell.w,cell.h/rows+.1f},color);
            }
            rule(cell.x,cell.y,cell.w,(SDL_Color){206,91,78,255});
        }
    }
    if(inside(rect,mouse_x,mouse_y)) {
        char hint[256];int xp=stat_level_get(actor,STAT_EXPERIENCE_POINTS);
        if(capped)snprintf(hint,sizeof(hint),"%s : %d (100%%)",game_text(stat_name(STAT_EXPERIENCE_POINTS)),xp);
        else snprintf(hint,sizeof(hint),"%s : %d / %d (%.1f%%)",game_text(stat_name(STAT_EXPERIENCE_POINTS)),
            xp,xp+level_experience_points_to_next_level(actor),progress/10.f);
        hud_control_hint(hint,rect,rect.x+rect.w/2,canvas_w-24);
    }
}

static int menu_paragraph(const char* text,SDL_FRect rect,int offset,SDL_Color color);
static int menu_paragraph_aligned(const char* text,SDL_FRect rect,int offset,SDL_Color color,bool align_center);
static int text_paragraph(int font,float line_height,const char* text,SDL_FRect rect,int offset,SDL_Color color,bool align_center);
static bool draw_portrait(int number, SDL_FRect rect);
static bool hud_region(float x,float y);
static SDL_FRect bottom_bar_rect(float x,float y,float w,float h);
static SDL_FRect bottom_bar_message_rect(void);

static bool hud_message_visible(void)
{
    return *message_text && SDL_GetTicks()-message_time
        < (text_measure(0,message_text)>475 ? 4000 : 12000);
}

static bool hud_message_expanded(void)
{
    if(!hud_message_visible())return false;
    SDL_FRect content=bottom_bar_message_rect();
    return menu_paragraph(message_text,(SDL_FRect){0,0,content.w,0},0,GOLD)*text_line_height()>content.h;
}

static void draw_hud_message(void)
{
    float width=fminf(940,canvas_w-80);
    SDL_FRect content={(canvas_w-width)/2+16,0,width-32,0};
    int rows=menu_paragraph(message_text,content,0,GOLD);
    content.h=rows*text_line_height();
    content.y=bottom_bar_rect(0,0,0,0).y-28-content.h;
    SDL_FRect box={content.x-16,content.y-12,width,content.h+24};
    hud_panel(box);
    menu_paragraph(message_text,content,0,GOLD);
}


#include "modern_top_bar.inc"

// clang-format off
/* Keep the item visible behind the count, including on bright spell art. */
static void draw_quickslot_count(int count, SDL_FRect r)
{
    char number[16];
    snprintf(number, sizeof(number), "%d", count);
    SDL_FRect ink = button_text_bounds(0, number);
    float scale = fminf(1, fminf((r.w-6)/fmaxf(1,ink.w), r.h*0.4f/fmaxf(1,ink.h)));
    float sx, sy;
    SDL_GetRenderScale(renderer, &sx, &sy);
    SDL_SetRenderScale(renderer, sx*scale, sy*scale);
    float x = (r.x+r.w-3)/scale-ink.x-ink.w;
    float y = (r.y+3)/scale-ink.y;
    for (int dy=-1; dy<=1; dy++) {
        for (int dx=-1; dx<=1; dx++) {
            if (dx || dy) text_draw(0, number, x+dx/scale, y+dy/scale, (SDL_Color){12,7,3,230});
        }
    }
    text_draw(0, number, x, y, count ? (SDL_Color){255,231,165,255} : MUTED);
    SDL_SetRenderScale(renderer, sx, sy);
}

/* Shared by the HUD, assignment strip and controller wheel. */
static void draw_quickslot_item(Hotkey* hk, SDL_FRect r)
{
    if (!hk || hk->type == HOTKEY_NONE) return;
    bool item = hk->type == HOTKEY_ITEM || hk->type == HOTKEY_ITEM_SPELL;
    bool empty = item && hk->count == 0;
    tig_art_id_t icon = hk->art_id;
    ArtTexture* gear = NULL;
    if (hk->type == HOTKEY_ITEM && hk->item_obj.obj) {
        int type = obj_field_int32_get(hk->item_obj.obj, OBJ_F_TYPE);
        if (type == OBJ_TYPE_WEAPON || type == OBJ_TYPE_ARMOR) {
            tig_art_id_t inventory = obj_field_int32_get(hk->item_obj.obj, OBJ_F_ITEM_INV_AID);
            if (inventory != TIG_ART_ID_INVALID) gear = art_get(inventory);
            if (gear && gear->texture) icon = inventory;
        }
    }
    if (gear && gear->texture && gear->height > 2 * gear->width) {
        /* Fit a long blade diagonally, away from the lower-left key label. */
        float h = fminf(r.w,r.h) * 1.15f, w = h * gear->width / gear->height;
        SDL_FRect dst = {r.x+(r.w-w)/2,r.y+(r.h-h)/2,w,h};
        SDL_RenderTextureRotated(renderer, gear->texture, NULL, &dst, -45, NULL, SDL_FLIP_NONE);
    } else {
        ArtTexture* art = empty ? art_get(icon) : NULL;
        if (art && art->texture) SDL_SetTextureAlphaMod(art->texture, 95);
        draw_art_id(icon, r, true);
        if (art && art->texture) SDL_SetTextureAlphaMod(art->texture, 255);
    }
    if (!item) return;
    if (hk->type == HOTKEY_ITEM && hk->item_obj.obj
        && IS_WEAR_INV_LOC(item_inventory_location_get(hk->item_obj.obj))) {
        outline(r, GOLD);
        outline((SDL_FRect){r.x+1,r.y+1,r.w-2,r.h-2}, GOLD);
    }
    if (hk->count >= 0) draw_quickslot_count(hk->count, r);
}
// clang-format on

#include "modern_bottom_bar.inc"

static void draw_hud(void)
{
    bool controls_enabled=intgame_mode_get()!=INTGAME_MODE_DIALOG;
    draw_top_bar(controls_enabled);
    int64_t pc=combat_input_actor();
    if(!pc)pc=player_get_local_pc_obj();
    draw_bottom_bar(pc, controls_enabled, false, pc);
}

static bool visible(void)
{
    return enabled && in_game && !mainmenu_ui_is_active() && player_get_local_pc_obj()!=OBJ_HANDLE_NULL;
}

static bool native_menu(void)
{
    if (enabled && confirming_menu) return true;
    if (!enabled || menu_suspended || !mainmenu_ui_is_active()) return false;
    if (slide_ui_is_active()) return false;
    MainMenuWindowType type = mainmenu_ui_window_type_get();
    return type == MM_WINDOW_NEW_CHAR || type == MM_WINDOW_PREGEN_CHAR
        || type == MM_WINDOW_LOAD_GAME || type == MM_WINDOW_SAVE_GAME || type == MM_WINDOW_CHAREDIT
        || type == MM_WINDOW_MAINMENU || type == MM_WINDOW_SINGLE_PLAYER
        || type == MM_WINDOW_PICK_NEW_OR_PREGEN
        || type == MM_WINDOW_MAINMENU_IN_PLAY || type == MM_WINDOW_MAINMENU_IN_PLAY_LOCKED
        || type == MM_WINDOW_OPTIONS;
}

bool modern_ui_menu_suspend(bool suspend)
{
    bool previous=menu_suspended;
    if(suspend) modern_graphics_cancel();
    menu_suspended=suspend;
    return previous;
}

static void menu_button_sound(int action,TigButtonState state)
{
    if(!native_menu() || confirming_menu)return;
    MainMenuWindowInfo* info=sub_5496C0(mainmenu_ui_window_type_get());
    int index=action-500;
    if(index<0 || index>=info->num_buttons)return;
    bool hidden=true;
    tig_button_is_hidden(info->buttons[index].button_handle,&hidden);
    TigButtonData data;
    if(hidden || tig_button_data(info->buttons[index].button_handle,&data)!=TIG_OK)return;
    int sound=-1;
    switch(state) {
    case TIG_BUTTON_STATE_PRESSED:sound=data.mouse_down_snd_id;break;
    case TIG_BUTTON_STATE_RELEASED:sound=data.mouse_up_snd_id;break;
    case TIG_BUTTON_STATE_MOUSE_INSIDE:sound=data.mouse_enter_snd_id;break;
    case TIG_BUTTON_STATE_MOUSE_OUTSIDE:sound=data.mouse_exit_snd_id;break;
    }
    if(sound>=0) {
        tig_sound_quick_play(sound);
        if(state==TIG_BUTTON_STATE_MOUSE_INSIDE)
            modern_pad_menu_pulse(&gamepad);
    }
}

static void menu_hover_sound(int action)
{
    if(action==menu_hovered_action)return;
    menu_button_sound(menu_hovered_action,TIG_BUTTON_STATE_MOUSE_OUTSIDE);
    menu_hovered_action=action;
    menu_button_sound(action,TIG_BUTTON_STATE_MOUSE_INSIDE);
}

static void menu_button(SDL_FRect rect, int action, const char* label, bool available)
{
    button(rect, action, "", -1, false, available);
    if(ornate_menu_style()) {
        main_menu_label(rect,label,menu_control_color(rect,false,available),available && pressed_action==action,false);
        return;
    }
    if (control_symbol(rect, label, available, !pad_focus_shown() && inside(rect, mouse_x, mouse_y))) return;
    button_label(MENU_BUTTON_FONT,label,(SDL_FRect){rect.x+10,rect.y+3,rect.w-20,rect.h-6},true,
        menu_control_color(rect,false,available));
}

static void draw_menu_background(void)
{
    fill((SDL_FRect){0,0,canvas_w,canvas_h}, (SDL_Color){0,0,0,255});
    if (menu_background) {
        float scale=fminf(canvas_w/menu_background_width,canvas_h/menu_background_height);
        SDL_FRect rect={(canvas_w-menu_background_width*scale)/2,
            (canvas_h-menu_background_height*scale)/2,
            menu_background_width*scale,menu_background_height*scale};
        SDL_RenderTexture(renderer,menu_background,NULL,&rect);
    }
}

/* Localized engine strings are converted only at the presentation boundary. */
static const char* game_text(const char* source)
{
    static char buffers[16][GAME_TEXT_PRESENTATION_CAPACITY];
    static unsigned next;
    char* result=buffers[next++%16];
    result[0]=0;from_game(source,result,8192);
    return result;
}

/* A name or description typed by the player, ready to draw. */
static const char* player_name_text(const char* source)
{
    char readable[PLAYER_NAME_TEXT_CAPACITY];
    return game_text(modern_ui_player_text(source, PLAYER_NAME_LIMIT, readable, sizeof(readable)));
}

/* A save header field that fills its array may have been cut inside a UTF-8
 * character. Leave that part out of the picture; the field keeps its bytes.
 * Text from an older encoding is recognized first, from the whole field. */
static const char* save_header_text(const char* field, size_t size)
{
    char readable[PLAYER_NAME_TEXT_CAPACITY], shown[256];
    size_t length = strlen(field);
    const char* text = modern_ui_player_text(field, PLAYER_NAME_LIMIT, readable, sizeof(readable));
    if (text != field) return game_text(text);
    if (floating_text_encoding() != GAME_TEXT_UTF8 || length != size - 1 || size > sizeof(shown)) return game_text(field);
    for (size_t back = 1; back <= 3 && back <= length; back++) {
        if (((unsigned char)field[length - back] & 0xC0) == 0x80) continue;
        if (classic_utf8_tail(field + length - back)) length -= back;
        break;
    }
    memcpy(shown, field, length);
    shown[length] = '\0';
    return game_text(shown);
}

/* Keep the original text alive for the body. The ordinary MES reader already
 * caps the whole record at MAX_STRING, not the Classic name buffer size. */
static const char* modern_background_name(const char* record)
{
    if (!record) return "";
    const char* separator = strchr(record, '\n');
    size_t length = separator ? (size_t)(separator - record) : strlen(record);
    if (separator && length && record[length - 1] == '\r') length--;
    char name[MAX_STRING];
    length = SDL_min(length, sizeof(name) - 1);
    memcpy(name, record, length);
    name[length] = 0;
    return game_text(name);
}

static const char* modern_background_description(const ModernCharacter* character,
    bool name_shortened, char* full_text, size_t capacity)
{
    const char* body = game_text(character->description);
    if (!name_shortened || character->description_kind != 2) return body;

    // The full label is also available without hovering with a pointer.
    const char* name = modern_background_name(character->background_text);
    if (character->description == character->background_text || !*body) return name;
    snprintf(full_text, capacity, "%s\n%s", name, body);
    return full_text;
}

#include "modern_aid.inc"

static const char* menu_text(int number)
{
    MesFileEntry entry={0};entry.num=number;
    mes_get_msg(mainmenu_ui_mes_file(),&entry);
    return game_text(entry.str);
}

static SDL_FRect main_menu_bounds(void)
{
    float scale=fminf(canvas_w/1672.0f,canvas_h/941.0f);
    return (SDL_FRect){(canvas_w-1672*scale)/2,(canvas_h-941*scale)/2,1672*scale,941*scale};
}

static SDL_FRect main_menu_plaque(SDL_FRect bounds,int index)
{
    static const float rows[]={333,432,530,628};
    float scale=bounds.w/1672;
    return (SDL_FRect){bounds.x+662*scale,bounds.y+rows[index]*scale,348*scale,83*scale};
}

static void main_menu_label(SDL_FRect rect,const char* label,SDL_Color color,bool pressed,bool title)
{
    NativeFont* font=&fonts[4];
    float top=font->size,bottom=0,width=text_measure(4,label);
    if(!font->texture || width<=0)return;
    for(const char* p=label;*p;) {
        int c=codepoint(&p);stbtt_packedchar* g=&font->glyphs[glyph_index(c)];
        if(g->y1>g->y0){top=fminf(top,font->size+g->yoff/font->density);bottom=fmaxf(bottom,font->size+g->yoff2/font->density);}
    }
    if(bottom<=top)return;
    float requested=title?1:button_scale/100.0f;
    float scale=fminf(requested*42/font->size,
        fminf((rect.w-rect.h*.65f)/width,rect.h*.46f*requested/(bottom-top)));
    float x=rect.x+(rect.w-width*scale)/2;
    float y=rect.y+(rect.h-(bottom-top)*scale)/2-top*scale+(pressed?1:0);
    for(int pass=0;pass<2;pass++) {
        SDL_SetTextureColorMod(font->texture,pass?color.r:12,pass?color.g:7,pass?color.b:3);
        SDL_SetTextureAlphaMod(font->texture,pass?color.a:220);
        float pen=x;
        for(const char* p=label;*p;) {
            int c=codepoint(&p);stbtt_packedchar* g=&font->glyphs[glyph_index(c)];
            SDL_FRect src={g->x0,g->y0,g->x1-g->x0,g->y1-g->y0};
            SDL_FRect dst={pen+g->xoff/font->density*scale,
                y+(font->size+g->yoff/font->density)*scale+(pass?0:1.5f),
                (g->xoff2-g->xoff)/font->density*scale,(g->yoff2-g->yoff)/font->density*scale};
            SDL_RenderTexture(renderer,font->texture,&src,&dst);
            pen+=g->xadvance/font->density*scale;
        }
    }
}

#include "modern_credits.inc"

static bool draw_main_menu(void)
{
    MainMenuWindowInfo* info=sub_5496C0(MM_WINDOW_MAINMENU);
    if(!main_menu_texture || !fonts[4].texture || info->num_buttons!=4)return false;
    SDL_FRect bounds=main_menu_bounds();
    fill((SDL_FRect){0,0,canvas_w,canvas_h},(SDL_Color){0,0,0,255});
    SDL_RenderTexture(renderer,main_menu_texture,NULL,&bounds);
    for(int i=0;i<4;i++) {
        bool hidden=true;
        tig_button_is_hidden(info->buttons[i].button_handle,&hidden);
        SDL_FRect rect=main_menu_plaque(bounds,i);
        bool hover=!hidden && inside(rect,mouse_x,mouse_y);
        bool pressed=hover && pressed_action==500+i;
        Uint8 shade=hidden?115:pressed?185:255;
        SDL_SetTextureColorMod(main_menu_texture,shade,shade,shade);
        menu_plaque_texture(rect, true);
        SDL_SetTextureColorMod(main_menu_texture,255,255,255);
        if (hover && !pad_focus_shown()) redden_wood(rect, 5);
        SDL_Color color = hidden ? MUTED : hover ? (pad_focus_shown() ? FOCUS_IVORY : UI_RED)
                                                 : (SDL_Color) { 244, 225, 184, 255 };
        main_menu_label(rect,menu_text(info->num+i),color,pressed,false);
        if (button_count < MAX_BUTTONS) buttons[button_count++] = (Button) { rect, 500 + i, !hidden, BRASS_MAIN_MENU };
    }
    return true;
}

static bool tutorial_available;

static bool draw_navigation_menu(MainMenuWindowType type)
{
    if(!ornate_menu_style())return false;
    bool pause = type == MM_WINDOW_MAINMENU_IN_PLAY || type == MM_WINDOW_MAINMENU_IN_PLAY_LOCKED;
    MainMenuWindowInfo* info=sub_5496C0(type);
    SDL_FRect bounds=main_menu_bounds();float scale=bounds.w/1672;
    fill((SDL_FRect){0,0,canvas_w,canvas_h},(SDL_Color){0,0,0,255});
    SDL_RenderTexture(renderer,single_player_texture,NULL,&bounds);
    SDL_FRect title={bounds.x+640*scale,bounds.y+162*scale,392*scale,83*scale};
    main_menu_label(title,menu_text(pause?4000:type==MM_WINDOW_SINGLE_PLAYER?10:50),GOLD,false,true);
    bool replay=tutorial_available && type==MM_WINDOW_SINGLE_PLAYER;
    float first=296+(5-info->num_buttons-(int)replay)*42;
    if(replay) {
        SDL_FRect rect={bounds.x+645*scale,bounds.y+first*scale,382*scale,72*scale};
        menu_button(rect,680,tr("Tutoriel","Tutorial"),true);
        first+=84;
    }
    for(int i=0;i<info->num_buttons;i++) {
        int index=pause?(i==0?info->num_buttons-1:i-1):i;
        bool hidden=true;tig_button_is_hidden(info->buttons[index].button_handle,&hidden);
        SDL_FRect rect={bounds.x+645*scale,bounds.y+(first+i*84)*scale,382*scale,72*scale};
        int label = pause && i == 0 ? 34 : info->num + index;
        bool saving=info->buttons[index].field_10==MM_WINDOW_SAVE_GAME;
        menu_button(rect,500+index,menu_text(label),!hidden && !(saving && modern_tutorial_active()));
    }
    return true;
}

static const char* character_text(int number)
{
    const char* result=game_text(modern_charedit_text(number));
    char* newline=strpbrk((char*)result,"\r\n");
    if(newline) *newline=0;
    return result;
}

static bool name_focused, name_replace, derived_stats;
static int description_tab=2, description_scroll, description_max;
static int save_page, sheet_category, sheet_page, sheet_selected;
static SDL_Texture *portrait_texture, *save_texture;
static int portrait_number=-1, thumbnail_index=-2;
static float portrait_width, portrait_height, thumbnail_width, thumbnail_height;

static SDL_Texture* texture_from_buffer(TigVideoBuffer* buffer, float* width, float* height)
{
    if(!buffer || tig_video_buffer_lock(buffer)!=TIG_OK) return NULL;
    TigVideoBufferData data;
    SDL_Texture* texture=NULL;
    if(tig_video_buffer_data(buffer,&data)==TIG_OK && data.width>0 && data.height>0) {
        Uint32* pixels=malloc((size_t)data.width*data.height*sizeof(*pixels));
        if(pixels) {
            for(int y=0;y<data.height;y++) for(int x=0;x<data.width;x++)
                pixels[y*data.width+x]=((Uint32*)((unsigned char*)data.pixels+y*data.pitch))[x]|0xFF000000;
            texture=rgba_texture(data.width,data.height,pixels);
            *width=data.width;*height=data.height;free(pixels);
        }
    }
    tig_video_buffer_unlock(buffer);
    return texture;
}

static void fitted_texture(SDL_Texture* texture,float width,float height,SDL_FRect rect)
{
    if(!texture || width<=0 || height<=0) return;
    float scale=fminf(rect.w/width,rect.h/height);
    rect.x+=(rect.w-width*scale)/2;rect.y+=(rect.h-height*scale)/2;
    rect.w=width*scale;rect.h=height*scale;
    SDL_RenderTexture(renderer,texture,NULL,&rect);
}

/* Optional PNG sidecars preserve the catalogue ID and classic BMPs. */
typedef struct HdPortrait {
    int number;
    Uint64 age;
    SDL_Texture* texture;
    int width;
    int height;
} HdPortrait;

static HdPortrait hd_portraits[8];
static Uint64 hd_portrait_clock;

static HdPortrait* hd_portrait(int number)
{
    HdPortrait* oldest = &hd_portraits[0];
    for (size_t i = 0; i < SDL_arraysize(hd_portraits); i++) {
        HdPortrait* entry = &hd_portraits[i];
        if (entry->age && entry->number == number) {
            entry->age = ++hd_portrait_clock;
            return entry;
        }
        if (entry->age < oldest->age) oldest = entry;
    }

    SDL_DestroyTexture(oldest->texture);
    *oldest = (HdPortrait){.number = number, .age = ++hd_portrait_clock};

    char bitmap[260];
    portrait_path(number, bitmap, sizeof(bitmap), 64);
    const char* name = SDL_strrchr(bitmap, '\\');
    char path[300];
    if (!name || !modern_media_path(MODERN_MEDIA_PORTRAIT, name + 1, 0, path, sizeof(path)))
        return oldest;

    int width, height;
    unsigned char* pixels = portrait_image_load_bounded(path, &width, &height, 2048);
    if (!pixels) return oldest;
    SDL_Surface* surface = SDL_CreateSurfaceFrom(width, height,
        SDL_PIXELFORMAT_RGBA32, pixels, width * 4);
    if (surface) {
        oldest->texture = SDL_CreateTextureFromSurface(renderer, surface);
        SDL_DestroySurface(surface);
    }
    if (oldest->texture) {
        oldest->width = width;
        oldest->height = height;
        SDL_SetTextureScaleMode(oldest->texture, SDL_SCALEMODE_LINEAR);
        if (SDL_getenv("ARCANUM_HD_PORTRAIT_TRACE")) {
            tig_debug_printf("HD portrait: id=%d size=%dx%d file=%s\n", number, width, height, path);
        }
    }
    stbi_image_free(pixels);
    return oldest;
}

static void refresh_media_art(void)
{
    int keep = 0;
    for (int i = 0; i < art_count; i++) {
        tig_art_id_t id = arts[i].id;
        if (art_can_use_inventory_png(id)) {
            SDL_DestroyTexture(arts[i].texture);
        } else {
            arts[keep++] = arts[i];
        }
    }
    art_count = keep;
    art_png_bytes = 0;
}

static void refresh_media_portraits(void)
{
    for (size_t i = 0; i < SDL_arraysize(hd_portraits); i++) {
        SDL_DestroyTexture(hd_portraits[i].texture);
        hd_portraits[i] = (HdPortrait) { 0 };
    }
    hd_portrait_clock = 0;
}

static bool draw_portrait(int number, SDL_FRect rect)
{
    HdPortrait* hd = modern_media_portraits_enabled() ? hd_portrait(number) : NULL;
    if ((!hd || !hd->texture) && number != portrait_number) {
        SDL_DestroyTexture(portrait_texture);portrait_texture=NULL;portrait_number=number;
        char path[260];portrait_path(number,path,sizeof(path),128);
        TigVideoBuffer* buffer=NULL;
        int result=*path ? tig_video_buffer_load_from_bmp(path,&buffer,1) : -1;
        if(result!=TIG_OK) {
            portrait_path(number,path,sizeof(path),64);
            result=*path ? tig_video_buffer_load_from_bmp(path,&buffer,1) : -1;
        }
        if(result==TIG_OK) {
            portrait_texture=texture_from_buffer(buffer,&portrait_width,&portrait_height);
            tig_video_buffer_destroy(buffer);
        }
    }
    fill(rect,(SDL_Color){17,12,9,255});outline(rect,GOLD);
    rect.x+=5;rect.y+=5;rect.w-=10;rect.h-=10;
    if (hd && hd->texture)
        fitted_texture(hd->texture, hd->width, hd->height, rect);
    else fitted_texture(portrait_texture, portrait_width, portrait_height, rect);
    return (hd && hd->texture) || portrait_texture;
}

/* Wrap at Unicode character boundaries, preserving text and explicit newlines.
 * Return the full line count so long translations remain reachable by scrolling. */
static int text_paragraph(int font,float line_height,const char* text,SDL_FRect rect,int offset,SDL_Color color,bool align_center)
{
    int row=0, visible_rows=rect.h>0?SDL_max(1,(int)(rect.h/line_height)):0;
    while(*text) {
        while(*text==' ' || *text=='\t' || *text=='\r') text++;
        if(!*text) break;
        const char *start=text,*scan=text,*space=NULL;
        float width=0;char line[1024];
        // A CRLF is one line ending, not a glyph to measure or draw.
        while (*scan && *scan != '\n' && !(*scan == '\r' && scan[1] == '\n')) {
            const char* before=scan;int c=codepoint(&scan);
            float next=fonts[font].glyphs[glyph_index(c)].xadvance/fonts[font].density;
            if((width+next>rect.w || scan-start>1000) && before>start) {scan=space && space>start ? space : before;break;}
            if(*before==' ') space=before;
            width+=next;
        }
        size_t length=(size_t)(scan-start);
        memcpy(line,start,length);line[length]=0;
        if(row>=offset && row<offset+visible_rows) {
            float x=align_center?rect.x+(rect.w-text_measure(font,line))/2:rect.x;
            text_draw(font,line,x,rect.y+(row-offset)*line_height,color);
        }
        row++;text=scan;
        if (*text == '\r' && text[1] == '\n')
            text += 2;
        else if (*text == '\n')
            text++;
    }
    return row;
}

static int menu_paragraph_aligned(const char* text,SDL_FRect rect,int offset,SDL_Color color,bool align_center)
{return text_paragraph(1,text_line_height(),text,rect,offset,color,align_center);}

static int menu_paragraph(const char* text,SDL_FRect rect,int offset,SDL_Color color)
{return menu_paragraph_aligned(text,rect,offset,color,false);}

static void description_panel(const char* text,SDL_FRect rect)
{
    fill(rect,(SDL_Color){20,14,10,210});outline(rect,(SDL_Color){116,85,43,255});
    SDL_FRect content={rect.x+20,rect.y+16,rect.w-82,rect.h-28};
    int rows=menu_paragraph(text,content,description_scroll,GOLD);
    description_max=rows-(int)(content.h/text_line_height());if(description_max<0)description_max=0;
    if(description_scroll>description_max)description_scroll=description_max;
    menu_button((SDL_FRect){rect.x+rect.w-49,rect.y+12,36,46},540,"^",description_scroll>0);
    menu_button((SDL_FRect){rect.x+rect.w-49,rect.y+rect.h-58,36,46},541,"v",description_scroll<description_max);
}

static bool text_in_button(SDL_FRect rect, int action, const char* label, bool selected, bool available)
{
    button(rect,action,"",-1,selected,available);
    return button_label(MENU_BUTTON_FONT, label, (SDL_FRect) { rect.x + 12, rect.y + 3, rect.w - 24, rect.h - 6 }, true,
        menu_control_color(rect,selected,available));
}

// Shared columns keep labels, values and their hit areas aligned on every tab.
static void option_button(SDL_FRect r,int action,const char* label,bool selected,bool available)
{
    button(r,action,"",-1,selected,available);
    button_label(MENU_BUTTON_FONT,label,(SDL_FRect){r.x+8,r.y+3,r.w-16,r.h-6},true,
        menu_control_color(r,selected,available));
}

/* The open page's tab is a brighter plaque; only the controller's focus has light around it. */
static void option_tab(SDL_FRect r, int action, const char* label, bool open, bool available)
{
    if (!open || !main_menu_texture) {
        option_button(r, action, label, open, available);
        return;
    }
    button(r, action, "", -1, false, available);
    brighten_plaque(r, BRASS_MENU);
    button_label(MENU_BUTTON_FONT, label, (SDL_FRect) { r.x + 8, r.y + 3, r.w - 16, r.h - 6 }, true, TAB_GOLD);
}

static float option_label_width(float w)
{
    if (options_tab == 3 && !key_gamepad) return fminf(w * .55f, fmaxf(300, 15 * text_size()));
    return fminf(300,w*.45f);
}

// clang-format off
static void option_row(float x,float y,float w,const char* label,bool enabled)
{
    float height=options_tab==0?32:options_tab==3?40:42;
    button_label(1,label,(SDL_FRect){x,y,option_label_width(w)-12,height},false,enabled?GOLD:MUTED);
    rule(x,y+(options_tab==0?32:options_tab==3?40:44),w,(SDL_Color){104,78,48,110});
}
// clang-format on

/* The two arrows and the value of a choice, without its label. */
static void option_stepper(float x, float y, float w, const char* value,
    int left, int right, bool less, bool more, bool enabled)
{
    float label_width=option_label_width(w);
    float cx=x+label_width,cw=fminf(355,w-label_width);
    float height = options_tab == 0 ? 32 : 42;
    float size = options_tab == 0 ? 30 : 36;
    button((SDL_FRect){cx,y+(height-size)/2,36,size},left,"<",-1,false,less);
    button_label(1,value,(SDL_FRect){cx+40,y,cw-80,height},true,enabled?(SDL_Color){240,224,191,255}:MUTED);
    button((SDL_FRect){cx+cw-36,y+(height-size)/2,36,size},right,">",-1,false,more);
}

static void option_choice(float x, float y, float w, const char* label, const char* value,
    int left, int right, bool less, bool more, bool enabled)
{
    option_row(x, y, w, label, enabled);
    option_stepper(x, y, w, value, left, right, less, more, enabled);
}

/* A numeric choice: the value above its bar, centred together between the arrows. */
static void option_level(float x, float y, float w, const char* label, const char* value, const ModernOption* option,
    int left, int right)
{
    bool enabled = option->enabled;
    float height = options_tab == 0 ? 32 : 42, start = x + option_label_width(w), width = fminf(355, w - option_label_width(w));
    SDL_FRect bar = { start + 50, y + height - 10, width - 100, 3 };
    option_choice(x, y, w, label, "", left, right, enabled && option->value > 0, enabled && option->value < option->maximum, enabled);
    button_label(1, value, (SDL_FRect) { start + 40, y + 1, width - 80, height - 12 }, true,
        enabled ? (SDL_Color) { 240, 224, 191, 255 } : MUTED);
    fill(bar, (SDL_Color) { 76, 57, 37, 255 });
    bar.w *= (float)option->value / option->maximum;
    fill(bar, GOLD);
}

static void option_section(float x,float y,float w,const char* title)
{
    button_label(2,title,(SDL_FRect){x,y-4,w,33},false,GOLD);
    rule(x,y+31,w,(SDL_Color){151,114,65,210});
}

#ifdef ARC_HD_SLICE
static bool read_hd_ini_line(FILE* file, char* line, size_t capacity)
{
    size_t length = 0;
    bool valid = true;
    int byte;
    while ((byte = fgetc(file)) != EOF && byte != '\n') {
        if (byte == '\0' || length == capacity - 1) {
            /* Consume the rest; neither a NUL nor an overflow starts a new line. */
            valid = false;
        } else if (valid) {
            line[length++] = (char)byte;
        }
    }
    if (byte == EOF && (ferror(file) || (valid && length == 0))) {
        return false;
    }
    if (valid && byte == '\n' && length != 0 && line[length - 1] == '\r') {
        --length;
    }
    line[valid ? length : 0] = '\0';
    return true;
}
#endif

#include "modern_keys.inc"
#ifdef ARC_HD_SLICE
#ifndef ARC_GRAPHICS_MODE_DEFAULT_HD
#define ARC_GRAPHICS_MODE_DEFAULT_HD 0
#endif
static bool graphics_mode_explicit;
static bool graphics_hd_preference;
static bool graphics_key;
bool modern_graphics_recovery_safe(void)
{
    return window && !SDL_TextInputActive(window)
        && !modern_graphics.deadline && !slide_ui_is_active() && !tig_movie_is_playing();
}
bool modern_graphics_safe(void)
{
    return modern_graphics_recovery_safe() && !tactical_active();
}
static void apply_world_graphics(void)
{
    tig_video_hd_request(modern_visual_improvements_enabled() && graphics_hd_preference);
}

static void choose_graphics(bool hd)
{
    if (!modern_graphics_safe() || !modern_visual_improvements_enabled()) {
        return;
    }
    if (!graphics_mode_explicit || graphics_hd_preference != hd) {
        graphics_hd_preference = hd;
        graphics_mode_explicit = true;
        apply_world_graphics();
        save_settings();
    }
}

static void toggle_graphics(void)
{
    if (!modern_visual_improvements_enabled()) {
        char notice[256];
        to_game(tr("Activez les graphismes améliorés dans les options pour passer en HD.",
                    "Turn on Improved graphics in Options to switch world textures."),
            notice, sizeof(notice));
        intgame_message_window_display_str(-1, notice);
        return;
    }
    choose_graphics(!graphics_hd_preference);
}

static const char* world_texture_label(bool hd, bool improved)
{
    if (hd != graphics_hd_preference) {
        return hd ? tr("HD", "HD") : tr("Original", "Original");
    }
    if (!improved) {
        return hd ? tr("HD (mémorisé)", "HD (saved)") : tr("Original (mémorisé)", "Original (saved)");
    }
    return hd ? tr("HD (choisi)", "HD (selected)") : tr("Original (choisi)", "Original (selected)");
}

static const char* graphics_status(void)
{
    if (!modern_visual_improvements_enabled()) {
        if (tig_video_hd_pending() && tig_video_publication().hd) {
            return tr("Application des textures originales…", "Applying original textures…");
        }
        return tr("Textures originales utilisées : graphismes améliorés désactivés.",
            "Using original textures while Improved graphics is off.");
    }
    if (tig_video_hd_pending()) {
        return graphics_hd_preference ? tr("Application des textures HD…", "Applying HD textures…")
                                      : tr("Application des textures originales…", "Applying original textures…");
    }
    HdPublication actual = tig_video_publication();
    if (!graphics_hd_preference || actual.hd) return "";
    switch (actual.reason) {
    case HD_PACK:
        return tr("Installez un pack de textures compatible pour utiliser le mode HD.", "Install a compatible texture pack to use HD.");
    case HD_OUTPUT:
        return tr("Cet affichage ne prend pas en charge les textures HD.", "This display mode does not support HD textures.");
    case HD_REJECTED:
        return tr("Les textures originales sont utilisées : cette scène ne prend pas en charge le mode HD.", "Using original textures: this scene does not support HD.");
    case HD_MEMORY:
        return tr("Les textures originales sont utilisées : mémoire insuffisante pour le mode HD.", "Using original textures: not enough memory for HD.");
    case HD_INCOMPLETE:
        return tr("Les textures originales sont utilisées pendant la préparation de la scène HD.", "Using original textures while the HD scene is prepared.");
    case HD_TEXTURE:
        return tr("Les textures originales sont utilisées : textures HD indisponibles.", "Using original textures: HD textures are unavailable.");
    case HD_RESET:
    case HD_HELD:
        return tr("Le rendu HD reprendra après la réinitialisation de l’affichage.", "HD rendering will resume after the display resets.");
    default:
        return tr("Les textures HD ne sont pas encore disponibles.", "HD textures are not available yet.");
    }
}

#endif

#include "modern_background.inc"
#include "modern_portrait_import.inc"

static void draw_character_menu(void)
{
    portrait_editor_poll();
    ModernCharacter c;if(!modern_mainmenu_character(&c,description_tab))return;
    if(portrait_editor.active) {
        if(c.editable && c.object==portrait_editor.object){draw_portrait_editor();return;}
        portrait_editor_close();
    }
    float w=fminf(1360,canvas_w-40),h=800,x=(canvas_w-w)/2,y=(canvas_h-h)/2;
    frame((SDL_FRect){x,y,w,h});
    centered(3,menu_text(c.editable?421:420),canvas_w/2,y+22,GOLD);
    rule(x+30,y+75,w-60,MUTED);
    float left=x+30,lw=360,right=left+lw+35,rw=w-lw-95;
    if(background_editor && c.editable) {
        draw_portrait(c.portrait,(SDL_FRect){left+98,y+97,164,164});
        text_draw(2,game_text(c.name),left,y+303,GOLD);
        text_draw(0,tr("Nom de l’antécédent","Background name"),left,y+360,MUTED);
        text_in_button((SDL_FRect){left,y+389,lw,58},589,background_title,background_text_field==1,true);
        text_draw(0,tr("Histoire personnelle","Personal history"),left,y+469,MUTED);
        draw_background_history(left,y+500,lw);
        draw_background_editor(&c,right,y+92,rw);
        return;
    }
    draw_portrait(c.portrait,(SDL_FRect){left+98,y+97,164,164});
    menu_button((SDL_FRect){left,y+153,66,52},502,"<",true);
    menu_button((SDL_FRect){left+lw-66,y+153,66,52},503,">",true);
    if(!c.editable) {
        char count[32];snprintf(count,sizeof(count),"%d / %d",c.index,c.count);
        centered(0,count,left+lw/2,y+269,MUTED);
    }
    const char* current_name = game_text(c.name);
    bool valid = !c.editable || (*c.name && strcmp(current_name, menu_text(500)) != 0);
    char name[160];
    SDL_strlcpy(name, name_focused && !valid ? "" : current_name, sizeof(name));
    if (name_focused && (name_replace || !*name || (SDL_GetTicks() / 500) % 2 == 0))
        SDL_strlcat(name, *name ? " |" : "|", sizeof(name));
    text_in_button((SDL_FRect){left,y+303,lw,58},522,name,name_focused,c.editable);
    if(c.editable) menu_button((SDL_FRect){left,y+267,lw,30},512,tr("Importer un portrait…","Import portrait…"),true);
    text_draw(0,character_text(5),left,y+386,MUTED);
    text_in_button((SDL_FRect){left+48,y+412,lw-96,52},530,game_text(c.gender),description_tab==0,true);
    if(c.editable) {
        menu_button((SDL_FRect){left,y+412,42,52},520,"<",c.gender_editable);
        menu_button((SDL_FRect){left+lw-42,y+412,42,52},521,">",c.gender_editable);
    }
    text_draw(0,menu_text(745),left,y+478,MUTED);
    text_in_button((SDL_FRect){left+48,y+504,lw-96,52},531,game_text(c.race),description_tab==1,true);
    if(c.editable) {
        menu_button((SDL_FRect){left,y+504,42,52},504,"<",true);
        menu_button((SDL_FRect){left+lw-42,y+504,42,52},505,">",true);
    }
    text_draw(0,menu_text(800),left,y+570,MUTED);
    char personal_title[96],personal_story[1024];
    bool personal=background_profile_read(c.object,personal_title,sizeof(personal_title),personal_story,sizeof(personal_story));
    bool background_shortened = text_in_button((SDL_FRect) { left + 48, y + 596, lw - 96, 72 }, 532,
        personal ? personal_title : modern_background_name(c.background_text), description_tab == 2, true);
    if(c.editable) {
        menu_button((SDL_FRect){left,y+606,42,52},506,"<",true);
        menu_button((SDL_FRect){left+lw-42,y+606,42,52},507,">",true);
    }
    if(c.editable) menu_button((SDL_FRect){left,y+675,lw,32},588,tr("Personnaliser…","Customize…"),true);
    text_in_button((SDL_FRect){right,y+92,rw/2-8,44},533,menu_text(739),!derived_stats,true);
    text_in_button((SDL_FRect){right+rw/2,y+92,rw/2,44},534,character_text(7),derived_stats,true);
    const int stats[]={STAT_STRENGTH,STAT_CONSTITUTION,STAT_DEXTERITY,STAT_BEAUTY,
        STAT_INTELLIGENCE,STAT_WILLPOWER,STAT_PERCEPTION,STAT_CHARISMA};
    for(int i=0;i<8;i++) {
        float sx=right+(i/4)*rw/2,sy=y+145+(i%4)*39;
        int stat=derived_stats?STAT_CARRY_WEIGHT+i:stats[i];
        char value[32];snprintf(value,sizeof(value),"%d",stat_level_get(c.object,stat));
        text_draw(derived_stats?0:1,game_text(stat_name(stat)),sx,sy,GOLD);
        text_draw(2,value,sx+rw/2-55,sy,GOLD);
    }
    const char* heading=personal && description_tab==2?menu_text(800):c.description_kind==0?character_text(5):c.description_kind==1?menu_text(745):menu_text(800);
    text_draw(2,heading,right,y+325,GOLD);
    char full_description[GAME_TEXT_PRESENTATION_CAPACITY];
    const char* detail;
    if (personal && description_tab == 2) {
        snprintf(full_description, sizeof(full_description), "%s\n%s", personal_title, personal_story);
        detail = full_description;
    } else {
        detail = modern_background_description(&c, background_shortened, full_description, sizeof(full_description));
    }
    description_panel(detail, (SDL_FRect) { right, y + 368, rw, 300 });
    if(background_pending_profile.active && background_pending_profile.object==c.object)
        text_draw(0,tr("Texte non enregistré : vérifiez le dossier modern-ui et réessayez.",
            "Text not saved: check the modern-ui folder and try again."),right,y+683,GOLD);
    else if(background_loadout.failed && background_loadout.object==c.object)
        text_draw(0,tr("Équipement impossible à ajouter : réduisez les quantités et réessayez.",
            "Could not add equipment: reduce quantities and try again."),right,y+683,GOLD);
    menu_button((SDL_FRect){left,y+716,280,54},501,menu_text(7002),true);
    menu_button((SDL_FRect){x+w-310,y+716,280,54},500,menu_text(7003),valid);
}

static void draw_load_menu(void)
{
    bool saving=mainmenu_ui_window_type_get()==MM_WINDOW_SAVE_GAME;
    MainMenuWindowInfo* info=sub_5496C0(saving?MM_WINDOW_SAVE_GAME:MM_WINDOW_LOAD_GAME);
    float w=fminf(1360,canvas_w-40),h=800,x=(canvas_w-w)/2,y=(canvas_h-h)/2;
    frame((SDL_FRect){x,y,w,h});
    centered(3,menu_text(saving?7021:7020),canvas_w/2,y+22,GOLD);
    rule(x+30,y+75,w-60,MUTED);
    float left=x+30,lw=w*.39f,right=left+lw+30,rw=w-lw-90;
    int pages=(info->cnt+7)/8;if(pages<1)pages=1;
    if(save_page>=pages)save_page=pages-1;
    for(int row=0;row<8;row++) {
        int index=save_page*8+row;if(index>=info->cnt)break;
        text_in_button((SDL_FRect) { left, y + 104 + row * 62, lw, 54 }, 550 + row,
            saving && index == 0 ? game_text(modern_mainmenu_save_name(index)) : player_name_text(modern_mainmenu_save_name(index)), info->selected_index == index, true);
    }
    if(!info->cnt) centered(1,menu_text(5005),left+lw/2,y+290,MUTED);
    menu_button((SDL_FRect){left,y+632,65,48},560,"<",save_page>0);
    menu_button((SDL_FRect){left+lw-65,y+632,65,48},561,">",save_page+1<pages);
    char count[64];snprintf(count,sizeof(count),"%d / %d",save_page+1,pages);
    centered(0,count,left+lw/2,y+645,MUTED);
    const GameSaveInfo* save=modern_mainmenu_save_info();
    if(thumbnail_index!=info->selected_index) {
        SDL_DestroyTexture(save_texture);save_texture=NULL;thumbnail_index=info->selected_index;
        if(save)save_texture=texture_from_buffer(save->thumbnail_video_buffer,&thumbnail_width,&thumbnail_height);
    }
    SDL_FRect preview={right,y+104,rw,300};
    if(saving && info->selected_index==0) {
        int64_t pc=player_get_local_pc_obj();
        if(pc) {
            draw_portrait(portrait_get(pc),(SDL_FRect){right+rw/2-100,y+110,200,200});
            char name[2048];
            object_examine_display(pc, pc, name, sizeof(name));
            centered(2,game_text(name),right+rw/2,y+334,GOLD);
            char level[160];snprintf(level,sizeof(level),"%s : %d",game_text(stat_name(STAT_LEVEL)),stat_level_get(pc,STAT_LEVEL));
            centered(1,level,right+rw/2,y+374,MUTED);
        }
    } else {
        fill(preview,(SDL_Color){15,10,8,255});
        fitted_texture(save_texture,thumbnail_width,thumbnail_height,preview);outline(preview,MUTED);
    }
    if(save) {
        text_draw(2, save_header_text(save->pc_name, sizeof(save->pc_name)), right, y + 422, GOLD);
        char level[160],date[80],time[80];
        snprintf(level,sizeof(level),"%s : %d",game_text(stat_name(STAT_LEVEL)),save->pc_level);
        text_draw(1,level,right,y+462,GOLD);
        text_draw(1,game_text(modern_mainmenu_save_location()),right,y+498,GOLD);
        DateTime saved_time=save->datetime;
        datetime_format_date(&saved_time,date,sizeof(date));datetime_format_time(&saved_time,time,sizeof(time));
        char when[180];snprintf(when,sizeof(when),"%s  %s",date,time);
        text_draw(0,game_text(when),right,y+535,MUTED);
        menu_paragraph(save_header_text(save->description, sizeof(save->description)), (SDL_FRect) { right, y + 574, rw, 81 }, 0, GOLD);
        if(!saving && save->version!=25)text_draw(1,menu_text(5004),right,y+666,(SDL_Color){230,120,95,255});
    }
    if(saving && info->selected_index==0) {
        text_draw(1,menu_text(2210),right,y+434,GOLD);
        SDL_FRect field={right,y+480,rw,58};
        char name[160];SDL_strlcpy(name,game_text(modern_mainmenu_save_description()),sizeof(name));
        if(name_focused && (SDL_GetTicks()/500)%2==0)SDL_strlcat(name," |",sizeof(name));
        text_in_button(field,522,name,name_focused,true);
    }
    menu_button((SDL_FRect){left,y+716,230,54},501,menu_text(54),true);
    text_in_button((SDL_FRect){x+w/2-220,y+716,440,54},502,menu_text(7022),false,info->selected_index>=(saving?1:0));
    menu_button((SDL_FRect){x+w-260,y+716,230,54},500,menu_text(saving?7021:7020),saving?info->selected_index>=0:save && save->version==25);
}

static const int sheet_stats[]={-1,-1,STAT_STRENGTH,STAT_CONSTITUTION,STAT_DEXTERITY,STAT_BEAUTY,
    STAT_INTELLIGENCE,STAT_WILLPOWER,STAT_PERCEPTION,STAT_CHARISMA};
static const int sheet_skills[]={BASIC_SKILL_BOW,BASIC_SKILL_DODGE,BASIC_SKILL_MELEE,BASIC_SKILL_THROWING,
    BASIC_SKILL_BACKSTAB,BASIC_SKILL_PICK_POCKET,BASIC_SKILL_PROWLING,BASIC_SKILL_SPOT_TRAP,
    BASIC_SKILL_GAMBLING,BASIC_SKILL_HAGGLE,BASIC_SKILL_HEAL,BASIC_SKILL_PERSUATION,
    TECH_SKILL_REPAIR,TECH_SKILL_FIREARMS,TECH_SKILL_PICK_LOCKS,TECH_SKILL_DISARM_TRAPS};

static void sheet_item(int64_t obj,int category,int index,const char** name,const char** description,int* value)
{
    if(category==0) {
        *name=index<2?character_text(106+index):game_text(stat_name(sheet_stats[index]));
        *description=game_text(modern_charedit_text(index<2?106+index:107+index));
        *value=index==0?object_hp_max(obj):index==1?critter_fatigue_max(obj):stat_level_get(obj,sheet_stats[index]);
    } else if(category==1) {
        int skill=sheet_skills[index];
        *name=game_text(index<12?basic_skill_name(skill):tech_skill_name(skill));
        *description=game_text(index<12?basic_skill_description(skill):tech_skill_description(skill));
        *value=index<12?basic_skill_points_get(obj,skill):tech_skill_points_get(obj,skill);
    } else if(category==2) {
        *name=game_text(tech_discipline_name_get(index));*description=game_text(tech_discipline_description_get(index));
        *value=tech_degree_get(obj,index);
    } else {
        *name=game_text(spell_college_name(index));*description=game_text(spell_college_description(index));
        *value=spell_college_level_get(obj,index);
    }
}

#include "modern_sheet.inc"

// clang-format off
static void draw_choice(const char* question,const char* left,const char* right);
// clang-format on

bool modern_ui_confirm(const char* message)
{
    modern_graphics_cancel();
    from_game(message,confirmation_text,sizeof(confirmation_text));
    confirmation_choice=-1;confirming_menu=true;
    pending_action=-1;button_count=0;pressed_action=-1;click_captured=false;
    while (confirmation_choice<0) {
        tig_ping();
        pad_ui_tick();
        if (pending_action==450 || pending_action==451) {
            confirmation_choice=pending_action==450;
            pending_action=-1;
        }
        TigMessage msg;
        while (tig_message_dequeue(&msg)==TIG_OK) {
            if (msg.type==TIG_MESSAGE_QUIT) confirmation_choice=0;
            if (msg.type==TIG_MESSAGE_REDRAW) gamelib_redraw();
        }
        tig_window_display();
        SDL_Delay(1);
    }
    confirming_menu=false;button_count=0;
    return confirmation_choice==1;
}

#include "modern_startup.inc"
#include "modern_tutorial.inc"

#include "modern_expert_prompt.inc"

enum {
    VISUAL_MASTER_ACTION = 644,
    VISUAL_WORLD_HD_ACTION = 645,
    VISUAL_MAPS_ACTION = 646,
    VISUAL_WORLD_ORIGINAL_ACTION = 449,
    VISUAL_SLIDES_ACTION = 647,
    VISUAL_WORLD_MAP_ACTION = 648,
};

static int graphics_keyboard_focus = -1;
static int graphics_page;
static bool graphics_page_focus_pending;

enum { OPTIONS_BACK_WIDTH = 144,
    OPTIONS_GAME_HEADING = 132,
    OPTIONS_GAME_FIRST_ROW = 170,
    OPTIONS_GAME_ROW_STEP = 32,
    OPTIONS_COMPANIONS_GAP = 36,
    GRAPHICS_PREVIOUS_PAGE_ACTION = 419,
    GRAPHICS_NEXT_PAGE_ACTION = 420,
    EDGE_SCROLL_LESS_ACTION = 700,
    EDGE_SCROLL_MORE_ACTION = 701,
};

static void draw_autopick_help(const char* help, float x, float row, float width, float bottom)
{
    // Keep the explanation beside the control; the last row may wrap into
    // its right-hand space without covering the Back button on the left.
    const float inset = option_label_width(width) + 137;
    SDL_FRect area = { x + inset, row, width - inset, bottom - row - 8 };
    if (area.w <= 0 || area.h <= 0) return;
    const float line = text_size() + 3;
    int rows = text_paragraph(0, line, help, (SDL_FRect) { 0, 0, area.w, 0 }, 0, MUTED, false);
    if (rows * line <= area.h) {
        text_paragraph(0, line, help, area, 0, MUTED, false);
        return;
    }

    // Long translations start beside On, then use the remaining setting
    // space under its controls, always to the right of the fixed Back button.
    const char* scan = help;
    const char* space = NULL;
    float used = 0;
    while (*scan && scan - help < 1000) {
        const char* before = scan;
        int cp = codepoint(&scan);
        float advance = fonts[0].glyphs[glyph_index(cp)].xadvance / fonts[0].density;
        if (used + advance > area.w && before > help) {
            scan = space && space > help ? space : before;
            break;
        }
        if (*before == ' ') space = before;
        used += advance;
    }
    char first[1024];
    size_t size = (size_t)(scan - help);
    memcpy(first, help, size);
    first[size] = '\0';
    area.h = line;
    text_paragraph(0, line, first, area, 0, MUTED, false);
    const float next = row + fmaxf(32, line);
    const float continuation_x = x + OPTIONS_BACK_WIDTH + 12;
    SDL_FRect continuation = { continuation_x, next, x + width - continuation_x, bottom - next - 8 };
    if (continuation.w > 0 && continuation.h > 0)
        text_paragraph(0, line, scan, continuation, 0, MUTED, false);
}

// clang-format off
typedef struct GraphicsVisualText {
    SDL_FRect label, help;
    float height;
    bool wide_help, paragraph_help;
} GraphicsVisualText;

static float graphics_visual_text_height(int font, const char* text, float width)
{
    return button_text_layout(font, text, width, 100).height + 2;
}

/* Within one full-width setting row, use the smaller complete layout:
 * label and description beside each other where they fit, stacked otherwise.
 * Neither text scale nor the shared Options frame changes. */
static GraphicsVisualText graphics_visual_text(float width, float control_width, float control_height,
    const char* label, const char* help)
{
    const float text = width - control_width - 14;
    ButtonTextLayout label_layout = button_text_layout(1, label, text, 100);
    ButtonTextLayout help_layout = button_text_layout(0, help, text, 100);
    float label_h = label_layout.height + 2, help_h = help_layout.height + 2;
    GraphicsVisualText best = {
        { 0, 0, text, label_h },
        { 0, label_h, text, help_h },
        fmaxf(control_height, label_h + help_h), false, false,
    };
    bool complete = !label_layout.shortened && !help_layout.shortened;
    /* Test complete two-column layouts; in a tie retain the stacked style. */
    for (int fraction = 30; fraction <= 55; fraction += 5) {
        float label_w = text * fraction / 100;
        float help_w = text - label_w - 12;
        ButtonTextLayout a = button_text_layout(1, label, label_w, 100);
        ButtonTextLayout b = button_text_layout(0, help, help_w, 100);
        if (a.shortened || b.shortened) continue;
        float height = fmaxf(control_height, fmaxf(a.height, b.height) + 2);
        if (!complete || height < best.height) {
            best = (GraphicsVisualText) {
                { 0, (height - a.height - 2) / 2, label_w, a.height + 2 },
                { label_w + 12, (height - b.height - 2) / 2, help_w, b.height + 2 },
                height, false, false,
            };
            complete = true;
        }
    }
    if (!complete) {
        /* A long translation gets the full row width beneath label/control,
         * rather than an ellipsis. Use the reading paragraph for its wrap. */
        const float top = fmaxf(control_height, label_h);
        ButtonTextLayout wide = button_text_layout(0, help, width, 100);
        const float line = text_size() + 3;
        float para_h = wide.shortened
            ? line * text_paragraph(0, line, help, (SDL_FRect) { 0, 0, width, 0 }, 0, MUTED, false)
            : wide.height + 2;
        best = (GraphicsVisualText) {
            { 0, 0, text, label_h }, { 0, top, width, para_h },
            top + para_h, true, wide.shortened,
        };
    }
    return best;
}

static void draw_graphics_visual_text(float x, float y, GraphicsVisualText layout,
    const char* label, const char* help, bool available)
{
    layout.label.x += x;
    layout.label.y += y;
    layout.help.x += x;
    layout.help.y += y;
    button_label(1, label, layout.label, false, available ? GOLD : MUTED);
    if (layout.paragraph_help) text_paragraph(0, text_size() + 3, help, layout.help, 0, MUTED, false);
    else button_label(0, help, layout.help, false, MUTED);
}

typedef struct GraphicsRow {
    int action;
    const char *label, *help, *value;
    bool available;
} GraphicsRow;

/* The same thin line as under the rows of the other Options tabs. */
static const SDL_Color OPTION_ROW_RULE = { 104, 78, 48, 110 };

static float graphics_control_width(float width, const char* value)
{
    return fminf(width * .32f, fmaxf(110, button_text_bounds(MENU_BUTTON_FONT, value).w + 20));
}

static float graphics_control_height(const char* value, float control_width)
{
    return fmaxf(36, graphics_visual_text_height(MENU_BUTTON_FONT, value, control_width - 16) + 6);
}

/* Height of the explanation, by the reading paragraph when it needs more than two lines. */
static float graphics_help_height(const char* help, float width, bool* paragraph)
{
    ButtonTextLayout layout = button_text_layout(0, help, width, 100);
    *paragraph = layout.shortened;
    if (!layout.shortened) return layout.height + 2;
    const float line = text_size() + 3;
    return line * text_paragraph(0, line, help, (SDL_FRect) { 0, 0, width, 0 }, 0, MUTED, false);
}

static void draw_graphics_help(const char* help, SDL_FRect area, bool paragraph)
{
    if (paragraph) text_paragraph(0, text_size() + 3, help, area, 0, MUTED, false);
    else button_label(0, help, area, false, MUTED);
}

/* Rows of the other Options tabs: the name, the control in the shared column
 * and the explanation after it. Zero when the name does not fit its column. */
static float graphics_row_height(float width, const GraphicsRow* row)
{
    const float column = option_label_width(width);
    const float control = graphics_control_width(width, row->value);
    ButtonTextLayout label = button_text_layout(1, row->label, column - 12, 100);
    if (label.shortened) return 0;
    bool paragraph;
    float help = graphics_help_height(row->help, width - column - control - 17, &paragraph);
    return fmaxf(42, fmaxf(graphics_control_height(row->value, control) + 4, fmaxf(label.height + 2, help)));
}

/* Draw one setting and return the top of the next one. Without room for the
 * shared columns, use the smallest complete layout of this row alone. */
static float draw_visual_setting(float x, float y, float width, const GraphicsRow* row, bool columns)
{
    float control = graphics_control_width(width, row->value);
    if (columns) {
        const float column = option_label_width(width);
        const float height = graphics_row_height(width, row);
        const float control_height = graphics_control_height(row->value, control);
        button_label(1, row->label, (SDL_FRect) { x, y, column - 12, height }, false, row->available ? GOLD : MUTED);
        option_button((SDL_FRect) { x + column, y + (height - control_height) / 2, control, control_height },
            row->action, row->value, false, row->available);
        SDL_FRect area = { x + column + control + 17, y, width - column - control - 17, height };
        bool paragraph;
        const float help = graphics_help_height(row->help, area.w, &paragraph);
        if (paragraph) {
            area.y += (height - help) / 2;
            area.h = help;
        }
        draw_graphics_help(row->help, area, paragraph);
        rule(x, y + height + 2, width, OPTION_ROW_RULE);
        return y + height + 6;
    }
    float control_height = graphics_control_height(row->value, control) + 4;
    GraphicsVisualText layout = graphics_visual_text(width, control, control_height, row->label, row->help);
    draw_graphics_visual_text(x, y, layout, row->label, row->help, row->available);
    float control_y = layout.wide_help ? y : y + (layout.height - control_height) / 2;
    option_button((SDL_FRect) { x + width - control, control_y, control, control_height },
        row->action, row->value, false, row->available);
    return y + layout.height + 1;
}

enum { GRAPHICS_ROW_CAPACITY = 8 };

static int graphics_media_rows(GraphicsRow* rows, bool available)
{
    const char* on = tr("Activé", "On");
    const char* off = tr("Désactivé", "Off");
    int count = 0;
    rows[count++] = (GraphicsRow) { 458, tr("Portraits des personnages", "Character portraits"),
        tr("Utiliser des portraits plus détaillés s’ils sont installés.", "Use clearer portraits when installed."),
        modern_media_portraits_enabled() ? on : off, available };
    rows[count++] = (GraphicsRow) { 425, tr("Icônes des objets", "Item icons"),
        tr("Icônes plus nettes si installées.", "Use clearer inventory icons when installed."),
        modern_media_enabled() ? on : off, available };
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
    rows[count++] = (GraphicsRow) { 459, tr("Vidéos", "Videos"),
        tr("Lire les vidéos améliorées si elles sont installées.", "Play improved videos when installed."),
        modern_media_movies_enabled() ? on : off, available };
#endif
    return count;
}

static float draw_graphics_rows(float x, float y, float width, const GraphicsRow* rows, int count, bool columns)
{
    for (int i = 0; i < count; ++i) y = draw_visual_setting(x, y, width, &rows[i], columns);
    return y;
}

static void draw_graphics_display_page(float x, float y, float width, bool pending)
{
    ModernGraphics* g = &modern_graphics;
    option_section(x, y + 134, width, tr("Affichage", "Display"));
    const char* modes[] = { tr("Fenêtre", "Windowed"), tr("Plein écran sans bordure", "Borderless fullscreen"),
        tr("Plein écran exclusif", "Exclusive fullscreen") };
    option_choice(x, y + 172, width, tr("Mode d’affichage", "Display mode"),
        modes[g->selected.mode], 410, 411, !pending, !pending, !pending);
    char resolution[64];
    snprintf(resolution, sizeof(resolution), "%d × %d", g->selected.width, g->selected.height);
    bool resize = !pending && g->count > 1 && g->selected.mode != 1;
    option_choice(x, y + 220, width, tr("Résolution", "Resolution"), resolution, 412, 413, resize, resize, resize);
    const char* display_help = *g->status ? g->status : g->selected.mode == 1
        ? tr("Le plein écran sans bordure utilise la résolution du bureau.", "Borderless fullscreen uses the desktop resolution.") : "";
    /* The note shares a line with the button, so no empty band is left without it. */
    const float apply_width = 380;
    button_label(0, display_help, (SDL_FRect) { x, y + 268, pending ? width : width - apply_width - 12, 52 },
        false, *g->status ? GOLD : MUTED);
    if (pending) return;
    option_button((SDL_FRect) { x + width - apply_width, y + 268, apply_width, 52 }, 414,
        tr("Appliquer l’affichage", "Apply display settings"), false, g->count > 0);

    option_section(x, y + 340, width, tr("Lisibilité", "Readability"));
    char scale[32];
    snprintf(scale, sizeof(scale), "%d %%", text_scale);
    option_choice(x, y + 378, width, tr("Taille du texte", "Text size"), scale,
        426, 427, !pending && text_scale > 75, !pending && text_scale < 150, true);
    snprintf(scale, sizeof(scale), "%d %%", button_scale);
    option_choice(x, y + 426, width, tr("Texte des boutons", "Button text"), scale,
        474, 475, !pending && button_scale > 75, !pending && button_scale < 150, true);
    button_label(MENU_BUTTON_FONT, tr("Aperçu du texte", "Text preview"),
        (SDL_FRect) { x, y + 474, width, 42 }, false, GOLD);
    rule(x, y + 518, width, OPTION_ROW_RULE);
    /* Keep the tutorial's camera choice on its existing tab, independent of graphics. */
    int edge_speed = scroll_edge_speed_get();
    char edge_value[16];
    snprintf(edge_value, sizeof(edge_value), "%d %%", edge_speed);
    const char* edge_label = tr("Vitesse au bord de l’écran", "Edge scroll speed");
    /* The French name needs two lines at large text sizes. */
    float edge_width = option_label_width(width) - 12;
    float edge_height = fmaxf(42, graphics_visual_text_height(1, edge_label, edge_width));
    button_label(1, edge_label, (SDL_FRect) { x, y + 522, edge_width, edge_height }, false, GOLD);
    option_stepper(x, y + 522 + (edge_height - 42) / 2, width, edge_value,
        EDGE_SCROLL_LESS_ACTION, EDGE_SCROLL_MORE_ACTION,
        !pending && edge_speed > SCROLL_EDGE_SPEED_MIN,
        !pending && edge_speed < SCROLL_EDGE_SPEED_MAX, true);
    rule(x, y + 524 + edge_height, width, OPTION_ROW_RULE);
    GraphicsRow camera = {
        429,
        tr("Mode de caméra", "Camera mode"),
        follow_camera ? tr("Les touches vous déplacent.", "Movement keys move you.")
                      : tr("Les touches déplacent la vue.", "Movement keys pan the view."),
        follow_camera ? tr("Vue suivie", "Follow Camera") : tr("Libre", "Free"),
        !pending,
    };
    draw_visual_setting(x, y + 528 + edge_height, width, &camera, graphics_row_height(width, &camera) > 0);
    option_button((SDL_FRect) { x + width - 194, y + 758, 194, 44 }, 428,
        tr("Par défaut", "Defaults"), false, !pending && (text_scale != 100 || button_scale != 100));
}

static void draw_graphics_visual_page(float x, float y, float width, bool pending)
{
    bool improved = modern_visual_improvements_enabled();
    bool available = improved && !pending;
    const char* on = tr("Activé", "On");
    const char* off = tr("Désactivé", "Off");
    option_section(x, y + 134, width, tr("Améliorations visuelles", "Visual enhancements"));
    bool master_available = !pending;
#ifdef ARC_HD_SLICE
    master_available = master_available && modern_graphics_safe();
#endif
    GraphicsRow rows[GRAPHICS_ROW_CAPACITY];
    int count = 0;
    rows[count++] = (GraphicsRow) { VISUAL_MASTER_ACTION, tr("Graphismes améliorés", "Improved graphics"),
        tr("Désactivez les améliorations sans perdre vos choix.", "Turn off enhancements without losing your choices."),
        improved ? on : off, master_available };
    count += graphics_media_rows(rows + count, available);
    rows[count++] = (GraphicsRow) { VISUAL_SLIDES_ACTION, tr("Images du récit", "Story slides"),
        tr("Utiliser des images plus nettes.", "Use sharper pictures."),
        modern_media_slides_enabled() ? on : off, available };
    rows[count++] = (GraphicsRow) { VISUAL_WORLD_MAP_ACTION, tr("Carte du monde", "World map"),
        tr("Utiliser une carte plus nette.", "Use a sharper map."),
        modern_media_world_map_enabled() ? on : off, available };
    rows[count++] = (GraphicsRow) { VISUAL_MAPS_ACTION, tr("Cartes locales détaillées", "Detailed local maps"),
        tr("Affiche les détails des cartes déjà préparées.", "Show extra detail on prepared local maps."),
        modern_visual_maps_enabled() ? on : off, available };
    const char* manage_label = tr("Gérer les fichiers…", "Manage files…");
    const char* map_help = *graphics_map_status ? graphics_map_status
        : tr("Préparez les cartes, ajoutez ou supprimez des vidéos.", "Prepare maps, add or delete movies.");
    float manage_help_height = graphics_visual_text_height(0, map_help, width);

    /* One layout for the whole page: every row in columns, or none of them. */
    bool columns = true;
    float total = manage_help_height;
    for (int i = 0; i < count; ++i) {
        float height = graphics_row_height(width, &rows[i]);
        columns = columns && height > 0;
        total += height + 6;
    }
#ifdef ARC_HD_SLICE
    const float column = option_label_width(width);
    const char* original_label = world_texture_label(false, improved);
    const char* hd_label = world_texture_label(true, improved);
    float value_width = fmaxf(button_text_bounds(MENU_BUTTON_FONT, original_label).w,
                            button_text_bounds(MENU_BUTTON_FONT, hd_label).w)
        + 20;
    float right = fminf(width * .44f, fmaxf(220, 2 * value_width + 8));
    float half = (right - 8) / 2;
    bool can_choose = master_available && improved;
    const char* label = tr("Textures du monde", "World textures");
    const char* help = tr("Remplace les textures du décor lorsque le pack est installé.", "Use sharper world textures when the pack is installed.");
    float choice_height = fmaxf(36, fmaxf(graphics_visual_text_height(MENU_BUTTON_FONT, original_label, half - 16), graphics_visual_text_height(MENU_BUTTON_FONT, hd_label, half - 16)) + 6);
    const char* status = graphics_status();
    float status_height = *status ? graphics_visual_text_height(0, status, width) + 6 : 0;
    /* Two buttons leave no room beside them: the explanation goes below, in their column. */
    bool paragraph;
    float help_height = graphics_help_height(help, width - column, &paragraph);
    columns = columns && !button_text_layout(1, label, column - 12, 100).shortened;
    total += choice_height + help_height + 14 + status_height;
#endif
    columns = columns && 172 + total <= 754;

    float row = draw_visual_setting(x, y + (columns ? 172 : 168), width, &rows[0], columns);
#ifdef ARC_HD_SLICE
    float choices = x + width - right, control_y = row;
    if (columns) {
        choices = x + column;
        control_y = row + 2;
        button_label(1, label, (SDL_FRect) { x, row, column - 12, choice_height + 4 }, false, can_choose ? GOLD : MUTED);
        draw_graphics_help(help, (SDL_FRect) { choices, row + choice_height + 6, width - column, help_height }, paragraph);
        row += choice_height + help_height + 8;
        rule(x, row + 2, width, OPTION_ROW_RULE);
        row += 6;
    } else {
        choice_height = fmaxf(44, choice_height);
        GraphicsVisualText layout = graphics_visual_text(width, right, choice_height, label, help);
        draw_graphics_visual_text(x, row, layout, label, help, can_choose);
        if (!layout.wide_help) control_y += (layout.height - choice_height) / 2;
        row += layout.height + 1;
    }
    option_button((SDL_FRect) { choices, control_y, half, choice_height }, VISUAL_WORLD_ORIGINAL_ACTION,
        original_label, !graphics_hd_preference, can_choose);
    option_button((SDL_FRect) { choices + half + 8, control_y, half, choice_height }, VISUAL_WORLD_HD_ACTION,
        hd_label, graphics_hd_preference, can_choose);
    if (*status) {
        button_label(0, status, (SDL_FRect) { x, row, width, status_height - 6 }, false, GOLD);
        row += status_height - (columns ? 0 : 5);
    }
#endif
    row = draw_graphics_rows(x, row, width, rows + 1, count - 1, columns);
    /* File management is an independent action, in the same fixed footer
     * position used by Defaults on page one. Its explanation has the whole
     * content width, not the narrow strip between two controls. */
    float manage_width = fminf(width * .40f, fmaxf(180, button_text_bounds(MENU_BUTTON_FONT, manage_label).w + 20));
    float manage_height = fmaxf(44, graphics_visual_text_height(MENU_BUTTON_FONT, manage_label, manage_width - 16) + 6);
    button_label(0, map_help, (SDL_FRect) { x, row, width, manage_help_height }, false, *graphics_map_status ? GOLD : MUTED);
    option_button((SDL_FRect) { x + width - manage_width, y + 758, manage_width, manage_height }, 446,
        manage_label, false, improved && !pending);
}

static void draw_graphics_options(float x, float y, float width, bool pending)
{
    if (graphics_page == 0 || pending) draw_graphics_display_page(x, y, width, pending);
    else draw_graphics_visual_page(x, y, width, pending);
    if (pending) return;
    float nav_x = x + (width - 162) / 2;
    button((SDL_FRect) { nav_x, y + 762, 36, 36 }, GRAPHICS_PREVIOUS_PAGE_ACTION, "<", -1, false, graphics_page > 0);
    button_label(1, graphics_page ? "2 / 2" : "1 / 2", (SDL_FRect) { nav_x + 40, y + 759, 82, 42 }, true, GOLD);
    button((SDL_FRect) { nav_x + 126, y + 762, 36, 36 }, GRAPHICS_NEXT_PAGE_ACTION, ">", -1, false, graphics_page < 1);
}

static bool graphics_page_action(int action)
{
    if (options_tab >= 0 || (action != GRAPHICS_PREVIOUS_PAGE_ACTION && action != GRAPHICS_NEXT_PAGE_ACTION)) return false;
    if (!modern_graphics.deadline) {
        int next = action == GRAPHICS_PREVIOUS_PAGE_ACTION ? 0 : 1;
        if (next != graphics_page) {
            graphics_page = next;
            /* Follow the keyboard to the other arrow; a click shows no focus. */
            if (graphics_keyboard_focus >= 0)
                graphics_keyboard_focus = next ? GRAPHICS_PREVIOUS_PAGE_ACTION : GRAPHICS_NEXT_PAGE_ACTION;
            graphics_page_focus_pending = true;
            button_count = 0;
            pressed_action = -1;
            click_captured = false;
        }
    }
    return true;
}

static void draw_menu(void)
{
    MainMenuWindowType type=mainmenu_ui_window_type_get();
    if(tutorial_choosing && !confirming_menu){
        draw_menu_background();
        draw_choice(tr("Quelles commandes voulez-vous apprendre ?","Which controls would you like to learn?"),
            tr("Clavier / souris","Keyboard / mouse"),tr("Manette","Gamepad"));
        return;
    }
    if(type==MM_WINDOW_MAINMENU && !confirming_menu && expert_invite){expert_prompt_draw();return;}
    if(type==MM_WINDOW_MAINMENU && !confirming_menu && tutorial_invite){tutorial_draw_invite();return;}
    if(type==MM_WINDOW_MAINMENU && !confirming_menu && draw_main_menu())return;
    bool options = type == MM_WINDOW_OPTIONS;
    bool pause = type == MM_WINDOW_MAINMENU_IN_PLAY || type == MM_WINDOW_MAINMENU_IN_PLAY_LOCKED;
    if((pause || type==MM_WINDOW_SINGLE_PLAYER || type==MM_WINDOW_PICK_NEW_OR_PREGEN) && !confirming_menu && draw_navigation_menu(type))return;
    if(type==MM_WINDOW_CHAREDIT)panel_backdrop();
    else draw_menu_background();
    if (confirming_menu) {draw_choice(confirmation_text,menu_text(260),menu_text(54));return;}
    if(type==MM_WINDOW_NEW_CHAR || type==MM_WINDOW_PREGEN_CHAR) {draw_character_menu();return;}
    if(type==MM_WINDOW_LOAD_GAME || type==MM_WINDOW_SAVE_GAME) {draw_load_menu();return;}
    if(type==MM_WINDOW_CHAREDIT) {draw_character_sheet();return;}
    float w = options ? fminf(1010, canvas_w - 32) : 610, h = options ? 830 : 660;
    float x = (canvas_w-w)/2, y = (canvas_h-h)/2;
    float frame_h = h;
    frame((SDL_FRect){x,y,w,frame_h});
    centered(3, options ? menu_text(12) : "Arcanum Renaissance", canvas_w/2, y+33, GOLD);
    const char* subtitle=pause ? menu_text(4000) :
        type==MM_WINDOW_SINGLE_PLAYER ? menu_text(10) : type==MM_WINDOW_PICK_NEW_OR_PREGEN ? menu_text(50) : "";
    if (!options) {
        centered(0,subtitle,canvas_w/2,y+80,MUTED);
        rule(x+36,y+112,w-72,(SDL_Color){117,87,44,255});
        MainMenuWindowInfo* info=sub_5496C0(type);
        int count=info->num_buttons;
        bool replay=tutorial_available && type==MM_WINDOW_SINGLE_PLAYER;
        float first=y+144+(5-count-(int)replay)*35;
        if(replay) {
            menu_button((SDL_FRect){x+55,first,w-110,58},680,tr("Tutoriel","Tutorial"),true);
            first+=81;
        }
        for (int row=0;row<count;row++) {
            int index=pause ? (row==0 ? count-1 : row-1) : row;
            MesFileEntry entry={0};entry.num=info->num+index;
            mes_get_msg(mainmenu_ui_mes_file(),&entry);
            char label[256];from_game(entry.str,label,sizeof(label));
            if(pause && row==0) SDL_strlcpy(label,menu_text(34),sizeof(label));
            bool hidden=true;
            tig_button_is_hidden(info->buttons[index].button_handle,&hidden);
            bool saving=info->buttons[index].field_10==MM_WINDOW_SAVE_GAME;
            menu_button((SDL_FRect){x+55,first+row*81,w-110,58},500+index,label,!hidden && !(saving && modern_tutorial_active()));
        }
        if(type!=MM_WINDOW_MAINMENU) centered(0,menu_text(pause?34:4003),canvas_w/2,y+h-46,MUTED);
        return;
    }
    ModernGraphics* g=&modern_graphics;
    bool pending=g->deadline!=0;
    float ox=x+64,ow=w-128;
    const char* tabs[]={tr("Graphismes","Graphics"),menu_text(4000),menu_text(4001),menu_text(4002),tr("Raccourcis","Key bindings")};
    float tab_width=(ow-24)/5;
    for(int i=0;i<5;i++){
        SDL_FRect tab={ox+i*(tab_width+6),y+83,tab_width,44};
        option_tab(tab, options_actions[i], tabs[i], options_tab == i - 1, !pending);
    }
    if(options_tab==3)draw_key_options(ox,y,ow);
    else if(options_tab>=0){
        const char* sections[]={tr("Règles de jeu","Game rules"),tr("Image et messages","Visual effects and messages"),tr("Volume","Volume")};
        option_section(ox,y+(options_tab==0?OPTIONS_GAME_HEADING:151),ow,sections[options_tab]);
        float row=y+(options_tab==0?OPTIONS_GAME_FIRST_ROW:193);
        for(int i=0;i<8;i++){
            ModernOption option;
            if(!modern_options_state(i,&option))continue;
            char value[256],label[256];
            SDL_strlcpy(label,game_text(option.label),sizeof(label));
            if(option.text)SDL_strlcpy(value,game_text(option.text),sizeof(value));
            else snprintf(value,sizeof(value),"%d / %d",option.value,option.maximum);
            if (option.numeric && option.maximum > 0)
                option_level(ox, row, ow, label, value, &option, 430 + i * 2, 431 + i * 2);
            else
                option_choice(ox, row, ow, label, value, 430 + i * 2, 431 + i * 2, option.enabled && !option.numeric,
                    option.enabled && !option.numeric, option.enabled);
            row+=options_tab==0?OPTIONS_GAME_ROW_STEP:62;
            if(options_tab==0 && i==1) {
                bool enabled=!tig_net_is_active();
                for (int camp=0;camp<2;camp++) {
                    bool expert=settings_get_value(&settings,camp?MODERN_ALLY_AI_KEY:MODERN_ENEMY_AI_KEY)==1;
                    option_choice(ox,row,ow,camp?tr("IA des alliés","Ally AI"):tr("IA des ennemis","Enemy AI"),
                        expert?tr("Expert","Expert"):tr("Classique","Classic"),684+camp*2,685+camp*2,
                        enabled && expert,enabled && !expert,enabled);
                    row+=OPTIONS_GAME_ROW_STEP;
                }
                ProgressionRules rules=modern_progression_rules(!modern_options_in_play());
                const char* cap=rules.cap==50?"50":rules.cap==100?"100":tr("Sans limite","Uncapped");
                option_choice(ox,row,ow,tr("Niveau maximum","Level cap"),cap,476,477,
                    enabled && rules.cap!=50,enabled && rules.cap!=0,enabled);
                row+=OPTIONS_GAME_ROW_STEP;
                snprintf(value,sizeof(value),"%d %%",rules.rate);
                option_choice(ox,row,ow,tr("Gains d’expérience","XP gain"),value,478,479,
                    enabled && rules.rate>25,enabled && rules.rate<100,enabled);
                row+=OPTIONS_GAME_ROW_STEP;
            }
        }
        if(options_tab==1){
            bool on=settings_get_value(&settings,MODERN_SUBTITLES_KEY)!=0;
            MesFileEntry entry={.num=on?1:0};
            const char* value=on?tr("Oui","Yes"):tr("Non","No");
            if(option_boolean_file!=MES_FILE_HANDLE_INVALID && mes_search(option_boolean_file,&entry))value=game_text(entry.str);
            option_row(ox,row,ow,tr("Sous-titres","Subtitles"),true);
            option_button((SDL_FRect){ox+option_label_width(ow),row+1,155,30},449,value,false,true);
            float hx=ox+option_label_width(ow)+172;
            button_label(0,tr("Cinématiques et diapositives de fin.","Movies and ending slides."),
                (SDL_FRect){hx,row,ox+ow-hx,32},false,MUTED);
        }
        if(options_tab==0){
            bool autosave=settings_get_value(&settings,MODERN_AUTOSAVE_KEY)!=0;
            MesFileEntry entry={.num=autosave?1:0};
            const char* value=autosave?tr("Oui","Yes"):tr("Non","No");
            if(option_boolean_file!=MES_FILE_HANDLE_INVALID && mes_search(option_boolean_file,&entry))value=game_text(entry.str);
            option_row(ox,row,ow,tr("Sauvegardes automatiques","Automatic saves"),true);
            option_button((SDL_FRect){ox+option_label_width(ow),row+1,155,30},447,value,false,true);
            float hx=ox+option_label_width(ow)+172;
            button_label(0,tr("Avant et après les combats, et avant les changements de zone.",
                "Before and after combat, and before changing areas."),(SDL_FRect){hx,row,ox+ow-hx,32},false,MUTED);
            row+=OPTIONS_GAME_ROW_STEP;
            option_row(ox,row,ow,tr("Dossier des sauvegardes","Save directory"),true);
            option_button((SDL_FRect){ox+option_label_width(ow),row+1,155,30},448,tr("Modifier…","Change…"),false,!tig_net_is_active());
            button_label(0,*modern_save_directory_get()?tr("Personnalisé","Custom"):tr("Dossier du jeu","Game folder"),
                (SDL_FRect){hx,row,ox+ow-hx,32},false,MUTED);
            row+=OPTIONS_GAME_ROW_STEP;
            option_section(ox,row+4,ow,tr("Compagnons","Companions"));
            row+=OPTIONS_COMPANIONS_GAP;
            for(int i=0;i<2;i++){
                bool on=settings_get_value(&settings,i?MODERN_FOLLOWER_AUTO_PICKUP_KEY:MODERN_UNLIMITED_FOLLOWERS_KEY)!=0;
                MesFileEntry entry={.num=on?1:0};
                const char* value=on?tr("Oui","Yes"):tr("Non","No");
                if(option_boolean_file!=MES_FILE_HANDLE_INVALID && mes_search(option_boolean_file,&entry))value=game_text(entry.str);
                if(i==1) button_label(1,tr("Ramassage automatique","Automatic pickup"),
                    (SDL_FRect){ox,row,option_label_width(ow)-12,32},false,GOLD);
                else option_row(ox,row,ow,tr("Compagnons illimités","Unlimited companions"),true);
                option_button((SDL_FRect){ox+option_label_width(ow),row+1,120,30},i?419:417,value,false,!tig_net_is_active());
                const char* help=i?tr("Les compagnons ramassent les objets au sol. Oui par défaut dans le jeu original.","Companions collect items from the ground. Yes is the original game’s default."):
                    tr("Ignore la limite de Charisme du groupe.","Ignores the party’s Charisma limit.");
                float hx=ox+option_label_width(ow)+137;
                if (i == 1) {
                    draw_autopick_help(help, ox, row, ow, y + frame_h);
                } else {
                    button_label(0,help,(SDL_FRect){hx,row,ox+ow-hx,32},false,MUTED);
                }
                row+=OPTIONS_GAME_ROW_STEP;
            }
        }
    } else {
        draw_graphics_options(ox, y, ow, pending);
    }
    if(options_tab>0)rule(ox,y+h-116,ow,(SDL_Color){151,114,65,210});
    if(pending){
        Uint64 now=SDL_GetTicks();
        char question[180];snprintf(question,sizeof(question),tr("Conserver cet affichage ? Rétablissement dans %d s.","Keep these display settings? Reverting in %d s."),
            g->deadline>now?(int)((g->deadline-now+999)/1000):0);
        text_draw(1,question,ox,y+h-104,GOLD);
        option_button((SDL_FRect){ox,y+h-68,160,44},416,tr("Rétablir","Revert"),false,true);
        option_button((SDL_FRect){ox+ow-160,y+h-68,160,44},415,tr("Conserver","Keep"),false,true);
    }else{
        option_button((SDL_FRect){ox,y+h-72,OPTIONS_BACK_WIDTH,44},405,menu_text(4003),false,true);
    }
    if (options_tab < 0 && !gamepad.active) {
        if (!pending && graphics_keyboard_focus >= 0) {
            for (int i = 0; i < button_count; ++i) {
                if (buttons[i].enabled && buttons[i].action == graphics_keyboard_focus) {
                    focus_glow(buttons[i].rect, buttons[i].brass);
                    break;
                }
            }
        }
    }
}
// clang-format on

static void menu_name_focus(bool focus)
{
    name_focused=focus;name_replace=focus;
    if(focus)SDL_StartTextInput(window);else SDL_StopTextInput(window);
}

static void menu_save_name_focus(void)
{
    menu_name_focus(true);
    if (modern_mainmenu_save_name_is_manual()) name_replace = false;
}

#include "modern_name_input.inc"

static bool creation_menu_action(int action)
{
    MainMenuWindowType type=mainmenu_ui_window_type_get();
    if(portrait_editor_action(action))return true;
    if(background_editor) return background_editor_action(action);
    if(action==588 && type==MM_WINDOW_NEW_CHAR) {
        ModernCharacter c;
        if(modern_mainmenu_character(&c,2) && c.editable) {menu_name_focus(false);background_editor_open(c.object);}
        return true;
    }
    if(action!=522 && name_focused)menu_name_focus(false);
    if(action>=500 && action<=510) {
        description_scroll=0;
        if(type==MM_WINDOW_NEW_CHAR) {
            if(action==504 || action==505)description_tab=1;
            if(action==506 || action==507)description_tab=2;
        }
        if(type==MM_WINDOW_LOAD_GAME || type==MM_WINDOW_SAVE_GAME)thumbnail_index=-2;
        modern_mainmenu_activate(action-500);button_count=0;return true;
    }
    if(action==522) {
        if (type == MM_WINDOW_NEW_CHAR)
            menu_character_name_focus();
        else if (type == MM_WINDOW_SAVE_GAME && sub_5496C0(type)->selected_index == 0)
            menu_save_name_focus();
        return true;
    }
    if(action==520 || action==521) {
        modern_mainmenu_gender(action==520?-1:1);description_tab=0;description_scroll=0;return true;
    }
    if(action>=530 && action<=532) {description_tab=action-530;description_scroll=0;return true;}
    if(action==533 || action==534) {derived_stats=action==534;return true;}
    if(action==540 || action==541) {
        description_scroll+=action==540?-3:3;
        if(description_scroll<0)description_scroll=0;
        if(description_scroll>description_max)description_scroll=description_max;
        return true;
    }
    if(type==MM_WINDOW_LOAD_GAME || type==MM_WINDOW_SAVE_GAME) {
        if(action>=550 && action<558) {modern_mainmenu_save_select(save_page*8+action-550);thumbnail_index=-2;
            if (type == MM_WINDOW_SAVE_GAME && sub_5496C0(type)->selected_index == 0) menu_save_name_focus();
            return true;
        }
        if(action==560 || action==561) {
            int pages=(sub_5496C0(type)->cnt+7)/8;
            save_page+=action==560?-1:1;
            if(save_page<0)save_page=0;if(save_page>=pages)save_page=pages>0?pages-1:0;
            return true;
        }
    }
    if(type==MM_WINDOW_CHAREDIT || play_sheet()) {
        if(action>=651 && action<=654) {
            sheet_category=action-650;sheet_page=sheet_selected=0;
            sheet_select_detail(sheet_category, 0);
            if (sheet_category == 4) sheet_scheme_focus();
            return true;
        }
        if(sheet_category==4 && (action==655 || action==656)) {
            int pages=(modern_charedit_scheme_count()+7)/8;
            sheet_scheme_page+=action==655?-1:1;
            if(sheet_scheme_page<0)sheet_scheme_page=0;
            if(sheet_scheme_page>=pages)sheet_scheme_page=pages>0?pages-1:0;
            return true;
        }
        if(sheet_category==4 && action>=660 && action<668) {
            modern_charedit_scheme_select(sheet_scheme_page*8+action-660);return true;
        }
        if(action>=684 && action<=687) {
            sheet_page=action-684;sheet_selected=sheet_page*4;sheet_select_detail(1,sheet_selected);return true;
        }
        if(action>=690 && action<700) {sheet_select_detail(0,action-690);return true;}
        if(action>=620 && action<640) {
            int index=(action-620)/2;sheet_select_detail(0,index);message_text[0]=0;
            modern_charedit_adjust(0,index,action%2?1:-1);return true;
        }
        if(action>=660 && action<676) {
            sheet_selected=sheet_category==1?sheet_page*4+action-660:action-660;
            sheet_select_detail(sheet_category,sheet_selected);return true;
        }
        if(action>=676 && action<=682) {
            sheet_select_detail(sheet_category,sheet_selected);sheet_degree=action-676;return true;
        }
        if(action==640 || action==641) {
            sheet_select_detail(sheet_category,sheet_selected);message_text[0]=0;
            modern_charedit_adjust(sheet_category,sheet_selected,action==641?1:-1);return true;
        }
        if(action>=600 && action<608) {
            sheet_selected=sheet_page*4+(action-600)/2;
            sheet_select_detail(1,sheet_selected);message_text[0]=0;
            modern_charedit_adjust(1,sheet_selected,action%2?1:-1);return true;
        }
    }
    return false;
}

/* Zoom affects the world raster only; native fonts and controls retain their density. */
static bool hud_region(float x,float y);
static void world_map_clear(void);
static bool menu_media_action(int type, int action)
{
    bool graphics = type == MM_WINDOW_OPTIONS && options_tab < 0 && !modern_graphics.deadline;
    bool editable = graphics && modern_visual_improvements_enabled();
    switch (action) {
    case VISUAL_MASTER_ACTION:
        if (graphics) {
#ifdef ARC_HD_SLICE
            if (!modern_graphics_safe()) return true;
#endif
            if (modern_visual_improvements_set(!modern_visual_improvements_enabled())) {
#ifdef ARC_HD_SLICE
                apply_world_graphics();
#endif
                refresh_media_art();
                refresh_media_portraits();
                world_map_clear();
            } else {
                SDL_Log("Could not save Improved graphics preference in modern-ui/visual.ini");
            }
        }
        return true;
    case VISUAL_MAPS_ACTION:
        if (editable && !modern_visual_maps_set(!modern_visual_maps_enabled())) {
            SDL_Log("Could not save Detailed local maps preference in modern-ui/visual.ini");
        }
        return true;
    case VISUAL_SLIDES_ACTION:
        if (editable && !modern_media_slides_set(!modern_media_slides_enabled())) {
            SDL_Log("Could not save the story slides preference in modern-ui/stills.ini");
        }
        return true;
    case VISUAL_WORLD_MAP_ACTION:
        if (editable) {
            if (modern_media_world_map_set(!modern_media_world_map_enabled())) {
                world_map_clear();
            } else {
                SDL_Log("Could not save the world map preference in modern-ui/stills.ini");
            }
        }
        return true;
    case 425:
        if (editable) {
            if (modern_media_set(!modern_media_enabled())) {
                refresh_media_art();
            } else {
                SDL_Log("Could not save the item icons preference in modern-ui/media-v2.ini");
            }
        }
        return true;
    case 458:
        if (editable) {
            if (modern_media_portraits_set(!modern_media_portraits_enabled())) {
                refresh_media_portraits();
            } else {
                SDL_Log("Could not save the character portraits preference in modern-ui/media-v2.ini");
            }
        }
        return true;
#ifdef ARC_MOVIE_REPLACEMENT_LAYER
    case 459:
        if (editable
            && !modern_media_movies_set(!modern_media_movies_enabled())) {
            SDL_Log("Could not save the HD videos preference in modern-ui/media-v2.ini");
        }
        return true;
#endif
    default:
        return false;
    }
}

static int zoom_base_width,zoom_base_height;
static float world_zoom = 1, zoom_factor = 1, zoom_anchor_x = .5f, zoom_anchor_y = .5f;
static int zoom_failed_width, zoom_failed_height;
static bool zoom_pending, zoom_started;
#ifdef ARC_BENCH_SCENARIO_LINUX
float modern_ui_bench_zoom(void)
{
    return world_zoom;
}
bool modern_ui_bench_ready(void)
{
    return enabled && skip_map_generation && !follow_camera;
}
#endif
static bool world_zoom_allowed(void)
{
    int panel=native_panel(),mode=intgame_mode_get();
    return enabled && in_game && visible() && !mainmenu_ui_is_active() && !journal
        && (panel==0 || panel==5) && !intgame_is_compact_interface()
        && (mode==INTGAME_MODE_MAIN || mode==INTGAME_MODE_SPELL
            || mode==INTGAME_MODE_SKILL || mode==INTGAME_MODE_ITEM);
}
bool modern_follow_camera_active(void)
{
    return follow_camera && world_zoom_allowed() && !menu_suspended
        && !slide_ui_is_active() && !tactical_active();
}

/* The selection accessor also rejects companions that can no longer be controlled. */
static int64_t follow_control_actor(void)
{
    int64_t selected=modern_party_selected();
    return selected ? selected : player_get_local_pc_obj();
}

#include "modern_free_camera.inc"

#include "modern_follow_camera.inc"

typedef struct FollowEdgeState {
    CameraMotion motion;
    int64_t goal_x, goal_y, actor_x, actor_y;
    int64_t origin_x, origin_y, actor;
    uint64_t map_generation;
    double offset_share; /* part of the sprite offset in use: none while refused */
    bool active, refused, recovering, resized;
} FollowEdgeState;

static FollowEdgeState follow_edge;

/* A resize changes the origin, not the actor's place. The goal keeps the
 * anchored view in case the next step is refused; an accepted step replaces it
 * and recentres at once. Only a refused view moves along with its anchor. */
void modern_follow_camera_reframe(int64_t dx, int64_t dy, int center_dx, int center_dy)
{
    if (!follow_edge.active) return;
    follow_edge.origin_x += dx;
    follow_edge.origin_y += dy;
    dx -= center_dx;
    dy -= center_dy;
    follow_edge.goal_x += dx;
    follow_edge.goal_y += dy;
    follow_edge.resized = true;
    if (!follow_edge.refused) return;
    follow_edge.motion.x.position += dx;
    follow_edge.motion.y.position += dy;
    follow_edge.motion.x.goal += dx;
    follow_edge.motion.y.goal += dy;
}

static void follow_edge_clear(void)
{
    int64_t x, y, loc;
    location_origin_get(&x, &y);
    if (follow_edge.active && follow_edge.map_generation == location_map_generation_get()
        && x == follow_edge.origin_x && y == follow_edge.origin_y
        && !location_origin_can_scroll(0, 0)) {
        int64_t dx = follow_edge.goal_x + hrp_iso_window_width_get() / 2 - x;
        int64_t dy = follow_edge.goal_y + hrp_iso_window_height_get() / 2 - y;
        /* A zoom can make the old accepted place fail the new edge check;
         * the original camera also keeps that place after a resize. */
        if (location_at(hrp_iso_window_width_get() / 2 - dx, hrp_iso_window_height_get() / 2 - dy, &loc)) {
            if (llabs(dx) < hrp_iso_window_width_get() && llabs(dy) < hrp_iso_window_height_get())
                scroll_follow_by(dx, dy);
            else {
                location_origin_reframe(dx, dy);
                iso_invalidate_rect(NULL);
            }
        }
    }
    follow_edge = (FollowEdgeState) { 0 };
}

static int64_t follow_render_actor;
static int follow_render_dx, follow_render_dy;
static TigRect follow_last_drawn_rect;

void modern_follow_actor_render_offset(int64_t obj, int* dx, int* dy)
{
    if (obj && obj == follow_render_actor) {
        *dx = follow_render_dx;
        *dy = follow_render_dy;
    } else {
        *dx = 0;
        *dy = 0;
    }
}

static TigRect follow_rect_expand(TigRect r, int pad)
{
    r.x -= pad;
    r.y -= pad;
    r.width += pad * 2;
    r.height += pad * 2;
    return r;
}

static void follow_invalidate_actor(int64_t obj, int shift_x, int shift_y)
{
    if (!obj || !obj_handle_is_valid(obj)) return;
    TigRect r = { 0 };
    object_get_rect(obj, 0x7, &r);
    if (r.width > 0 && r.height > 0) {
        r.x += shift_x;
        r.y += shift_y;
        r = follow_rect_expand(r, 56);
        iso_invalidate_rect(&r);
    }
}

static void follow_render_clear(void)
{
    if (follow_last_drawn_rect.width > 0 && follow_last_drawn_rect.height > 0) {
        iso_invalidate_rect(&follow_last_drawn_rect);
    }
    follow_last_drawn_rect = (TigRect) { 0 };
    if (follow_render_actor && (follow_render_dx || follow_render_dy)) {
        int64_t old_actor = follow_render_actor;
        follow_invalidate_actor(old_actor, 0, 0);
        follow_render_actor = 0;
        follow_render_dx = 0;
        follow_render_dy = 0;
        follow_invalidate_actor(old_actor, 0, 0);
    } else {
        follow_render_actor = 0;
        follow_render_dx = 0;
        follow_render_dy = 0;
    }
}

void modern_follow_camera_tick(void)
{
    CameraMotion* motion = &follow_edge.motion;
    if (!modern_follow_camera_active()) {
        follow_edge_clear();
        follow_render_clear();
        return;
    }
    int64_t pc=follow_control_actor();
    if (!pc) {
        follow_edge_clear();
        follow_render_clear();
        return;
    }
    if (follow_render_actor != pc) {
        follow_edge_clear();
        follow_render_clear();
    }
    TigRect pre_rect = { 0 };
    object_get_rect(pc, 0x7, &pre_rect);
    if (pre_rect.width > 0 && pre_rect.height > 0) {
        pre_rect = follow_rect_expand(pre_rect, 56);
    }
    int64_t dx,dy;
    location_calc_dist_from_screen_center(obj_field_int64_get(pc,OBJ_F_LOCATION),&dx,&dy);
    dx-=obj_field_int32_get(pc,OBJ_F_OFFSET_X);
    dy-=obj_field_int32_get(pc,OBJ_F_OFFSET_Y);

    Uint64 now=SDL_GetTicksNS();
    int64_t origin_x,origin_y;
    location_origin_get(&origin_x,&origin_y);
    double target_x,target_y;
    /* Sample the actor in a viewport-independent frame. A zoom changes the
     * screen centre, not the actor's motion; feeding that change to the spring
     * caused a sideways drift while the framebuffer was resized. */
    int64_t center_x=hrp_iso_window_width_get()/2,center_y=hrp_iso_window_height_get()/2;
    static int previous_width,previous_height;
    static Uint64 zoom_log_time;
    if(previous_width!=hrp_iso_window_width_get() || previous_height!=hrp_iso_window_height_get()) {
        previous_width=hrp_iso_window_width_get();previous_height=hrp_iso_window_height_get();
        if(gamepad.active && SDL_GetTicks()-zoom_log_time>=250) {
            zoom_log_time=SDL_GetTicks();modern_pad_log("zoom-follow-error",(int)dx,(int)dy);
        }
    }
    int64_t raw_x = dx + origin_x - center_x;
    int64_t raw_y = dy + origin_y - center_y;
    uint64_t generation = location_map_generation_get();
    if (follow_edge.active && (follow_edge.map_generation != generation || follow_edge.actor != pc || origin_x != follow_edge.origin_x || origin_y != follow_edge.origin_y)) {
        /* A map load or another owner moved the view. Never return to the old place. */
        follow_edge = (FollowEdgeState) { 0 };
    }
    bool started = !follow_edge.active;
    if (started) {
        follow_edge.active = true;
        follow_edge.map_generation = generation;
        follow_edge.actor = pc;
        follow_edge.goal_x = origin_x - center_x;
        follow_edge.goal_y = origin_y - center_y;
        follow_edge.actor_x = raw_x;
        follow_edge.actor_y = raw_y;
    }
    bool actor_jump = llabs(raw_x - follow_edge.actor_x) > 48 || llabs(raw_y - follow_edge.actor_y) > 48;
    follow_edge.actor_x = raw_x;
    follow_edge.actor_y = raw_y;
    bool accepted = location_origin_can_scroll(raw_x + center_x - origin_x, raw_y + center_y - origin_y);
    if (accepted) {
        if (follow_edge.refused && !actor_jump) follow_edge.recovering = true;
        follow_edge.goal_x = raw_x;
        follow_edge.goal_y = raw_y;
        follow_edge.refused = false;
    } else {
        if (!follow_edge.refused) {
            /* Start from the view as it is: a resize may have moved it. */
            motion->x.position = origin_x - center_x;
            motion->y.position = origin_y - center_y;
            motion->x.goal = follow_edge.goal_x;
            motion->y.goal = follow_edge.goal_y;
            /* The anchored view is off the hero at once; he stays in place. */
            if (follow_edge.resized) follow_edge.offset_share = 0;
        }
        follow_edge.refused = true;
    }
    follow_edge.resized = false;
    if (actor_jump) follow_edge.recovering = false;
    /* The sprite leaves and rejoins the centred place gradually, or the hero
     * would jump over the ground in the camera's stead. */
    double share_step = started || actor_jump || !motion->frame_time ? 1.0 : (now - motion->frame_time) * 4e-9;
    follow_edge.offset_share = SDL_clamp(follow_edge.offset_share + (follow_edge.refused ? -share_step : share_step), 0.0, 1.0);
    bool edge_motion = follow_edge.refused || follow_edge.recovering;
    if (!motion->frame_time && !accepted) {
        motion->x.position = motion->x.goal = follow_edge.goal_x;
        motion->y.position = motion->y.goal = follow_edge.goal_y;
        motion->frame_time = now;
    }
    Uint64 previous = motion->frame_time;
    follow_camera_target(motion, now, follow_edge.goal_x, follow_edge.goal_y,
        edge_motion, &target_x, &target_y);
    int64_t cam_x = llround(target_x);
    int64_t cam_y = llround(target_y);
    int64_t step_x = cam_x + center_x - origin_x;
    int64_t step_y = cam_y + center_y - origin_y;
    bool large_jump = llabs(step_x) >= hrp_iso_window_width_get() || llabs(step_y) >= hrp_iso_window_height_get();
    int64_t center_loc;
    bool safe_center = location_at(center_x - step_x, center_y - step_y, &center_loc);
    /* Both ends can be accepted while a small interpolated step is refused. */
    if (!large_jump && accepted && safe_center && (step_x || step_y)
        && !location_origin_can_scroll(step_x, step_y)) {
        follow_edge.recovering = true;
        edge_motion = true;
    }
    if (!large_jump && (step_x || step_y)) {
        if (follow_last_drawn_rect.width > 0 && follow_last_drawn_rect.height > 0) {
            iso_invalidate_rect(&follow_last_drawn_rect);
        }
        if (edge_motion) {
            if (safe_center) scroll_follow_by(step_x, step_y);
        } else {
            scroll_by(step_x, step_y);
        }
    } else if (large_jump) {
        location_origin_scroll(step_x, step_y);
        iso_invalidate_rect(NULL);
    }
    int64_t after_x, after_y;
    location_origin_get(&after_x, &after_y);
    follow_edge.origin_x = after_x;
    follow_edge.origin_y = after_y;
    if (follow_edge.recovering && cam_x == follow_edge.goal_x && cam_y == follow_edge.goal_y
        && after_x == cam_x + center_x && after_y == cam_y + center_y) follow_edge.recovering = false;
    int64_t actual_dx = after_x - origin_x;
    int64_t actual_dy = after_y - origin_y;
    /* Fast runs can span more than 48 pixels across two poses. Keep the
     * sprite centred up to a full tile without moving its simulation. */
    int new_dx = (large_jump || (step_x && !actual_dx)) ? 0 : (int)(follow_edge.offset_share * SDL_clamp(raw_x - cam_x, -80, 80));
    int new_dy = (large_jump || (step_y && !actual_dy)) ? 0 : (int)(follow_edge.offset_share * SDL_clamp(raw_y - cam_y, -80, 80));
    follow_camera_log(now, previous, motion->pose_time == now, actual_dx, actual_dy, new_dx, new_dy,
        actual_dx != step_x || actual_dy != step_y);
    int prev_dx = follow_render_dx;
    int prev_dy = follow_render_dy;
    int64_t prev_actor = follow_render_actor;
    follow_render_actor = pc;
    follow_render_dx = new_dx;
    follow_render_dy = new_dy;
    TigRect post_rect = { 0 };
    object_get_rect(pc, 0x7, &post_rect);
    if (post_rect.width > 0 && post_rect.height > 0) {
        post_rect = follow_rect_expand(post_rect, 56);
    }
    if (!large_jump && (follow_render_dx != prev_dx || follow_render_dy != prev_dy || follow_render_actor != prev_actor || actual_dx != 0 || actual_dy != 0 || follow_render_dx != 0 || follow_render_dy != 0)) {
        if (follow_last_drawn_rect.width > 0 && follow_last_drawn_rect.height > 0) {
            TigRect shifted_last = follow_last_drawn_rect;
            shifted_last.x += (int)actual_dx;
            shifted_last.y += (int)actual_dy;
            iso_invalidate_rect(&shifted_last);
        }
        if (pre_rect.width > 0 && pre_rect.height > 0) {
            pre_rect.x += (int)actual_dx;
            pre_rect.y += (int)actual_dy;
            iso_invalidate_rect(&pre_rect);
        }
        if (post_rect.width > 0 && post_rect.height > 0) {
            iso_invalidate_rect(&post_rect);
        }
    }
    follow_last_drawn_rect = post_rect;
}

static void world_zoom_log(int width,int height,bool resized)
{
    /* A held trigger can resize every frame. Sample at most twice a second
     * and retain only this session's first 128 samples. */
    static unsigned samples;
    static Uint64 next;
    Uint64 now=SDL_GetTicks();
    if(samples>=128 || (resized && now<next))return;
    next=now+500;
    int w=0,h=0;
    SDL_FRect r={0};
    SDL_GetRenderOutputSize(renderer,&w,&h);
    SDL_GetRenderLogicalPresentationRect(renderer,&r);
    FILE* log=fopen("ArcanumModern/world-zoom.log",samples?"a":"w");
    if(log){
        fprintf(log,"ticks_ms=%llu requested=%dx%d resized=%d output=%dx%d viewport=%.1f,%.1f,%.1f,%.1f\n",
            (unsigned long long)now,width,height,resized,w,h,r.x,r.y,r.w,r.h);
        fclose(log);
        samples++;
    }
}
// clang-format on

static float world_zoom_clamp(float zoom)
{
    float minimum = fmaxf(.5f, fmaxf(zoom_base_width / 4096.0f, zoom_base_height / 4096.0f));
    float maximum = fminf(zoom_base_width / 800.0f, zoom_base_height / 600.0f);
    return fmaxf(minimum, fminf(maximum, zoom));
}

static void world_zoom_sync(void)
{
    if (!window) return;
    /* Both Classic and HD use the same world raster. Window units can differ
     * from output pixels on HiDPI; leave legacy and menu sizing alone. */
    bool active = enabled && in_game && !intgame_is_compact_interface();
    int output_width, output_height;
    bool sized = active ? SDL_GetRenderOutputSize(renderer, &output_width, &output_height)
                        : SDL_GetWindowSize(window, &output_width, &output_height);
    if (!sized || output_width <= 0 || output_height <= 0) return;
    float scale=fmaxf(1,fmaxf(800.0f/output_width,600.0f/output_height));
    scale=fminf(scale,fminf(4096.0f/output_width,4096.0f/output_height));
    zoom_base_width=(int)lroundf(output_width*scale);
    zoom_base_height=(int)lroundf(output_height*scale);
    /* D-26: resize clamps the effective zoom, not the player's wheel setting. */
    if (active) {
        zoom_started = true;
        world_zoom = world_zoom_clamp((zoom_base_height / 720.0f) * zoom_factor);
    }
    float zoom = active ? world_zoom : 1;
    int width = (int)lroundf(zoom_base_width / zoom), height = (int)lroundf(zoom_base_height / zoom);
    if (width == hrp_iso_window_width_get() && height == hrp_iso_window_height_get()) {
        zoom_failed_width = zoom_failed_height = 0;
    } else {
        /* Do not retry the same failed resize every frame. A different target
         * or another wheel action may try again without losing the setting. */
        if (width != zoom_failed_width || height != zoom_failed_height) {
            float ax = active && zoom_pending ? zoom_anchor_x : .5f;
            float ay = active && zoom_pending ? zoom_anchor_y : .5f;
            bool resized = modern_world_resize(width, height, ax, ay);
            world_zoom_log(width, height, resized);
            if (resized) {
                zoom_failed_width = zoom_failed_height = 0;
            } else {
                zoom_failed_width = width;
                zoom_failed_height = height;
                SDL_Log("World zoom: unable to resize framebuffer");
            }
        }
        if (active && zoom_failed_width) {
            /* The retained raster fits the drawable on its tighter axis. Keep
             * the result in the same normalized units as the zoom limits. */
            float fit_x = (float)output_width / hrp_iso_window_width_get();
            float fit_y = (float)output_height / hrp_iso_window_height_get();
            world_zoom = scale * fminf(fit_x, fit_y);
        }
    }
    zoom_pending = false;
}
static bool world_zoom_event(SDL_Event* event)
{
    if (event->type != SDL_EVENT_MOUSE_WHEEL || !zoom_started || !world_zoom_allowed() || native_panel()) return false;
    int w,h;SDL_GetWindowSize(window,&w,&h);if(w<=0 || h<=0)return false;
    float x=event->wheel.mouse_x/w,y=event->wheel.mouse_y/h;
    if(hud_region(x*canvas_w,y*canvas_h))return true;
    if(SDL_GetMouseState(NULL,NULL)&(SDL_BUTTON_LMASK|SDL_BUTTON_RMASK|SDL_BUTTON_MMASK))return true;
    float rx,ry;
    if(!SDL_RenderCoordinatesFromWindow(renderer,event->wheel.mouse_x,event->wheel.mouse_y,&rx,&ry))return true;
    x=rx/hrp_iso_window_width_get();y=ry/hrp_iso_window_height_get();
    if(x<0 || x>1 || y<0 || y>1)return true;
    float delta=event->wheel.y;
    if(event->wheel.direction==SDL_MOUSEWHEEL_FLIPPED)delta=-delta;
    if (delta == 0) return true;
    /* A failed resize can leave the visible zoom outside the allowed range.
     * Clamping a wheel step must not move opposite to that step. */
    float next = world_zoom_clamp(world_zoom * powf(1.12f, fmaxf(-8, fminf(8, delta))));
    if (delta > 0 ? next <= world_zoom : next >= world_zoom) return true;
    zoom_factor = next / (zoom_base_height / 720.0f);
    world_zoom = next;
    zoom_failed_width = zoom_failed_height = 0;
    zoom_anchor_x=fmaxf(0,fminf(1,x));zoom_anchor_y=fmaxf(0,fminf(1,y));zoom_pending=true;
    return true;
}

void modern_ui_menu_tick(void)
{
    world_zoom_sync();
    save_directory_tick();
    pad_ui_tick();
    if (!enabled) return;
    if(save_directory_open) {
        if(pending_action>=0){int action=pending_action;pending_action=-1;save_directory_action(action);}
        return;
    }
    if(mainmenu_ui_is_active() && mainmenu_ui_window_type_get()==MM_WINDOW_SHOP) {
        in_game=true;panels_tick();
        if(pending_action>=0) {int action=pending_action;pending_action=-1;panels_action(action);}
        return;
    }
    int type=mainmenu_ui_is_active() ? (int)mainmenu_ui_window_type_get() : -1;
    if (type != menu_previous_type) {
        if (type == MM_WINDOW_MAINMENU || !key_binding[KB_HUD]) hud_hidden = false;
        modern_graphics_cancel();
        if(background_editor) {background_editor=false;background_text_field=0;SDL_StopTextInput(window);}
        if(name_focused)menu_name_focus(false);
        description_scroll=0;description_tab=2;derived_stats=false;
        sheet_category=1;sheet_page=sheet_selected=0;sheet_select_detail(1,0);message_text[0]=0;
        thumbnail_index=-2;
        if(type==MM_WINDOW_LOAD_GAME || type==MM_WINDOW_SAVE_GAME) {
            int selected=sub_5496C0(type)->selected_index;
            if(type==MM_WINDOW_SAVE_GAME) {
                if(selected<0)selected=0;
                modern_mainmenu_save_select(selected);
                if (selected == 0) menu_save_name_focus();
            }
            save_page=selected>=0?selected/8:0;
        }
        options_tab = -1;
        graphics_page = 0;
        graphics_page_focus_pending = false;
        key_edit = -1;
        graphics_keyboard_focus = -1;
        if (type == MM_WINDOW_OPTIONS) {
            graphics_map_status[0] = 0;
            modern_graphics_begin();
        }
        menu_previous_type=type;
        menu_hovered_action=-1;
        button_count=0;
        pressed_action=-1;click_captured=false;
    }
    modern_graphics_tick();
    if (native_menu() && !confirming_menu && type == MM_WINDOW_MAINMENU && expert_prompt_tick()) return;
    if (native_menu() && !confirming_menu && tutorial_menu_tick(type)) return;
    if (!native_menu() || pending_action < 400 || pending_action > EDGE_SCROLL_MORE_ACTION) return;
    int action=pending_action;pending_action=-1;
    if (type == MM_WINDOW_OPTIONS && options_tab == 0 && action >= 684 && action <= 687) {
        if (!tig_net_is_active() && !modern_graphics.deadline) {
            settings_set_value(&settings, action < 686 ? MODERN_ENEMY_AI_KEY : MODERN_ALLY_AI_KEY, action & 1);
            settings_set_value(&settings, MODERN_AI_PROMPT_KEY, 1);
            settings_save(&settings);
        }
        return;
    }
    if(type==MM_WINDOW_OPTIONS && action==448) {
        save_directory_open=true;save_directory_phase=0;button_count=0;
        pressed_action=-1;click_captured=false;modern_pad_barrier(&gamepad);return;
    }
    if(type==MM_WINDOW_OPTIONS && action>=430 && action<446) {
        if(options_tab>=0 && !modern_graphics.deadline)modern_options_adjust((action-430)/2,action%2?1:-1);
        return;
    }
    if (type == MM_WINDOW_OPTIONS && graphics_page_action(action)) return;
    if (menu_media_action(type, action)) return;
    if(type==MM_WINDOW_OPTIONS && key_options_action(action))return;
    if(creation_menu_action(action))return;
    bool locked=type==MM_WINDOW_MAINMENU_IN_PLAY_LOCKED;
    menu_suspended=true; /* Classic confirmation dialogs must remain interactive. */
    switch (action) {
    case 400: modern_mainmenu_activate(locked?2:4); break;
    case 401: if(!locked) modern_mainmenu_activate(0); break;
    case 402: if(!locked) modern_mainmenu_activate(1); break;
    case 403: modern_mainmenu_activate(locked?0:2); break;
    case 404: modern_mainmenu_activate(locked?1:3); break;
    case 405: if(type==MM_WINDOW_OPTIONS)modern_options_return();else mainmenu_ui_close(true); break;
    case 406: if(!modern_graphics.deadline && modern_options_select(0))options_tab=0;break;
    case 407:
        if (!modern_graphics.deadline) {
            options_tab = -1;
            graphics_page = 0;
            graphics_keyboard_focus = -1;
            graphics_page_focus_pending = false;
        }
        break;
    case 408: if(!modern_graphics.deadline && modern_options_select(1))options_tab=1;break;
    case 409: if(!modern_graphics.deadline && modern_options_select(2))options_tab=2;break;
    case 446:
        if (type == MM_WINDOW_OPTIONS && options_tab < 0 && !modern_graphics.deadline
            && modern_visual_improvements_enabled()) {
            char* executable=modern_maps_executable(NULL);
            bool proceed=prepare_maps(executable,true);
            SDL_free(executable);
            pressed_action=-1;click_captured=false;button_count=0;
            if(!proceed){SDL_Event quit={0};quit.type=SDL_EVENT_QUIT;SDL_PushEvent(&quit);}
        }
        break;
#ifdef ARC_HD_SLICE
    case VISUAL_WORLD_HD_ACTION:
        if (type == MM_WINDOW_OPTIONS && options_tab < 0) choose_graphics(true);
        break;
#endif
    case 410: modern_graphics_mode(-1); break;
    case 411: modern_graphics_mode(1); break;
    case 412: modern_graphics_resolution(-1); break;
    case 413: modern_graphics_resolution(1); break;
    case 414:
        if (type == MM_WINDOW_OPTIONS && options_tab < 0) modern_graphics_apply();
        break;
    case 415: modern_graphics_confirm(); break;
    case 416: modern_graphics_cancel(); break;
    case EDGE_SCROLL_LESS_ACTION:
    case EDGE_SCROLL_MORE_ACTION:
        if (type == MM_WINDOW_OPTIONS && options_tab < 0 && !modern_graphics.deadline) {
            int speed = scroll_edge_speed_get();
            int next = SDL_clamp(speed + (action == EDGE_SCROLL_MORE_ACTION ? 50 : -50),
                SCROLL_EDGE_SPEED_MIN, SCROLL_EDGE_SPEED_MAX);
            if (next != speed) {
                settings_set_value(&settings, SCROLL_EDGE_SPEED_KEY, next);
                settings_save(&settings);
            }
        }
        break;
    case 429:
        if(type==MM_WINDOW_OPTIONS && options_tab<0 && !modern_graphics.deadline) {
            follow_camera=!follow_camera;
            save_settings();
        }
        break;
    case 476:case 477:case 478:case 479:
        if(type==MM_WINDOW_OPTIONS && options_tab==0 && !tig_net_is_active()) {
            bool defaults=!modern_options_in_play();
            ProgressionRules rules=modern_progression_rules(defaults);
            if(action==476)rules.cap=rules.cap==0?100:50;
            else if(action==477)rules.cap=rules.cap==50?100:0;
            else rules.rate=SDL_clamp(rules.rate+(action==478?-25:25),25,100);
            modern_progression_set_rules(rules,defaults);
            if(defaults)save_settings();
        }
        break;
    case 426:case 427:case 428:case 474:case 475:
        if(type==MM_WINDOW_OPTIONS && options_tab<0 && !modern_graphics.deadline) {
            if(action==428)text_scale=button_scale=100;
            else if(action>=474)button_scale=SDL_clamp(button_scale+(action==474?-25:25),75,150);
            else text_scale=SDL_clamp(text_scale+(action==426?-25:25),75,150);
            save_settings();
        }
        break;
    case 449:
        if (type == MM_WINDOW_OPTIONS && options_tab == 1) {
            settings_set_value(&settings, MODERN_SUBTITLES_KEY, !settings_get_value(&settings, MODERN_SUBTITLES_KEY));
            settings_save(&settings);
        }
#ifdef ARC_HD_SLICE
        else if (type == MM_WINDOW_OPTIONS && options_tab < 0)
            choose_graphics(false);
#endif
        break;
    case 447:
        if(type==MM_WINDOW_OPTIONS && options_tab==0) {
            settings_set_value(&settings,MODERN_AUTOSAVE_KEY,!settings_get_value(&settings,MODERN_AUTOSAVE_KEY));
            settings_save(&settings);
        }
        break;
    case 419:
        if(type==MM_WINDOW_OPTIONS && options_tab==0 && !tig_net_is_active()) {
            settings_set_value(&settings,MODERN_FOLLOWER_AUTO_PICKUP_KEY,!settings_get_value(&settings,MODERN_FOLLOWER_AUTO_PICKUP_KEY));
            settings_save(&settings);
        }
        break;
    case 417:
        if(type==MM_WINDOW_OPTIONS && options_tab==0 && !tig_net_is_active()) {
            settings_set_value(&settings,MODERN_UNLIMITED_FOLLOWERS_KEY,settings_get_value(&settings,MODERN_UNLIMITED_FOLLOWERS_KEY)==1?0:1);
            settings_save(&settings);
        }
        break;
    }
    menu_suspended=false;
    button_count=0;
}

// clang-format off
/* Native play panels share this file's text, materials and input helpers. */
#include "modern_map_cache.inc"
#include "modern_panels.inc"
#include "modern_floating_health.inc"
#include "modern_combat.inc"
#include "modern_portrait_target.inc"
#include "modern_party.inc"
#include "modern_inventory_members.inc"
#include "modern_sheet_members.inc"
#include "modern_inventory_party.inc"
#include "modern_item_menu.inc"
#include "modern_gamepad_ui.inc"
#include "modern_confirmation.inc"
#include "modern_save_directory_ui.inc"
// clang-format on

/* Stable-size maintenance controls for the character currently controlled. */
static int maintained_ids[32],maintained_spells[32],maintained_count,maintained_page;
static int64_t maintained_actor,maintained_pressed_actor;
static int maintained_pressed_id=-1;
static SDL_FRect maintained_rect;

static bool maintained_region(float x,float y)
{
    return hud && !journal && !native_panel() && maintained_rect.w>0 && inside(maintained_rect,x,y);
}

static void draw_maintained_spells(void)
{
    maintained_rect=(SDL_FRect){0};
    if(!hud || journal || native_panel())return;
    int64_t actor=combat_input_actor();
    /* Keep the player's effects visible during enemy turns, without commands. */
    if(!actor)actor=player_get_local_pc_obj();
    if(!actor || !obj_handle_is_valid(actor))return;
    if(actor!=maintained_actor){maintained_page=0;maintained_actor=actor;}
    maintained_count=modern_maintained_spells(actor,maintained_ids,maintained_spells,32);
    int capacity=stat_level_get(actor,STAT_INTELLIGENCE)/4;
    if(capacity<0)capacity=0;if(capacity>5)capacity=5;
    int slots=maintained_count>capacity?maintained_count:capacity;
    bool integrated=!tactical_active();
    int page_size=integrated?3:5;
    if(integrated && slots<3)slots=3;
    if(!slots)return;
    int pages=(slots+page_size-1)/page_size;if(maintained_page>=pages)maintained_page=pages-1;
    int visible=slots-maintained_page*page_size;if(visible>page_size)visible=page_size;
    float width=190+visible*46+(pages>1?62:0),x=(canvas_w-width)/2,y=82;
    maintained_rect=integrated?top_bar_rect(535,10,340,72):(SDL_FRect){x,y,width,64};
    if(!integrated) {
        hud_panel(maintained_rect);
        text_compact(tactical_text(TC_MAINTAINED),x+14,y+12,150,false,GOLD);
        char count[40];snprintf(count,sizeof(count),"%d / %d",maintained_count,capacity);
        text_draw(0,count,x+14,y+36,MUTED);
    }
    bool ready=combat_input_ready(actor) && intgame_mode_get()!=INTGAME_MODE_DIALOG;
    int hovered=-1;SDL_FRect hover={0};
    for(int i=0;i<visible;i++) {
        int index=maintained_page*page_size+i;bool active=index<maintained_count;
        SDL_FRect r=integrated?top_bar_spell_rect(i):(SDL_FRect){x+174+i*46,y+10,40,44};
        if(integrated && top_bar_texture)top_bar_control(r,2500+i,active && ready);
        else button(r,2500+i,"",-1,active,active && ready);
        if(active) {
            draw_art(spell_icon(maintained_spells[index]),(SDL_FRect){r.x+4,r.y+4,r.w-8,r.h-8},true);
            if(inside(r,mouse_x,mouse_y)){hovered=index;hover=r;}
        }
    }
    if(pages>1) {
        button(integrated?top_bar_rect(780,29,38,38):(SDL_FRect){x+width-70,y+18,26,28},2505,"<",-1,false,maintained_page>0);
        button(integrated?top_bar_rect(830,29,38,38):(SDL_FRect){x+width-40,y+18,26,28},2506,">",-1,false,maintained_page+1<pages);
    }
    if(hovered>=0) {
        if(integrated)y=10;
        char name[2048];SDL_strlcpy(name,game_text(spell_name(maintained_spells[hovered])),sizeof(name));
        float w=fminf(540,fmaxf(260,text_measure(1,name)+24)),xx=fmaxf(8,fminf(canvas_w-w-8,hover.x));
        SDL_FRect content={xx+14,y+86,w-28,0};int lines=menu_paragraph(name,content,0,GOLD);
        if(lines>3)lines=3;
        float h=lines*text_line_height()+50;
        hud_panel((SDL_FRect){xx,y+74,w,h});
        content.h=lines*text_line_height();menu_paragraph(name,content,0,GOLD);
        text_compact(ready?tr("Cliquer pour arrêter le sort","Click to stop the spell"):tactical_text(actor==combat_input_actor()?TC_BUSY:TC_WAIT),xx+14,y+94+lines*text_line_height(),w-28,false,MUTED);
    }
}

static bool maintained_action(int action)
{
    if(action<2500 || action>2506)return false;
    if(!hud || journal || native_panel() || mainmenu_ui_is_active())return true;
    if(action>=2505){maintained_page+=action==2505?-1:1;if(maintained_page<0)maintained_page=0;return true;}
    /* The slot can change while the mouse is held: act on the pressed run ID. */
    if(maintained_pressed_id>=0 && maintained_pressed_actor==combat_input_actor()
        && intgame_mode_get()!=INTGAME_MODE_DIALOG)
        modern_spell_stop(maintained_pressed_actor,maintained_pressed_id);
    maintained_pressed_id=-1;
    return true;
}

static SDL_FRect quest_tracker_rect(void)
{
    return (SDL_FRect){canvas_w-335,85,320,116};
}

static void draw_quest_tracker(void)
{
    if(journal || native_panel() || tactical_active() || !hud)return;
    notebook_sync();if(tracked_quest<0)return;
    if(!tracked_refresh || SDL_GetTicks()-tracked_refresh>2000){
        tracked_refresh=SDL_GetTicks();tracked_text[0]=0;
        int64_t pc=player_get_local_pc_obj();QuestLogbookEntry quests[2000];
        int count=quest_get_logbook_data(pc,quests);
        for(int i=0;i<count;i++)if(quests[i].num==tracked_quest){
            if(quests[i].state==QUEST_STATE_ACCEPTED || quests[i].state==QUEST_STATE_ACHIEVED){
                char raw[32768];quest_copy_description(pc,tracked_quest,raw,sizeof(raw));
                from_game(raw,tracked_text,sizeof(tracked_text));
            }
            break;
        }
    }
    if(!*tracked_text)return;
    SDL_FRect r=quest_tracker_rect();
    hud_panel(r);
    if (inside(r, mouse_x, mouse_y)) redden_wood(r, 6);
    text_draw(0,tr("Quête suivie","Tracked quest"),r.x+14,r.y+13,menu_control_color(r,false,true));
    rule(r.x+14,r.y+35,r.w-28,MUTED);
    menu_paragraph(tracked_text,(SDL_FRect){r.x+14,r.y+45,r.w-28,54},0,GOLD);
    if(button_count<MAX_BUTTONS)buttons[button_count++]=(Button){r,2301,true};
}


static bool hud_region(float x,float y)
{
    if (hud_hidden) return false;
    if(tactical_log_region(x,y))return true;
    if(maintained_region(x,y) || party_region(x,y))return true;
    if(!tactical_active() && tracked_quest>=0 && *tracked_text && inside(quest_tracker_rect(),x,y))return true;
    if(tactical_active())return tactical_region(x,y);
    return inside(top_bar_rect(0,0,TOP_BAR_SOURCE_WIDTH,TOP_BAR_SOURCE_HEIGHT),x,y)
        || inside(bottom_bar_rect(0,0,BOTTOM_BAR_SOURCE_WIDTH,BOTTOM_BAR_SOURCE_HEIGHT),x,y);
}

#include "modern_tutorial_lessons.inc"

static int hit(float x,float y)
{
    for(int i=button_count-1;i>=0;i--) if(buttons[i].enabled && inside(buttons[i].rect,x,y)) return buttons[i].action;
    return -1;
}

// clang-format off
static void quickslot_hint(int slot,char* hint,size_t capacity,bool show_key)
{
    hint[0]=0;
    if(slot<0 || slot>=20)return;
    Hotkey* hk=modern_hotkey_get(slot);
    if(!hk || hk->type==HOTKEY_NONE)return;
    char name[2048]="";
    if(hk->type==HOTKEY_ITEM || hk->type==HOTKEY_ITEM_SPELL) {
        int64_t item=hk->item_obj.obj;
        if(item && obj_handle_is_valid(item)) {
            object_examine(item,combat_input_actor(),name);
        } else if(!item && hk->count==0) {
            int description=modern_hotkey_stock_description(slot);
            const char* label=description>=0?description_get(description):NULL;
            if(label)SDL_strlcpy(name,label,sizeof(name));
        }
    } else if(hk->type==HOTKEY_SPELL && hk->data>=0 && hk->data<SPELL_COUNT)
        SDL_strlcpy(name,spell_name(hk->data),sizeof(name));
    else if(hk->type==HOTKEY_SKILL && hk->data>=0 && hk->data<4)
        SDL_strlcpy(name,sub_57A700(hk->data),sizeof(name));
    if(!*name)return;
    if(show_key)snprintf(hint,capacity,"[%s%d] %s",slot>=10?tr("Maj + ","Shift + "):"",(slot+1)%10,game_text(name));
    else SDL_strlcpy(hint,game_text(name),capacity);
    if(hk->type==HOTKEY_ITEM_SPELL && hk->data>=0 && hk->data<SPELL_COUNT) {
        SDL_strlcat(hint," · ",capacity);
        SDL_strlcat(hint,game_text(spell_name(hk->data)),capacity);
    }
}
// clang-format on

/* Controller focus also moves the UI pointer. Keep the action name visible,
 * but only show a keyboard chord when keyboard/mouse is the active input. */
static void action_binding_hint(int binding, bool show_key, char* hint, size_t capacity)
{
    if (binding < 0) {
        if (capacity) hint[0] = 0;
        return;
    }
    if (show_key)
        snprintf(hint, capacity, "%s [%s]", key_label(binding), key_name(binding));
    else
        SDL_strlcpy(hint, key_label(binding), capacity);
}

// clang-format off
static void draw_quickslot_hint(void)
{
    SDL_FRect anchor={0};int slot=-1;
    if(native_panel()) {
        slot=binding_slot_at(mouse_x,mouse_y);
        if(slot>=0)anchor=binding_slots[slot%10];
    } else if(hud) {
        for(int i=button_count-1;i>=0;i--)if(inside(buttons[i].rect,mouse_x,mouse_y)) {
            if(buttons[i].action>=300 && buttons[i].action<320){slot=buttons[i].action-300;anchor=buttons[i].rect;}
            break;
        }
    }
    char hint[4096];quickslot_hint(slot,hint,sizeof(hint),!gamepad.active);if(!*hint)return;
    float width=fminf(fminf(540,canvas_w-24),fmaxf(150,text_measure(1,hint)+28));
    float xx=fmaxf(12,fminf(canvas_w-width-12,anchor.x+anchor.w/2-width/2));
    SDL_FRect content={xx+14,0,width-28,0};
    int lines=menu_paragraph(hint,content,0,GOLD);if(lines>4)lines=4;
    float height=lines*text_line_height()+18,yy=fmaxf(8,anchor.y-height-8);
    SDL_FRect box={xx,yy,width,height};hud_panel(box);
    content.y=yy+9;content.h=height-18;menu_paragraph(hint,content,0,GOLD);
}
// clang-format on

static void draw_gameplay_hud(void)
{
    int panel = native_panel();
    bool show_bars = hud && !journal && (!panel || panel == 4);
    if (show_bars && tactical_active()) draw_tactical_preview();
    if (hud_hidden) return;

    if (show_bars) {
        if (tactical_active())
            draw_tactical_hud();
        else
            draw_hud();
    }
    draw_maintained_spells();
    if (hud && !journal && !panel) draw_tactical_log();
    draw_party();
    draw_quest_tracker();
}

// clang-format off
static void render_overlay(SDL_Renderer* target)
{
    art_frame_begin();
    if(slide_ui_is_active() || tig_movie_is_playing())return;
    bool menu=native_menu();
    if(!menu && !native_panel() && (!visible() || (!hud && !journal))) return;
    renderer=target;
    art_frame++;
    if(journal && !capturing && !captured && SDL_getenv("ARCANUM_UI_CAPTURE_DIR")) capture_reviews();
    update_geometry();
    int ww,wh;
    SDL_GetWindowSize(window,&ww,&wh);
    float mx,my;SDL_GetMouseState(&mx,&my);
    if(!gamepad.active && ww>0 && wh>0) {mouse_x=mx*canvas_w/ww;mouse_y=my*canvas_h/wh;}
    int old_w,old_h;SDL_RendererLogicalPresentation old_mode;
    SDL_GetRenderLogicalPresentation(renderer,&old_w,&old_h,&old_mode);
    SDL_SetRenderLogicalPresentation(renderer,(int)canvas_w,(int)canvas_h,SDL_LOGICAL_PRESENTATION_LETTERBOX);
    SDL_BlendMode old_blend;SDL_GetRenderDrawBlendMode(renderer,&old_blend);
    SDL_SetRenderDrawBlendMode(renderer,SDL_BLENDMODE_BLEND);
    button_count=0;
    button_overflow_hint[0]=0;
    tutorial_pad_visible=false;
    if(menu) {
        draw_menu();
        if(mainmenu_ui_window_type_get()==MM_WINDOW_MAINMENU && !confirming_menu) {
            const char* version="v" ARCANUM_RENAISSANCE_VERSION;
            text_draw(0,version,canvas_w-text_measure(0,version)-16,
                canvas_h-fonts[0].size-16,MUTED);
        }
    }
    else {
        if(!hud_hidden)draw_floating_health();
        draw_world_bubbles();
        world_hover_rect=(SDL_FRect){0};
        if(!hud_region(mouse_x,mouse_y) && !hud)draw_world_hover();
        drawing_hud=true;
        draw_gameplay_hud();
        drawing_hud=false;
        drawing_play_panel=true;
        if(journal || native_panel())button_count=0;
        if(journal) draw_journal();
        float pointer_x=mouse_x,pointer_y=mouse_y;
        item_menu_hold_pointer();
        draw_play_panels();
        draw_binding_bar();
        mouse_x=pointer_x;mouse_y=pointer_y;
        tutorial_draw_lesson();
        drawing_play_panel=false;
    }
    if(!menu && item_menu_valid()){button_overflow_hint[0]=0;draw_item_menu();}
    else if(key_edit<0 && !*button_overflow_hint && !tutorial_pad_visible)for(int i=button_count-1;i>=0;i--)if(inside(buttons[i].rect,mouse_x,mouse_y)) {
        int action=buttons[i].action,binding=key_for_action(action);char hint[256]="";
        action_binding_hint(binding,!gamepad.active,hint,sizeof(hint));
        if(*hint)hud_control_hint(hint,buttons[i].rect,mouse_x,450);
        break;
    }
    if(!menu && !journal && !item_menu_valid())draw_quickslot_hint();
    if(*button_overflow_hint) {
        float width=fminf(540,canvas_w-24);
        SDL_FRect box={fmaxf(12,fminf(canvas_w-width-12,mouse_x-width/2)),0,width,0};
        SDL_FRect content={box.x+12,0,width-24,0};
        int rows=menu_paragraph(button_overflow_hint,content,0,GOLD);
        if(rows>4)rows=4;
        box.h=rows*text_line_height()+16;box.y=fmaxf(8,fminf(canvas_h-box.h-8,mouse_y+24));
        hud_panel(box);content.y=box.y+8;content.h=box.h-16;
        menu_paragraph(button_overflow_hint,content,0,GOLD);
    }
    if(save_directory_open)save_directory_draw();
    pad_draw();
    SDL_SetRenderDrawBlendMode(renderer,old_blend);
    SDL_SetRenderLogicalPresentation(renderer,old_w,old_h,old_mode);
}
// clang-format on

static void render_cursor(SDL_Renderer* target)
{
    if (!enabled || (gamepad.active && (!pad_cursor_mode || pad_radial || pad_binding.type)) || slide_ui_is_active() || tig_movie_is_playing()) return;
    renderer = target;
    update_geometry();
    int ww, wh, old_w, old_h;
    SDL_GetWindowSize(window, &ww, &wh);
    float x, y;
    SDL_GetMouseState(&x, &y);
    if (ww <= 0 || wh <= 0 || (!gamepad.active && SDL_GetMouseFocus() != window)) return;
    if(gamepad.active){x=mouse_x;y=mouse_y;}
    else {x *= canvas_w / ww; y *= canvas_h / wh;}
    SDL_RendererLogicalPresentation old_mode;
    SDL_GetRenderLogicalPresentation(renderer, &old_w, &old_h, &old_mode);
    SDL_SetRenderLogicalPresentation(renderer, (int)canvas_w, (int)canvas_h, SDL_LOGICAL_PRESENTATION_LETTERBOX);
    if (native_menu() || journal || native_panel() || (hud && hud_region(x, y)))
        draw_art(0, (SDL_FRect){x, y, 28, 35}, true);
    else tig_mouse_display_native(renderer, x, y, 1.0f);
    SDL_SetRenderLogicalPresentation(renderer, old_w, old_h, old_mode);
}

static void search_focus(bool on)
{
    searching=on;
    if(on) SDL_StartTextInput(window); else SDL_StopTextInput(window);
}

static void save_settings(void)
{
    FILE* f=fopen("modern-ui/settings.ini.tmp","w");
    if(f) {
        ProgressionRules defaults=modern_progression_rules(true);
        fprintf(f,"TextScale=%d\nButtonTextScale=%d\nLevelCap=%d\nXPGain=%d\n",
            text_scale,button_scale,defaults.cap,defaults.rate);
        fprintf(f,"FollowCamera=%d\nSkipMapGeneration=%d\n",(int)follow_camera,(int)skip_map_generation);
        fprintf(f, "SkipHdOffer=%d\nHdMoviesOffered=%d\n", (int)skip_hd_offer, hd_presets_offered);
        fprintf(f, "CompareEquipment=%d\nShowMapNotes=%d\nJournalFavoritesOnly=%d\n",
            (int)inventory_compare, (int)memos_visible, (int)journal_favorites_default);
        fprintf(f, "ShowMapExits=%d\n", (int)map_exits_visible);
        if (*configured_encoding) fprintf(f, "GameEncoding=%s\n", configured_encoding);
#ifdef ARC_HD_SLICE
        if (graphics_mode_explicit) {
            fprintf(f, "graphics.mode=%s\n", graphics_hd_preference ? "hd" : "classic");
        }
#endif
        if (*configured_legacy_encoding) fprintf(f, "LegacyGameEncoding=%s\n", configured_legacy_encoding);
        if(fclose(f)==0) SDL_RenamePath("modern-ui/settings.ini.tmp","modern-ui/settings.ini");
    }
}

void modern_ui_normalize_game_text(const char* source, char* destination, size_t capacity)
{
    from_game(source, destination, capacity);
}

bool modern_ui_decode_legacy_resource_text(TigTextEncoding encoding, const char* source, char* destination, size_t capacity)
{
    GameTextEncoding legacy;
    switch (encoding) {
    case TIG_TEXT_WINDOWS_1250:
        legacy = GAME_TEXT_CP1250;
        break;
    case TIG_TEXT_WINDOWS_1251:
        legacy = GAME_TEXT_CP1251;
        break;
    case TIG_TEXT_WINDOWS_1252:
        legacy = GAME_TEXT_CP1252;
        break;
    default:
        return false;
    }
    from_encoding(legacy, source, destination, capacity);
    return true;
}

bool modern_ui_game_text_is_utf8(void)
{
    return settings_loaded && game_encoding == GAME_TEXT_UTF8;
}

static void load_settings(void)
{
    ProgressionRules defaults={50,100};
    text_scale=100;button_scale=0;follow_camera=false;skip_map_generation=false;
    skip_hd_offer = false;
    hd_presets_offered = 0;
    inventory_compare = true;
    memos_visible = true;
    map_exits_visible = true;
    journal_favorites_default = false;
#ifdef ARC_HD_SLICE
    bool graphics_hd = ARC_GRAPHICS_MODE_DEFAULT_HD != 0;
    graphics_mode_explicit = false;
    FILE* file = fopen(GAME_TEXT_SETTINGS_PATH, "rb");
#else
    FILE* file = fopen(GAME_TEXT_SETTINGS_PATH, "r");
#endif
    configured_encoding[0] = 0;
    configured_legacy_encoding[0] = 0;
    char line[GAME_TEXT_SETTINGS_LINE_CAPACITY];
    int value, legacy_book = 0;
    bool explicit_scale = false;
#ifdef ARC_HD_SLICE
    while (file && read_hd_ini_line(file, line, sizeof(line))) {
#else
    while(file && fgets(line,sizeof(line),file)) {
#endif
        char trailing;
        if (game_text_read_encoding_line(line, configured_encoding)) continue;
        if (read_legacy_encoding_line(line)) continue;
        if(sscanf(line,"TextScale=%d",&value)==1 && value>=75 && value<=150 && value%25==0){text_scale=value;explicit_scale=true;}
        else if(sscanf(line,"TextSize=%d",&value)==1 && value>=16 && value<=26)legacy_book=25*((value+2)/5);
        else if(sscanf(line,"ButtonTextScale=%d",&value)==1 && value>=75 && value<=150 && value%25==0)button_scale=value;
        else if(sscanf(line,"LevelCap=%d",&value)==1 && (value==0 || value==50 || value==100))defaults.cap=value;
        else if(sscanf(line,"XPGain=%d",&value)==1 && value>=25 && value<=100 && value%25==0)defaults.rate=value;
        else if(sscanf(line,"SkipMapGeneration=%d",&value)==1)skip_map_generation=value==1;
        else if (sscanf(line, "SkipHdOffer=%d", &value) == 1)
            skip_hd_offer = value == 1;
        else if (sscanf(line, "HdMoviesOffered=%d", &value) == 1 && value >= 0 && value < 1 << (MODERN_HD_PRESETS + 1))
            hd_presets_offered = value;
        else if(sscanf(line,"FollowCamera=%d",&value)==1)follow_camera=value==1;
        else if (sscanf(line, "CompareEquipment=%1d %c", &value, &trailing) == 1 && (value == 0 || value == 1))
            inventory_compare = value == 1;
        else if (sscanf(line, "ShowMapExits=%1d %c", &value, &trailing) == 1 && (value == 0 || value == 1))
            map_exits_visible = value == 1;
        else if (sscanf(line, "ShowMapNotes=%1d %c", &value, &trailing) == 1 && (value == 0 || value == 1))
            memos_visible = value == 1;
        else if (sscanf(line, "JournalFavoritesOnly=%1d %c", &value, &trailing) == 1 && (value == 0 || value == 1))
            journal_favorites_default = value == 1;
#ifdef ARC_HD_SLICE
        else if (strcmp(line, "graphics.mode=hd") == 0) {
            graphics_hd = true;
            graphics_mode_explicit = true;
        } else if (strcmp(line, "graphics.mode=classic") == 0) {
            graphics_hd = false;
            graphics_mode_explicit = true;
        }
#endif
    }
    if (file) fclose(file);
#ifdef ARC_HD_SLICE
    graphics_hd_preference = graphics_hd;
    apply_world_graphics();
#endif
    const char* env = SDL_getenv(GAME_TEXT_ENCODING_ENV);
    const char* selection = game_text_select_encoding(env, configured_encoding);
    encoding_source = env && *env ? "environment" : *configured_encoding ? "settings" : "default";
    game_encoding = parse_game_encoding(selection);
    if (*selection && game_encoding == GAME_TEXT_CP1252
        && SDL_strcasecmp(selection, "windows-1252") && SDL_strcasecmp(selection, "cp1252"))
        encoding_source = "invalid-fallback";
    select_legacy_encoding();
    settings_loaded = true;
    if (!explicit_scale) {
        text_scale = button_scale ? button_scale : legacy_book ? legacy_book
                                                               : 100;
        if (legacy_book > text_scale) text_scale = legacy_book;
    }
    if(!button_scale)button_scale=explicit_scale?text_scale:100;
    modern_progression_set_rules(defaults,true);
}

// clang-format off
static void activate(int action)
{
    if(action==1112){
        if(!mainmenu_ui_is_active() && !native_panel() && !journal && intgame_mode_get()!=INTGAME_MODE_DIALOG
            && (tactical_active() || combat_realtime_active()) && !tig_net_is_active()){
            selector=0;party_menu_obj=0;tactical_has_preview=false;
            if(intgame_mode_get()==INTGAME_MODE_SPELL)spell_ui_cancel();
            else if(intgame_mode_get()==INTGAME_MODE_SKILL || intgame_mode_get()==INTGAME_MODE_ITEM)intgame_mode_set(INTGAME_MODE_MAIN);
            combat_turn_based_toggle();
        }
        return;
    }
    if(modern_combat_input_blocked())return;
    if((action>=2000 && action<2128) || action==2300 || action==2301){notebook_action(action);return;}
    if(maintained_action(action))return;
    if(party_action(action))return;
    if(tactical_action(action))return;
    if(panels_action(action))return;
    /* A conversation may begin between a HUD click and its deferred dispatch. */
    if(intgame_mode_get()==INTGAME_MODE_DIALOG) return;
    if(action>=100 && action<108) {
        chapter=action-100;spread=0;search[0]=0;quest_filter=0;dirty=true;search_focus(false);
    } else switch(action) {
    case 952: {
        if(!combat_input_ready(combat_input_actor()))break;
        TigMessage message={0};message.type=TIG_MESSAGE_KEYBOARD;
        message.data.keyboard.key=SDLK_A;message.data.keyboard.pressed=true;
        hotkey_ui_process_event(&message);
        break;
    }
    case 200: logbook_ui_close();break;
    case 201: search_focus(true);break;
    case 202: if(text_scale>75) {text_scale-=25;dirty=true;spread=0;save_settings();} break;
    case 203: if(text_scale<150) {text_scale+=25;dirty=true;spread=0;save_settings();} break;
    case 204: if(spread>0) spread--;break;
    case 205: if(spread+1<spread_count) spread++;break;
    case 210:case 211:case 212:case 213:case 214:quest_filter=action-210;spread=0;dirty=true;break;
    default:
        if(action>=300 && action<320) {
            modern_hotkey_activate(action-300);
        } else modern_intgame_action(action);
    }
}
// clang-format on

#ifdef ARC_HD_SLICE
static bool graphics_key_context(void)
{
    int mode = intgame_mode_get();
    // Stock panels take the big-window lock even when F9 hides the Modern HUD.
    return in_game && !mainmenu_ui_is_active() && !intgame_big_window_is_locked()
        && !native_panel() && !journal && !save_directory_open && !portrait_editor.active && !album.pages
        && !slide_ui_is_active() && !tig_movie_is_playing()
        && SDL_GetKeyboardFocus() == window && !SDL_TextInputActive(window)
        && (mode == INTGAME_MODE_MAIN || mode == INTGAME_MODE_SPELL
            || mode == INTGAME_MODE_SKILL || mode == INTGAME_MODE_ITEM);
}

static bool handle_graphics_key_event(const SDL_Event* event)
{
    static bool captured[SDL_SCANCODE_COUNT];

    if (event->type == SDL_EVENT_WINDOW_FOCUS_LOST) {
        graphics_key = false;
        return false;
    }
    if (event->type != SDL_EVENT_KEY_DOWN && event->type != SDL_EVENT_KEY_UP) {
        return false;
    }
    SDL_Scancode key = event->key.scancode;
    if (key <= SDL_SCANCODE_UNKNOWN || key >= SDL_SCANCODE_COUNT) {
        return false;
    }

    /* The physical key release belongs to the accepted press even if Shift
     * is already up, the UI changed, or a movie started in the meantime. */
    if (event->type == SDL_EVENT_KEY_UP) {
        bool consume = captured[key];
        captured[key] = false;
        return consume;
    }
    if (event->key.repeat) {
        return captured[key];
    }
    /* A fresh press after a lost release must be classified again. */
    captured[key] = false;

    if ((event->key.mod & (SDL_KMOD_CTRL | SDL_KMOD_ALT | SDL_KMOD_GUI))
        || !key_is(KB_GRAPHICS, key, event->key.mod) || !graphics_key_context()) {
        return false;
    }
    captured[key] = true;
    if (!modern_visual_improvements_enabled() || modern_graphics_safe()) {
        graphics_key = !graphics_key;
    }
    return true;
}
#endif

static void toggle_hud(void)
{
    hud_hidden = !hud_hidden;
    /* Swallow any outstanding release without activating a vanished button. */
    if (party_capture) click_captured = true;
    party_capture = false;
    party_menu_obj = 0;
    pressed_action = maintained_pressed_id = -1;
    button_count = 0;
    tig_window_invalidate_rect(NULL);
}

#include "modern_view_slide.inc"

static bool handle_event(SDL_Event* event)
{
    if(modern_pad_event(&gamepad,event))return true;
    hotbar_event(event);
#ifdef ARC_HD_SLICE
    if (handle_graphics_key_event(event)) {
        return true;
    }
#endif
    static bool captured_keys[SDL_SCANCODE_COUNT];
    bool keyboard = event->type == SDL_EVENT_KEY_DOWN || event->type == SDL_EVENT_KEY_UP;
    SDL_Scancode key = keyboard ? event->key.scancode : SDL_SCANCODE_UNKNOWN;
    bool valid_key = key > SDL_SCANCODE_UNKNOWN && key < SDL_SCANCODE_COUNT;

    if (tig_movie_is_playing()) {
        if (valid_key && event->type == SDL_EVENT_KEY_UP) captured_keys[key] = false;
        return false;
    }

    bool camera_consumed = tactical_camera_event(event);
    /* A key press belongs to the UI that consumed it, including its release.
     * Escape may close that UI before KEY_UP arrives; forwarding the release
     * would reopen the pause menu in the legacy game loop.
     */
    if (keyboard && valid_key && captured_keys[key]) {
        if (event->type == SDL_EVENT_KEY_UP) captured_keys[key] = false;
        return true;
    }
    bool consumed = camera_consumed || view_slide_event(event) || handle_ui_event(event);
    if (consumed && event->type == SDL_EVENT_KEY_DOWN && valid_key) captured_keys[key] = true;
    if (!consumed && event->type == SDL_EVENT_MOUSE_MOTION) pad_owns_pointer = false;
    return consumed;
}

static unsigned follow_walk_taps;

static bool modern_camera_enabled(void)
{
    int mode=intgame_mode_get();
    return enabled && in_game && !mainmenu_ui_is_active() && !journal && !native_panel()
        && !slide_ui_is_active() && !searching && !menu_suspended
        && SDL_GetKeyboardFocus()==window && !SDL_TextInputActive(window)
        && !(SDL_GetModState()&(SDL_KMOD_CTRL|SDL_KMOD_ALT|SDL_KMOD_GUI))
        && (mode==INTGAME_MODE_MAIN || mode==INTGAME_MODE_SPELL || mode==INTGAME_MODE_SKILL || mode==INTGAME_MODE_ITEM);
}
bool modern_camera_key(int scancode)
{
    if(!modern_camera_enabled() || scancode<0 || scancode>=SDL_SCANCODE_COUNT)return false;
    const int directions[]={SDL_SCANCODE_W,SDL_SCANCODE_A,SDL_SCANCODE_S,SDL_SCANCODE_D};
    for(int i=0;i<4;i++)if(scancode==directions[i]) {
        int key=key_binding[KB_UP+i]&~KEY_SHIFT;
        return key_is(KB_UP+i,key,SDL_GetModState()) && SDL_GetKeyboardState(NULL)[key];
    }
    return false;
}

// clang-format off
static bool handle_binding_event(SDL_Event* event)
{
    if((event->key.mod&(SDL_KMOD_CTRL|SDL_KMOD_ALT|SDL_KMOD_GUI)) || SDL_TextInputActive(window))return false;
    int key=event->key.scancode,mods=event->key.mod;
    if(key>=SDL_SCANCODE_1 && key<=SDL_SCANCODE_0 && !native_panel()
        && intgame_mode_get()!=INTGAME_MODE_DIALOG) {
        if(event->type==SDL_EVENT_KEY_DOWN && !event->key.repeat) {
            tactical_pressed_actor=combat_input_actor();
            pending_action=300+key-SDL_SCANCODE_1+((mods&SDL_KMOD_SHIFT)?10:0);
        }
        return true;
    }
    for(int i=KB_UP;i<=KB_RIGHT;i++)if(key_is(i,key,mods)) {
        if(!modern_camera_enabled())return false;
        if(event->type==SDL_EVENT_KEY_DOWN && !event->key.repeat && modern_follow_camera_active())
            follow_walk_taps|=1U<<(i-KB_UP);
        return true;
    }
    const int actions[]={2,0,1,3,6,5,8,9,951,950,1100,-1,-1,-1,-1,7,-1,952,1112,-1,1113,1114};
    int binding=-1;
    for(int i=0;i<KB_COUNT;i++)if(key_is(i,key,mods)){binding=i;break;}
#ifdef ARC_HD_SLICE
    if(binding==KB_GRAPHICS)return false;
#endif
    if(binding==KB_SORT)return true; /* Active only inside the inventory. */
    if(binding>=0) {
        if(event->type==SDL_EVENT_KEY_DOWN && !event->key.repeat && !native_panel() && intgame_mode_get()!=INTGAME_MODE_DIALOG) {
            if(binding==KB_HUD){toggle_hud();return true;}
            tactical_pressed_actor=combat_input_actor();pending_action=actions[binding];
            if(tactical_active() && binding==KB_INVENTORY)pending_action=1104;
            if(tactical_active() && binding==KB_CHARACTER)pending_action=1105;
            if(binding==KB_END && !tactical_active())pending_action=-1;
        }
        return true;
    }
    /* Unassigned defaults must not trigger an engine shortcut. */
    for(int i=0;i<KB_COUNT;i++)if((i<KB_UP || i==KB_COMBAT || i==KB_LAST || i==KB_MODE) && key_default(i)==key_chord(key,mods))return true;
    // The native A shortcut has moved to its own configurable binding.
    if(key==SDL_GetScancodeFromKey('a',NULL))return true;
    return false;
}
// clang-format on

static bool graphics_keyboard_event(const SDL_Event* event)
{
    if (!native_menu() || mainmenu_ui_window_type_get() != MM_WINDOW_OPTIONS
        || options_tab >= 0 || modern_graphics.deadline || save_directory_open
        || confirming_menu || (event->type != SDL_EVENT_KEY_DOWN && event->type != SDL_EVENT_KEY_UP)
        || (event->key.mod & (SDL_KMOD_CTRL | SDL_KMOD_ALT | SDL_KMOD_GUI))) {
        return false;
    }
    SDL_Scancode key = event->key.scancode;
    bool previous = (event->key.mod & SDL_KMOD_SHIFT) != 0;
    int index = -1;
    for (int i = 0; i < button_count; ++i) {
        if (buttons[i].enabled && buttons[i].action == graphics_keyboard_focus) {
            index = i;
            break;
        }
    }
    if (key == SDL_SCANCODE_TAB) {
        if (event->type == SDL_EVENT_KEY_DOWN && !event->key.repeat) {
            int cursor = index < 0 ? (previous ? button_count : -1) : index;
            for (int i = 0; i < button_count; ++i) {
                cursor = (cursor + (previous ? -1 : 1) + button_count) % button_count;
                if (buttons[cursor].enabled) {
                    graphics_keyboard_focus = buttons[cursor].action;
                    break;
                }
            }
        }
        return true;
    }
    if (index >= 0 && (key == SDL_SCANCODE_RETURN || key == SDL_SCANCODE_SPACE)) {
        if (event->type == SDL_EVENT_KEY_DOWN && !event->key.repeat) {
            pending_action = buttons[index].action;
        }
        return true;
    }
    return false;
}

// clang-format off
static bool handle_ui_event(SDL_Event* event)
{
    if(save_directory_open && save_directory_event(event))return true;
    if(album.pages) return credit_event(event);
    if(portrait_editor.active){
        int pw,ph;SDL_GetWindowSize(window,&pw,&ph);
        if(pw>0 && ph>0 && portrait_editor_event(event,pw,ph))return true;
    }
    if(key_options_event(event))return true;
    if(graphics_keyboard_event(event))return true;
    if(!mainmenu_ui_is_active() && tutorial_next_rect.w>0 &&
       (event->type==SDL_EVENT_MOUSE_BUTTON_DOWN || event->type==SDL_EVENT_MOUSE_BUTTON_UP)) {
        int w,h;SDL_GetWindowSize(window,&w,&h);
        static bool lesson_pressed;
        bool over=w>0 && h>0 && inside(tutorial_next_rect,event->button.x*canvas_w/w,event->button.y*canvas_h/h);
        if(event->type==SDL_EVENT_MOUSE_BUTTON_DOWN && over){lesson_pressed=event->button.button==SDL_BUTTON_LEFT;return true;}
        if(event->type==SDL_EVENT_MOUSE_BUTTON_UP && lesson_pressed){
            lesson_pressed=false;tutorial_skip=over;return true;
        }
    }
    if(item_menu_event(event))return true;
    if(inventory_sort_event(event))return true;
    if(slide_ui_is_active())return false;
    bool menu=native_menu();
    if(event->type==SDL_EVENT_WINDOW_MOUSE_LEAVE || event->type==SDL_EVENT_WINDOW_FOCUS_LOST)
        menu_hover_sound(-1);
    if(event->type==SDL_EVENT_WINDOW_MOUSE_LEAVE)pointer_outside=true;
    else if(event->type==SDL_EVENT_MOUSE_MOTION || event->type==SDL_EVENT_MOUSE_BUTTON_DOWN)pointer_outside=false;
    if(in_game && fonts[0].texture && !mainmenu_ui_is_active()
        && (event->type==SDL_EVENT_KEY_DOWN || event->type==SDL_EVENT_KEY_UP)
        && event->key.scancode==SDL_SCANCODE_F9) {
        if(event->type==SDL_EVENT_KEY_DOWN && !event->key.repeat) pending_action=999;
        return true;
    }
    if(!menu && panels_event(event))return true;
    if(!menu && party_event(event))return true;
    if(!menu && !hud_hidden && hud && !journal && !native_panel() && tactical_log_event(event))return true;
    if(world_zoom_event(event))return true;
    if(!menu && (!visible() || (!hud && !journal))) return false;
    int ww,wh;SDL_GetWindowSize(window,&ww,&wh);
    if(ww<=0 || wh<=0) return false;
    if(menu && (event->type==SDL_EVENT_MOUSE_MOTION || event->type==SDL_EVENT_MOUSE_BUTTON_DOWN)) {
        startup_key_choice=-1;
        if(tutorial_choosing)tutorial_key_choice=-1;
    }
    if(event->type==SDL_EVENT_MOUSE_MOTION) {
        mouse_x=event->motion.x*canvas_w/ww;mouse_y=event->motion.y*canvas_h/wh;
        if(menu)menu_hover_sound(hit(mouse_x,mouse_y));
        return menu; /* Block hover/clicks on the covered classic menu. */
    }
    if(event->type==SDL_EVENT_MOUSE_BUTTON_DOWN || event->type==SDL_EVENT_MOUSE_BUTTON_UP) {
        graphics_keyboard_focus=-1;
        mouse_x=event->button.x*canvas_w/ww;mouse_y=event->button.y*canvas_h/wh;
        bool over=menu || journal || (hud && hud_region(mouse_x,mouse_y));
        if(event->button.down && over) {
            tactical_pressed_actor=combat_input_actor();
            click_captured=true;pressed_button=event->button.button;pressed_action=hit(mouse_x,mouse_y);
            if(!portrait_target_press(pressed_button,pressed_action))pressed_action=-1;
            if(pressed_action>=300 && pressed_action<320)pressed_action=300+(pressed_action-300)%10+hotbar_offset();
            if(menu)menu_button_sound(pressed_action,TIG_BUTTON_STATE_PRESSED);
            maintained_pressed_id=-1;
            if(pressed_action>=2500 && pressed_action<2505) {
                int index=maintained_page*(tactical_active()?5:3)+pressed_action-2500;
                if(index<maintained_count){maintained_pressed_id=maintained_ids[index];maintained_pressed_actor=maintained_actor;}
            }
            return true;
        }
        if(!event->button.down && click_captured) {
            int released_action=hit(mouse_x,mouse_y);
            if(released_action>=300 && released_action<320)released_action=300+(released_action-300)%10+hotbar_offset();
            if(event->button.button==pressed_button && pressed_action==released_action
                && (pressed_button==SDL_BUTTON_LEFT || pressed_action>=0)) {
                if(menu)menu_button_sound(pressed_action,TIG_BUTTON_STATE_RELEASED);
                pending_action=pressed_action;
            }
            pressed_action=-1;click_captured=false;return true;
        }
        return menu || journal;
    }
    if(menu) {
        MainMenuWindowType type=mainmenu_ui_window_type_get();
        if(type==MM_WINDOW_MAINMENU && !confirming_menu && !tutorial_choosing
            && (expert_invite || tutorial_invite) && startup_key_event(event,expert_invite))return true;
        if(tutorial_choosing && !confirming_menu){
            if(event->type==SDL_EVENT_KEY_DOWN || event->type==SDL_EVENT_KEY_UP){
                if(event->type==SDL_EVENT_KEY_DOWN && !event->key.repeat){
                    switch(event->key.scancode){
                    case SDL_SCANCODE_ESCAPE:pending_action=681;break;
                    case SDL_SCANCODE_LEFT:tutorial_key_choice=450;break;
                    case SDL_SCANCODE_RIGHT:tutorial_key_choice=451;break;
                    case SDL_SCANCODE_TAB:tutorial_key_choice=tutorial_key_choice==450?451:450;break;
                    case SDL_SCANCODE_RETURN:pending_action=tutorial_key_choice==451?451:450;break;
                    default:break;
                    }
                }
                return true;
            }
        }
        if(background_editor && event->type==SDL_EVENT_TEXT_INPUT) {background_editor_text(event->text.text,false);return true;}
        if(background_editor && (event->type==SDL_EVENT_KEY_DOWN || event->type==SDL_EVENT_KEY_UP)) {
            if(event->type==SDL_EVENT_KEY_DOWN && event->key.scancode==SDL_SCANCODE_BACKSPACE)background_editor_text("",true);
            if(event->type==SDL_EVENT_KEY_DOWN && !event->key.repeat) {
                if(event->key.scancode==SDL_SCANCODE_ESCAPE) pending_action=586;
                else if(event->key.scancode==SDL_SCANCODE_RETURN) {
                    if(background_text_field==2 || background_text_field==5)background_editor_text("\n",false);
                    else {background_text_field=0;SDL_StopTextInput(window);}
                }
                else if(event->key.scancode==SDL_SCANCODE_TAB)pending_action=background_text_field==1?590:589;
                else if(background_text_field && (event->key.mod&SDL_KMOD_CTRL)) {
                    if(event->key.key==SDLK_A)background_text_replace=true;
                    else if(event->key.key==SDLK_V) {
                        char* pasted=SDL_GetClipboardText();
                        if(pasted){background_editor_text(pasted,false);SDL_free(pasted);}
                    }
                }
            }
            return true;
        }
        if(background_editor && event->type==SDL_EVENT_MOUSE_WHEEL) {
            if(background_rules_mode>=2 && inside(background_rules_rect,mouse_x,mouse_y))pending_action=event->wheel.y>0?625:626;
            else if(inside(background_story_rect,mouse_x,mouse_y))pending_action=event->wheel.y>0?591:592;
            return true;
        }
        if(!confirming_menu && event->type==SDL_EVENT_TEXT_INPUT && name_focused) {
            menu_name_input(event->text.text,false);return true;
        }
        if(!confirming_menu && event->type==SDL_EVENT_MOUSE_WHEEL) {
            if(type==MM_WINDOW_LOAD_GAME || type==MM_WINDOW_SAVE_GAME)pending_action=event->wheel.y>0?560:561;
            else pending_action=event->wheel.y>0?540:541;
            return true;
        }
        if(!confirming_menu && name_focused && event->type==SDL_EVENT_KEY_DOWN) {
            if(event->key.scancode==SDL_SCANCODE_ESCAPE || event->key.scancode==SDL_SCANCODE_RETURN || event->key.scancode==SDL_SCANCODE_TAB) {
                menu_name_focus(false);
                if(type==MM_WINDOW_SAVE_GAME && event->key.scancode==SDL_SCANCODE_RETURN && !event->key.repeat)pending_action=500;
            }
            else if(event->key.scancode==SDL_SCANCODE_BACKSPACE)menu_name_input("",true);
            else if(event->key.scancode==SDL_SCANCODE_A && (event->key.mod&SDL_KMOD_CTRL))name_replace=true;
            return true;
        }
        if(event->type==SDL_EVENT_KEY_DOWN || event->type==SDL_EVENT_KEY_UP) {
            if(event->type==SDL_EVENT_KEY_DOWN && !event->key.repeat) {
                MainMenuWindowType type=mainmenu_ui_window_type_get();
                if(confirming_menu) {
                    if(event->key.scancode==SDL_SCANCODE_ESCAPE || event->key.scancode==SDL_SCANCODE_N) pending_action=451;
                    if(event->key.scancode==SDL_SCANCODE_RETURN || event->key.scancode==SDL_SCANCODE_Y) pending_action=450;
                } else if(event->key.scancode==SDL_SCANCODE_ESCAPE) {
                    if(modern_graphics.deadline) pending_action=416;
                    else if(type==MM_WINDOW_MAINMENU_IN_PLAY || type==MM_WINDOW_MAINMENU_IN_PLAY_LOCKED)
                        pending_action=500+sub_5496C0(type)->num_buttons-1;
                    else if(type!=MM_WINDOW_MAINMENU) pending_action=405;
                } else if(event->key.scancode==SDL_SCANCODE_RETURN && modern_graphics.deadline) pending_action=415;
                else if(type==MM_WINDOW_LOAD_GAME || type==MM_WINDOW_SAVE_GAME) {
                    int selected=sub_5496C0(type)->selected_index;
                    if(event->key.scancode==SDL_SCANCODE_UP && selected>0) {
                        modern_mainmenu_save_select(selected-1);save_page=(selected-1)/8;thumbnail_index=-2;
                        if(type==MM_WINDOW_SAVE_GAME && selected-1==0)menu_save_name_focus();
                    } else if(event->key.scancode==SDL_SCANCODE_DOWN && selected+1<sub_5496C0(type)->cnt) {
                        modern_mainmenu_save_select(selected+1);save_page=(selected+1)/8;thumbnail_index=-2;
                    } else if(event->key.scancode==SDL_SCANCODE_RETURN
                        && (type==MM_WINDOW_SAVE_GAME ? selected>=0 : modern_mainmenu_save_info() && modern_mainmenu_save_info()->version==25))pending_action=500;
                    else if(event->key.scancode==SDL_SCANCODE_PAGEUP)pending_action=560;
                    else if(event->key.scancode==SDL_SCANCODE_PAGEDOWN)pending_action=561;
                } else if(type==MM_WINDOW_PREGEN_CHAR) {
                    if(event->key.scancode==SDL_SCANCODE_LEFT)pending_action=502;
                    if(event->key.scancode==SDL_SCANCODE_RIGHT)pending_action=503;
                    if(event->key.scancode==SDL_SCANCODE_RETURN)pending_action=500;
                } else if(type==MM_WINDOW_NEW_CHAR && event->key.scancode==SDL_SCANCODE_TAB)pending_action=522;
                else if(event->key.scancode==SDL_SCANCODE_PAGEUP)pending_action=540;
                else if(event->key.scancode==SDL_SCANCODE_PAGEDOWN)pending_action=541;
            }
            return true;
        }
        return event->type==SDL_EVENT_MOUSE_WHEEL || event->type==SDL_EVENT_TEXT_INPUT;
    }
    if(event->type==SDL_EVENT_MOUSE_WHEEL && journal) {
        if(event->wheel.y<0 && spread+1<spread_count) spread++;
        if(event->wheel.y>0 && spread>0) spread--;
        return true;
    }
    if(event->type==SDL_EVENT_TEXT_INPUT && searching) {
        if(strlen(search)+strlen(event->text.text)<sizeof(search)) SDL_strlcat(search,event->text.text,sizeof(search));
        dirty=true;spread=0;return true;
    }
    if(event->type==SDL_EVENT_KEY_DOWN || event->type==SDL_EVENT_KEY_UP) {
        bool down=event->type==SDL_EVENT_KEY_DOWN;
        SDL_Scancode key=event->key.scancode;
        if(journal) {
            if(down && !event->key.repeat) {
                if(key==SDL_SCANCODE_ESCAPE || (key==SDL_SCANCODE_SPACE && !searching)) {
                    if(searching) search_focus(false);else pending_action=200;
                } else if(searching && key==SDL_SCANCODE_BACKSPACE) {
                    size_t n=strlen(search);
                    if(n) {do {n--;} while(n>0 && ((unsigned char)search[n]&0xC0)==0x80);search[n]=0;dirty=true;spread=0;}
                } else if(searching && key==SDL_SCANCODE_RETURN) search_focus(false);
                else if(!searching) {
                    if(key_is(KB_JOURNAL,key,event->key.mod)) pending_action=200;
                    if(key==SDL_SCANCODE_RIGHT || key==SDL_SCANCODE_PAGEDOWN) pending_action=205;
                    if(key==SDL_SCANCODE_LEFT || key==SDL_SCANCODE_PAGEUP) pending_action=204;
                }
            }
            return true;
        }
        return handle_binding_event(event);
    }
    return false;
}
// clang-format on

static SDL_Texture* make_material(bool paper)
{
    Uint32 pixels[256*256];
    unsigned noise=0x5A37;
    for(int y=0;y<256;y++) for(int x=0;x<256;x++) {
        noise=noise*1664525u+1013904223u;
        int n=(int)((noise>>24)&15)-7;
        int grain=(int)(7*sin(y*.7+sin(x*.04)*2)+4*sin(y*.13+x*.01));
        int r=paper?217+n:49+n/2+grain;
        int g=paper?202+n:31+n/3+grain/2;
        int b=paper?168+n:21+n/4+grain/3;
        pixels[y*256+x]=0xFF000000u|((Uint32)r<<16)|((Uint32)g<<8)|(Uint32)b;
    }
    return rgba_texture(256,256,pixels);
}

/* Light that is brightest on the border of a rectangle with cut corners and
 * fades over GLOW_SIZE / 4 pixels outside it, faster inside. */
static SDL_Texture* make_glow(void)
{
    Uint32 pixels[GLOW_SIZE * GLOW_SIZE];
    const float spread = GLOW_SIZE / 4, cut = 5;
    for (int y = 0; y < GLOW_SIZE; y++) {
        for (int x = 0; x < GLOW_SIZE; x++) {
            float dx = spread - fminf(x + .5f, GLOW_SIZE - x - .5f);
            float dy = spread - fminf(y + .5f, GLOW_SIZE - y - .5f);
            float distance = fmaxf(fmaxf(dx, dy), (dx + dy + cut) * .7071f);
            float light = distance > 0 ? 1 - distance / spread : 1 + distance / 3;
            light = SDL_clamp(light, 0, 1);
            pixels[y * GLOW_SIZE + x] = (Uint32)(light * light * 165) << 24 | 0xFFB048;
        }
    }
    return rgba_texture(GLOW_SIZE, GLOW_SIZE, pixels);
}

static bool modern_ui_start(void)
{
    modern_health_reset();
    if(SDL_getenv("ARCANUM_LEGACY_UI")) return false;
    if(tig_video_renderer_get(&renderer)!=TIG_OK || tig_video_window_get(&window)!=TIG_OK) return false;
    book_font_data=SDL_LoadFile("modern-ui/Book.ttf",&book_font_size);
    if(!book_font_data) {modern_ui_exit();return false;}
    load_settings();
    key_load();
    modern_pad_init(&gamepad);
    pad_load();
    update_geometry();
    if(!fonts[0].texture || !fonts[1].texture || !fonts[2].texture || !fonts[3].texture
        || !fonts[BUTTON_FONT].texture || !fonts[MENU_BUTTON_FONT].texture) {modern_ui_exit();return false;}
    wood_texture=make_material(false);paper_texture=make_material(true);
    glow_texture = make_glow();
    SDL_Surface* background=SDL_LoadPNG("modern-ui/menu-background.png");
    if(background) {
        menu_background_width=(float)background->w;menu_background_height=(float)background->h;
        menu_background=SDL_CreateTextureFromSurface(renderer,background);
        SDL_DestroySurface(background);
    }
    SDL_Surface* main_menu=SDL_LoadPNG("modern-ui/main-menu.png");
    if(main_menu) {
        main_menu_width=(float)main_menu->w;main_menu_height=(float)main_menu->h;
        main_menu_texture=SDL_CreateTextureFromSurface(renderer,main_menu);
        SDL_DestroySurface(main_menu);
        if(main_menu_texture)SDL_SetTextureScaleMode(main_menu_texture,SDL_SCALEMODE_LINEAR);
    }
    SDL_Surface* single_player=SDL_LoadPNG("modern-ui/single-player.png");
    if(single_player) {
        single_player_width=(float)single_player->w;single_player_height=(float)single_player->h;
        single_player_texture=SDL_CreateTextureFromSurface(renderer,single_player);
        SDL_DestroySurface(single_player);
        if(single_player_texture)SDL_SetTextureScaleMode(single_player_texture,SDL_SCALEMODE_LINEAR);
    }
    SDL_Surface* hud_surface=SDL_LoadPNG("modern-ui/hud-atlas.png");
    if(hud_surface) {
        hud_atlas_width=(float)hud_surface->w;hud_atlas_height=(float)hud_surface->h;
        hud_atlas=SDL_CreateTextureFromSurface(renderer,hud_surface);
        SDL_DestroySurface(hud_surface);
        if(hud_atlas)SDL_SetTextureScaleMode(hud_atlas,SDL_SCALEMODE_LINEAR);
    }
    SDL_Surface* top_bar=SDL_LoadPNG("modern-ui/top-bar.png");
    if(top_bar) {
        top_bar_texture=SDL_CreateTextureFromSurface(renderer,top_bar);
#ifdef ARC_HD_SLICE
        if(top_bar_texture)panel_prepare(renderer,top_bar);
#endif
        SDL_DestroySurface(top_bar);
        if(top_bar_texture)SDL_SetTextureScaleMode(top_bar_texture,SDL_SCALEMODE_LINEAR);
    }
    bottom_bar_load();
    sheet_art_load();
    inventory_rack = panel_texture_load("modern-ui/inventory-rack.png", 1254, 1254,
        modern_inventory_rack_png, modern_inventory_rack_png_size);
    pad_marks = panel_texture_load("modern-ui/gamepad-buttons.png", 2016, 384,
        modern_gamepad_buttons_png, modern_gamepad_buttons_png_size);
    pad_wheel_load();
    confirmation_load();
    SDL_Surface* play_panel=SDL_LoadPNG("modern-ui/play-panel.png");
    if(play_panel) {
        play_panel_texture=SDL_CreateTextureFromSurface(renderer,play_panel);
        SDL_DestroySurface(play_panel);
        if(play_panel_texture)SDL_SetTextureScaleMode(play_panel_texture,SDL_SCALEMODE_LINEAR);
    }
    inventory_actions_texture = panel_texture_load("modern-ui/inventory-actions.png", 0, 0,
        modern_inventory_actions_png, modern_inventory_actions_png_size);
    SDL_Surface* controls=SDL_LoadPNG("modern-ui/control-icons.png");
    if(controls) {
        control_icons_texture=SDL_CreateTextureFromSurface(renderer,controls);
        SDL_DestroySurface(controls);
        if(control_icons_texture) {
            SDL_SetTextureScaleMode(control_icons_texture,SDL_SCALEMODE_LINEAR);
            SDL_SetTextureBlendMode(control_icons_texture,SDL_BLENDMODE_BLEND);
        }
    }
    SDL_Surface* skill_icons=SDL_LoadPNG("modern-ui/skill-icons.png");
    if(skill_icons) {
        skill_icons_texture=SDL_CreateTextureFromSurface(renderer,skill_icons);
        SDL_DestroySurface(skill_icons);
        if(skill_icons_texture)SDL_SetTextureScaleMode(skill_icons_texture,SDL_SCALEMODE_LINEAR);
    }
    mes_load("mes\\OptionsOffOn.mes",&option_boolean_file);
    zoom_started = zoom_pending = in_game = false;
    mes_load("mes\\OptionsCombatMode.mes",&combat_mode_file);
    enabled=true;
    combat_tactical_enable();
    if(SDL_getenv("ARCANUM_UI_SELFTEST")) verify_text_layout();
#ifdef ARC_HD_SLICE
    tig_video_world_layers(render_overlay, render_cursor);
#endif
    tig_video_set_overlay(render_overlay);
    tig_video_set_cursor_overlay(render_cursor);
    tig_message_set_native_filter(handle_event);
    tig_debug_printf("Arcanum Modern: native interface initialized.\n");
    tig_font_set_text_backend(&classic_text_backend);
    return true;
}
// clang-format on

bool modern_ui_init(void)
{
    if (modern_ui_start()) return true;
    classic_text_start();
    return false;
}

bool modern_ui_enabled(void) {return enabled;}
bool modern_ui_take_pause_request(void) {bool requested=pad_pause_request;pad_pause_request=false;return requested;}
void modern_ui_gamepad_barrier(void) {modern_pad_barrier(&gamepad);}

typedef struct FollowWalk {
    int64_t pc, destination, start_tile;
    int direction;
    bool tapped;
    bool stick; /* The gamepad stick owns this walk; otherwise the movement keys do. */
    AnimID id;
} FollowWalk;

/* Log only routing changes and path attempts, never names, positions or save data. */
static void follow_walk_log(const char* event,int64_t actor,int direction,unsigned held,unsigned taps,int outcome)
{
    int saved_errno=errno;
    FILE* log=fopen("ArcanumModern/follow-input.log","ab+");
    if(log){
        fseek(log,0,SEEK_END);
        if(ftell(log)>=1024*1024){
            fclose(log);log=NULL;
            if(remove("ArcanumModern/follow-input.previous.log")==0 || errno==ENOENT){
                if(rename("ArcanumModern/follow-input.log","ArcanumModern/follow-input.previous.log")==0)
                    log=fopen("ArcanumModern/follow-input.log","ab");
            }
        }
        if(log){
            fprintf(log,"ticks_ms=%llu event=%s actor=%llu hero=%llu direction=%d held=%u taps=%u outcome=%d\n",
                (unsigned long long)SDL_GetTicks(),event,(unsigned long long)actor,
                (unsigned long long)player_get_local_pc_obj(),direction,held,taps,outcome);
            fclose(log);
        }
    }
    errno=saved_errno;
}

static FollowWalk follow_walk;

static bool follow_walk_find_id(int64_t obj, AnimID* out)
{
    int prev = -1;
    for (int slot = anim_find_first(obj); slot != -1 && slot != prev; slot = anim_find_next(slot, obj)) {
        prev = slot;
        AnimRunInfo* run = &anim_run_info[slot];
        if ((run->flags & 0x01) != 0 && run->anim_obj == obj
            && (run->goals[0].type == AG_MOVE_TO_TILE || run->goals[0].type == AG_RUN_TO_TILE)) {
            *out = run->id;
            return true;
        }
    }
    return false;
}

static AnimRunInfo* follow_walk_animation(void)
{
    AnimRunInfo* run;
    if (!follow_walk.pc || !anim_id_to_run_info(&follow_walk.id,&run)
        || run->anim_obj!=follow_walk.pc
        || (run->goals[0].type!=AG_MOVE_TO_TILE && run->goals[0].type!=AG_RUN_TO_TILE)
        || run->goals[0].params[AGDATA_TARGET_TILE].loc!=follow_walk.destination) return NULL;
    return run;
}

/* The stick and the movement keys share one record, so a live record alone does
 * not tell who is steering. A click or a map route goes elsewhere or in a
 * run of its own, so it does not match the record. */
static bool follow_walk_steered_by_stick(int64_t actor)
{
    return follow_walk.stick && follow_walk.pc == actor && follow_walk_animation();
}

static void follow_walk_stop(void)
{
    AnimRunInfo* run = follow_walk_animation();
    if (run && obj_handle_is_valid(follow_walk.pc)) {
        AnimPath* path = &run->path;
        if (!tig_net_is_active()) {
            int64_t loc = obj_field_int64_get(follow_walk.pc, OBJ_F_LOCATION);
            int offset_x = obj_field_int32_get(follow_walk.pc, OBJ_F_OFFSET_X);
            int offset_y = obj_field_int32_get(follow_walk.pc, OBJ_F_OFFSET_Y);
            bool in_step = run->current_goal >= 0
                && run->goals[run->current_goal].type == AG_ATTEMPT_MOVE
                && (run->flags & 0x10) != 0
                && (path->flags & 0x01) == 0
                && path->curr >= 0 && path->curr < path->max
                && path->max <= (int)sizeof(path->rotations);
            bool near_center = abs(offset_x) <= 12 && abs(offset_y) <= 12
                && ((path->flags & 0x02) == 0 || run->extra_target_tile == 0 || loc == run->extra_target_tile);
            bool moved = follow_walk.start_tile != 0 && loc != follow_walk.start_tile;
            if (!follow_walk.tapped && moved && (!in_step || near_center)) {
                follow_walk_log("stop-cancel", follow_walk.pc, follow_walk.direction,
                    (unsigned)path->curr, (unsigned)path->max, in_step ? 1 : 0);
                anim_interrupt(&run->id, PRIORITY_3);
            } else if (in_step) {
                int64_t stop = loc;
                if (run->extra_target_tile != 0) {
                    stop = run->extra_target_tile;
                } else if ((path->flags & 0x02) == 0) {
                    if (!location_in_dir(loc, path->rotations[path->curr], &stop)) stop = loc;
                }
                path->max = path->curr + 1;
                path->flags &= ~0x04;
                path->field_F0 = stop;
                for (int g = 0; g <= run->current_goal; g++) {
                    run->goals[g].params[AGDATA_TARGET_TILE].loc = stop;
                }
                follow_walk_log("stop-trunc", follow_walk.pc, follow_walk.direction,
                    (unsigned)path->curr, (unsigned)path->max, (int)location_dist(loc, stop));
            } else {
                int64_t stop = loc;
                if (!location_in_dir(loc, follow_walk.direction, &stop)) stop = loc;
                if (stop != follow_walk.destination) anim_goal_move_to_tile(follow_walk.pc, stop);
            }
        } else {
            int64_t stop = path->field_E8;
            if (stop && path->curr >= 0 && path->curr < path->max && path->max <= (int)sizeof(path->rotations)) {
                for (int i = 0; i <= path->curr; i++)
                    location_in_dir(stop, path->rotations[i], &stop);
            } else {
                int64_t tile = obj_field_int64_get(follow_walk.pc, OBJ_F_LOCATION);
                if (!location_in_dir(tile, follow_walk.direction, &stop)) stop = tile;
            }
            if (stop != follow_walk.destination) anim_goal_move_to_tile(follow_walk.pc, stop);
        }
    }
    follow_walk.pc = 0;
    follow_walk.stick = false;
    follow_walk.tapped = false;
    follow_walk.start_tile = 0;
}

static float pad_stick_angle(ModernPadVector stick)
{
    const float two_pi = 6.28318530718f;
    float angle = atan2f(stick.x, -stick.y);
    if (angle < 0.0f) angle += two_pi;
    return angle;
}

/* Even headings follow one native direction. Odd headings aim between two
 * neighbours. Keep a wider band around the eight straight runs. */
static int pad_heading(float angle, int previous)
{
    const float step = 0.3926990817f; /* 22.5 degrees */
    /* Enter a native heading within 13.5 degrees. Stay in it to 16.6
     * degrees, or within 12 degrees of an intermediate heading. */
    if (previous >= 0) {
        float diff = remainderf(angle - previous * step, 16 * step);
        if (fabsf(diff) <= ((previous & 1) ? 0.21f : 0.29f)) return previous;
    }
    int nearest = (int)floorf(angle / (2 * step) + 0.5f);
    float diff = angle - nearest * (2 * step);
    return (2 * nearest + (diff > 0.235f) - (diff < -0.235f) + 16) % 16;
}

static int64_t pad_stride_end(AnimRunInfo* run, int64_t tile)
{
    if (!run || run->current_goal < 0 || run->goals[run->current_goal].type != AG_ATTEMPT_MOVE
        || !(run->flags & 0x10) || (run->path.flags & 1) || run->path.curr < 0
        || run->path.curr >= run->path.max || run->path.max > (int)sizeof(run->path.rotations)) return tile;
    if (run->extra_target_tile) return run->extra_target_tile;
    int64_t next;
    if (!(run->path.flags & 2) && location_in_dir(tile, run->path.rotations[run->path.curr], &next)) return next;
    return tile;
}

/* Reject detours. An intermediate target combines equal
 * numbers of steps in the two bordering directions. */
static bool pad_preview(int64_t actor, int64_t from, int heading, int steps, int64_t* dest, int* first)
{
    int a = heading / 2, b = ((heading + 1) / 2) & 7;
    int split = a == b ? 0 : steps / 2;
    int64_t mid;
    AnimPath path;
    if (!location_in_range(from, a, steps - split, &mid)
        || !location_in_range(mid, b, split, dest)
        || !anim_preview_from_tile(actor, from, *dest, &path) || path.max != steps) return false;
    for (int i = 0; i < steps; i++) {
        if (path.rotations[i] != a && path.rotations[i] != b) return false;
    }
    *first = path.rotations[0];
    return true;
}

static bool pad_walk_tick(void)
{
    static bool walking,running;
    static int active_heading = -1, routed_heading = -1;
    static int64_t active_actor;
    static float angle;
    static Uint64 sample_time;
    static Uint64 retry_at;
    static Uint64 slow_since;
    static float prev_stick_len;
    ModernPadVector stick=gamepad.left;
    bool allowed=gamepad.enabled && gamepad.active && gamepad.focused && pad_world_ready()
        && !pad_radial && !tactical_active() && (intgame_mode_get()==INTGAME_MODE_MAIN || pad_aiming());
    int64_t actor=follow_control_actor();
    if (walking && actor != active_actor) {
        follow_walk_stop();
        walking = false;
        running = false;
        slow_since = 0;
        retry_at = 0;
    }
    active_actor = actor;
    if(!allowed || !stick.length || !actor || !critter_is_active(actor)) {
        if(walking){follow_walk_log("pad-stop",actor,-1,0,0,allowed);follow_walk_stop();}
        walking = false;
        running = false;
        slow_since = 0;
        retry_at = 0;
        prev_stick_len = 0.0f;
        return false;
    }
    Uint64 now = SDL_GetTicks();
    bool snapping_back = walking && (prev_stick_len - stick.length > 0.15f) && stick.length < 0.70f;
    prev_stick_len = stick.length;
    if (snapping_back) {
        if (running && stick.length <= 0.48f && !slow_since) slow_since = now;
        return true;
    }
    bool can_run = critter_encumbrance_level_get(actor) < 4;
    bool run;
    if (!can_run) {
        run = false;
        slow_since = 0;
    } else if (walking && running) {
        if (stick.length > 0.48f) {
            run = true;
            slow_since = 0;
        } else {
            if (!slow_since) slow_since = now;
            if (now - slow_since < 160) {
                /* Hold current run while stick may be springing back to center;
                 * do not switch to walk or extend the path. */
                return true;
            }
            run = false;
            slow_since = 0;
        }
    } else if (walking) {
        run = stick.length >= 0.72f;
        slow_since = 0;
    } else {
        run = stick.length >= 0.65f;
        slow_since = 0;
    }
    const float sector = 0.7853981634f;
    float raw = pad_stick_angle(stick);
    float delta = remainderf(raw - angle, 8 * sector);
    /* Smooth small running corrections in time, not frames. Large intentional
     * turns, releases and the first input on another actor respond immediately. */
    if (walking && running && run && fabsf(delta) < 0.65f) {
        angle += delta * (1.0f - expf(-(float)(now - sample_time) / 42.0f));
        if (angle < 0) angle += 8 * sector;
        if (angle >= 8 * sector) angle -= 8 * sector;
    } else {
        angle = raw;
    }
    sample_time = now;
    int heading = pad_heading(angle, walking ? active_heading : -1);
    int dir = ((int)floorf(angle / sector + 0.5f)) & 7;
    int64_t prev_start = (walking && follow_walk.pc == actor) ? follow_walk.start_tile : 0;
    if (walking && running != run) {
        modern_pad_log("stick-motion", modern_follow_camera_active(), run);
        follow_walk_log("pad-route", actor, dir, 0, 0, run);
        follow_walk_stop();retry_at=0;
    }
    if (!walking || heading != active_heading) {
        if (walking) modern_pad_log("stick-turn", active_heading, heading);
        retry_at = 0;
    }
    walking = true;
    running = run;
    active_heading = heading;
    if(now<retry_at)return true;
    int64_t tile=obj_field_int64_get(actor,OBJ_F_LOCATION);
    AnimRunInfo* motion = follow_walk.pc == actor ? follow_walk_animation() : NULL;
    int64_t from = pad_stride_end(motion, tile);
    /* Renew a four-step mixed route after a pair. Renewing after three
     * repeatedly drops its last step and biases long runs towards an axis. */
    if (motion && routed_heading == heading && location_dist(from, follow_walk.destination) > 2) {
        follow_walk.stick = true; /* The stick may keep a route the keys began. */
        return true;
    }
    retry_at = now + 80;
    int side = remainderf(angle - dir * sector, 8 * sector) >= 0 ? 1 : -1;
    const int candidates[] = { heading, 2 * dir, 2 * ((dir + side + 8) & 7), 2 * ((dir - side + 8) & 7) };
    for (int c = (heading & 1) ? 0 : 1; c < 4; c++) {
        int route = candidates[c];
        int max_steps = c == 0 ? 4 : (route == heading ? 6 : 3);
        for (int steps = max_steps; steps > 0; steps -= c == 0 ? 2 : 1) {
            int64_t destination;
            int try_dir;
            if (!pad_preview(actor, from, route, steps, &destination, &try_dir)) continue;
            if (destination == follow_walk.destination && follow_walk_animation()) {
                follow_walk.stick = true;
                return true;
            }
            bool moved = run ? anim_goal_run_to_tile(actor, destination) : anim_goal_walk_to_tile(actor, destination);
            follow_walk_log("pad-path", actor, try_dir, 0, 0, moved);
            if (moved && (follow_walk_find_id(actor, &follow_walk.id) || sub_423300(actor, &follow_walk.id))) {
                routed_heading = route;
                follow_walk.start_tile = prev_start ? prev_start : tile;
                follow_walk.pc = actor;
                follow_walk.destination = destination;
                follow_walk.direction = try_dir;
                follow_walk.tapped = false;
                follow_walk.stick = true;
                modern_map_route_cancel_tracking();
            }
            return true;
        }
    }
    // The last stride before an obstacle is still the stick's until its tile is entered.
    if (motion && from == follow_walk.destination && tile != from) return true;
    follow_walk_log("pad-blocked", actor, dir, 0, 0, 0);
    follow_walk_stop();return true;
}

static void follow_walk_tick(void)
{
    static Uint64 retry_at;
    static int previous_direction=-1;
    static int64_t previous_actor;
    if (pad_walk_tick()) {
        follow_walk_taps = 0;
        previous_direction = -1;
        previous_actor = 0;
        retry_at = 0;
        return;
    }
    int64_t pc=follow_control_actor();
    unsigned held=0,taps=follow_walk_taps;
    follow_walk_taps=0;
    int direction=-1;
    if (modern_follow_camera_active() && modern_camera_enabled() && intgame_mode_get()==INTGAME_MODE_MAIN) {
        const int keys[]={SDL_SCANCODE_W,SDL_SCANCODE_A,SDL_SCANCODE_S,SDL_SCANCODE_D};
        for(int i=0;i<4;i++)if(modern_camera_key(keys[i]))held|=1U<<i;
        unsigned input=held ? held : taps;
        int x=((input & 8)!=0)-((input & 2)!=0);
        int y=((input & 4)!=0)-((input & 1)!=0);
        static const int directions[3][3]={{7,0,1},{6,-1,2},{5,4,3}};
        direction=directions[y+1][x+1];
    }
    if (direction!=previous_direction || pc!=previous_actor) {
        if(direction>=0 || previous_direction>=0)follow_walk_log("route",pc,direction,held,taps,0);
        follow_walk_stop();
        previous_actor=pc;
        previous_direction=direction;
        retry_at=0;
    }
    if (direction<0)return;
    if (!pc || !critter_is_active(pc)) {follow_walk_stop();return;}
    int64_t tile=obj_field_int64_get(pc,OBJ_F_LOCATION);
    if (follow_walk_animation() && location_dist(tile,follow_walk.destination)>2)return;
    Uint64 now=SDL_GetTicks();
    if (now<retry_at)return;
    retry_at=now+100;
    // Give the native walker a continuous straight path. Renew it before
    // the last tile, when the engine would otherwise return to its idle pose.
    for (int steps=held ? 8 : 1; steps>0; --steps) {
        int64_t destination;
        AnimPath path;
        if (!location_in_range(tile,direction,steps,&destination)
            || !anim_preview_path(pc,destination,false,&path) || path.max>steps)continue;
        bool straight=true;
        for (int i=0;i<path.max;i++)if(path.rotations[i]!=direction)straight=false;
        if (!straight)continue;
        if (destination==follow_walk.destination && follow_walk_animation())return;
        bool moved = anim_goal_move_to_tile(pc, destination)
            && (follow_walk_find_id(pc, &follow_walk.id) || sub_423300(pc, &follow_walk.id));
        follow_walk_log("path",pc,direction,held,taps,moved);
        if (moved) {
            if (follow_walk.pc != pc) follow_walk.start_tile = tile;
            follow_walk.pc=pc;
            follow_walk.direction=direction;
            follow_walk.destination=destination;
            follow_walk.tapped = (held == 0);
            follow_walk.stick = false;
        }
        return;
    }
    follow_walk_log("blocked",pc,direction,held,taps,0);
}

// clang-format off
void modern_ui_tick(void)
{
    /* The menu tick below already synchronizes the raster. */
    if (enabled) in_game = true;
    modern_ui_menu_tick();
    modern_map_route_tick();
    /* A turn change can clear pending actor commands, but the mode switch
     * belongs to the whole encounter, even during an enemy's action. */
    if(pending_action==1112){pending_action=-1;activate(1112);}
    tactical_tick();
    follow_walk_tick();
#ifdef ARC_HD_SLICE
    if(graphics_key && graphics_key_context())toggle_graphics();
    graphics_key=false;
#endif
    if(pending_action==999 && tactical_active())pending_action=-1;
    if(pending_action==999) {
        pending_action=-1;
        if(journal) logbook_ui_close();
        enabled=!enabled;
        tig_video_set_cursor_overlay(enabled ? render_cursor : NULL);
        tig_window_invalidate_rect(NULL);
        modern_map_action(8);
        if(!enabled) {modern_intgame_hud_hide(false);hud=false;}
    }
    world_zoom_sync();
    modern_sleep_sync(enabled);
    modern_fate_sync(enabled);
    modern_bubbles_sync(enabled);
    modern_written_sync(enabled);
    if(!enabled) {modern_followers_sync(false);return;}
    in_game=true;
    item_menu_tick();
    panels_tick();
    if(pending_action>=0) {int action=pending_action;pending_action=-1;activate(action);}
    bool active=visible();
    hud=active && !intgame_is_compact_interface()
        /* Dialogue choices live in the world window, independently of the bars.
         * Keep our HUD when an NPC starts talking (including the opening scene).
         */
        && (intgame_mode_get()==INTGAME_MODE_MAIN || intgame_mode_get()==INTGAME_MODE_DIALOG || intgame_mode_get()==INTGAME_MODE_SPELL || intgame_mode_get()==INTGAME_MODE_SKILL || intgame_mode_get()==INTGAME_MODE_ITEM || journal)
        && iso_interface_window_get()==ROTWIN_TYPE_MSG;
    modern_intgame_hud_hide(hud || journal || native_panel());
    if(hud && !journal && !native_panel() && !mainmenu_ui_is_active() && intgame_mode_get()==INTGAME_MODE_MAIN)
        modern_intgame_cursor_sync();
    party_tick();
}
// clang-format on

void modern_ui_journal_open(void)
{
    journal=true;spread=0;dirty=true;search[0]=0;quest_filter=0;
    journal_favorites = journal_favorites_default;
    tig_mouse_set_button(TIG_MOUSE_BUTTON_LEFT,false);
}

void modern_ui_journal_close(void)
{
    journal=false;search_focus(false);dirty=true;
}

void modern_ui_message(const char* text)
{
    if(!enabled || !text || !*text) return;
    from_game(text,message_text,sizeof(message_text));message_time=SDL_GetTicks();
    for(char* p=message_text;*p;p++) if(*p=='\n' || *p=='\r') *p=' ';
}

// clang-format off
void modern_ui_exit(void)
{
    modern_hd_download_stop();
    classic_text_exit();
    save_directory_shutdown();
    modern_pad_exit(&gamepad);
    modern_health_reset();
    tutorial_exit();
    SDL_SetAtomicInt(&portrait_picker.alive,0);
    if(SDL_GetAtomicInt(&portrait_picker.state)==2) {
        SDL_free(portrait_picker.path);portrait_picker.path=NULL;SDL_SetAtomicInt(&portrait_picker.state,0);
    }
    portrait_editor_close();
    tactical_portraits_clear();
    if(combat_mode_file!=MES_FILE_HANDLE_INVALID){mes_unload(combat_mode_file);combat_mode_file=MES_FILE_HANDLE_INVALID;}
    if(option_boolean_file!=MES_FILE_HANDLE_INVALID){mes_unload(option_boolean_file);option_boolean_file=MES_FILE_HANDLE_INVALID;}
    modern_graphics_cancel();
    SDL_free(ui_translation_data);
    ui_translation_data = NULL;
    ui_translation_count = 0;
    ui_translation_loaded = false;
    tig_video_set_overlay(NULL);tig_video_set_cursor_overlay(NULL);tig_message_set_native_filter(NULL);
    for(int i=0;i<FONT_COUNT;i++) {SDL_DestroyTexture(fonts[i].texture);fonts[i].texture=NULL;}
    for(int i=0;i<art_count;i++) if(arts[i].texture)SDL_DestroyTexture(arts[i].texture);
    art_count=0;
    art_png_bytes=0;
    SDL_DestroyTexture(wood_texture);SDL_DestroyTexture(paper_texture);
    SDL_DestroyTexture(glow_texture);
    glow_texture = NULL;
    SDL_DestroyTexture(menu_background);menu_background=NULL;
    SDL_DestroyTexture(main_menu_texture);main_menu_texture=NULL;
    SDL_DestroyTexture(single_player_texture);single_player_texture=NULL;
#ifdef ARC_HD_SLICE
    panel_release();
#endif
    SDL_DestroyTexture(top_bar_texture);top_bar_texture=NULL;
    SDL_DestroyTexture(bottom_bar_texture);bottom_bar_texture=NULL;
    for(int i=0;i<2;i++){SDL_DestroyTexture(bottom_bar_liquid[i]);bottom_bar_liquid[i]=NULL;}
    SDL_DestroyTexture(confirmation_texture);confirmation_texture=NULL;
    SDL_DestroyTexture(pad_marks);pad_marks=NULL;
    SDL_DestroyTexture(pad_wheel_texture);pad_wheel_texture=NULL;
    pad_silhouette_reset();
    follow_render_clear();
    SDL_DestroyTexture(hud_atlas);hud_atlas=NULL;drawing_hud=false;
    SDL_DestroyTexture(play_panel_texture);play_panel_texture=NULL;drawing_play_panel=false;
    sheet_art_release();
    SDL_DestroyTexture(inventory_rack);inventory_rack=NULL;
    SDL_DestroyTexture(skill_icons_texture);skill_icons_texture=NULL;
    SDL_DestroyTexture(control_icons_texture);control_icons_texture=NULL;
    map_exits_clear();
    SDL_DestroyTexture(map_texture);map_texture=NULL;
    map_cache_clear();world_map_clear();
    SDL_DestroyTexture(inventory_actions_texture);inventory_actions_texture=NULL;
    SDL_DestroyTexture(portrait_texture);portrait_texture=NULL;portrait_number=-1;
    for (size_t i = 0; i < SDL_arraysize(hd_portraits); i++) {
        SDL_DestroyTexture(hd_portraits[i].texture);
        hd_portraits[i] = (HdPortrait){0};
    }
    hd_portrait_clock = 0;
    SDL_DestroyTexture(save_texture);save_texture=NULL;thumbnail_index=-2;
    wood_texture=paper_texture=NULL;
    SDL_free(book_font_data);
    book_font_data=NULL;
    floating_font_source=NULL;
    free(lines);lines=NULL;line_count=line_capacity=0;
    enabled=false;
}
// clang-format on

/* Optional QA captures exercise the real journal at native display resolutions. */
static void capture_reviews(void)
{
    const char* directory=SDL_getenv("ARCANUM_UI_CAPTURE_DIR");
    SDL_Surface* background=SDL_RenderReadPixels(renderer,NULL);
    if(!background) {captured=true;return;}
    SDL_Texture* bg=SDL_CreateTextureFromSurface(renderer,background);
    SDL_DestroySurface(background);
    if(!bg) {captured=true;return;}
    SDL_Texture* previous=SDL_GetRenderTarget(renderer);
    int ow,oh;SDL_RendererLogicalPresentation mode;
    SDL_GetRenderLogicalPresentation(renderer,&ow,&oh,&mode);
    const int sizes[][2]={{1920,1080},{2560,1440},{3840,2160},{1280,1024}};
    capturing=true;
    for(int i=0;i<4;i++) {
        int w=sizes[i][0],h=sizes[i][1];
        SDL_Texture* target=SDL_CreateTexture(renderer,SDL_PIXELFORMAT_ARGB8888,SDL_TEXTUREACCESS_TARGET,w,h);
        if(!target) continue;
        SDL_SetRenderTarget(renderer,target);
        SDL_SetRenderLogicalPresentation(renderer,w,h,SDL_LOGICAL_PRESENTATION_DISABLED);
        SDL_RenderTexture(renderer,bg,NULL,NULL);
        render_overlay(renderer);
        SDL_Surface* result=SDL_RenderReadPixels(renderer,NULL);
        if(result) {
            char path[1024];snprintf(path,sizeof(path),"%s/journal-%dx%d.bmp",directory,w,h);
            SDL_SaveBMP(result,path);SDL_DestroySurface(result);
            tig_debug_printf("Modern UI capture: %dx%d, %d journal lines, %d spreads\n",w,h,(int)line_count,spread_count);
        }
        SDL_SetRenderTarget(renderer,previous);
        SDL_DestroyTexture(target);
    }
    SDL_SetRenderLogicalPresentation(renderer,ow,oh,mode);
    SDL_DestroyTexture(bg);
    capturing=false;captured=true;dirty=true;
}

/* Verify encoding, accent-insensitive search and lossless wrapping at each width. */
static void verify_text_layout(void)
{
    char converted[128],normalized[128];
    const char* sample_text = "Une quête, une clé.";
    const char* expected = "une quete, une cle.";
    if (game_encoding == GAME_TEXT_CP1251) {
        sample_text = "ҐЄІЇ Ёж";
        expected = "ґєії ёж";
    } else if (game_encoding == GAME_TEXT_CP1250 || game_encoding == GAME_TEXT_UTF8) {
        sample_text = "Příliš žluťoučký kůň Łódź";
        expected = "prilis zlutoucky kun lodz";
    }
    char encoded[128];
    to_game(sample_text, encoded, sizeof(encoded));
    from_game(encoded, converted, sizeof(converted));
    fold_search(converted, normalized, sizeof(normalized));
    if (strcmp(converted, sample_text) || strcmp(normalized, expected)) {
        tig_debug_printf("MODERN UI TEST FAILED: encoding/search\n");
        exit(EXIT_FAILURE);
    }
    char sample[12000],original[12000],rejoined[12000];
    SDL_strlcpy(sample,"1 janvier 1885\n",sizeof(sample));
    for (int i = 0; i < 60; i++) {
        SDL_strlcat(sample, sample_text, sizeof(sample));
        SDL_strlcat(sample, " ", sizeof(sample));
    }
    for(int i=0;i<400;i++) SDL_strlcat(sample,"w",sizeof(sample));
    SDL_strlcat(sample," fin.",sizeof(sample));
    size_t k=0;
    for(const char* p=sample;*p;p++) if(*p!=' ' && *p!='\n' && *p!='\r') original[k++]=*p;
    original[k]=0;
    float saved_width=text_width;
    const float widths[]={180,260,360,480};
    for(int w=0;w<4;w++) {
        text_width=widths[w];line_count=0;wrap_text(sample,0,true);k=0;
        for(size_t i=0;i<line_count;i++) {
            if(text_measure(lines[i].heading?0:1,lines[i].text)>text_width+.01f) {
                tig_debug_printf("MODERN UI TEST FAILED: line overflow\n");exit(EXIT_FAILURE);
            }
            for(const char* p=lines[i].text;*p;p++) if(*p!=' ') rejoined[k++]=*p;
        }
        rejoined[k]=0;
        if(strcmp(original,rejoined)!=0) {
            tig_debug_printf("MODERN UI TEST FAILED: text lost during wrapping\n");exit(EXIT_FAILURE);
        }
    }
    text_width=saved_width;line_count=0;dirty=true;
    tig_debug_printf("MODERN UI TEST PASS: encoding, search normalization, lossless wrapping at 4 widths\n");
}

#include "modern_map_startup.inc"
