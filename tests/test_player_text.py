#!/usr/bin/env python3
"""Check that names and notes typed under an old encoding are shown readably
with UTF-8 game text, and that their stored bytes never change by themselves."""
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

from player_text_fixture import function, player_text_source
from ui_utf8_fixture import SDL_UTF8_STUBS

src = Path(__file__).resolve().parents[1] / 'source/src'
ui = src / 'ui'


def read(path):
    return (src / path).read_text(encoding='utf-8')


objects, dialog, maps, menu = map(read, ('game/object.c', 'game/dialog.c', 'ui/wmap_ui.c', 'ui/mainmenu_ui.c'))
limits = re.search(r'enum \{ PLAYER_NAME_LIMIT.*?\};', read('ui/modern_ui.h')).group() + '\n'
limits += re.search(r'enum \{ PLAYER_NAME_TEXT_CAPACITY.*?\};', read('ui/modern_ui.h')).group() + '\n'

# The stored name seeds merchant stock, and paths use the stored save name.
assert 'object_examine_bounded(pc, pc, name, sizeof(name));' in read('game/item.c')
assert 'player_text' not in read('game/gamelib.c')
assert 'strcpy(mainmenu_ui_textedit_buffer, mainmenu_ui_gsl.names[v1 - 1] + 8);' in menu
# Classic draws every stored name and description through the helper.
for name in ('mainmenu_ui_load_game_refresh', 'mainmenu_ui_save_game_refresh'):
    assert function(menu, f'void {name}(TigRect* rect)').count('mainmenu_ui_player_text(') == 3, name
# Every other place that draws a hero name or a note uses the readable text.
for path, call, count in (
        ('ui/tb_ui.c', 'object_examine_display(target_obj, source_obj, buffer, MAX_STRING);', 1),
        ('ui/inven_ui.c', 'object_examine_display(qword_682C78, inven_ui_pc_obj, byte_682C8C, sizeof(byte_682C8C));', 1),
        ('ui/charedit_ui.c', 'object_examine_display(charedit_obj, charedit_obj, name, sizeof(name));', 1),
        ('ui/intgame.c', 'object_examine_display(object,pc,name,sizeof(name));', 1),
        ('ui/modern_combat_hover.inc', 'object_examine_display(object,viewer,name,sizeof(name));', 1),
        ('ui/modern_combat.inc', 'object_examine_display(', 6),
        ('ui/modern_combat_panel.inc', 'object_examine_display(', 1),
        ('ui/modern_party.inc', 'object_examine_display(', 2),
        ('ui/modern_gamepad_ui.inc', 'object_examine_display(obj,player_get_local_pc_obj(),raw,sizeof(raw));', 1),
        ('ui/modern_gamepad_ui.inc', 'object_examine_display(portrait,player_get_local_pc_obj(),name,sizeof(name));', 1),
        ('ui/modern_ui.c', 'object_examine_display(pc,pc,name,sizeof(name));', 1),
        ('ui/modern_ui.c', 'player_name_text(modern_mainmenu_save_name(index))', 1),
        ('ui/modern_ui.c', 'save_header_text(save->pc_name,sizeof(save->pc_name))', 1),
        ('ui/modern_ui.c', 'save_header_text(save->description,sizeof(save->description))', 1),
        ('ui/modern_panels.inc', 'object_examine_display(obj,player_get_local_pc_obj(),text,sizeof(text));', 1),
        ('ui/modern_panels.inc', 'modern_ui_player_text(label->text,PLAYER_NOTE_LIMIT,readable,sizeof(readable))', 1),
        ('ui/wmap_ui.c', '.typed = note->type != WMAP_NOTE_TYPE_LOC', 1),
        ('ui/wmap_ui.c', 'intgame_message_window_display_str(-1, wmap_note_text(note));', 1),
        ('ui/wmap_ui.c', 'tig_font_write(note->video_buffer, wmap_note_text(note),', 1),
        ('ui/wmap_ui.c', 'char* buffer = wmap_note_edit_begin(note);', 1)):
    assert read(path).count(call) == count, (path, call)

code = r'''
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef uint16_t Uint16;
#define SDL_strcasecmp strcasecmp
#define SDL_strncasecmp strncasecmp
#define SDL_getenv getenv
#define SDL_arraysize(a) (sizeof(a)/sizeof((a)[0]))
static size_t SDL_strlcpy(char* dst,const char* src,size_t cap)
{size_t n=strlen(src);if(cap){size_t c=n<cap-1?n:cap-1;memcpy(dst,src,c);dst[c]=0;}return n;}
''' + SDL_UTF8_STUBS + 'static bool settings_loaded;\n' + limits \
    + player_text_source(ui).replace('#include <SDL3/SDL.h>\n', '') + r'''
#include "game/dialog_presentation.h"
#define OBJ_HANDLE_NULL 0
#define OBJ_F_TYPE 1
enum { OBJ_TYPE_PC = 15, OBJ_TYPE_NPC = 16 };
typedef struct { int64_t pc_obj, npc_obj; } DialogState;
static const char* stored_name;
static int object_type = OBJ_TYPE_PC;
static int obj_field_int32_get(int64_t obj, int field) { (void)obj; assert(field == OBJ_F_TYPE); return object_type; }
static void object_examine_impl(int64_t obj, int64_t pc, char* buffer, size_t capacity)
{ (void)obj; (void)pc; if (capacity) SDL_strlcpy(buffer, stored_name, capacity); else strcpy(buffer, stored_name); }
''' + function(objects, 'void object_examine(int64_t obj, int64_t pc_obj, char* buffer)') \
    + function(objects, 'void object_examine_bounded(int64_t obj, int64_t pc_obj, char* buffer, size_t capacity)') \
    + function(objects, 'void object_examine_display(int64_t obj, int64_t pc_obj, char* buffer, size_t capacity)') \
    + function(dialog, 'static const char* dialog_player_name(DialogState* state, char* buffer, size_t capacity)') \
    + dialog[dialog.index('typedef struct DialogProseView {'):dialog.index('/* A readable name can take')] \
    + function(dialog, 'static void dialog_expand_player_name(char* dst, const char* src, const char* player_name)') \
    + function(dialog, 'void sub_416B00(char* dst, char* src, DialogState* a3)') + r'''
enum { WMAP_NOTE_TYPE_NOTE, WMAP_NOTE_TYPE_LOC = 6 };
typedef struct { int type; unsigned flags; char str[250]; } WmapNote;
typedef struct { char* buffer; int size; } TextEdit;
static TextEdit wmap_ui_textedit;
static WmapNote stru_66D718;
static WmapNote* dword_66D9D4;
static int removed, added;
static bool wmap_note_add(WmapNote* note) { (void)note; added++; return true; }
static bool wmap_note_remove(WmapNote* note) { (void)note; removed++; return true; }
static void sub_564070(bool a1) { (void)a1; wmap_ui_textedit.buffer = NULL; }
static int wmap_ui_mode;
static void refresh(void) {}
static struct { void (*refresh)(void); } wmap_ui_mode_info[1] = {{refresh}};
#define WMAP_NOTE_EDIT_SIZE 50
static char wmap_note_edit_buffer[sizeof(((WmapNote*)0)->str)];
#define SDL_min(a,b) ((a)<(b)?(a):(b))
''' + ''.join(function(maps, signature) for signature in (
        'bool sub_5643C0(const char* str)',
        'char* wmap_note_text(WmapNote* note)',
        'static char* wmap_note_edit_begin(WmapNote* note)',
        'static void wmap_note_edit_confirm(WmapNote* note, const char* text)',
        'void wmap_ui_textedit_on_enter(TextEdit* textedit)')) + r'''
static const char* game_text(const char* text) { static char shown[1024]; strcpy(shown, text); return shown; }
''' + function(read('ui/modern_ui.c'), 'static const char* save_header_text(const char* field, size_t size)') \
    + function(read('game/gamelib.c'), 'static void gamelib_saveinfo_copy_string(char* dst, size_t capacity, const char* src)') + r'''
/* A hero name through the 24-byte field of a save header to the Modern screen. */
static void header(const char* stored, const char* expected)
{
    char field[24], kept[24];
    gamelib_saveinfo_copy_string(field, sizeof(field), stored);
    memcpy(kept, field, sizeof(field));
    if (strcmp(save_header_text(field, sizeof(field)), expected)) { fprintf(stderr, "FAIL: expected [%s], header [%s]\n", expected, save_header_text(field, sizeof(field))); assert(0); }
    assert(!memcmp(kept, field, sizeof(field)) && !strncmp(kept, stored, 23));
}
static void encodings(const char* game, const char* legacy)
{
    setenv(GAME_TEXT_ENCODING_ENV, game, 1);
    if (legacy) setenv(GAME_TEXT_LEGACY_ENCODING_ENV, legacy, 1); else unsetenv(GAME_TEXT_LEGACY_ENCODING_ENV);
    floating_encoding_read = legacy_encoding_read = false;
}
static void field(const char* raw, size_t limit, const char* expected)
{
    char stored[256], buffer[PLAYER_NAME_TEXT_CAPACITY];
    strcpy(stored, raw);
    const char* shown = modern_ui_player_text(stored, limit, buffer, sizeof(buffer));
    if (strcmp(shown, expected)) { fprintf(stderr, "FAIL: expected [%s], shown [%s]\n", expected, shown); assert(0); }
    assert(!strcmp(stored, raw));
    if (!strcmp(raw, expected)) assert(shown == stored);
}
static void name(const char* raw, const char* expected) { field(raw, PLAYER_NAME_LIMIT, expected); }
static void line(const char* source, const char* expected)
{
    char text[1100], out[1000];
    DialogState state = {1, 2};
    strcpy(text, source);
    sub_416B00(out, text, &state);
    if (strcmp(out, expected)) { fprintf(stderr, "FAIL: expected [%s], line [%s]\n", expected, out); assert(0); }
    assert(!strcmp(text, source));
}
static void open_note(WmapNote* note) { dword_66D9D4 = note; wmap_ui_textedit.buffer = wmap_note_edit_begin(note); }

int main(void)
{
    encodings("utf-8", "windows-1252");
    name("\xCD\xF1igo", "Íñigo");
    name("Jos\xE9", "José");                       /* short: E9 is not cut UTF-8 */
    name("Íñigo", "Íñigo");
    name("José", "José");
    name("Bob", "Bob");
    name("", "");
    name("\xC3\xA9t\xE9", "Ã©té");                 /* one bad byte: the whole field is legacy */
    /* Longer than the old fields: nothing was cut, so it is legacy text. */
    name("Éabcdefghijklmnopqrst\xC3", "Éabcdefghijklmnopqrst"); /* 23 bytes */
    name("Éabcdefghijklmnopqrstu\xC3", "Ã‰abcdefghijklmnopqrstuÃ"); /* 24 bytes */
    name("Éabcdefghijklmnopqrstuvwxyzabcdefgh\xC3", "Ã‰abcdefghijklmnopqrstuvwxyzabcdefghÃ");
    name("\xCD\xF1igo abcdefghijklmnopqrstuvwxyz\xE9", "Íñigo abcdefghijklmnopqrstuvwxyzé");
    name("Íñigo abcdefghijklmnopqrstuvwxyz", "Íñigo abcdefghijklmnopqrstuvwxyz");
    name("abcdefghijklmnopqrstu\xE9", "abcdefghijklmnopqrstué");          /* 22 bytes, ASCII before */
    name("Éabcdefghijklmnopqrs\xC3", "Éabcdefghijklmnopqrs"); /* 22 bytes, cut UTF-8 */
    name("Éabcdefghijklmnopqr\xC3", "Ã‰abcdefghijklmnopqrÃ"); /* 21 bytes: below the limit */
    name("абвгдежзийк\xD0", "абвгдежзийк");        /* 23 bytes */
    name("a€bcdefghijklmnopqr\xE2\x82", "a€bcdefghijklmnopqr");
    name("абвгд\xD0-абвгдежз", "Ð°Ð±Ð²Ð³Ð´Ð-Ð°Ð±Ð²Ð³Ð´ÐµÐ¶Ð·"); /* bad byte inside */

    /* Map notes: the limit is 49 bytes. */
    char note48[64], note49[64], view[256];
    for (int size = 47; size <= 60; size++) {
        char stored[64];
        memset(stored, 'n', sizeof(stored)); memcpy(stored, "É", 2); stored[size - 1] = '\xC3'; stored[size] = 0;
        const char* text = modern_ui_player_text(stored, PLAYER_NOTE_LIMIT, view, sizeof(view));
        assert(!strncmp(text, size == 49 || size == 50 ? "Én" : "Ã‰n", 3));
        assert(strlen(text) == (size_t)(size == 49 || size == 50 ? size - 1 : size + 4));
    }
    memset(note49, 'n', sizeof(note49)); memcpy(note49, "É", 2); note49[48] = '\xC3'; note49[49] = 0;
    memcpy(view, note49, 48); view[48] = 0;
    field(note49, PLAYER_NOTE_LIMIT, view);
    memcpy(note48, note49, 47); note48[47] = '\xC3'; note48[48] = 0;
    assert(modern_ui_player_text(note48, PLAYER_NOTE_LIMIT, view, sizeof(view)) == view);
    assert(!strncmp(view, "Ã‰nnn", strlen("Ã‰nnn")) && !strcmp(view + strlen(view) - 2, "Ã"));

    encodings("utf-8", "CP1251");
    name("\xC2\xB3\xEA\xF2\xEE\xF0", "Віктор");
    name("\xCF\xB8\xF2\xF0", "Пётр");
    name("Пётр", "Пётр");
    encodings("utf8", "cp1250");
    name("\xA3ukasz", "Łukasz");
    /* Czech legacy fields use the same CP1250 decoder; valid UTF-8 and
     * ASCII from new saves stay byte-identical. */
    name("\xD8" "eho" "\xF8", "Řehoř");
    name("Řehoř", "Řehoř");
    name("English Hero", "English Hero");
    header("\xD8" "eho" "\xF8", "Řehoř");
    header("Řehoř", "Řehoř");
    header("English Hero", "English Hero");
    field("P\xF8\xED" "li\x9A \x9E" "lu\x9D" "ou\xE8" "k\xFD", PLAYER_NOTE_LIMIT, "Příliš žluťoučký");
    field("Příliš žluťoučký", PLAYER_NOTE_LIMIT, "Příliš žluťoučký");
    field("English note", PLAYER_NOTE_LIMIT, "English note");
    char tiny[4];
    assert(!strcmp(modern_ui_player_text("\xA3\xA3\xA3", PLAYER_NAME_LIMIT, tiny, sizeof(tiny)), "Ł"));

    /* Without a usable hint, or with legacy game text, nothing is touched. */
    static const char* const off[][2] = {{"utf-8", NULL}, {"utf-8", ""}, {"utf-8", "utf-8"}, {"utf-8", "latin1"},
        {"windows-1252", "windows-1252"}, {"windows-1251", "windows-1252"}, {"windows-1250", "cp1251"}, {"", "cp1251"}};
    for (size_t i = 0; i < SDL_arraysize(off); i++) {
        encodings(off[i][0], off[i][1]);
        name("\xCD\xF1igo", "\xCD\xF1igo");
        name("Éabcdefghijklmnopqrs\xC3", "Éabcdefghijklmnopqrs\xC3");
        stored_name = "\xCD\xF1igo";
        line("Hello, @pcname@.", "Hello, \xCD\xF1igo.");
        WmapNote note = {.str = "\xCD\xF1"};
        open_note(&note);
        assert(wmap_ui_textedit.buffer == note.str && wmap_ui_textedit.size == 50);
    }

    /* The save header keeps 23 raw bytes; only the drawn text depends on settings. */
    encodings("utf-8", "windows-1251");
    header("Александрова", "Александров");
    header("\xCF\xB8\xF2\xF0", "Пётр");
    header("\xCC\xE0\xEA\xF1\xE8\xEC\xE8\xEB\xE8\xE0\xED \xC0\xEB\xE5\xEA\xF1\xE0\xED\xE4\xF0\xEE\xE2\xE8\xF7", "Максимилиан Александров");
    encodings("utf-8", NULL);
    header("Александрова", "Александров");
    header("\xCF\xB8\xF2\xF0", "\xCF\xB8\xF2\xF0");
    encodings("windows-1251", "windows-1251");
    header("\xCF\xB8\xF2\xF0", "\xCF\xB8\xF2\xF0");

    /* Settings file, before the other settings are loaded; the variable wins. */
    encodings("utf-8", NULL);
    FILE* f = fopen(GAME_TEXT_SETTINGS_PATH, "w"); assert(f);
    fputs("GameEncoding=windows-1250\nLegacyGameEncoding=windows-1251\n", f); fclose(f);
    name("\xCF\xB8\xF2\xF0", "Пётр");
    encodings("utf-8", "windows-1252");
    name("\xCF\xB8\xF2\xF0", "Ï¸òð");
    encodings("utf-8", "unknown");
    name("\xCF\xB8\xF2\xF0", "\xCF\xB8\xF2\xF0");

    /* Only a player's name is converted, and only for display. */
    encodings("utf-8", "windows-1252");
    char shown[64], raw[64];
    stored_name = "\xCD\xF1igo";
    object_examine_display(1, 2, shown, sizeof(shown)); assert(!strcmp(shown, "Íñigo"));
    object_examine(1, 2, raw); assert(!strcmp(raw, stored_name));
    object_examine_bounded(1, 2, raw, sizeof(raw)); assert(!strcmp(raw, stored_name));
    object_type = OBJ_TYPE_NPC;
    object_examine_display(1, 2, shown, sizeof(shown)); assert(!strcmp(shown, stored_name));
    line("@pcname@", "\xCD\xF1igo");
    object_type = OBJ_TYPE_PC;

    /* The rest of a line keeps its bytes, even if they are not UTF-8. */
    line("¿Qué, @pcname@? \xE9 @npcname@ @other@!", "¿Qué, Íñigo? \xE9 Íñigo !");
    line("Qué", "Qué");
    line("@PCName@@npcname@@@.@pcname", "ÍñigoÍñigo.@pcname");
    /* The line's real length counts, not one name for every `@`. The readable
     * name has 7 bytes; a line holds 999 and ends between characters. */
    static const struct { int before; const char* shown; } ends[] = {
        {985, "Íñigo"}, {991, "Íñigo"}, {992, "Íñigo"}, {993, "Íñig"}, {996, "Í"}, {997, "Í"}, {998, ""}, {999, ""}};
    for (size_t i = 0; i < SDL_arraysize(ends); i++) {
        char full[1100], expected[1000];
        int n = ends[i].before;
        memset(full, 'x', sizeof(full)); strcpy(full + n, "@pcname@");
        memcpy(expected, full, (size_t)n); strcpy(expected + n, ends[i].shown);
        line(full, expected);
        if (n <= 985) { /* unknown tokens print nothing and take no room */
            strcpy(full + n, "@other@@none@@pcname@!"); strcat(expected, "!");
            line(full, expected);
        }
    }
    /* Nothing follows a name that did not fit whole: 124 of "Íñigo " are 992. */
    char many[1100] = "", all[1000] = "";
    for (int i = 0; i < 120; i++) strcat(many, "@pcname@ ");
    for (int i = 0; i < 120; i++) strcat(all, "Íñigo ");
    line(many, all);
    strcpy(many + 1080 - 9 * 5, "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxx @pcname@!");
    all[8 * 115] = 0; strcat(all, "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxx Íñigo!");
    line(many, all);

    /* Classic map note: opening, leaving and confirming without a change. */
    WmapNote note = {.str = "Taberna de \xCD\xF1igo"}, before = note;
    assert(!strcmp(wmap_note_text(&note), "Taberna de Íñigo"));
    open_note(&note);
    assert(wmap_ui_textedit.buffer != note.str && !strcmp(wmap_ui_textedit.buffer, "Taberna de Íñigo"));
    strcat(wmap_ui_textedit.buffer, "!"); sub_564070(true);
    assert(!memcmp(&note, &before, sizeof(note)));
    open_note(&note); wmap_ui_textedit_on_enter(&wmap_ui_textedit);
    assert(!memcmp(&note, &before, sizeof(note)));
    /* A confirmed change is written as UTF-8. */
    open_note(&note); strcat(wmap_ui_textedit.buffer, " ñ"); wmap_ui_textedit_on_enter(&wmap_ui_textedit);
    assert(!strcmp(note.str, "Taberna de Íñigo ñ") && !added && !removed);
    open_note(&note); assert(wmap_ui_textedit.buffer != note.str && wmap_ui_textedit.size == 50);
    /* A full note takes more bytes in UTF-8 and is not cut. */
    encodings("utf-8", "windows-1251");
    memset(&note, 0, sizeof(note)); memset(note.str, '\xE6', 49); before = note;
    open_note(&note);
    assert(strlen(wmap_ui_textedit.buffer) == 98 && wmap_ui_textedit.size == 99);
    wmap_ui_textedit_on_enter(&wmap_ui_textedit); assert(!memcmp(&note, &before, sizeof(note)));
    open_note(&note); memcpy(wmap_ui_textedit.buffer, "я", 2); wmap_ui_textedit_on_enter(&wmap_ui_textedit);
    assert(strlen(note.str) == 98 && !strncmp(note.str, "яж", 4));
    /* Erasing still removes the note; area names are left alone. */
    note = before; open_note(&note); wmap_ui_textedit.buffer[0] = 0; wmap_ui_textedit_on_enter(&wmap_ui_textedit);
    assert(removed == 1);
    note.type = WMAP_NOTE_TYPE_LOC; assert(wmap_note_text(&note) == note.str);
    puts("PASS: old names, descriptions and notes are readable, stored bytes change only on a confirmed edit");
}
'''

with tempfile.TemporaryDirectory(prefix='arcanum-player-text-') as folder:
    work = Path(folder)
    (work / 'modern-ui').mkdir()
    (work / 'test.c').write_text(code, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-function', '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                    '-I', str(src), str(work / 'test.c'), '-o', str(work / 'test')], check=True)
    subprocess.run([str(work / 'test')], cwd=work, check=True)
