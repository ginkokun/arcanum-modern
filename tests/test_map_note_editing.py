#!/usr/bin/env python3
"""Open, cancel and confirm Classic map notes from old saves, with the
production note code, text field and conversion. Notes have up to 249 bytes."""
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


def read(name):
    text = (ui / name).read_text(encoding='utf-8')
    return '\n'.join(line for line in text.splitlines() if not line.startswith('#include')) + '\n'


maps, header = read('wmap_ui.c'), read('modern_ui.h')
limits = '\n'.join(re.search(rf'enum \{{ {name}.*?\}};', header).group()
                   for name in ('PLAYER_NAME_LIMIT', 'PLAYER_NAME_TEXT_CAPACITY')) + '\n'
# A save can hold a note that fills `str`, and nothing longer.
assert 'if (size < 0 || size >= (int)sizeof(note->str)) return false;' in maps
note_size = re.search(r'char str\[(\d+)\];', maps[maps.index('typedef struct WmapNote {'):]).group(1)
buffer = re.search(r'#define WMAP_NOTE_EDIT_SIZE .*?static char wmap_note_edit_buffer\[.*?\];\n', maps, re.S).group()

code = r"""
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
#define SDL_getenv getenv
#define SDL_arraysize(a) (sizeof(a)/sizeof((a)[0]))
#define SDL_min(a, b) ((a) < (b) ? (a) : (b))
static size_t SDL_strlcpy(char* dst, const char* src, size_t cap)
{ size_t n = strlen(src); if (cap) { size_t c = n < cap - 1 ? n : cap - 1; memcpy(dst, src, c); dst[c] = 0; } return n; }
#define TIG_OK 0
typedef struct { int unused; } SDL_Window;
typedef struct { int unused; } GameInitInfo;
static int tig_video_window_get(SDL_Window** window) { *window = NULL; return TIG_OK; }
static bool SDL_StartTextInput(SDL_Window* window) { (void)window; return true; }
static bool SDL_StopTextInput(SDL_Window* window) { (void)window; return true; }
enum { SDLK_HOME = 1, SDLK_UP, SDLK_LEFT, SDLK_RIGHT, SDLK_DOWN, SDLK_INSERT,
    SDLK_DELETE, SDLK_BACKSPACE, SDLK_TAB, SDLK_RETURN };
enum { TIG_MESSAGE_KEYBOARD, TIG_MESSAGE_TEXT_INPUT };
typedef struct {
    int type;
    union { struct { int key; bool pressed; } keyboard; struct { const char* text; } text; } data;
} TigMessage;
""" + SDL_UTF8_STUBS + 'static bool settings_loaded;\n' + limits \
    + player_text_source(ui).replace('#include <SDL3/SDL.h>\n', '') \
    + read('textedit_ui.h') + read('textedit_ui.c') + r"""
enum { WMAP_NOTE_TYPE_NOTE, WMAP_NOTE_TYPE_LOC = 6 };
typedef struct { int id, type; unsigned flags; char str[""" + note_size + r"""]; char after[64]; } WmapNote;
static WmapNote stru_66D718;
static WmapNote* dword_66D9D4;
static int removed, added, windows, wmap_ui_mode;
static bool wmap_ui_textedit_focused;
static bool wmap_note_add(WmapNote* note) { (void)note; added++; return true; }
static bool wmap_note_remove(WmapNote* note) { (void)note; removed++; return true; }
static void refresh(void) {}
static struct { void (*refresh)(void); } wmap_ui_mode_info[1] = {{refresh}};
static struct { int font; } wmap_note_type_info[1];
enum { ROTWIN_TYPE_MAP_NOTE };
static void iso_interface_window_set(int type) { (void)type; windows++; }
static void intgame_text_edit_refresh(const char* text, int font) { (void)font; assert(strlen(text) < 256); }
static void wmap_ui_textedit_on_enter(TextEdit* textedit);
static void wmap_ui_textedit_on_change(TextEdit* textedit);
""" + buffer + r"""
static TextEdit wmap_ui_textedit = {0, NULL, WMAP_NOTE_EDIT_SIZE, wmap_ui_textedit_on_enter, wmap_ui_textedit_on_change, NULL};
""" + ''.join(function(maps, signature) for signature in (
        'bool sub_5643C0(const char* str)',
        'char* wmap_note_text(WmapNote* note)',
        'static char* wmap_note_edit_begin(WmapNote* note)',
        'static void wmap_note_edit_confirm(WmapNote* note, const char* text)',
        'void sub_564030(WmapNote* note)',
        'void sub_564070(bool a1)',
        'void wmap_ui_textedit_on_enter(TextEdit* textedit)',
        'void wmap_ui_textedit_on_change(TextEdit* textedit)')) + r"""
static void encodings(const char* game, const char* legacy)
{
    setenv(GAME_TEXT_ENCODING_ENV, game, 1);
    if (legacy) setenv(GAME_TEXT_LEGACY_ENCODING_ENV, legacy, 1); else unsetenv(GAME_TEXT_LEGACY_ENCODING_ENV);
    floating_encoding_read = legacy_encoding_read = false;
}
static void press(int key)
{
    TigMessage msg = {.type = TIG_MESSAGE_KEYBOARD, .data.keyboard = {key, true}};
    assert(textedit_ui_process_message(&msg));
}
static void type(const char* text)
{
    TigMessage msg = {.type = TIG_MESSAGE_TEXT_INPUT, .data.text.text = text};
    textedit_ui_process_message(&msg);
}
static WmapNote make(const char* first, char fill, int size)
{
    WmapNote note = {.id = 7};
    memset(note.str, fill, (size_t)size);
    memcpy(note.str, first, strlen(first));
    memset(note.after, 'z', sizeof(note.after));
    return note;
}
static void same(const WmapNote* note, const WmapNote* before) { assert(!memcmp(note, before, sizeof(*note))); }

/* Every way of leaving without a confirmed change keeps the stored bytes. */
static void check_untouched(WmapNote* note)
{
    const WmapNote before = *note;
    sub_564030(note);
    assert(wmap_ui_textedit.buffer != note->str && textedit_ui_is_focused());
    press(SDLK_BACKSPACE); type("ñ"); press(SDLK_HOME); type("w"); press(SDLK_DELETE);
    sub_564070(true);
    same(note, &before);
    assert(!textedit_ui_is_focused() && !wmap_ui_textedit.buffer);
    sub_564030(note); textedit_ui_submit(); same(note, &before);
    sub_564030(note); textedit_ui_clear(); textedit_ui_restore(); textedit_ui_submit(); same(note, &before);
    sub_564030(note); press(SDLK_BACKSPACE); textedit_ui_restore(); press(SDLK_RETURN); same(note, &before);
}
/* `note` reads as `size` bytes of UTF-8. Replace its last letter and confirm. */
static void check_edit(WmapNote note, int size, int last, const char* letter)
{
    char expected[600];
    check_untouched(&note);
    sub_564030(&note);
    assert((int)strlen(wmap_ui_textedit.buffer) == size);
    snprintf(expected, sizeof(expected), "%.*s%s", size - last, wmap_ui_textedit.buffer, letter);
    press(SDLK_BACKSPACE); type(letter); press(SDLK_RETURN);
    assert(!strcmp(note.str, expected) && strlen(note.str) <= 249);
    /* Typing on, from either end, never leaves the note. */
    sub_564030(&note);
    for (int i = 0; i < 300; i++) type("я");
    press(SDLK_HOME);
    for (int i = 0; i < 300; i++) type(i % 2 ? "a" : "я");
    press(SDLK_RETURN);
    assert(strlen(note.str) <= 249);
    for (size_t i = 0; i < sizeof(note.after); i++) assert(note.after[i] == 'z');
}

int main(void)
{
    static const int sizes[] = {48, 49, 50, 51, 100, 202, 203, 204, 205, 247, 248};
    encodings("utf-8", "windows-1252");
    for (size_t i = 0; i < SDL_arraysize(sizes); i++)
        check_edit(make("\xCD\xF1", 'n', sizes[i] - 2), sizes[i] , 1, "z");
    /* The longest note that can be edited. At its very end the text field takes
     * one byte less, so that inserting text elsewhere cannot overfill the note. */
    check_edit(make("\xCD", 'n', 248), 249, 1, "");
    WmapNote filled = make("\xCD", 'n', 248), full = filled;
    sub_564030(&filled);
    press(SDLK_HOME);
    for (int i = 0; i < 5; i++) type("a");
    press(SDLK_RETURN);
    same(&filled, &full); /* nothing fitted, so nothing changed */
    encodings("utf-8", "windows-1251");
    check_edit(make("", '\xE6', 49), 98, 2, "я");
    check_edit(make("", '\xE6', 124), 248, 2, "я");

    /* Too long to be stored as UTF-8: shown, but the editor does not open. */
    WmapNote longest = make("", '\xE6', 249), before = longest;
    assert(strlen(wmap_note_text(&longest)) == 498);
    int opened = windows;
    sub_564030(&longest);
    type("a");
    assert(windows == opened && !textedit_ui_is_focused() && !wmap_ui_textedit_focused && !dword_66D9D4);
    same(&longest, &before);
    longest = before = make("", '\xE6', 125);
    sub_564030(&longest); assert(!textedit_ui_is_focused()); same(&longest, &before);
    /* It does not disturb another note that is being edited. */
    WmapNote other = make("", '\xE6', 60);
    sub_564030(&other); sub_564030(&longest);
    assert(dword_66D9D4 == &other && wmap_ui_textedit.size == 121 && strlen(wmap_ui_textedit.buffer) == 120);
    textedit_ui_submit();

    /* The longest text that needs no conversion: opening and restoring is exact. */
    static const char* const hints[] = {NULL, "windows-1252"};
    for (size_t i = 0; i < 2; i++) {
        encodings("utf-8", hints[i]);
        WmapNote plain = make("", 'n', 249), kept = plain;
        sub_564030(&plain); assert((wmap_ui_textedit.buffer == plain.str) == !hints[i]);
        type("a"); press(SDLK_BACKSPACE); textedit_ui_restore(); press(SDLK_RETURN);
        same(&plain, &kept);
    }
    encodings("windows-1251", "windows-1251");
    WmapNote legacy = before = make("", '\xE6', 249);
    sub_564030(&legacy); textedit_ui_clear(); textedit_ui_restore(); press(SDLK_RETURN); same(&legacy, &before);

    /* With a hint, every saved note is staged: closing the editor after typing
     * keeps its bytes, and only a confirmed change is stored. */
    static const char* const notes[] = {"Inn", "Taberna de Íñigo", "Taberna de \xCD\xF1igo"};
    static const char* const off[][2] = {{"utf-8", NULL}, {"utf-8", "latin1"}, {"windows-1252", "windows-1252"}};
    for (size_t i = 0; i < SDL_arraysize(notes); i++) {
        encodings("utf-8", "windows-1252");
        WmapNote saved = make(notes[i], '\0', 0), stored = saved;
        check_untouched(&saved);
        sub_564030(&saved); type("abc"); sub_564070(false); same(&saved, &stored);
        sub_564030(&saved); textedit_ui_clear(); sub_564070(true); same(&saved, &stored);
        sub_564030(&saved); type("!"); press(SDLK_RETURN);
        assert(!strcmp(saved.str, i ? "Taberna de Íñigo!" : "Inn!"));
        /* Without one, the note itself is edited, as in earlier versions. */
        for (size_t j = 0; j < SDL_arraysize(off); j++) {
            encodings(off[j][0], off[j][1]);
            saved = stored;
            sub_564030(&saved); assert(wmap_ui_textedit.buffer == saved.str && wmap_ui_textedit.size == 50);
            type("abc"); sub_564070(true);
            assert(!strncmp(saved.str, stored.str, strlen(stored.str)) && !strcmp(saved.str + strlen(stored.str), "abc"));
        }
    }
    /* A new note is typed into its own record and added from there. */
    encodings("utf-8", "windows-1252");
    stru_66D718.str[0] = '\0'; added = 0;
    sub_564030(&stru_66D718); assert(wmap_ui_textedit.buffer == stru_66D718.str);
    type("Íñigo"); assert(!strcmp(stru_66D718.str, "Íñigo"));
    press(SDLK_RETURN); assert(added == 1); added = 0;

    /* Erasing removes the note. */
    encodings("utf-8", "windows-1252");
    WmapNote erased = make("\xCD", 'n', 20);
    removed = 0; sub_564030(&erased); textedit_ui_clear(); press(SDLK_RETURN);
    assert(removed == 1 && !added);
    puts("PASS: old map notes of every length open, cancel and save without touching other bytes");
}
"""

with tempfile.TemporaryDirectory(prefix='arcanum-map-note-') as folder:
    work = Path(folder)
    (work / 'modern-ui').mkdir()
    (work / 'test.c').write_text(code, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-function', '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                    '-I', str(src), str(work / 'test.c'), '-o', str(work / 'test')], check=True)
    subprocess.run([str(work / 'test')], cwd=work, check=True)
