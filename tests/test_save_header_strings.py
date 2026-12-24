#!/usr/bin/env python3
"""Check that save header text never keeps bytes from a previously read save.

The menu reads every selected save into one static GameSaveInfo. The strings in
a .gsi file are stored with a length and no terminator. The test runs the real
reader on synthetic headers, the copy that fills the hero name on saving, and
the text the Modern save screen draws."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'source/src/game/gamelib.c').read_text(encoding='utf-8')
header = (root / 'source/src/game/gamelib.h').read_text(encoding='utf-8')


def function(signature, text=source):
    start = text.index(signature + '\n{')
    return text[start:text.index('\n}\n', start) + 3]


info_start = header.index('typedef struct GameSaveInfo {')
info = header[info_start:header.index('} GameSaveInfo;', info_start) + len('} GameSaveInfo;')]
helper = 'static bool gamelib_saveinfo_read_string(TigFile* stream, char* str, size_t capacity)'
reader = function('bool gamelib_saveinfo_load(const char* name, GameSaveInfo* save_info)')
reader = (function(helper) if helper + '\n{' in source else '') + reader
writer = 'static void gamelib_saveinfo_copy_string(char* dst, size_t capacity, const char* src)'
reader += function(writer)
assert 'gamelib_saveinfo_copy_string(save_info->pc_name, sizeof(save_info->pc_name), pc_name);' \
    in function(next(line for line in source.splitlines() if line.startswith('bool gamelib_saveinfo_init(')))

ui = root / 'source/src/ui'
classic = (ui / 'modern_classic_text.inc').read_text(encoding='utf-8')
modern = (ui / 'modern_ui.c').read_text(encoding='utf-8')
shown = function('static bool classic_utf8_tail(const char* p)', classic) \
    + function('static const char* save_header_text(const char* field, size_t size)', modern)
for field in ('pc_name', 'description'):
    assert modern.count(f'save_header_text(save->{field}, sizeof(save->{field}))') == 1
    assert f'game_text(save->{field})' not in modern
# The stored bytes choose the module, so reading them must not use the setting.
assert 'encoding' not in reader.replace('another encoding', '').replace('whatever encoding', '')

code = r'''
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
typedef FILE TigFile;
typedef struct { uint32_t days, milliseconds; } DateTime;
typedef struct TigVideoBuffer TigVideoBuffer;
#define TIG_OK 0
static char byte_5D0A50[260];
static FILE* current;
static TigFile* tig_file_fopen(const char* path, const char* mode) { (void)path; (void)mode; rewind(current); return current; }
/* Like the engine, a zero-sized read reports no items. */
static size_t reads, bytes_read;
static size_t tig_file_fread(void* p, size_t size, size_t count, TigFile* f)
{ reads++; bytes_read += size * count; return size && count ? fread(p, size, count, f) : 0; }
static int tig_file_ftell(TigFile* f) { return (int)ftell(f); }
static int tig_file_fseek(TigFile* f, int offset, int origin) { return fseek(f, offset, origin); }
static const int* reported_length;
static int tig_file_filelength(TigFile* f)
{ if (reported_length) return *reported_length; long at = ftell(f); assert(!fseek(f, 0, SEEK_END)); long end = ftell(f); assert(!fseek(f, at, SEEK_SET)); return (int)end; }
static int tig_file_fclose(TigFile* f) { (void)f; return 0; }
static int tig_video_buffer_load_from_bmp(const char* path, TigVideoBuffer** out, unsigned flags) { (void)path; (void)out; (void)flags; return TIG_OK; }
enum { GAME_TEXT_CP1251, GAME_TEXT_UTF8 };
static int game_encoding;
static int floating_text_encoding(void) { return game_encoding; }
enum { PLAYER_NAME_LIMIT = 22, PLAYER_NAME_TEXT_CAPACITY = 256 * 3 };
/* No older encoding is configured here; test_player_text.py covers that. */
static const char* modern_ui_player_text(const char* raw, size_t limit, char* buffer, size_t capacity)
{ (void)limit; (void)buffer; (void)capacity; return raw; }
static const char* game_text(const char* source) { static char shown[512]; snprintf(shown, sizeof(shown), "%s", source); return shown; }
''' + info + '\n' + reader + shown + r'''
typedef struct { int size; const char* bytes; } Text;
static void put(const void* p, size_t size) { if (size) assert(fwrite(p, size, 1, current) == 1); }
static void put_text(Text text) { put(&text.size, sizeof(text.size)); if (text.size > 0 && text.size != INT_MAX) put(text.bytes, (size_t)text.size); }
static Text text(const char* s) { return (Text){(int)strlen(s), s}; }
static bool read_header(GameSaveInfo* out, Text module, Text pc, Text description)
{
    GameSaveInfo v = {.version = 25, .map = 7, .pc_portrait = 3, .pc_level = 12, .pc_location = 99, .story_state = 4,
        .datetime = {5, 6}};
    if (current) fclose(current);
    current = tmpfile();
    assert(current);
    put(&v.version, sizeof(v.version));
    put_text(module);
    put_text(pc);
    put(&v.map, sizeof(v.map));
    put(&v.datetime, sizeof(v.datetime));
    put(&v.pc_portrait, sizeof(v.pc_portrait));
    put(&v.pc_level, sizeof(v.pc_level));
    put(&v.pc_location, sizeof(v.pc_location));
    put(&v.story_state, sizeof(v.story_state));
    put_text(description);
    return gamelib_saveinfo_load("Slot0001", out);
}
static void expect_numbers(const GameSaveInfo* s)
{
    assert(s->version == 25 && s->map == 7 && s->pc_portrait == 3 && s->pc_level == 12);
    assert(s->pc_location == 99 && s->story_state == 4 && s->datetime.days == 5 && s->datetime.milliseconds == 6);
}
static void expect(GameSaveInfo* s, const char* module, const char* pc, const char* description)
{
    assert(read_header(s, text(module), text(pc), text(description)));
    if (strcmp(s->module_name, module) || strcmp(s->pc_name, pc) || strcmp(s->description, description)) {
        fprintf(stderr, "FAIL: expected [%s] [%s] [%s], read [%s] [%s] [%s]\n",
            module, pc, description, s->module_name, s->pc_name, s->description);
        assert(!"save header text kept bytes from the previous save");
    }
    expect_numbers(s);
}
/* The first bytes that fit, with any setting and any encoding of the name. */
static void check_raw(GameSaveInfo* s, const char* name)
{
    static const char* const settings[] = {"utf-8", "windows-1250", "windows-1251", "windows-1252"};
    char expected[24] = "", copy[24];
    memcpy(expected, name, strnlen(name, 23));
    for (size_t i = 0; i < sizeof(settings) / sizeof(settings[0]); i++) {
        setenv("ARCANUM_GAME_ENCODING", settings[i], 1);
        assert(read_header(s, text(name), text(name), text(name)));
        expect_numbers(s);
        assert(!strcmp(s->module_name, name) && !strcmp(s->description, name));
        assert(!memcmp(s->pc_name, expected, strlen(expected) + 1));
        gamelib_saveinfo_copy_string(copy, sizeof(copy), name);
        assert(!strcmp(copy, expected));
    }
}
/* `count` ASCII letters and one character, as the Modern save screen shows
 * them: a character that fits is kept, one cut at the field's end goes. */
static void check_shown(size_t count, const char* character)
{
    char name[64] = "", field[24], before[24];
    size_t width = strlen(character);
    memset(name, 'n', count);
    strcpy(name + count, character);
    gamelib_saveinfo_copy_string(field, sizeof(field), name);
    memcpy(before, field, sizeof(field));
    game_encoding = GAME_TEXT_UTF8;
    assert(strlen(save_header_text(field, sizeof(field))) == (count + width <= 23 ? count + width : count));
    game_encoding = GAME_TEXT_CP1251;
    assert(!strcmp(save_header_text(field, sizeof(field)), field));
    assert(!memcmp(field, before, sizeof(field)));
}
/* A real payload: `size` stored bytes, then the rest of the header. */
static void check_huge(GameSaveInfo* s, long size, long missing)
{
    int stored = (int)size, version = 25;
    GameSaveInfo v = {.map = 7, .pc_portrait = 3, .pc_level = 12, .pc_location = 99, .datetime = {5, 6}, .story_state = 4};
    if (current) fclose(current);
    current = tmpfile();
    assert(current);
    put(&version, sizeof(version));
    put_text(text("Arcanum"));
    put(&stored, sizeof(stored));
    put("Maximilian the Extraordinary", 28);
    assert(!fseek(current, size - 28 - missing, SEEK_CUR));
    if (!missing) {
        put(&v.map, sizeof(v.map)); put(&v.datetime, sizeof(v.datetime));
        put(&v.pc_portrait, sizeof(v.pc_portrait)); put(&v.pc_level, sizeof(v.pc_level));
        put(&v.pc_location, sizeof(v.pc_location)); put(&v.story_state, sizeof(v.story_state));
        put_text(text("Inn"));
    } else {
        put("", 1);
    }
    reads = 0;
    bytes_read = 0;
    assert(gamelib_saveinfo_load("Slot0001", s) == !missing);
    assert(reads <= 16 && bytes_read < 200);
    if (missing) return;
    expect_numbers(s);
    assert(!strcmp(s->pc_name, "Maximilian the Extraord") && !strcmp(s->description, "Inn"));
}
int main(void)
{
    static const char* characters[] = {"\xD0\xB0", "\xE2\x82\xAC", "\xF0\x9F\x98\x80"};
    static GameSaveInfo s;
    char longest[24], module[256], oversized[512];
    memset(longest, 'n', 23); longest[23] = 0;
    memset(module, 'm', 255); module[255] = 0;

    expect(&s, "Long module name", "Maximilian", "Tarant evening");
    expect(&s, "Arcanum", "Bob", "Inn");
    /* Bytes are returned as stored, in whatever encoding the save used. */
    expect(&s, "Arcanum", "\xCD\xF1igo", "Jos\xE9");
    expect(&s, "Arcanum", "Ivo", "");
    /* The longest values that fit with their terminator. */
    expect(&s, module, longest, module);
    expect(&s, "Arcanum", "Bob", "Inn");

    /* A pregenerated hero can have a longer name. The game writes such headers,
     * so the name is cut to its field and everything after it stays correct. */
    memset(oversized, 'x', sizeof(oversized));
    for (int size = 24; size <= 37; size++) {
        assert(read_header(&s, text("Arcanum"), (Text){size, oversized}, text("Inn")));
        assert(strlen(s.pc_name) == 23 && !strncmp(s.pc_name, oversized, 23));
        expect_numbers(&s);
        assert(!strcmp(s.module_name, "Arcanum") && !strcmp(s.description, "Inn"));
    }
    assert(read_header(&s, (Text){300, oversized}, text("Bob"), (Text){256, oversized}));
    assert(strlen(s.module_name) == 255 && !strcmp(s.pc_name, "Bob") && strlen(s.description) == 255);
    expect_numbers(&s);

    /* The setting never changes the stored bytes. */
    static const char* names[] = {"Bob", "\xCD\xF1igo", "Александрова", "nnnnnnnnnnnnnnnnnnnnnn\xE9tail",
        "nnnnnnnnnnnnnnnnnnnnnn\xD0\xB0tail", "\xCC\xE0\xEA\xF1\xE8\xEC\xE8\xEB\xE8\xE0\xED \xC0\xEB\xE5\xEA\xF1\xE0\xED\xE4\xF0\xEE\xE2\xE8\xF7"};
    for (size_t i = 0; i < sizeof(names) / sizeof(names[0]); i++) check_raw(&s, names[i]);

    /* Only the Modern save screen leaves out a cut character. */
    for (size_t i = 0; i < 3; i++)
        for (size_t count = 23 - strlen(characters[i]); count <= 23; count++) check_shown(count, characters[i]);
    game_encoding = GAME_TEXT_UTF8;
    char full[24] = "";
    memcpy(full, "Александрова", 23);
    assert(!strcmp(save_header_text(full, sizeof(full)), "Александров"));
    /* Shorter text was not cut here; what it ends with is left to the font. */
    assert(!strcmp(save_header_text("Jos\xE9", 24), "Jos\xE9"));
    assert(!strcmp(save_header_text("", 24), ""));

    /* The rest of a very long field is skipped at once, and a length that runs
     * past the end of the file fails, also by one byte. */
    check_huge(&s, 64L << 20, 0);
    check_huge(&s, 64L << 20, 1);
    check_huge(&s, 64L << 20, 32L << 20);
    /* A file length that failed or does not fit in an int. */
    static const int lengths[] = {-1, INT_MIN, INT_MIN + 1, 0, 3};
    for (size_t i = 0; i < sizeof(lengths) / sizeof(lengths[0]); i++) {
        reported_length = &lengths[i];
        assert(!read_header(&s, text("Arcanum"), text("Bob"), text("Inn")));
    }
    reported_length = NULL;

    /* Damaged lengths fail without writing past the field. */
    assert(!read_header(&s, text("Arcanum"), (Text){-1, oversized}, text("Inn")));
    assert(!read_header(&s, text("Arcanum"), text("Bob"), (Text){INT_MAX, ""}));
    /* The last field too: enough bytes to fill it, but fewer than declared. */
    char last[600];
    memset(last, 'x', sizeof(last));
    assert(read_header(&s, text("Arcanum"), text("Bob"), (Text){600, last}) && strlen(s.description) == 255);
    assert(!ftruncate(fileno(current), ftell(current) - 1));
    assert(!gamelib_saveinfo_load("Slot0001", &s));
    expect(&s, "Arcanum", "Bob", "Inn");
    fclose(current);
    puts("PASS: save header bytes are exact in every encoding, cut characters are not drawn, damaged and huge lengths are bounded");
}
'''

with tempfile.TemporaryDirectory(prefix='arcanum-save-header-') as folder:
    work = Path(folder)
    (work / 'test.c').write_text(code, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra', '-Werror',
                    '-I', str(root / 'source/src'),
                    '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                    str(work / 'test.c'), '-o', str(work / 'test')], check=True)
    subprocess.run([str(work / 'test')], cwd=work, check=True,
                   env={key: value for key, value in os.environ.items() if key != 'ARCANUM_GAME_ENCODING'})
