#!/usr/bin/env python3
"""Drive the start-up HD dialog with synthetic movies and the real download helper.

check.py PROBE HELPER [--captures DIR] [--interface TSV]. Nothing here needs game data or a network.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import http.server
import json
import os
from pathlib import Path
import shutil
import shlex
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
PRESETS = {'800': 3, '1080': 5, '1440': 7}
MOVIES = ('50000.bik', 'SierraLogo.bik')
PICTURES = {'portraits': 'HUM_01.png', 'slides': 'arcanum-a.png'}
options = argparse.Namespace()


def movie(preset, name):
    seed = (preset+name).encode()
    return b'BIKi'+(seed*(1 << 16))[:PRESETS[preset]*60000]


def picture(kind):
    size = {'portraits': (256, 256), 'slides': (3200, 2400)}[kind]
    return b'\x89PNG\r\n\x1a\n'+struct.pack('>I4sII', 13, b'IHDR', *size)+kind.encode()*2000


class Server(http.server.ThreadingHTTPServer):
    """A local source that can stall, so a download can be caught half way."""
    daemon_threads = True

    def __init__(self, folder):
        self.folder, self.stall_after, self.stalls = folder, None, '.bik'
        self.asked = None  # called when the file list is asked for; False answers 404
        super().__init__(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.shutdown()
        self.server_close()

    @property
    def url(self):
        return f'http://127.0.0.1:{self.server_port}/'


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        path = self.server.folder/self.path.lstrip('/')
        if not path.is_file():
            return self.send_error(404)
        if path.name == 'manifest.json' and self.server.asked and not self.server.asked():
            return self.send_error(404)
        data, start = path.read_bytes(), 0
        if wanted := self.headers.get('Range'):
            start = int(wanted.split('=')[1].split('-')[0])
            self.send_response(206)
            self.send_header('Content-Range', f'bytes {start}-{len(data)-1}/{len(data)}')
        else:
            self.send_response(200)
        self.send_header('Content-Length', str(len(data)-start))
        self.end_headers()
        try:
            limit = self.server.stall_after
            if limit is not None and path.suffix == self.server.stalls:
                self.wfile.write(data[start:limit])
                self.wfile.flush()
                while self.server.stall_after is not None:
                    time.sleep(.02)
                start = max(start, limit)
            self.wfile.write(data[start:])
        except OSError:
            pass


class HdFiles(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.game, self.source = Path(temporary.name)/'game', Path(temporary.name)/'source'
        shutil.copytree(ROOT/'game/modern-ui', self.game/'modern-ui')
        (self.game/'ArcanumModern/hd').mkdir(parents=True)
        self.set_free(20_000_000_000)
        if options.interface:
            pack = self.game/'modern-ui/language-packs/zz'
            pack.mkdir(parents=True)
            shutil.copy(options.interface, pack/'interface.tsv')
        for preset in PRESETS:
            (self.source/preset).mkdir(parents=True)
            for name in MOVIES:
                (self.source/preset/name).write_bytes(movie(preset, name))
        self.list_movies()
        self.listed = None

    def publish_pictures(self, *kinds):
        for kind in kinds or PICTURES:
            base = self.source/'pictures'/kind
            (base/kind).mkdir(parents=True)
            (base/kind/PICTURES[kind]).write_bytes(picture(kind))
            subprocess.run([sys.executable, '-B', ROOT/'tools/build-hd-media-manifest.py', base, '--component', kind],
                           check=True, stdout=subprocess.DEVNULL)

    def assert_pictures(self, *kinds):
        found = {k: p.read_bytes() for k, n in PICTURES.items() if (p := self.game/f'modern-ui/hd-{k}'/n).exists()}
        self.assertEqual(found, {k: picture(k) for k in kinds})

    def list_movies(self):
        subprocess.run([sys.executable, '-B', ROOT/'tools/build-hd-media-manifest.py', self.source],
                       check=True, stdout=subprocess.DEVNULL)

    def run_dialog(self, *steps, size=(1280, 800), scale=100, page=False, source=None, ok=True, maps=False, **env):
        """Fails unless every step ran and the dialog then closed by itself. The
        question about local maps comes second, and only with `maps`."""
        environment = {k: v for k, v in os.environ.items() if not k.startswith(('ARCANUM_', 'PROBE_'))}
        if not maps:
            environment['PROBE_MAPS_READY'] = '1'
        source = source or self.listed
        # The production source list is no longer empty. Tests must never use it.
        environment['ARCANUM_HD_MEDIA_SOURCE'] = str(self.game/'unlisted' if source == 'none' else source or self.source)
        if options.interface:
            environment['ARCANUM_UI_LANGUAGE'] = 'zz'
        environment |= {k: str(v) for k, v in env.items()}
        # Model a deliberately unlisted component without the production service.
        # The real local helper still provides free space, state and error codes.
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        original = None
        if source == 'none' and helper.is_file():
            (self.game/'unlisted').mkdir(exist_ok=True)
            original = helper.read_bytes()
            with tempfile.NamedTemporaryFile(prefix='no-source-helper-', dir=helper.parent, delete=False) as copy:
                copy.write(original)
                local = Path(copy.name)
            local.chmod(0o755)
            quoted = shlex.quote(str(local))
            helper.write_text('#!/bin/sh\n'
                f'if [ "$1" = status ]; then out=$({quoted} "$@") || exit $?; '
                "printf '%s\\n' \"$out\" | sed -e 's/^source .*/source none/' -e 's/^component \\([^ ]*\\) .*/component \\1 none/'; "
                f'else exec {quoted} "$@"; fi\n')
        try:
            result = subprocess.run([options.probe, *map(str, size), str(scale), page if isinstance(page, str) else 'page' if page else 'offer', *steps],
                                    cwd=self.game, env=environment, capture_output=True, text=True, timeout=60)
        finally:
            if original is not None:
                helper.write_bytes(original)
                local.unlink()
        if not ok:
            self.assertNotEqual(result.returncode, 0)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout.splitlines()[-1])

    def shot(self, name):
        folder = options.captures or self.game
        return f'shot:{folder/name}.png'

    def installed(self):
        root = self.game/'modern-ui/hd-movies'
        return {p.relative_to(root).as_posix() for p in root.rglob('*.bik')}

    def assert_installed(self, *presets):
        self.assertEqual(self.installed(), {f'{p}/{n}' for p in presets for n in MOVIES})
        for preset in presets:
            for name in MOVIES:
                self.assertEqual((self.game/'modern-ui/hd-movies'/preset/name).read_bytes(), movie(preset, name))

    def set_free(self, size):
        """Free space comes from the helper's trial switch, never from this machine."""
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        helper.write_text(f'#!/bin/sh\nexec "{options.helper}" "$@" --assume-free {size}\n')
        helper.chmod(0o755)

    def let_go_when_told(self, server):
        """The step touch:go ends the stall, so a slow machine changes nothing."""
        def release():
            while not (self.game/'go').exists() and server.stall_after is not None:
                time.sleep(.02)
            server.stall_after = None
        threading.Thread(target=release, daemon=True).start()

    def test_preset_follows_the_screen(self):
        for size, preset in {(1280, 800): '800', (1600, 900): '800', (1920, 1080): '1080',
                             (2560, 1440): '1440', (3440, 1440): '1440'}.items():
            with self.subTest(size=size):
                shutil.rmtree(self.game/'modern-ui/hd-media', ignore_errors=True)
                self.run_dialog(f'expect:suggested={preset}', f'expect:preset={preset}', 'expect:movies=1',
                                'expect:offer=media', 'expect:selected=play', 'key:esc', size=size)
        self.assertEqual(self.installed(), set())

    def test_accepts_everything_with_one_button(self):
        self.publish_pictures()
        result = self.run_dialog('expect:pictures_row=0', 'expect:movies_row=0', self.shot('1-offer'), 'pad:dpup',
                                 'expect:selected=start', 'pad:a', 'wait:offer=maps', self.shot('2-maps'), 'pad:b',
                                 maps=True, PROBE_FINISH=1)
        self.assertEqual((result['proceed'], result['download']), (True, 'done'))
        self.assert_installed('800')
        self.assert_pictures(*PICTURES)
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False))

    def test_changes_the_preset_with_a_gamepad_and_keyboard(self):
        self.run_dialog('pad:dpdown', 'expect:selected=advanced', 'pad:a', 'expect:selected=movies', 'expect:advanced=0',
                        'pad:dpright', 'expect:preset=1080',
                        self.shot('3-advanced'), 'pad:dpleft', 'pad:dpleft', 'expect:preset=800',
                        'key:right', 'key:right', 'key:right', 'expect:preset=1440', 'click:less', 'expect:preset=1080',
                        'pad:a', 'expect:movies=0', 'pad:a', 'expect:movies=1', 'pad:dpdown', 'expect:selected=start', 'pad:a')
        self.assert_installed('1080')

    def test_nothing_selected_cannot_start(self):
        self.run_dialog('click:advanced', 'click:movies', 'expect:start=0', 'click:start', 'expect:start=0', 'pad:b')

    def test_pictures_without_the_movies(self):
        self.publish_pictures()
        self.run_dialog('click:advanced', 'click:movies', 'expect:start=1', 'click:start')
        self.assertEqual(self.installed(), set())
        self.assert_pictures(*PICTURES)
        # The answer was given, so the movies are not asked about at every start.
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False))
        self.run_dialog('wait:idle', 'click:800', 'wait:ready=800', 'key:esc', page=True)
        self.assert_installed('800')

    def test_only_offered_parts_are_named(self):
        self.publish_pictures('slides')
        self.run_dialog('expect:parts=2', self.shot('22-slides-only'), 'click:start')
        self.assert_pictures('slides')

    def change_status(self, *lines):
        """The real answer, except for lines that begin like these."""
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        edits = ''.join(f" -e 's/^{' '.join(line.split()[:-1])} .*/{line}/'" for line in lines)
        helper.write_text(f'#!/bin/sh\nif [ "$1" = status ]; then "{options.helper}" "$@" --assume-free 20000000000 | sed{edits}; '
                          f'else exec "{options.helper}" "$@" --assume-free 20000000000; fi\n')

    def test_a_part_without_a_source_is_not_offered(self):
        self.publish_pictures()
        for state in 'none', 'offline', 'busy':
            with self.subTest(state=state):
                self.change_status(f'component movies {state}')
                self.run_dialog('expect:movies=0', 'expect:advanced=0', 'expect:parts=2', 'key:esc')
        self.change_status('component movies none')
        self.run_dialog('click:start')
        self.assert_pictures(*PICTURES)
        self.assertEqual(self.installed(), set())

    def test_a_part_that_was_not_reached_is_not_noted_as_offered(self):
        self.publish_pictures()
        settings = self.game/'modern-ui/settings.ini'
        for state, bits in ('ready', 8|1), ('offline', 1), ('busy', 1):
            with self.subTest(state=state):
                settings.unlink(missing_ok=True)
                self.change_status(f'component portraits {state}')
                self.run_dialog('expect:movies=1', 'key:esc')
                self.assertIn(f'HdMoviesOffered={bits}', settings.read_text().split())
        for state, bits in ('offline', 8), ('busy', 8):
            with self.subTest(movies=state):
                settings.unlink(missing_ok=True)
                self.change_status(f'component movies {state}')
                self.run_dialog('expect:movies=0', 'key:esc')
                self.assertIn(f'HdMoviesOffered={bits}', settings.read_text().split())

    def test_an_unusable_folder_of_one_kind_leaves_the_rest(self):
        self.publish_pictures()
        state = self.game/'modern-ui/hd-media/portraits'
        state.mkdir(parents=True)
        (state/'wanted').write_text('not a preset\n')
        (self.game/'modern-ui/hd-portraits').symlink_to(self.source)
        self.run_dialog('expect:movies=1', 'expect:parts=2', 'click:start', 'wait:offer=maps', 'key:esc', maps=True, PROBE_FINISH=1)
        self.assert_installed('800')
        self.assert_pictures('slides')

    def test_only_a_new_part_is_offered_after_a_refusal(self):
        self.run_dialog('click:start')
        self.publish_pictures()
        settings = self.game/'modern-ui/settings.ini'
        settings.write_text(settings.read_text().replace('HdMoviesOffered=1\n', 'HdMoviesOffered=9\n'))
        # The pictures were declined; a larger screen brings only its movies.
        self.run_dialog('expect:movies=1', 'expect:preset=1440', 'expect:parts=1', 'key:esc', size=(2560, 1440))
        self.assertIn('HdMoviesOffered=13', settings.read_text())
        # The movies of this screen were declined; the pictures are new.
        settings.write_text(settings.read_text().replace('HdMoviesOffered=13', 'HdMoviesOffered=5'))
        self.run_dialog('expect:movies=0', 'expect:advanced=0', 'expect:parts=2', 'click:start', size=(2560, 1440))
        self.assert_pictures(*PICTURES)
        self.assert_installed('800')

    def test_unfinished_movies_give_no_space_to_the_pictures(self):
        self.publish_pictures()
        self.half_finish_1080()
        self.set_free((64 << 20)+10_000)
        self.run_dialog('expect:preset=1080', 'expect:start=0', 'key:esc')

    def test_a_refusal_holds_although_the_helper_cannot_run(self):
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        good, settings = helper.read_text(), self.game/'modern-ui/settings.ini'
        for failure in None, 'kill -9 $$', 'exit 127':
            with self.subTest(failure=failure):
                settings.unlink(missing_ok=True)
                self.agree_to('800')
                helper.write_text(f'#!/bin/sh\n{failure}\n')
                helper.chmod(0o755 if failure else 0o644)
                self.run_dialog('expect:offer=blocked', 'click:skip')
                helper.write_text(good)
                helper.chmod(0o755)
                self.run_dialog('expect:offer=maps', 'key:esc', maps=True, PROBE_FINISH=1)
                self.assertEqual(self.installed(), set())

    def test_a_refusal_holds_although_giving_up_fails(self):
        self.agree_to('800')
        self.set_free(1_000_000)
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        helper.write_text(helper.read_text().replace('exec', '[ "$1" = cancel ] && kill -9 $$\nexec'))
        self.run_dialog('expect:start=0', 'click:skip')
        self.set_free(20_000_000_000)
        self.run_dialog('expect:offer=maps', 'key:esc', maps=True, PROBE_FINISH=1)
        self.assertEqual(self.installed(), set())

    def test_partial_pictures_that_were_stopped_can_be_deleted(self):
        self.publish_pictures()
        self.queue('portraits')
        state = self.game/'modern-ui/hd-media/portraits'
        sha = hashlib.sha256(picture('portraits')).hexdigest()
        part = state/f'{sha}.part'
        part.write_bytes(picture('portraits')[:99])
        (state/'partials').write_text(sha+'\n')
        self.change_status(*(f'component {kind} none' for kind in PICTURES))
        self.run_dialog('wait:idle', 'click:pictures', 'expect:confirm=pictures', 'click:pictures', 'wait:idle',
                        'expect:remove_failed=0', 'key:esc', page=True)
        self.assertFalse(part.exists())

    def test_a_retry_waits_until_the_files_are_known(self):
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        helper.write_text(f'#!/bin/sh\n[ "$1" = install ] && touch broken && exit 5\n[ -e broken ] && exit 1\nexec "{options.helper}" "$@"\n')
        self.run_dialog('click:advanced', 'click:movies', 'click:movies', 'click:start', 'wait:movies=failed', 'wait:space=unknown',
                        'expect:retry=0', 'click:play')

    def test_agreed_pictures_go_on_without_movies_that_do_not_fit(self):
        """After "don't ask again" nothing may be asked, so what fits is received."""
        self.publish_pictures()
        self.agree_to('1080')
        self.queue('slides')
        (self.game/'modern-ui/settings.ini').write_text('SkipHdOffer=1\n')
        self.set_free((64 << 20)+100_000)
        self.resume()
        self.assert_pictures('slides')
        self.assertEqual((self.installed(), self.wanted()), (set(), ['1080']))

    def test_waiting_parts_are_shown_and_finished_ones_noticed(self):
        self.publish_pictures()
        with Server(self.source) as server:
            server.stall_after, server.stalls = 100, '.png'
            self.run_dialog('wait:idle', 'click:pictures', 'wait:idle', 'click:800', 'wait:idle', 'wait:movies=running', 'expect:running=800',
                            'expect:running=pictures', 'key:esc', page=True, source=server.url)
            server.stall_after, server.stalls = 60000, '.bik'
            self.run_dialog('wait:idle', 'click:800', 'wait:ready=pictures', 'wait:movies=running', 'expect:running=800',
                            'key:esc', page=True, source=server.url)
            server.stall_after = None

    def test_a_quick_second_choice_keeps_the_first(self):
        """The helper of the first one is replaced before it could record anything."""
        self.publish_pictures()
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        helper.write_text(helper.read_text().replace('exec', '[ "$1" = install ] && sleep .5\nexec', 1))
        self.run_dialog('wait:idle', 'click:pictures', 'click:800', 'click:1440', 'wait:movies=done', 'key:esc', page=True)
        self.assert_pictures(*PICTURES)
        self.assert_installed('800', '1440')
        self.assertEqual(self.wanted(), [])

    def test_a_cancelled_second_choice_keeps_the_first(self):
        self.publish_pictures()
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        helper.write_text(helper.read_text().replace('exec', '[ "$1" = install ] && sleep .5\nexec', 1))
        self.run_dialog('wait:idle', 'click:pictures', 'click:800', 'click:800', 'wait:movies=done', 'key:esc', page=True)
        self.assert_pictures(*PICTURES)
        self.assertEqual(self.installed(), set())
        self.assertEqual(self.wanted(), [])

    def queue(self, kind):
        state = self.game/'modern-ui/hd-media'/kind
        state.mkdir(parents=True)
        shutil.copy(self.source/'pictures'/kind/'manifest.json', state)
        (state/'wanted').write_text(kind+'\n')

    def test_pictures_are_offered_once_to_a_player_who_has_the_movies(self):
        """Also when their lists could not be reached at the first offer."""
        self.run_dialog('expect:parts=1', 'click:start')
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False))
        self.publish_pictures()
        self.run_dialog('expect:movies=0', 'expect:advanced=0', 'click:play')
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False))

    def test_movies_that_do_not_fit_do_not_hold_up_the_pictures(self):
        self.publish_pictures()
        self.set_free((64 << 20)+100_000)
        self.run_dialog('expect:start=1', self.shot('23-pictures-fit'), 'click:start', 'wait:movies=failed', 'expect:code=4',
                        self.shot('24-movies-wait'), 'click:play')
        self.assert_pictures(*PICTURES)
        self.assertEqual(self.installed(), set())
        self.run_dialog('expect:movies=1', 'expect:start=0', 'key:esc')
        self.set_free(20_000_000_000)
        # Observe the resumed download through the maps offer first. A failed
        # probe for a closed dialog could race the tiny completed download.
        self.resume()
        self.assert_installed('800')
        self.assertEqual(self.wanted(), [])
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False))

    def test_giving_up_movies_that_do_not_fit_keeps_the_pictures(self):
        self.publish_pictures()
        self.agree_to('1080')
        self.set_free((64 << 20)+100_000)
        self.run_dialog('expect:preset=1080', 'click:advanced', 'click:movies', 'expect:start=1', 'click:start')
        self.assert_pictures(*PICTURES)
        self.assertEqual(self.wanted(), [])

    def test_manages_the_pictures_as_one_row(self):
        self.publish_pictures()
        self.run_dialog('wait:idle', 'expect:pictures_row=1', self.shot('25-manage-pictures'), 'click:pictures',
                        'wait:ready=pictures', 'click:pictures', 'expect:confirm=pictures', 'click:pictures', 'wait:idle',
                        'key:esc', page=True)
        self.assert_pictures()

    def test_a_helper_that_cannot_run_is_named(self):
        """As after an archive tool dropped the permission to run programs."""
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        helper.chmod(0o644)
        self.run_dialog('expect:offer=blocked', 'expect:start=0', self.shot('26-blocked'), 'click:play')
        self.run_dialog(self.shot('27-manage-blocked'), 'key:esc', page=True)
        self.run_dialog('expect:offer=blocked', 'click:skip', 'wait:offer=maps', 'click:play', maps=True)
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False))
        helper.unlink()
        (self.game/'modern-ui/settings.ini').unlink()
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False))

    def test_decline_now_and_for_good(self):
        result = self.run_dialog('click:play', 'wait:offer=maps', 'click:play', maps=True)
        self.assertEqual((result['skip_maps'], result['skip_offer']), (0, 0))
        result = self.run_dialog('click:skip', 'wait:offer=maps', 'click:skip', maps=True)
        self.assertEqual((result['skip_maps'], result['skip_offer']), (1, 1))
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False, maps=True))
        self.assertEqual(self.installed(), set())

    def test_refusing_maps_does_not_refuse_movies_never_shown(self):
        result = self.run_dialog('expect:offer=maps', 'click:skip', source='none', maps=True)
        self.assertEqual((result['skip_maps'], result['skip_offer']), (1, 0))
        self.run_dialog('expect:offer=media', 'click:start', maps=True)
        self.assert_installed('800')

    def test_an_old_refusal_of_maps_still_allows_movies(self):
        (self.game/'modern-ui/settings.ini').write_text('SkipMapGeneration=1\n')
        self.run_dialog('expect:offer=media', 'expect:movies=1', 'click:start', maps=True)
        self.assert_installed('800')

    def test_playing_leaves_the_download_running(self):
        with Server(self.source) as server:
            server.stall_after = 60000
            shown = Path(self.shot('28-maps-next').removeprefix('shot:'))
            shown.unlink(missing_ok=True)

            def release():
                while server.stall_after is not None:
                    time.sleep(.05)
                    if shown.exists():
                        server.stall_after = None
            waiting = threading.Thread(target=release, daemon=True)
            waiting.start()
            result = self.run_dialog('click:start', 'wait:bytes=1', self.shot('4-progress'), 'click:play',
                                     'wait:offer=maps', 'wait:movies=running', self.shot('28-maps-next'), 'key:esc',
                                     source=server.url, maps=True, PROBE_FINISH=1)
            server.stall_after = None
            waiting.join()
        self.assertEqual(result['download'], 'done')
        self.assert_installed('800')

    def test_an_interrupted_download_resumes_at_the_next_start(self):
        with Server(self.source) as server:
            server.stall_after = 60000
            result = self.run_dialog('click:start', 'wait:bytes=1', 'close', source=server.url)
            self.assertEqual((result['proceed'], result['download']), (False, 'running'))
            self.assertEqual(self.installed(), set())
            self.assertTrue(list((self.game/'modern-ui/hd-media').glob('*.part')))
            server.stall_after = None
            # Only maps are asked about now; the agreed movies continue by themselves.
            result = self.run_dialog('expect:offer=maps', 'key:esc', maps=True, source=server.url, PROBE_FINISH=1)
        self.assertEqual(result['download'], 'done')
        self.assert_installed('800')

    def test_an_unsafe_drive_is_named(self):
        """The refusal itself is tested in the helper, on real FAT volumes."""
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        helper.write_text(helper.read_text().replace('exec', '[ "$1" = install ] && exit 8\nexec', 1))
        self.run_dialog('click:start', 'wait:movies=failed', 'expect:code=8', 'expect:retry=1',
                        self.shot('20-unsafe-drive'), 'click:play')
        self.assertFalse(self.installed())

    def test_an_overloaded_service_is_named(self):
        """Not as a missing connection. What was received and agreed to stays."""
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        good = helper.read_text()
        helper.write_text(good.replace('exec', '[ "$1" = install ] && exit 9\nexec', 1))
        self.run_dialog('click:start', 'wait:movies=failed', 'expect:code=9', 'expect:retry=1', 'expect:busy_error=1',
                        self.shot('31-overloaded'), 'click:play')
        settings = self.game/'modern-ui/settings.ini'
        settings.unlink(missing_ok=True)
        self.run_dialog('key:esc')
        settings.unlink(missing_ok=True)
        helper.write_text('#!/bin/sh\n'+f'"{options.helper}" "$@" --assume-free 20000000000 | sed "s/ready$/busy/"\n')
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False))
        self.assertNotIn('HdMoviesOffered=1', settings.read_text() if settings.exists() else '')
        self.run_dialog('wait:idle', 'expect:source=busy', 'expect:busy_row=1', self.shot('32-manage-overloaded'), 'key:esc', page=True)
        helper.write_text(good)
        self.run_dialog('expect:movies=1', 'key:esc')

    def test_overloaded_unlisted_portraits_do_not_make_installed_slides_everything(self):
        self.publish_pictures('slides')
        self.run_dialog('click:start')
        self.assert_installed('800')
        self.assert_pictures('slides')
        self.change_status('component portraits busy')
        self.run_dialog('wait:idle', 'expect:source=ready', 'expect:busy_row=1', 'expect:busy_picture=1',
                        'expect:all_row=0', 'key:esc', page=True)

    def test_overloaded_portraits_do_not_hide_downloadable_slides(self):
        self.publish_pictures('slides')
        self.change_status('component portraits busy')
        self.run_dialog('wait:idle', 'expect:source=ready', 'expect:busy_row=1', 'expect:busy_picture=1',
                        'expect:all_row=1', 'expect:pictures_row=1', 'click:pictures', 'wait:movies=done',
                        'wait:idle', 'expect:busy_picture=1', 'key:esc', page=True)
        self.assert_pictures('slides')
        self.assertFalse(self.installed())

    def test_overloaded_cached_portraits_do_not_reserve_space_for_healthy_slides(self):
        self.publish_pictures()
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        helper.write_text(f'#!/bin/sh\nif [ "$1" = status ]; then "{options.helper}" "$@" --assume-free 200000000 | '
                          "sed -e 's/^component portraits .*/component portraits busy/' "
                          "-e 's/^preset portraits .*/preset portraits 1 8000000000 8000000000 0 0/'; "
                          f'else exec "{options.helper}" "$@" --assume-free 200000000; fi\n')
        self.run_dialog('wait:idle', 'expect:source=ready', 'expect:busy_row=1', 'expect:busy_picture=1',
                        'expect:pictures_row=1', 'expect:all_row=1', 'key:esc', page=True)

    def test_a_damaged_file_is_reported_and_can_be_retried(self):
        bad = self.source/'800'/MOVIES[0]
        bad.write_bytes(movie('800', MOVIES[0])[:-1]+b'!')
        self.run_dialog('click:start', 'wait:movies=failed', 'expect:code=6', 'expect:retry=1',
                        self.shot('5-damaged'), 'click:retry', 'wait:movies=failed', 'click:play')
        self.assertNotIn('800/'+MOVIES[0], self.installed())
        bad.write_bytes(movie('800', MOVIES[0]))
        # The failed agreement has ended, so the next start asks again.
        self.run_dialog('expect:movies=1', 'click:start')
        self.assert_installed('800')

    def test_a_full_disk_still_shows_the_offer(self):
        self.set_free(1_000_000)
        self.run_dialog('expect:offer=media', 'expect:start=0', self.shot('6-full-disk'), 'click:start', 'expect:start=0', 'click:play')
        self.assertEqual(self.installed(), set())
        self.set_free(20_000_000_000)
        self.run_dialog('expect:start=1', 'click:start')
        self.assert_installed('800')

    def without_movies(self):
        """No source is listed; maps still need to know the disk."""
        self.listed = 'none'

    def break_status(self, until=None):
        """The helper cannot tell the free space, for good or until a file appears."""
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        test = f'[ ! -e {until} ] && ' if until else ''
        helper.write_text(helper.read_text().replace('exec', f'[ "$1" = status ] && {test}exit 1\nexec', 1))

    def test_maps_need_known_free_space(self):
        self.without_movies()
        for page in (True, False):
            with self.subTest(page=page):
                self.set_free(20_000_000_000)
                start, click = ('maps_row', 'click:maps') if page else ('start', 'click:start')
                self.run_dialog('wait:space=known', f'expect:{start}=1', 'key:esc', page=page, maps=True)
                self.break_status()
                self.run_dialog('expect:space=unknown', f'expect:{start}=0', self.shot(f'17-unknown-{page:d}'),
                                click, f'expect:{start}=0', 'wait:screen='+('page' if page else 'offer'),
                                'expect:mapjob=off', 'key:esc', page=page, maps=True)

    def test_a_full_disk_stops_maps_without_a_source(self):
        self.without_movies()
        self.set_free(1_000_000)
        self.run_dialog('expect:space=known', 'expect:offer=maps', 'expect:start=0', self.shot('18-full-maps-only'), 'click:start',
                        'expect:mapjob=off', 'click:play', maps=True)
        self.run_dialog('wait:space=known', 'expect:maps_row=0', self.shot('19-manage-full-maps-only'), 'click:maps',
                        'expect:mapjob=off', 'key:esc', page=True, maps=True)
        self.set_free(20_000_000_000)
        self.run_dialog('expect:start=1', 'click:start', 'wait:maps=running', 'maps:done', maps=True)
        self.run_dialog('wait:space=known', 'expect:maps_row=1', 'click:maps', 'wait:maps=running', 'maps:done', 'wait:screen=page', 'key:esc', page=True, maps=True)

    def test_free_space_is_asked_for_until_it_is_known(self):
        self.without_movies()
        self.break_status(until='answer')
        for page in (False, True):
            with self.subTest(page=page):
                (self.game/'answer').unlink(missing_ok=True)
                row = 'maps_row' if page else 'start'
                self.run_dialog('expect:space=unknown', f'expect:{row}=0', 'touch:answer',
                                'wait:space=known', 'wait:idle', f'expect:{row}=1', 'key:esc', page=page, maps=True)

    def agree_to(self, *presets):
        """Leaves an accepted download that has not received anything yet."""
        state = self.game/'modern-ui/hd-media'
        state.mkdir(exist_ok=True)
        shutil.copy(self.source/'manifest.json', state)
        (state/'wanted').write_text(' '.join(presets)+'\n')

    def test_an_agreed_download_that_no_longer_fits_is_offered_again(self):
        self.agree_to('1080')
        self.set_free(1_000_000)
        self.run_dialog('expect:movies=1', 'expect:preset=1080', 'expect:start=0', 'click:play')
        self.run_dialog('click:skip')
        self.set_free(20_000_000_000)
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False))
        self.assertEqual(self.installed(), set())

    def queued_slide(self, *movies):
        data = b"synthetic picture" * 100
        sha = hashlib.sha256(data).hexdigest()
        self.agree_to(*movies)
        state = self.game/'modern-ui/hd-media/slides'
        state.mkdir()
        (state/'manifest.json').write_text(json.dumps({'format':1, 'files':[
            dict(preset='slides', name='arcanum-test.png', bytes=len(data), sha256=sha)
        ]}))
        (state/'wanted').write_text('slides\n')
        part = state/f'{sha}.part'
        part.write_bytes(data[:55])
        (state/'partials').write_text(sha+'\n')
        return state, part

    def test_refusing_gives_up_agreed_pictures_too(self):
        state, part = self.queued_slide('1080')
        self.set_free(1_000_000)
        self.run_dialog('expect:movies=1', 'click:skip')
        self.assertEqual(((state/'wanted').read_text().split(), self.wanted()), ([], []))
        self.assertFalse(part.exists())

    def test_everything_agreed_to_goes_on_at_the_next_start(self):
        self.publish_pictures()
        self.agree_to('800')
        self.queue('slides')
        self.resume()
        self.assert_installed('800')
        self.assert_pictures('slides')

    def resume(self):
        """A start that asks only about maps, while the download goes on behind it."""
        result = self.run_dialog('expect:offer=maps', 'key:esc', maps=True, PROBE_FINISH=1)
        self.assertEqual(result['download'], 'done')

    def test_a_smaller_choice_replaces_one_that_no_longer_fits(self):
        need = {p: sum(len(movie(p, n)) for n in MOVIES) for p in PRESETS}
        self.agree_to('1080')
        self.set_free((64 << 20)+need['800'])
        self.run_dialog('expect:preset=1080', 'expect:start=0', 'click:advanced', 'click:less', 'expect:start=1', 'click:start')
        self.assert_installed('800')
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False))
        shutil.rmtree(self.game/'modern-ui/hd-movies')
        shutil.rmtree(self.game/'modern-ui/hd-media')
        self.agree_to('800', '1080')
        self.run_dialog('expect:preset=800', 'expect:start=1', 'click:start')
        self.assert_installed('800')

    def half_finish_1080(self):
        """One movie is installed, the other one has started, and the disk is now full."""
        self.set_free(20_000_000_000)
        self.run_dialog('click:advanced', 'click:more', 'click:start')
        state, name = self.game/'modern-ui/hd-media', MOVIES[1]
        (self.game/'modern-ui/hd-movies/1080'/name).unlink()
        data = movie('1080', name)
        sha = hashlib.sha256(data).hexdigest()
        (state/f'{sha}.part').write_bytes(data[:100_000])
        (state/'partials').write_text(sha+'\n')
        (state/'wanted').write_text('1080\n')
        (state/'complete').unlink()
        self.set_free(1_000_000)

    def test_giving_up_an_unfinished_size_frees_its_space(self):
        self.half_finish_1080()
        self.run_dialog('expect:preset=1080', self.shot('16-offer-again'), 'click:skip', scale=150)
        self.assertEqual(self.installed(), set())
        self.assertFalse(list((self.game/'modern-ui/hd-media').glob('*.part')))

    def test_replacing_an_unfinished_size_counts_the_space_it_frees(self):
        self.half_finish_1080()
        need = sum(len(movie('800', n)) for n in MOVIES)
        freed = len(movie('1080', MOVIES[0]))+100_000
        self.assertGreater(freed, need)
        # Alone too little, but enough once the unfinished size is gone.
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        room = (64 << 20)+need
        helper.write_text(f'#!/bin/sh\n[ -d modern-ui/hd-movies/1080 ] && [ "$1" = status ] && free={room-freed} || free={room}\n'
                          f'exec "{options.helper}" "$@" --assume-free $free\n')
        helper.chmod(0o755)
        self.run_dialog('expect:start=0', 'click:advanced', 'click:less', 'expect:start=1', 'click:start')
        self.assert_installed('800')
        self.assertFalse(list((self.game/'modern-ui/hd-media').glob('*.part')))

    def test_an_unfinished_size_can_be_deleted_when_it_does_not_fit(self):
        self.half_finish_1080()
        self.run_dialog('wait:idle', self.shot('15-manage-unfinished'), 'click:1080', 'expect:confirm=1080', 'click:1080',
                        'wait:idle', 'key:esc', page=True)
        self.assertEqual(self.installed(), set())
        self.assertFalse(list((self.game/'modern-ui/hd-media').glob('*.part')))

    def test_giving_up_an_update_keeps_the_installed_movies(self):
        self.run_dialog('click:start')
        for name in MOVIES:
            (self.source/'800'/name).write_bytes(movie('800', name)[:-1]+b'2')
        self.list_movies()
        with Server(self.source) as server:
            server.stall_after = 60000
            self.run_dialog('wait:idle', 'click:800', 'wait:bytes=1', 'click:800', 'wait:movies=off', 'wait:idle', 'key:esc',
                            page=True, source=server.url)
            server.stall_after = None
        self.assert_installed('800')
        self.agree_to('800')
        self.set_free(1_000_000)
        self.run_dialog('expect:movies=1', 'click:skip')
        self.assert_installed('800')
        self.assertFalse(list((self.game/'modern-ui/hd-media').glob('*.part')))

    def test_an_offline_source_costs_nothing_received(self):
        self.half_finish_1080()
        self.set_free((64 << 20)+100_000)
        self.run_dialog('expect:preset=1080', 'click:advanced', 'click:less', 'expect:start=1', 'click:start', 'wait:movies=failed', 'expect:code=5',
                        'click:play', source='http://127.0.0.1:9/')
        self.assertEqual(self.installed(), {'1080/'+MOVIES[0]})
        self.assertTrue(list((self.game/'modern-ui/hd-media').glob('*.part')))

    def test_maps_leave_room_for_a_resumed_download(self):
        self.agree_to('1440')
        self.set_free((64 << 20)+8_000_000_000)
        with Server(self.source) as server:
            server.stall_after = 60000
            self.run_dialog('expect:offer=maps', 'expect:start=0', 'key:esc', maps=True, source=server.url)

    def test_a_size_that_is_not_published_is_looked_up_once(self):
        shutil.rmtree(self.source/'1440')
        self.list_movies()
        self.publish_pictures()
        self.run_dialog('click:start', size=(1920, 1080))
        for _ in range(2):
            self.assertIn('never opened', self.run_dialog('key:esc', ok=False, size=(2560, 1440)))
            (self.game/'modern-ui/hd-media/manifest.json').unlink(missing_ok=True)
        # The second start did not ask the source, which would store the list again.
        self.run_dialog('key:esc', ok=False, size=(2560, 1440))
        self.assertFalse((self.game/'modern-ui/hd-media/manifest.json').exists())

    def test_a_failed_removal_is_reported(self):
        self.run_dialog('click:start')
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        helper.write_text(helper.read_text().replace('exec', '[ "$1" = remove ] && exit 1\nexec', 1))
        self.run_dialog('wait:idle', 'click:800', 'click:800', 'wait:idle', 'expect:remove_failed=1',
                        self.shot('14-remove-failed'), 'key:esc', page=True)
        self.assert_installed('800')

    def test_a_removal_on_a_full_disk_says_so(self):
        self.run_dialog('click:start')
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        helper.write_text(helper.read_text().replace('exec', '[ "$1" = remove ] && exit 4\nexec', 1))
        self.run_dialog('wait:idle', 'click:800', 'click:800', 'wait:idle', 'expect:remove_failed=1',
                        self.shot('21-remove-full-disk'), 'key:esc', page=True)
        self.assert_installed('800')

    def test_a_refused_offer_is_taken_up_later_in_the_options(self):
        """Declined for good at the start, everything missing arrives with one press."""
        self.publish_pictures()
        self.run_dialog('click:skip')
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False))
        # Do not race a tiny two-picture fixture: pause its local PNG transfer
        # until both queued rows have been observed, then let the job finish.
        with Server(self.source) as server:
            server.stall_after, server.stalls = 10, '.png'
            self.let_go_when_told(server)
            self.run_dialog('wait:idle', 'expect:all_row=1', self.shot('28-page-missing'), 'click:all', 'wait:movies=running',
                            'expect:all_row=0', 'expect:running=pictures', 'expect:running=1080', 'touch:go', 'wait:movies=done', 'wait:idle',
                            'expect:all_row=0', self.shot('29-page-installed'), 'key:esc', page=True, size=(1920, 1080), source=server.url)
        self.assert_pictures(*PICTURES)
        self.assert_installed('1080')
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False, size=(1920, 1080)))

    def test_everything_takes_the_chosen_movie_size(self):
        self.publish_pictures()
        self.run_dialog('wait:idle', 'expect:preset=800', 'click:size', 'expect:preset=1080', 'click:all', 'wait:movies=done', 'key:esc', page=True)
        self.assert_pictures(*PICTURES)
        self.assert_installed('1080')
        # The installed size is shown next time, and no other one counts as missing.
        self.run_dialog('wait:idle', 'expect:preset=1080', 'expect:all_row=0', 'click:size', 'expect:all_row=0', 'expect:movies_row=1',
                        'key:esc', page=True)

    def test_one_kind_can_be_taken_when_everything_does_not_fit(self):
        self.publish_pictures()
        self.set_free((64 << 20)+100_000)
        self.run_dialog('wait:idle', 'expect:all_row=0', 'expect:movies_row=0', 'expect:pictures_row=1', self.shot('30-page-little-space'),
                        'click:all', 'click:pictures', 'wait:ready=pictures', 'key:esc', page=True)
        self.assert_pictures(*PICTURES)
        self.assertFalse(self.installed())

    def test_nothing_is_published_yet(self):
        self.run_dialog('wait:idle', 'expect:all_row=0', 'expect:pictures_row=0', 'expect:movies_row=0', 'expect:maps_row=1',
                        self.shot('31-page-nothing-published'), 'key:esc', page=True, maps=True, source='none')

    def test_files_can_be_deleted_but_not_added_while_the_switch_is_off(self):
        self.publish_pictures()
        self.run_dialog('click:advanced', 'click:movies', 'click:start')
        self.run_dialog('wait:idle', 'expect:movies_row=1', 'click:switch', 'expect:movies_row=0', 'expect:all_row=0', 'expect:maps_row=0',
                        'expect:pictures_row=1', self.shot('32-page-off'), 'click:pictures', 'click:pictures', 'wait:idle',
                        'expect:remove_failed=0', 'click:switch', 'expect:all_row=1', 'key:esc', page=True, maps=True)
        self.assert_pictures()

    def switches(self, world, improved, movies='off'):
        """The switches of earlier versions are off, all or all but the movies."""
        folder = self.game/'modern-ui'
        (folder/'settings.ini').write_text(f'graphics.mode={world}\n')
        (folder/'media-v2.ini').write_text(f'ReplacementPreferences=2\nCharacterPortraits=off\nItemIcons=off\nHDVideos={movies}\n')
        choice = f'ImprovedGraphics={improved}\n' if improved else ''
        (folder/'visual.ini').write_text(f'VisualPreferences=1\n{choice}DetailedMaps=off\n')
        return lambda: [(folder/name).read_bytes() for name in ('media-v2.ini', 'visual.ini')]

    def test_switch_on_offers_movies_whatever_was_off_before(self):
        """Not world textures, nor a switch that no longer exists, hide the movies."""
        for world, improved, movies in (('classic', 'on', 'off'), ('hd', 'on', 'off'), ('classic', None, 'on')):
            with self.subTest(world=world, improved=improved):
                choices = self.switches(world, improved, movies)
                before = choices()
                result = self.run_dialog('expect:offer=media', 'expect:movies=1', 'click:start')
                self.assertIn(result['world'], ('hd', 'none'))
                self.assertFalse(options.world and result['world'] == 'none', 'built without the HD world')
                self.assert_installed('800')
                result = self.run_dialog('wait:idle', 'click:800', 'click:800', 'wait:idle', 'expect:remove_failed=0',
                                         'key:esc', page=True)
                self.assertIn(result['world'], ('hd', 'none'))
                self.assertFalse(self.installed())
                self.assertEqual(choices(), before)

    def test_switch_off_offers_nothing(self):
        """Off by the player's choice, or because everything was off before."""
        for world in ('classic', 'hd'):
            for improved in ('off', None):
                with self.subTest(world=world, improved=improved):
                    choices = self.switches(world, improved)
                    before = choices()
                    self.assertIn('never opened', self.run_dialog('key:esc', ok=False))
                    self.assertEqual(choices(), before)
        self.assertFalse(self.installed())

    def test_a_disk_that_fills_during_the_download(self):
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        # Space disappears between the offer and the download.
        helper.write_text(f'#!/bin/sh\n[ "$1" = install ] && touch full\n[ -e full ] && free=1000000 || free=20000000000\n'
                          f'exec "{options.helper}" "$@" --assume-free $free\n')
        helper.chmod(0o755)
        self.run_dialog('click:start', 'wait:movies=failed', 'expect:code=4', 'wait:idle',
                        self.shot('12-disk-filled'), 'expect:retry=1', 'click:play')
        self.run_dialog('wait:idle', 'expect:maps_row=0', self.shot('13-manage-full'), 'key:esc', page=True, maps=True)

    def test_unpublished_sizes_are_passed_over(self):
        shutil.rmtree(self.source/'1080')
        self.list_movies()
        self.run_dialog('expect:suggested=1440', 'click:advanced', 'expect:selected=movies', 'key:left',
                        'expect:preset=800', 'key:right', 'expect:preset=1440', 'key:right', 'expect:preset=1440',
                        'key:esc', size=(1920, 1080))

    def test_closing_during_a_removal_finishes_it(self):
        self.run_dialog('click:start')
        self.agree_to('1080')
        result = self.run_dialog('wait:idle', 'click:800', 'expect:confirm=800', 'click:800', 'key:esc', page=True, PROBE_FINISH=1)
        self.assertEqual((result['download'], result['code']), ('done', 0))
        self.assert_installed('1080')

    def order_helpers(self, server, first, offline=False):
        """Forces whether a status request ('status') or the download ('install') gets ahead.

        Only markers decide, never timing. `armed` appears when the first refresh of the dialog has
        ended. `go` lets the other side start: when the one ahead asks for the file list, which it does
        only while it holds the movie lock, or when a status that takes no lock has ended.
        """
        helper, trace, armed, go = (self.game/n for n in ('ArcanumModern/hd/hd-media-helper', 'trace', 'armed', 'go'))
        for marker in (trace, armed, go):
            marker.unlink(missing_ok=True)
        waits = 'install' if first == 'status' else 'status|refresh'
        helper.write_text(f"""#!/bin/sh
name=$1
case "$*" in *--refresh*) name=refresh;; esac
if [ -e armed ]; then
    echo "launch $name" >> trace
    case $name in {waits}) while [ -e armed ] && [ ! -e go ]; do sleep .01; done;; esac
fi
"{options.helper}" "$@" --assume-free 20000000000
code=$?
[ -e armed ] && echo "end $name $code" >> trace
[ $name = refresh ] && touch armed
[ -e armed ] && [ {first}:$name = status:status ] && touch go
exit $code
""")

        def asked():
            if not armed.exists():
                return True
            if not go.exists():
                go.touch()
                ended = ('end install',) if first == 'status' else ('end status', 'end refresh')
                limit = time.monotonic()+3
                while time.monotonic() < limit and not any(line.startswith(ended) for line in trace.read_text().splitlines()):
                    time.sleep(.01)
            return not offline
        server.asked = asked

    def assert_refreshed_only_after_the_download(self, code=0):
        """No request for the movie lock while a download runs, and one after it."""
        lines = (self.game/'trace').read_text().splitlines()
        running, installs = set(), []
        for line in lines:
            word, name, *rest = line.split()
            if word == 'launch':
                running.add(name)
                self.assertFalse({'install', 'refresh'} <= running, lines)
            else:
                running.discard(name)
                installs += rest if name == 'install' else []
        self.assertEqual(installs, [str(code)], lines)
        self.assertIn('end refresh 0', lines[lines.index(f'end install {code}'):], lines)

    def wanted(self):
        return (self.game/'modern-ui/hd-media/wanted').read_text().split()

    def resume_after_a_removal(self, first):
        self.run_dialog('click:start')
        self.agree_to('1080')
        with Server(self.source) as server:
            self.order_helpers(server, first)
            self.run_dialog('wait:idle', 'click:800', 'click:800', 'wait:movies=done', 'wait:idle', 'expect:source=ready',
                            'wait:ready=1080', 'key:esc', page=True, source=server.url)
        self.assert_installed('1080')
        self.assertEqual(self.wanted(), [])
        self.assert_refreshed_only_after_the_download()

    def test_a_status_ahead_of_a_resumed_download_leaves_it_the_lock(self):
        self.resume_after_a_removal('status')

    def test_a_resumed_download_ahead_of_a_status_keeps_the_lock(self):
        self.resume_after_a_removal('install')

    def test_a_failed_resumed_download_stays_agreed_and_can_be_retried(self):
        self.run_dialog('click:start')
        self.agree_to('1080')
        with Server(self.source) as server:
            self.order_helpers(server, 'status', offline=True)
            self.run_dialog('wait:idle', 'click:800', 'click:800', 'wait:movies=failed', 'expect:code=5', 'wait:idle',
                            'expect:source=offline', 'key:esc', page=True, source=server.url)
            self.assertEqual((self.wanted(), self.installed()), (['1080'], set()))
            self.assert_refreshed_only_after_the_download(5)
            server.asked = None
            self.set_free(20_000_000_000)
            self.run_dialog('wait:idle', 'click:1080', 'wait:ready=1080', 'key:esc', page=True, source=server.url)
        self.assert_installed('1080')

    def test_returning_from_maps_does_not_disturb_a_download(self):
        with Server(self.source) as server:
            self.order_helpers(server, 'status')
            self.run_dialog('wait:idle', 'click:1080', 'wait:movies=running', 'click:maps', 'wait:maps=running', 'click:play',
                            'wait:screen=page', 'wait:movies=done', 'wait:idle', 'expect:source=ready', 'key:esc',
                            page=True, maps=True, source=server.url)
        self.assert_installed('1080')
        self.assert_refreshed_only_after_the_download()

    def test_a_slow_source_does_not_hide_the_offer(self):
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        helper.write_text(helper.read_text().replace('exec', 'sleep .7\nexec', 1))
        self.run_dialog('expect:movies=1', 'key:esc')

    def test_map_failure_and_retry(self):
        self.run_dialog('click:start', 'wait:maps=running', 'maps:failed', 'wait:maps=failed',
                        'expect:retry=1', self.shot('7-maps-failed'), 'click:retry', 'wait:maps=running', 'maps:done',
                        source='none', maps=True)

    def test_offline_and_unconfigured_sources_leave_only_maps(self):
        self.run_dialog('expect:offer=maps', self.shot('8-maps-only'), 'key:esc', source='none', maps=True)
        self.run_dialog('expect:offer=maps', 'key:esc', source='http://127.0.0.1:9/', maps=True)
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False, source='none'))

    def test_a_larger_screen_is_mentioned_once(self):
        self.run_dialog('click:start')
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False))
        self.run_dialog('expect:suggested=1440', 'expect:offer=media', 'key:esc', size=(2560, 1440))
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False, size=(2560, 1440)))

    def test_manages_presets_later(self):
        own = self.game/'modern-ui/hd-movies/50000.bik'
        own.parent.mkdir(parents=True, exist_ok=True)
        own.write_bytes(b'player')
        self.run_dialog('wait:idle', 'click:1440', 'wait:ready=1440', 'click:800', 'wait:ready=800', self.shot('9-manage'), 'click:1440', 'expect:confirm=1440',
                        self.shot('10-confirm'), 'click:size', 'expect:confirm=-', 'click:1440', 'click:1440',
                        'wait:idle', 'key:esc', page=True)
        self.assertEqual(own.read_bytes(), b'player')
        own.unlink()
        self.assert_installed('800')

    def test_cancels_a_download(self):
        with Server(self.source) as server:
            server.stall_after = 60000
            self.run_dialog('wait:idle', 'click:1080', 'wait:bytes=1', self.shot('11-manage-download'),
                            'click:1080', 'wait:movies=off', 'wait:idle', 'key:esc', page=True, source=server.url)
        self.assertEqual(self.installed(), set())
        self.assertFalse(list((self.game/'modern-ui/hd-media').glob('*.part')))

    def test_artwork_cancelled_on_a_reopened_page_leaves_the_movies(self):
        """The files are not known yet when the page is opened again during a download."""
        self.publish_pictures()
        (self.game/'answer').touch()
        self.break_status(until='answer')
        with Server(self.source) as server:
            server.stall_after, server.stalls = 10, '.png'
            self.let_go_when_told(server)
            self.run_dialog('wait:idle', 'click:1080', 'wait:movies=running', 'click:pictures', 'wait:bytes=1', 'expect:running=1080',
                            'delete:answer', 'leave', 'return', 'expect:space=unknown', 'click:pictures', 'wait:movies=off',
                            'expect:pictures_row=0', 'touch:go', 'leave', 'touch:answer', 'wait:movies=running', 'return', 'wait:movies=done',
                            'wait:idle', 'key:esc', page=True, source=server.url)
        self.assert_installed('1080')
        self.assert_pictures()

    def test_portraits_that_arrive_at_once_are_looked_up_again(self):
        self.publish_pictures()
        self.run_dialog('wait:idle', 'portrait:miss', 'click:pictures', 'wait:portrait=new', 'key:esc', page=True)

    def test_portraits_that_go_on_after_a_restart_are_looked_up_again(self):
        self.publish_pictures()
        with Server(self.source) as server:
            server.stall_after, server.stalls = 10, '.png'
            self.run_dialog('wait:idle', 'click:pictures', 'wait:bytes=1', 'key:esc', page=True, source=server.url)
            server.stall_after = 20  # a little more than the first time
            self.let_go_when_told(server)
            self.run_dialog('portrait:miss', 'wait:bytes=1', 'expect:running=pictures', 'touch:go', 'wait:movies=done', 'wait:portrait=new', 'key:esc',
                            page='start', source=server.url)
        self.assert_pictures(*PICTURES)

    def test_download_all_goes_on_with_the_agreed_size(self):
        self.publish_pictures()
        self.agree_to('1440')
        with Server(self.source) as server:
            server.stall_after = 60000
            self.run_dialog('wait:idle', 'expect:preset=1440', 'click:size', 'expect:preset=800', 'expect:all_row=1', 'click:all',
                            'expect:running=1440', 'expect:unasked=800', 'key:esc', page=True, source=server.url)

    def test_the_state_before_a_download_is_not_shown_after_it(self):
        self.publish_pictures()
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        helper.write_text(helper.read_text().replace('exec', '[ "$1" = status ] && sleep .5\nexec', 1))
        self.run_dialog('wait:idle', 'expect:all_row=1', 'expect:joined=1', 'click:all', 'wait:movies=done', 'expect:space=unknown',
                        'expect:all_row=0', 'expect:pictures_row=0', 'wait:idle', 'expect:all_row=0', 'expect:pictures_row=1',
                        'expect:joined=1', 'click:pictures', 'click:pictures', 'wait:space=unknown', 'expect:pictures_row=0',
                        'wait:idle', 'expect:all_row=1', 'key:esc', page=True)
        self.assert_pictures()

    def test_an_unanswered_deletion_is_forgotten(self):
        self.publish_pictures()
        self.run_dialog('wait:idle', 'click:pictures', 'wait:movies=done', 'wait:idle', 'click:pictures', 'expect:confirm=pictures',
                        'leave', 'return', 'expect:confirm=-', 'wait:idle', 'click:pictures', 'expect:confirm=pictures', 'wait:confirm=-',
                        'key:esc', page=True)

    def test_the_page_shows_the_size_on_its_way(self):
        self.publish_pictures()
        with Server(self.source) as server:
            server.stall_after = 60000
            self.run_dialog('wait:idle', 'click:1440', 'wait:bytes=1', 'click:size', 'expect:preset=800', 'expect:all_row=1',
                            'leave', 'return', 'expect:preset=1440', 'wait:idle', 'expect:preset=1440', 'click:size', 'click:all',
                            'wait:movies=running', 'expect:running=1440', 'expect:unasked=800', 'key:esc', page=True, source=server.url)

    def test_every_text_size_fits(self):
        self.publish_pictures()
        self.set_free((64 << 20)+100_000)  # the longest text: pictures fit, movies do not
        for scale in (75, 125, 150):
            with self.subTest(scale=scale):
                self.run_dialog(self.shot(f'text-{scale}-offer'), 'click:advanced', self.shot(f'text-{scale}-advanced'), 'key:esc',
                                'wait:offer=maps', self.shot(f'text-{scale}-maps'), 'key:esc', scale=scale, maps=True)
                self.run_dialog('wait:idle', self.shot(f'text-{scale}-manage'), 'key:esc', scale=scale, page=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('probe', type=lambda p: str(Path(p).resolve()))
    parser.add_argument('helper', type=lambda p: Path(p).resolve())
    parser.add_argument('--captures', type=lambda p: Path(p).resolve())
    parser.add_argument('--interface', type=Path, help='draw the captures in this translation')
    parser.add_argument('--world', action='store_true', help='the probe must have the world texture switch')
    options, rest = parser.parse_known_args()
    if options.captures:
        options.captures.mkdir(parents=True, exist_ok=True)
    suite = unittest.defaultTestLoader.loadTestsFromNames(rest or ['HdFiles'], sys.modules[__name__])

    def flatten(tests):
        return [test for item in tests for test in (flatten(item) if isinstance(item, unittest.TestSuite) else [item])]

    def run(test):
        started, result = time.monotonic(), unittest.TestResult()
        test.run(result)
        return test, result, time.monotonic()-started

    failed = False
    # Each test has its own folders and processes and mostly waits for them.
    with ThreadPoolExecutor(4) as pool:
        for test, result, seconds in pool.map(run, flatten(suite)):
            problems = result.failures+result.errors
            failed = failed or bool(problems)
            print('FAIL' if problems else 'skip' if result.skipped else 'ok', test.id().split('.')[-1], f'{seconds:.1f}s', flush=True)
            for case, text in problems:
                print(case, text, sep='\n')
    sys.exit(failed)
