#!/usr/bin/env python3
"""Movie and ending-slide subtitles.

The engine reads NAME.srt (NAME.TRACK.srt for another audio track) beside a
movie or slide narration through the game file system, so the selected
language pack overrides the campaign's own file, and the English set bundled
in modern-ui/subtitles/en fills in when neither has one. This compiles the
SubRip parser under ASan/UBSan, then checks that movies, slides, the setting
and the Options toggle use it, that the log records file names and counts
only, and that every bundled file is valid and shipped in the packages.
"""
from pathlib import Path
import os
import re
import shlex
import subprocess
import tempfile
import importlib.util
import unicodedata

root = Path(__file__).resolve().parents[1]
src = root / 'source/src'
ui = src / 'ui'


def text(path):
    return (src / path).read_text(encoding='utf-8')


code = r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "modern_subtitle_cues.h"

static ModernSubtitleTrack parse(const char* s, bool ok)
{
    ModernSubtitleTrack t;
    assert(modern_subtitle_parse(s, strlen(s), &t) == ok);
    return t;
}

int main(void)
{
    /* BOM, CRLF, comma and dot milliseconds, a block without a counter,
     * surrounding blanks and multi-line text. */
    ModernSubtitleTrack t = parse(
        "\xEF\xBB\xBF" "1\r\n00:00:01,000 --> 00:00:02,500\r\n  First line  \r\nsecond\r\n\r\n"
        "00:01:00.250 --> 00:01:03.000 X1:10\r\n\xD0\x9F\xD1\x80\xD0\xB8\xD0\xB2\xD0\xB5\xD1\x82\r\n", true);
    assert(t.count == 2 && t.skipped == 0);
    assert(t.cues[0].start_ms == 1000 && t.cues[0].end_ms == 2500);
    assert(strcmp(t.cues[0].text, "First line\nsecond") == 0);
    assert(t.cues[1].start_ms == 60250 && t.cues[1].end_ms == 63000);
    assert(strcmp(t.cues[1].text, "\xD0\x9F\xD1\x80\xD0\xB8\xD0\xB2\xD0\xB5\xD1\x82") == 0);
    assert(modern_subtitle_find(&t, 999) == -1);
    assert(modern_subtitle_find(&t, 1000) == 0);
    assert(modern_subtitle_find(&t, 2500) == -1);
    assert(modern_subtitle_find(&t, 62000) == 1);
    modern_subtitle_free(&t);

    /* Malformed, reversed and empty blocks are skipped; cues are sorted and
     * overlaps show the later cue. */
    t = parse("1\n00:00:05,000 --> 00:00:09,000\nlater\n\n"
              "2\nnot a time\ntext\n\n"
              "3\n00:00:04,000 --> 00:00:03,000\nreversed\n\n"
              "4\n00:00:06,000 --> 00:00:07,000\n\n"
              "5\n00:00:01,000 --> 00:00:06,000\nearlier\n", true);
    assert(t.count == 2 && t.skipped == 3);
    assert(strcmp(t.cues[0].text, "earlier") == 0 && strcmp(t.cues[1].text, "later") == 0);
    assert(modern_subtitle_find(&t, 5500) == 1 && modern_subtitle_find(&t, 2000) == 0);
    modern_subtitle_free(&t);

    /* Invalid UTF-8, embedded NUL, no usable cue and oversized input fail. */
    t = parse("1\n00:00:01,000 --> 00:00:02,000\n\xC0\xAF\n", false);
    assert(t.count == 0 && t.cues == NULL);
    ModernSubtitleTrack u;
    assert(!modern_subtitle_parse("1\n00:00:01,000 --> 00:00:02,000\na\0b\n", 36, &u));
    parse("just text\n", false);
    char* big = malloc(MODERN_SUBTITLE_MAX_BYTES + 1);
    memset(big, 'a', MODERN_SUBTITLE_MAX_BYTES + 1);
    assert(!modern_subtitle_parse(big, MODERN_SUBTITLE_MAX_BYTES + 1, &u));
    free(big);
    assert(modern_subtitle_find(NULL, 0) == -1);
    puts("PASS: SubRip cues parse, sort and resolve by time; invalid files are rejected");
    return 0;
}
'''

subtitles = text('ui/modern_subtitles.c')
header = text('ui/modern_subtitles.h')
assert '#define MODERN_SUBTITLES_KEY "modern subtitles"' in header
# Lookup through the game file system, track-specific names, setting honoured.
assert '"%.*s.%d.srt"' in subtitles and '"%.*s.srt"' in subtitles
assert subtitles.count('tig_file_exists(path, NULL)') == 2 and 'SDL_tolower' in subtitles, 'lowercase pack paths are found'
assert 'tig_file_exists(path, NULL)' in subtitles and 'tig_file_fopen(path, "rb")' in subtitles
assert 'settings_get_value(&settings, MODERN_SUBTITLES_KEY)' in subtitles
# The campaign directory is mounted after the pack, so the pack file is read
# directly and first; the campaign's file only when the pack has none.
opener = subtitles[subtitles.index('ModernSubtitles* modern_subtitles_open('):]
assert '"modern-ui/language-packs/%s/module"' in subtitles
assert '#define MODERN_SUBTITLES_BUNDLED "modern-ui/subtitles/en"' in header
assert (opener.index('pack_file(path, pack)') < opener.index('SDL_LoadFile(pack, &size)')
        < opener.index('base_file(path, &data, &size)') < opener.index('disk_file(MODERN_SUBTITLES_BUNDLED, path, pack)')
        < opener.index('source = "bundled";')), 'pack, then campaign, then the bundled English file'
# Log: names and counts only, rotated, rate-limited.
log = subtitles[subtitles.index('static void subtitles_log'):subtitles.index('static const char* base_name')]
assert '"ArcanumModern/subtitles.log"' in log and '"ArcanumModern/subtitles.previous.log"' in log
assert 'entries++ >= 20' in log and 'modern_diagnostic_log_append' in log
for event in ('event=missing', 'event=unusable', 'event=loaded', 'event=font_unavailable'):
    assert event in subtitles, event
assert 'cues[subtitles->cue].text' not in log
# Rendering uses the interface font in output pixels.
assert 'SDL_LoadFile("modern-ui/Book.ttf"' in subtitles
assert 'SDL_LOGICAL_PRESENTATION_DISABLED' in subtitles

gmovie = text('game/gmovie.c')
assert gmovie.count('modern_subtitles_prepare_movie(path, sound_track);') == 2, 'both playback attempts use the game path'
assert 'modern_subtitles_close(modern_subtitles_take_movie());' in gmovie
movie = text('ui/modern_movie.c')
assert 'movie.subtitles = modern_subtitles_take_movie();' in movie
assert re.search(r'modern_subtitles_update\(movie->subtitles, [^;]*timestamp[^;]*\);\s*modern_subtitles_draw\(movie->subtitles, movie->renderer\);', movie)
assert 'modern_subtitles_close(movie.subtitles);' in movie

slide = text('ui/slide_ui.c')
assert 'slide_ui_subtitles = modern_subtitles_open(speech_path, 0, "slide");' in slide
assert 'modern_subtitles_update(slide_ui_subtitles, (Uint64)elapsed)' in slide
assert 'modern_subtitles_draw(slide_ui_subtitles, renderer);' in slide
assert 'modern_subtitles_close(slide_ui_subtitles);' in slide

gamelib = text('game/gamelib.c')
assert 'settings_register(&settings, MODERN_SUBTITLES_KEY, "1", NULL);' in gamelib
menu = text('ui/modern_ui.c')
assert re.search(r'if\(options_tab==1\)\{\s*bool on=settings_get_value\(&settings,MODERN_SUBTITLES_KEY\)', menu)
assert re.search(r'case 449:\s*if\s*\(type\s*==\s*MM_WINDOW_OPTIONS\s*&&\s*options_tab\s*==\s*1\)', menu)
assert re.search(r'\(options_tab\s*==\s*1\s*&&\s*action\s*==\s*449\)', text('ui/modern_gamepad_ui.inc'))

# Pack tools accept the same subtitle paths as the launcher.
pack_rule = re.search(r"SUBTITLES = re.compile\(r'([^']+)'\)", (root / 'tools/language-packs/pack.py').read_text(encoding='utf-8')).group(1)
launcher_rule = re.search(r'r"\^(module/[^"]+\.srt)\$"', (root / 'tools/launcher/src/pack_validation.rs').read_text(encoding='utf-8')).group(1)
assert pack_rule == launcher_rule, (pack_rule, launcher_rule)
for good in ('module/movies/01138.srt', 'module/movies/02112.1.srt', 'module/sound/speech/slide/v13_m.srt'):
    assert re.fullmatch(pack_rule, good), good
for bad in ('global/movies/01138.srt', 'module/movies/A0021.srt', 'module/sound/speech/01324/v1_m.srt'):
    assert not re.fullmatch(pack_rule, bad), bad

# The bundled English set: paths a pack may use, UTF-8 NFC SubRip with
# ordered times, and every file in the release asset list.
bundled = root / 'game/modern-ui/subtitles/en'
files = sorted(bundled.rglob('*'))
assert files, 'bundled English subtitles'
stamp = r'(\d\d):(\d\d):(\d\d),(\d{3})'
def ms(m, i):
    h, mi, sec, milli = (int(m.group(i + k)) for k in range(4))
    return ((h * 60 + mi) * 60 + sec) * 1000 + milli
for path in files:
    if path.is_dir():
        continue
    name = path.relative_to(bundled).as_posix()
    assert re.fullmatch(pack_rule, 'module/' + name), name
    data = path.read_bytes().decode('utf-8')
    assert unicodedata.is_normalized('NFC', data) and '\r' not in data, name
    blocks = [b.split('\n') for b in data.strip('\n').split('\n\n')]
    previous = 0
    for block in blocks:
        m = re.fullmatch(stamp + ' --> ' + stamp, block[1])
        assert block[0].isdigit() and m and len(block) > 2 and all(line.strip() for line in block[2:]), (name, block)
        start, end = ms(m, 1), ms(m, 5)
        assert previous <= start < end, (name, block[1])
        previous = start
spec = importlib.util.spec_from_file_location('windows_package', root / 'tools/package-windows.py')
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)
shipped = {name for name in package.ASSETS if name.startswith('subtitles/')}
assert shipped == {path.relative_to(bundled.parent.parent).as_posix() for path in files if path.is_file()}
print(f'PASS: {len(shipped)} bundled English subtitle files are valid and packaged')

cmake = (root / 'source/CMakeLists.txt').read_text(encoding='utf-8')
assert '"src/ui/modern_subtitle_cues.c"' in cmake and '"src/ui/modern_subtitles.c"' in cmake

with tempfile.TemporaryDirectory(prefix='renaissance-subtitles-') as tmp:
    source = Path(tmp) / 'test.c'
    binary = Path(tmp) / 'test'
    source.write_text(code, encoding='utf-8')
    subprocess.run([*shlex.split(os.environ.get('CC', 'cc')), '-std=c17', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-I', ui, '-I', src,
                    source, ui / 'modern_subtitle_cues.c', '-o', binary], check=True)
    print(subprocess.run([str(binary)], check=True, stdout=subprocess.PIPE, text=True).stdout.strip())
