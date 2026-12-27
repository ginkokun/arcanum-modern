#!/usr/bin/env python3
"""Check that the Classic character sheet keeps long UTF-8 names intact and inside its window."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
ui = root / 'source/src/ui'
source = (ui / 'charedit_ui.c').read_text(encoding='utf-8')
objects = (root / 'source/src/game/object.c').read_text(encoding='utf-8')
classic = (ui / 'modern_classic_text.inc').read_text(encoding='utf-8')
floating = (ui / 'modern_floating_text.inc').read_text(encoding='utf-8')


def function(name, text=source):
    match = re.search(r'^(?:static )?\w+ ' + name + r'\([^;{]*\)\n\{', text, re.M)
    return text[match.start():text.index('\n}', match.start()) + 2] + '\n' if match else ''


# The technology panel also draws art and buttons. Take only its text buffers
# and the loop that builds the component lines.
tech = function('charedit_refresh_tech_win')
buffers = '\n'.join(re.findall(r'^    (?:char (?:str|components|products)\[.*|int max_width);$', tech, re.M))
assert buffers.count('char ') >= 2
end = tech.index('    if (next_degree > degree) {')
start = tech.rindex('    }\n', 0, tech.index('schematic_ui_learned_schematic_product_name')) + 6
lines = tech[start:end]
# The panel heading, up to where it is drawn.
start = tech.rindex('    snprintf(', 0, tech.index('tech_discipline_name_get'))
heading = tech[start:tech.index('    sub_55B880(', start)]
window = '' if 'tig_window_data' in lines else '    tig_window_data(charedit_tech_win, &window_data);\n'
assert 'icon_font.width' not in heading or 'tig_font_measure(&icon_font)' in tech[:start]

code = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAX_STRING 2000
#define GRAVITY_CENTER_HORIZONTAL 1
#define GRAVITY_CENTER_VERTICAL 2
#define HRP_SHIFT 240
#define FREE(p) (names_alive--, free(p))
enum { OBJ_F_TYPE, OBJ_F_PC_PLAYER_NAME, OBJ_F_KEY_KEY_ID, OBJ_F_ITEM_DESCRIPTION_UNKNOWN, OBJ_F_DESCRIPTION };
enum { OBJ_TYPE_KEY, OBJ_TYPE_PC, OBJ_TYPE_NPC };
enum { STAT_RACE, STAT_GENDER, STAT_AGE };
enum { CHAREDIT_STAT_UNSPENT_POINTS, CHAREDIT_STAT_LEVEL, CHAREDIT_STAT_XP_TO_NEXT_LEVEL };
typedef int tig_font_handle_t;
typedef int tig_window_handle_t;
typedef struct { int x, y, width, height; } TigRect;
typedef struct { TigRect rect; } TigWindowData;
typedef struct { const char* str; int width, height, flags; } TigFont;
typedef struct { const char* str; int x, y, value; } S5C8150;

static int64_t charedit_obj;
static int charedit_window_handle, charedit_tech_win = 1, charedit_selected_tech;
static int charedit_morph15_white_font, charedit_morph15_yellow_font, charedit_flare12_white_font;
static int charedit_garmond9_white_font, charedit_nick16_white_font;
static S5C8150 stru_5C8150[9], stru_5C81E0[13], stru_5C8850[7], stru_5C88C0[7], stru_5C8FC8[3];
static const char *object_name, *item_names[2], *product = "PRODUCT", *discipline, *degree;
static int obj_type, fonts, names_alive;
static char drawn[3 * MAX_STRING], drawn_product[MAX_STRING];

/* The production trimming helper decides what one letter is. */
typedef enum { GAME_TEXT_LEGACY, GAME_TEXT_UTF8 } GameTextEncoding;
static GameTextEncoding encoding = GAME_TEXT_UTF8;
static const char* book_font_data = "loaded";
static GameTextEncoding floating_text_encoding(void) { return encoding; }
""" + function('floating_text_step', floating) + function('classic_utf8_tail', classic) \
    + function('modern_ui_classic_trim_offset', classic) + r"""
enum { PLAYER_NAME_LIMIT = 22, PLAYER_NAME_TEXT_CAPACITY = 768 };
/* test_player_text.py covers names from an older encoding. */
static const char* modern_ui_player_text(const char* raw, size_t limit, char* buffer, size_t capacity)
{
    (void)limit; (void)buffer; (void)capacity;
    return raw;
}
static size_t SDL_strlcpy(char* dst, const char* src, size_t size)
{
    size_t len = strlen(src);
    if (size) {
        size_t count = len < size ? len : size - 1;
        memcpy(dst, src, count);
        dst[count] = 0;
    }
    return len;
}

/* Ten pixels a letter, or a byte for the bitmap font. As in the UTF-8 backend,
 * a byte order mark and an incomplete letter at the end take no space. */
static int text_width(const char* s)
{
    int width = 0;
    if (encoding != GAME_TEXT_UTF8 || !book_font_data) return 10 * (int)strlen(s);
    while (*s) {
        const char* start = s;
        int code = floating_text_step(&s);
        if (code < 0) {
            assert(classic_utf8_tail(start));
            break;
        }
        if (code != 0xFEFF) width += 10;
    }
    return width;
}
static void tig_font_push(int font) { (void)font; fonts++; }
static void tig_font_pop(void) { fonts--; }
static void tig_font_measure(TigFont* font)
{
    /* Production reads these as input. */
    assert(fonts == 1 && font->width == 0 && font->height == 0 && font->flags == 0);
    font->width = text_width(font->str);
    font->height = 12;
}
static int tig_window_data(int window, TigWindowData* data)
{
    assert(window == charedit_tech_win);
    data->rect = (TigRect){503 + HRP_SHIFT, 104, 250, 330};
    return 0;
}
static void hrp_apply(TigRect* rect, int gravity) { (void)gravity; rect->x += HRP_SHIFT; }
static int obj_field_int32_get(int64_t obj, int field) { (void)obj; (void)field; return obj_type; }
static bool critter_is_monstrous(int64_t obj) { (void)obj; return false; }
static int charedit_stat_value_get(int64_t obj, int stat) { (void)obj; return stat; }
static int stat_level_get(int64_t obj, int stat) { (void)obj; return stat; }
static const char* race_name(int race) { (void)race; return "RACE"; }
static const char* gender_name(int gender) { (void)gender; return "GENDER"; }
static const bool object_editor = false;
static bool obj_type_is_item(int type) { (void)type; return false; }
static bool item_is_identified(int64_t obj) { (void)obj; return true; }
static const char* key_description_get(int key) { (void)key; return NULL; }
static int critter_description_get(int64_t obj, int64_t pc) { assert(obj == pc); return 1; }
static const char* description_get(int num) { assert(num == 1 && obj_type == OBJ_TYPE_NPC); return object_name; }
static void obj_field_string_get(int64_t obj, int field, char** value)
{
    (void)obj;
    /* Only a player has this field. */
    assert(field == OBJ_F_PC_PLAYER_NAME && obj_type == OBJ_TYPE_PC);
    *value = NULL;
    if (object_name) {
        *value = malloc(strlen(object_name) + 1);
        assert(*value);
        strcpy(*value, object_name);
        names_alive++;
    }
}
static const char* schematic_ui_learned_schematic_product_name(int tech, int degree)
{
    (void)tech; (void)degree;
    return product;
}
static void schematic_ui_learned_schematic_component_names(int tech, int degree, char* a, char* b)
{
    (void)tech; (void)degree;
    strcpy(a, item_names[0]);
    strcpy(b, item_names[1]);
}
static const char* tech_discipline_name_get(int tech) { (void)tech; return discipline; }
static const char* tech_degree_name_get(int value) { (void)value; return degree; }
static int tech_degree_get(int64_t obj, int tech) { (void)obj; (void)tech; return 0; }
#define SDL_min(a, b) ((a) < (b) ? (a) : (b))
static void sub_55B880(int window, int font, S5C8150* items, const char** list, int a5, int count)
{
    (void)window; (void)font; (void)a5; (void)count;
    if (list && items == &stru_5C8150[3]) snprintf(drawn, sizeof(drawn), "%s", list[0]);
}
""" + ''.join(function(name, objects) for name in (
    'object_examine_copy', 'object_examine_impl', 'object_examine', 'object_examine_bounded',
    'object_examine_display')) \
    + function('charedit_trim_text') \
    + function('charedit_refresh_basic_info') + r"""
static void component_lines(void)
{
""" + ('    TigWindowData window_data;\n    TigRect text_rect;\n' if 'text_rect' in lines else '') + buffers + r"""
    int index;
""" + (window if 'window_data' in lines else '') + lines + r"""
    for (index = 0; index < 7; index++) {
        snprintf(drawn_product, sizeof(drawn_product), "%s", stru_5C8850[index].str);
        snprintf(drawn, sizeof(drawn), "%s", stru_5C88C0[index].str);
    }
}

static int icon_width = 18;
static void heading_line(void)
{
    char str[7][2 * MAX_STRING + 8];
    int max_width;
    TigFont icon_font = { .width = icon_width };
    (void)max_width;
    (void)icon_font;
""" + heading + r"""
    snprintf(drawn, sizeof(drawn), "%s", str[0]);
}

#define X5(a) a a a a a
#define X20(a) X5(a) X5(a) X5(a) X5(a)
#define ZH "\xd0\xb6"             /* two bytes */
#define EURO "\xe2\x82\xac"       /* three bytes */
#define CLEF "\xf0\x9d\x84\x9e"   /* four bytes */
#define NTILDE "\xf1"             /* one byte in Windows-1252 */

static void name_as(int type, const char* text, const char* expected)
{
    object_name = text;
    obj_type = type;
    charedit_refresh_basic_info();
    assert(fonts == 0 && names_alive == 0);
    assert(strcmp(drawn, expected) == 0);
}

static void name(const char* text, const char* expected)
{
    name_as(OBJ_TYPE_PC, text, expected);
    name_as(OBJ_TYPE_NPC, text, expected);
}

static void components(const char* a, const char* b, const char* expected)
{
    item_names[0] = a;
    item_names[1] = b;
    component_lines();
    assert(fonts == 0);
    assert(strcmp(drawn, expected) == 0);
    /* The text starts 46 pixels into a 250 pixel window. */
    assert(46 + text_width(drawn) <= 250);
}

static void product_name(const char* text, const char* expected)
{
    product = text;
    components("Wire", "Gear", "[Wire]+[Gear]");
    assert(strcmp(drawn_product, expected) == 0);
    /* The name shares its column and window with the components. */
    assert(46 + text_width(drawn_product) <= 250);
}

static void heading(const char* a, const char* b, const char* expected)
{
    int left;
    discipline = a;
    degree = b;
    heading_line();
    assert(fonts == 0);
    assert(strcmp(drawn, expected) == 0);
    /* It must not cover the icon on its left or the tech level on its right. */
    left = 621 - text_width(drawn) / 2;
    assert(left >= 520 + icon_width && left + text_width(drawn) <= 707);
}

static char* repeat(const char* letter, size_t bytes)
{
    char* text = malloc(bytes + 1);
    size_t size = strlen(letter);
    assert(text && bytes % size == 0);
    for (size_t i = 0; i < bytes; i++) text[i] = letter[i % size];
    text[bytes] = 0;
    return text;
}

static void test_names(void)
{
    name("", "");
    name("Virgil", "Virgil");
    name("abcdefghijklmnopqrstuvwxyz", "abcdefghijklmnopqrstuvwx");
    /* 22 letters fit the line but need 44 bytes. */
    name(X20(ZH) ZH ZH, X20(ZH) ZH ZH);
    /* Too wide for the line: cut to the 24 letters that fit. */
    name(X20(X5(ZH)), X20(ZH) ZH ZH ZH ZH);
    name(X20(EURO) X5(EURO), X20(EURO) EURO EURO EURO EURO);
    name(X20(CLEF) X5(CLEF), X20(CLEF) CLEF CLEF CLEF CLEF);
}

static void test_components(void)
{
    components("Wire", "Gear", "[Wire]+[Gear]");
    components(X5(ZH), X5(ZH), "[" X5(ZH) "]+[" X5(ZH) "]");
    /* Too wide for the window: cut to the 20 letters that fit. */
    components(X5(ZH) X5(ZH), X20(ZH), "[" X5(ZH) X5(ZH) "]+[" X5(ZH) ZH);
    components(X20(ZH) X20(ZH), X20(ZH) X20(ZH), "[" X5(ZH) X5(ZH) X5(ZH) ZH ZH ZH ZH);
    components(X20(EURO), X20(EURO), "[" X5(EURO) X5(EURO) X5(EURO) EURO EURO EURO EURO);
    components(X20(CLEF), X20(CLEF), "[" X5(CLEF) X5(CLEF) X5(CLEF) CLEF CLEF CLEF CLEF);
}

static void test_products(void)
{
    product_name("", "");
    product_name("Eye Gear", "Eye Gear");
    product_name(X20(ZH), X20(ZH));
    /* Too wide for the window: cut to the 20 letters that fit. */
    product_name(X20(ZH) ZH, X20(ZH));
    product_name(X20(EURO) X5(EURO), X20(EURO));
    product_name(X20(CLEF) X5(CLEF), X20(CLEF));
}

static void test_heading(void)
{
    heading("Smithy", "Novice", "Smithy Novice");
    heading(X5(ZH) X5(ZH), X5(ZH), X5(ZH) X5(ZH) " " X5(ZH));
    /* 16 letters fit when the icon is nearer to the middle. */
    heading(X5(ZH) X5(ZH), X20(ZH), X5(ZH) X5(ZH) " " X5(ZH));
    heading(X5(CLEF) X5(CLEF), X20(CLEF), X5(CLEF) X5(CLEF) " " X5(CLEF));
    /* 17 letters fit when the tech level is. */
    icon_width = 10;
    heading(X5(ZH) X5(ZH), X20(ZH), X5(ZH) X5(ZH) " " X5(ZH) ZH);
    icon_width = 18;
}

/* Without UTF-8 text or its font, every byte is a letter. */
static void test_legacy(void)
{
    encoding = GAME_TEXT_LEGACY;
    for (int pass = 0; pass < 2; pass++) {
        name("Virgil", "Virgil");
        name(X20(NTILDE) X5(NTILDE), X20(NTILDE) NTILDE NTILDE NTILDE NTILDE);
        components(X20(NTILDE), X20(NTILDE), "[" X5(NTILDE) X5(NTILDE) X5(NTILDE) NTILDE NTILDE NTILDE NTILDE);
        /* An odd byte limit would show a trim by whole UTF-8 letters. */
        components(X20(ZH), X20(ZH), "[" X5(ZH) ZH ZH ZH ZH "\xd0");
        heading(X5(NTILDE) X5(NTILDE), X20(NTILDE), X5(NTILDE) X5(NTILDE) " " X5(NTILDE));
        product_name(X20(NTILDE), X20(NTILDE));
        product_name(X20(NTILDE) NTILDE, X20(NTILDE));
        encoding = GAME_TEXT_UTF8;
        book_font_data = NULL;
    }
}

/* A stored player name can be longer than any text buffer. */
static void test_stored_name(void)
{
    char* text = repeat("a", 60000);
    name(text, "aaaaaaaaaaaaaaaaaaaaaaaa");
    free(text);
    /* The buffer limit falls inside a letter; trimming to the line removes the rest of it. */
    text = repeat(ZH, 60000);
    name(text, X20(ZH) ZH ZH ZH ZH);
    free(text);
    text = repeat(CLEF, 60000);
    name(text, X20(CLEF) CLEF CLEF CLEF CLEF);
    free(text);
    name(NULL, "");
    encoding = GAME_TEXT_LEGACY;
    text = repeat(NTILDE, 60000);
    name(text, X20(NTILDE) NTILDE NTILDE NTILDE NTILDE);
    free(text);
}

int main(int argc, char** argv)
{
    assert(argc == 2);
    for (int i = 0; i < 7; i++) stru_5C88C0[i].x = 549;
    stru_5C8FC8[0].x = 520;
    stru_5C8FC8[1].x = -621;
    stru_5C8FC8[2].x = 707;
    if (strcmp(argv[1], "names") == 0) test_names();
    else if (strcmp(argv[1], "components") == 0) test_components();
    else if (strcmp(argv[1], "products") == 0) test_products();
    else if (strcmp(argv[1], "heading") == 0) test_heading();
    else if (strcmp(argv[1], "legacy") == 0) test_legacy();
    else if (strcmp(argv[1], "stored name") == 0) test_stored_name();
    else return 1;
    return 0;
}
"""

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)
    (path / 'test.c').write_text(code, encoding='utf-8')
    cc = shlex.split(os.environ.get('CC', 'cc -fsanitize=address,undefined -fno-sanitize-recover=all'))
    subprocess.run(cc + ['-std=c11', '-Wall', '-Werror', '-Wno-unused-function', '-Wno-unused-variable', '-g',
                         str(path / 'test.c'), '-o', str(path / 'test')], check=True)
    failed = [case for case in ('names', 'components', 'products', 'heading', 'legacy', 'stored name')
              if subprocess.run([str(path / 'test'), case]).returncode]
    assert not failed, 'Classic character sheet: ' + ', '.join(failed)
print('Classic character sheet keeps long names')
