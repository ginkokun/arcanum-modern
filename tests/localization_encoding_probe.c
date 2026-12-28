/* MRV-735: software renderer with a distinct synthetic pixel per atlas slot.
 * No font, window, donor data or production language-pack loader. */
#include "../source/third_party/stb/stb_truetype.h"
#include "game/modern_progression.h"
#include "ui/modern_encoding.h"
#include "ui/modern_glyphs.h"
#include <assert.h>
#include <stdio.h>

static bool follow_camera, skip_map_generation, skip_hd_offer, settings_loaded;
static int hd_presets_offered;
enum { MODERN_HD_PRESETS = 3 };
static bool inventory_compare, memos_visible, map_exits_visible, journal_favorites_default;
static int text_scale, button_scale;
static ProgressionRules config;
ProgressionRules modern_progression_rules(bool defaults)
{
    assert(defaults);
    return config;
}
void modern_progression_set_rules(ProgressionRules rules, bool defaults)
{
    assert(defaults);
    config = rules;
}
static char configured_encoding[32];
static const char* encoding_source;
static SDL_Renderer* renderer;
#include "display.inc"

static void check_display(const char* label, const char* expected)
{
    SDL_Surface* surface = SDL_CreateSurface(32, 1, SDL_PIXELFORMAT_ARGB8888);
    assert(surface);
    renderer = SDL_CreateSoftwareRenderer(surface);
    assert(renderer);
    NativeFont* font = &fonts[0];
    font->density = 1;
    int points[GLYPH_COUNT];
    glyph_points(points);
    Uint32 atlas[GLYPH_COUNT];
    for (int i = 0; i < GLYPH_COUNT; ++i) {
        font->glyphs[i] = (stbtt_packedchar){.x0=i, .x1=i+1, .y1=1, .xoff2=1, .yoff2=1, .xadvance=1};
        atlas[i] = 0xff000000u + points[i];
    }
    font->texture = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_ARGB8888,
                                      SDL_TEXTUREACCESS_STATIC, GLYPH_COUNT, 1);
    assert(font->texture && SDL_UpdateTexture(font->texture, NULL, atlas, sizeof(atlas)));
    text_draw(0, label, 0, 0, (SDL_Color){255, 255, 255, 255});
    assert(SDL_RenderPresent(renderer));
    int n = 0;
    while (*expected) {
        Uint32 c = SDL_StepUTF8(&expected, NULL);
        /* Independent Unicode oracle for these all-Cyrillic samples. */
        assert(c >= 0x400 && c <= 0x491 && n < surface->w);
        assert(((Uint32*)surface->pixels)[n] == 0xff000000u + c);
        n++;
    }
    assert(n > 0 && n < surface->w && ((Uint32*)surface->pixels)[n] == 0);
    SDL_DestroyTexture(font->texture);
    SDL_DestroyRenderer(renderer);
    SDL_DestroySurface(surface);
}

int main(int argc, char** argv)
{
    assert(argc == 6 && SDL_Init(0));
    const char* ini = "modern-ui/settings.ini";
    FILE* file = fopen(ini, "w");
    assert(file && fputs("GameEncoding=windows-1251\n", file) >= 0 && !fclose(file));
    load_settings();
    assert(settings_loaded && game_encoding == GAME_TEXT_CP1251 && !strcmp(encoding_source, "settings"));
    assert(SDL_setenv_unsafe("ARCANUM_GAME_ENCODING", "utf8", 1) == 0);
    load_settings();
    assert(game_encoding == GAME_TEXT_UTF8 && !strcmp(encoding_source, "environment"));
    save_settings();
    assert(SDL_unsetenv_unsafe("ARCANUM_GAME_ENCODING") == 0);
    load_settings();
    assert(game_encoding == GAME_TEXT_CP1251);
    const char* label = !strcmp(argv[1], "tsv") ? argv[2] : game_text(argv[2]);
    assert(!strcmp(label, argv[3]));
    check_display(label, argv[3]);
    char haystack[64], needle[64], name[24];
    fold_search(label, haystack, sizeof(haystack));
    fold_search(argv[4], needle, sizeof(needle));
    assert(!strcmp(haystack, argv[4]) && *needle && strstr(haystack, needle));
    fold_search("Ъ", needle, sizeof(needle));
    assert(!strstr(haystack, needle));
    /* Journal matching preserves Unicode letters even if the atlas cannot draw them. */
    fold_search("Ё中", haystack, sizeof(haystack));
    fold_search("?", needle, sizeof(needle));
    assert(!strcmp(haystack, "ё中") && !strstr(haystack, needle));
    to_game(label, name, sizeof(name));
    assert(!strcmp(name, argv[5]) && !strcmp(game_text(name), argv[3]));
    assert(!remove(ini));
    load_settings();
    assert(game_encoding == GAME_TEXT_CP1252 && !strcmp(encoding_source, "default"));
    assert(!strcmp(game_text("Cl\xe9"), "Clé"));
    SDL_Quit();
    return 0;
}
