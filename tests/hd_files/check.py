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
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
PRESETS = {'800': 3, '1080': 5, '1440': 7}
MOVIES = ('50000.bik', 'SierraLogo.bik')
options = argparse.Namespace()


def movie(preset, name):
    seed = (preset+name).encode()
    return b'BIKi'+(seed*(1 << 16))[:PRESETS[preset]*60000]


class Server(http.server.ThreadingHTTPServer):
    """A local source that can stall, so a download can be caught half way."""
    daemon_threads = True

    def __init__(self, folder):
        self.folder, self.stall_after = folder, None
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
            if limit is not None and path.suffix == '.bik':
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

    def list_movies(self):
        subprocess.run([sys.executable, '-B', ROOT/'tools/build-hd-media-manifest.py', self.source],
                       check=True, stdout=subprocess.DEVNULL)

    def run_dialog(self, *steps, size=(1280, 800), scale=100, manage=False, source=None, ok=True, **env):
        """Fails unless every step ran and the dialog then closed by itself."""
        environment = {k: v for k, v in os.environ.items() if not k.startswith(('ARCANUM_', 'PROBE_'))}
        if source != 'none':
            environment['ARCANUM_HD_MEDIA_SOURCE'] = str(source or self.source)
        if options.interface:
            environment['ARCANUM_UI_LANGUAGE'] = 'zz'
        environment |= {k: str(v) for k, v in env.items()}
        result = subprocess.run([options.probe, *map(str, size), str(scale), 'manage' if manage else 'offer', *steps],
                                cwd=self.game, env=environment, capture_output=True, text=True, timeout=60)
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

    def test_preset_follows_the_screen(self):
        for size, preset in {(1280, 800): '800', (1600, 900): '800', (1920, 1080): '1080',
                             (2560, 1440): '1440', (3440, 1440): '1440'}.items():
            with self.subTest(size=size):
                shutil.rmtree(self.game/'modern-ui/hd-media', ignore_errors=True)
                self.run_dialog(f'expect:suggested={preset}', f'expect:preset={preset}', 'expect:movies=1',
                                'expect:maps=1', 'expect:selected=play', 'key:esc', size=size)
        self.assertEqual(self.installed(), set())

    def test_accepts_everything_at_once_with_a_gamepad(self):
        result = self.run_dialog(self.shot('1-offer'), 'pad:dpup', 'expect:selected=start', 'pad:a', 'wait:screen=progress',
                                 'wait:movies=done', 'wait:maps=running', self.shot('2-progress-maps'), 'maps:done')
        self.assertEqual((result['proceed'], result['download']), (True, 'done'))
        self.assert_installed('800')

    def test_changes_the_preset_with_a_gamepad_and_keyboard(self):
        self.run_dialog('pad:dpup', 'pad:dpup', 'expect:selected=movies', 'pad:dpright', 'expect:preset=1080',
                        self.shot('3-other-preset'), 'pad:dpleft', 'pad:dpleft', 'expect:preset=800',
                        'key:right', 'key:right', 'key:right', 'expect:preset=1440', 'click:less', 'expect:preset=1080',
                        'pad:a', 'expect:movies=0', 'pad:a', 'expect:movies=1', 'pad:dpup', 'pad:a', 'expect:maps=0',
                        'pad:dpdown', 'pad:dpdown', 'expect:selected=start', 'pad:a')
        self.assert_installed('1080')

    def test_nothing_selected_cannot_start(self):
        self.run_dialog('click:maps', 'click:movies', 'expect:start=0', 'click:start', 'expect:start=0', 'pad:b')

    def test_decline_now_and_for_good(self):
        result = self.run_dialog('click:play')
        self.assertEqual((result['skip_maps'], result['skip_offer']), (0, 0))
        result = self.run_dialog('click:skip')
        self.assertEqual((result['skip_maps'], result['skip_offer']), (1, 1))
        self.assertIn('the dialog closed early', self.run_dialog('key:esc', ok=False))
        self.assertEqual(self.installed(), set())

    def test_refusing_maps_does_not_refuse_movies_never_shown(self):
        result = self.run_dialog('expect:movies_row=0', 'click:skip', source='none')
        self.assertEqual((result['skip_maps'], result['skip_offer']), (1, 0))
        self.run_dialog('expect:movies_row=1', 'expect:maps=0', 'click:start')
        self.assert_installed('800')

    def test_an_old_refusal_of_maps_still_allows_movies(self):
        (self.game/'modern-ui/settings.ini').write_text('SkipMapGeneration=1\n')
        self.run_dialog('expect:maps_row=1', 'expect:maps=0', 'expect:movies=1', 'click:start')
        self.assert_installed('800')

    def test_playing_leaves_the_download_running(self):
        with Server(self.source) as server:
            server.stall_after = 60000
            shown = Path(self.shot('4-progress').removeprefix('shot:'))
            shown.unlink(missing_ok=True)

            def release():
                while server.stall_after is not None:
                    time.sleep(.05)
                    if shown.exists():
                        server.stall_after = None
            waiting = threading.Thread(target=release, daemon=True)
            waiting.start()
            result = self.run_dialog('click:start', 'wait:bytes=1', self.shot('4-progress'), 'click:play',
                                     source=server.url, PROBE_FINISH=1)
            server.stall_after = None
            waiting.join()
        self.assertEqual(result['download'], 'done')
        self.assert_installed('800')

    def test_an_interrupted_download_resumes_at_the_next_start(self):
        with Server(self.source) as server:
            server.stall_after = 60000
            result = self.run_dialog('click:maps', 'click:start', 'wait:bytes=1', 'close', source=server.url)
            self.assertEqual((result['proceed'], result['download']), (False, 'running'))
            self.assertEqual(self.installed(), set())
            self.assertTrue(list((self.game/'modern-ui/hd-media').glob('*.part')))
            server.stall_after = None
            # Only maps are offered now; the agreed movies continue by themselves.
            result = self.run_dialog('expect:movies_row=0', 'expect:maps_row=1', 'key:esc', source=server.url, PROBE_FINISH=1)
        self.assertEqual(result['download'], 'done')
        self.assert_installed('800')

    def test_an_unsafe_drive_is_named(self):
        """The refusal itself is tested in the helper, on real FAT volumes."""
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        helper.write_text(helper.read_text().replace('exec', '[ "$1" = install ] && exit 8\nexec', 1))
        self.run_dialog('click:maps', 'click:start', 'wait:movies=failed', 'expect:code=8', 'expect:retry=1',
                        self.shot('20-unsafe-drive'), 'click:play')
        self.assertFalse(self.installed())

    def test_a_damaged_file_is_reported_and_can_be_retried(self):
        bad = self.source/'800'/MOVIES[0]
        bad.write_bytes(movie('800', MOVIES[0])[:-1]+b'!')
        self.run_dialog('click:maps', 'click:start', 'wait:movies=failed', 'expect:code=6', 'expect:retry=1',
                        self.shot('5-damaged'), 'click:retry', 'wait:movies=failed', 'click:play')
        self.assertNotIn('800/'+MOVIES[0], self.installed())
        bad.write_bytes(movie('800', MOVIES[0]))
        # The failed agreement has ended, so the next start asks again.
        self.run_dialog('click:maps', 'expect:movies=1', 'click:start')
        self.assert_installed('800')

    def test_a_full_disk_still_shows_the_offer(self):
        self.set_free(1_000_000)
        self.run_dialog('expect:maps=1', 'expect:start=0', self.shot('6-full-disk'), 'click:start', 'expect:start=0', 'click:play')
        self.assertEqual(self.installed(), set())
        self.set_free(20_000_000_000)
        self.run_dialog('click:maps', 'expect:start=1', 'click:start')
        self.assert_installed('800')

    def without_movies(self):
        """Movies are switched off; maps still need to know the disk."""
        (self.game/'modern-ui/media-v2.ini').write_text('ReplacementPreferences=2\nHDVideos=off\n')

    def break_status(self, until=None):
        """The helper cannot tell the free space, for good or until a file appears."""
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        test = f'[ ! -e {until} ] && ' if until else ''
        helper.write_text(helper.read_text().replace('exec', f'[ "$1" = status ] && {test}exit 1\nexec', 1))

    def test_maps_need_known_free_space(self):
        for movies in (True, False):
            for manage in (True, False):
                with self.subTest(movies=movies, manage=manage):
                    self.set_free(20_000_000_000)
                    if not movies:
                        self.without_movies()
                    start = 'maps_row' if manage else 'start'
                    click = 'click:maps' if manage else 'click:start'
                    self.run_dialog('expect:space=known', f'expect:{start}=1', 'expect:movies_row=0' if not movies else 'wait:idle',
                                    'key:esc', manage=manage)
                    self.break_status()
                    self.run_dialog('expect:space=unknown', f'expect:{start}=0', self.shot(f'17-unknown-{movies:d}{manage:d}'),
                                    click, f'expect:{start}=0', 'wait:screen='+('manage' if manage else 'offer'),
                                    'expect:mapjob=off', 'key:esc', manage=manage)
                (self.game/'modern-ui/media-v2.ini').unlink(missing_ok=True)

    def test_a_full_disk_stops_maps_when_movies_are_off(self):
        self.without_movies()
        self.set_free(1_000_000)
        self.run_dialog('expect:space=known', 'expect:maps=1', 'expect:start=0', self.shot('18-full-maps-only'), 'click:start',
                        'expect:mapjob=off', 'click:play')
        self.run_dialog('expect:space=known', 'expect:maps_row=0', self.shot('19-manage-full-maps-only'), 'click:maps',
                        'expect:mapjob=off', 'key:esc', manage=True)
        self.set_free(20_000_000_000)
        self.run_dialog('expect:start=1', 'click:start', 'wait:maps=running', 'maps:done')
        self.run_dialog('expect:maps_row=1', 'click:maps', 'wait:maps=running', 'maps:done', 'wait:screen=manage', 'key:esc', manage=True)

    def test_free_space_is_asked_for_until_it_is_known(self):
        self.without_movies()
        self.break_status(until='answer')
        for manage in (False, True):
            with self.subTest(manage=manage):
                (self.game/'answer').unlink(missing_ok=True)
                timer = threading.Timer(1.5, (self.game/'answer').touch)
                timer.start()
                row = 'maps_row' if manage else 'start'
                self.run_dialog('expect:space=unknown', f'expect:{row}=0', 'wait:space=known', 'wait:idle', f'expect:{row}=1', 'key:esc', manage=manage)
                timer.join()

    def agree_to(self, *presets):
        """Leaves an accepted download that has not received anything yet."""
        state = self.game/'modern-ui/hd-media'
        state.mkdir(exist_ok=True)
        shutil.copy(self.source/'manifest.json', state)
        (state/'wanted').write_text(' '.join(presets)+'\n')

    def test_an_agreed_download_that_no_longer_fits_is_offered_again(self):
        self.agree_to('1080')
        self.set_free(1_000_000)
        self.run_dialog('expect:movies=1', 'expect:preset=1080', 'expect:start=0', 'click:play', PROBE_MAPS_READY=1)
        self.run_dialog('click:skip', PROBE_MAPS_READY=1)
        self.set_free(20_000_000_000)
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False, PROBE_MAPS_READY=1))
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

    def test_skip_movies_leaves_picture_only_agreement(self):
        state, part = self.queued_slide()
        self.run_dialog('expect:movies=1', 'click:skip', PROBE_MAPS_READY=1)
        self.assertEqual((state/'wanted').read_text().split(), ['slides'])
        self.assertEqual(len(part.read_bytes()), 55)

    def test_skip_movies_cancels_only_agreed_movie_sizes(self):
        state, part = self.queued_slide('1080')
        data = movie('1080', MOVIES[0])
        sha = hashlib.sha256(data).hexdigest()
        movie_part = state.parent/f'{sha}.part'
        movie_part.write_bytes(data[:100])
        with (state.parent/'partials').open('a') as f:
            f.write(sha+'\n')
        self.set_free(1_000_000)
        self.run_dialog('expect:movies=1', 'click:skip', PROBE_MAPS_READY=1)
        self.assertEqual((state/'wanted').read_text().split(), ['slides'])
        self.assertEqual(len(part.read_bytes()), 55)
        self.assertFalse(movie_part.exists())

    def test_movie_auto_resume_does_not_download_agreed_picture(self):
        state, part = self.queued_slide('800')
        self.run_dialog('expect:movies_row=0', 'expect:maps_row=1', 'key:esc', PROBE_FINISH=1)
        self.assert_installed('800')
        self.assertEqual((state/'wanted').read_text().split(), ['slides'])
        self.assertEqual(len(part.read_bytes()), 55)

    def test_stale_picture_progress_does_not_block_movie_start(self):
        state, part = self.queued_slide()
        old_progress = 'download slides 1234 9999\n'
        (state.parent/'progress').write_text(old_progress)
        result = self.run_dialog('expect:movies=1', 'click:start', PROBE_MAPS_READY=1)
        self.assertEqual(result['download'], 'done')
        self.assert_installed('800')
        self.assertEqual((state/'wanted').read_text().split(), ['slides'])
        self.assertEqual(len(part.read_bytes()), 55)
        self.assertNotEqual((state.parent/'progress').read_text(), old_progress)

    def test_a_smaller_choice_replaces_one_that_no_longer_fits(self):
        need = {p: sum(len(movie(p, n)) for n in MOVIES) for p in PRESETS}
        self.agree_to('1080')
        self.set_free((64 << 20)+need['800'])
        self.run_dialog('expect:preset=1080', 'expect:start=0', 'click:less', 'expect:start=1', 'click:start', PROBE_MAPS_READY=1)
        self.assert_installed('800')
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False, PROBE_MAPS_READY=1))
        shutil.rmtree(self.game/'modern-ui/hd-movies')
        shutil.rmtree(self.game/'modern-ui/hd-media')
        self.agree_to('800', '1080')
        self.run_dialog('expect:preset=800', 'expect:start=1', 'click:start', PROBE_MAPS_READY=1)
        self.assert_installed('800')

    def half_finish_1080(self):
        """One movie is installed, the other one has started, and the disk is now full."""
        self.set_free(20_000_000_000)
        self.run_dialog('click:maps', 'click:more', 'click:start')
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
        self.run_dialog('expect:start=0', 'click:less', 'expect:start=1', 'click:start', PROBE_MAPS_READY=1)
        self.assert_installed('800')
        self.assertFalse(list((self.game/'modern-ui/hd-media').glob('*.part')))

    def test_an_unfinished_size_can_be_deleted_when_it_does_not_fit(self):
        self.half_finish_1080()
        self.run_dialog('wait:idle', self.shot('15-manage-unfinished'), 'click:1080', 'expect:confirm=1080', 'click:1080',
                        'wait:idle', 'key:esc', manage=True)
        self.assertEqual(self.installed(), set())
        self.assertFalse(list((self.game/'modern-ui/hd-media').glob('*.part')))

    def test_giving_up_an_update_keeps_the_installed_movies(self):
        self.run_dialog('click:maps', 'click:start')
        for name in MOVIES:
            (self.source/'800'/name).write_bytes(movie('800', name)[:-1]+b'2')
        self.list_movies()
        with Server(self.source) as server:
            server.stall_after = 60000
            self.run_dialog('wait:idle', 'click:800', 'wait:bytes=1', 'click:800', 'wait:movies=off', 'wait:idle', 'key:esc',
                            manage=True, source=server.url)
            server.stall_after = None
        self.assert_installed('800')
        self.agree_to('800')
        self.set_free(1_000_000)
        self.run_dialog('expect:movies=1', 'click:skip', PROBE_MAPS_READY=1)
        self.assert_installed('800')
        self.assertFalse(list((self.game/'modern-ui/hd-media').glob('*.part')))

    def test_an_offline_source_costs_nothing_received(self):
        self.half_finish_1080()
        self.set_free((64 << 20)+100_000)
        self.run_dialog('expect:preset=1080', 'click:less', 'expect:start=1', 'click:start', 'wait:movies=failed', 'expect:code=5',
                        'click:play', PROBE_MAPS_READY=1, source='http://127.0.0.1:9/')
        self.assertEqual(self.installed(), {'1080/'+MOVIES[0]})
        self.assertTrue(list((self.game/'modern-ui/hd-media').glob('*.part')))

    def test_maps_leave_room_for_a_resumed_download(self):
        self.agree_to('1440')
        self.set_free((64 << 20)+8_000_000_000)
        with Server(self.source) as server:
            server.stall_after = 60000
            self.run_dialog('expect:movies_row=0', 'expect:maps=1', 'expect:start=0', 'key:esc', source=server.url)

    def test_a_size_that_is_not_published_is_looked_up_once(self):
        shutil.rmtree(self.source/'1440')
        self.list_movies()
        self.run_dialog('click:start', size=(1920, 1080), PROBE_MAPS_READY=1)
        for _ in range(2):
            self.assertIn('never opened', self.run_dialog('key:esc', ok=False, size=(2560, 1440), PROBE_MAPS_READY=1))
            (self.game/'modern-ui/hd-media/manifest.json').unlink(missing_ok=True)
        # The second start did not ask the source, which would store the list again.
        self.run_dialog('key:esc', ok=False, size=(2560, 1440), PROBE_MAPS_READY=1)
        self.assertFalse((self.game/'modern-ui/hd-media/manifest.json').exists())

    def test_a_failed_removal_is_reported(self):
        self.run_dialog('click:maps', 'click:start')
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        helper.write_text(helper.read_text().replace('exec', '[ "$1" = remove ] && exit 1\nexec', 1))
        self.run_dialog('wait:idle', 'click:800', 'click:800', 'wait:idle', 'expect:remove_failed=1',
                        self.shot('14-remove-failed'), 'key:esc', manage=True)
        self.assert_installed('800')

    def test_a_removal_on_a_full_disk_says_so(self):
        self.run_dialog('click:maps', 'click:start')
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        helper.write_text(helper.read_text().replace('exec', '[ "$1" = remove ] && exit 4\nexec', 1))
        self.run_dialog('wait:idle', 'click:800', 'click:800', 'wait:idle', 'expect:remove_failed=1',
                        self.shot('21-remove-full-disk'), 'key:esc', manage=True)
        self.assert_installed('800')

    def switches(self, world, master='on', movies='on'):
        """Everything that is not about movies is off."""
        folder = self.game/'modern-ui'
        (folder/'settings.ini').write_text(f'graphics.mode={world}\n')
        (folder/'media-v2.ini').write_text(f'ReplacementPreferences=2\nCharacterPortraits=off\nItemIcons=off\nHDVideos={movies}\n')
        (folder/'visual.ini').write_text(f'VisualPreferences=1\nImprovedGraphics={master}\nDetailedMaps=off\n')
        return lambda: [(folder/name).read_bytes() for name in ('media-v2.ini', 'visual.ini')]

    def test_switches_movies_need_no_other_part(self):
        """Not world textures, portraits, icons or detailed maps."""
        for world in ('classic', 'hd'):
            with self.subTest(world=world):
                choices = self.switches(world)
                before = choices()
                result = self.run_dialog('expect:movies_row=1', 'expect:maps_row=0', 'click:start')
                self.assertIn(result['world'], (world, 'none'))
                self.assertFalse(options.world and result['world'] == 'none', 'built without the world switch')
                self.assert_installed('800')
                result = self.run_dialog('wait:idle', 'click:800', 'click:800', 'wait:idle', 'expect:remove_failed=0',
                                         'key:esc', manage=True)
                self.assertIn(result['world'], (world, 'none'))
                self.assertFalse(self.installed())
                self.assertEqual(choices(), before)

    def test_switches_movies_off_or_master_off_offer_nothing(self):
        for world in ('classic', 'hd'):
            for off in ('master', 'movies'):
                with self.subTest(world=world, off=off):
                    choices = self.switches(world, **{off: 'off'})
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
        self.run_dialog('click:maps', 'click:start', 'wait:movies=failed', 'expect:code=4', 'wait:idle',
                        self.shot('12-disk-filled'), 'expect:retry=1', 'click:play')
        self.run_dialog('wait:idle', 'expect:maps_row=0', self.shot('13-manage-full'), 'key:esc', manage=True)

    def test_unpublished_sizes_are_passed_over(self):
        shutil.rmtree(self.source/'1080')
        self.list_movies()
        self.run_dialog('expect:suggested=1440', 'key:up', 'key:up', 'expect:selected=movies', 'key:left',
                        'expect:preset=800', 'key:right', 'expect:preset=1440', 'key:right', 'expect:preset=1440',
                        'key:esc', size=(1920, 1080))

    def test_closing_during_a_removal_finishes_it(self):
        self.run_dialog('click:maps', 'click:start')
        self.agree_to('1080')
        result = self.run_dialog('wait:idle', 'click:800', 'expect:confirm=800', 'click:800', 'key:esc', manage=True, PROBE_FINISH=1)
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
        self.run_dialog('click:maps', 'click:start')
        self.agree_to('1080')
        with Server(self.source) as server:
            self.order_helpers(server, first)
            self.run_dialog('wait:idle', 'click:800', 'click:800', 'wait:movies=done', 'wait:idle', 'expect:source=ready',
                            'wait:ready=1080', 'key:esc', manage=True, source=server.url)
        self.assert_installed('1080')
        self.assertEqual(self.wanted(), [])
        self.assert_refreshed_only_after_the_download()

    def test_a_status_ahead_of_a_resumed_download_leaves_it_the_lock(self):
        self.resume_after_a_removal('status')

    def test_a_resumed_download_ahead_of_a_status_keeps_the_lock(self):
        self.resume_after_a_removal('install')

    def test_a_failed_resumed_download_stays_agreed_and_can_be_retried(self):
        self.run_dialog('click:maps', 'click:start')
        self.agree_to('1080')
        with Server(self.source) as server:
            self.order_helpers(server, 'status', offline=True)
            self.run_dialog('wait:idle', 'click:800', 'click:800', 'wait:movies=failed', 'expect:code=5', 'wait:idle',
                            'expect:source=offline', 'key:esc', manage=True, source=server.url)
            self.assertEqual((self.wanted(), self.installed()), (['1080'], set()))
            self.assert_refreshed_only_after_the_download(5)
            server.asked = None
            self.set_free(20_000_000_000)
            self.run_dialog('wait:idle', 'click:1080', 'wait:ready=1080', 'key:esc', manage=True, source=server.url)
        self.assert_installed('1080')

    def test_returning_from_maps_does_not_disturb_a_download(self):
        with Server(self.source) as server:
            self.order_helpers(server, 'status')
            self.run_dialog('wait:idle', 'click:1080', 'wait:movies=running', 'click:maps', 'wait:maps=running', 'click:play',
                            'wait:screen=manage', 'wait:movies=done', 'wait:idle', 'expect:source=ready', 'key:esc',
                            manage=True, source=server.url)
        self.assert_installed('1080')
        self.assert_refreshed_only_after_the_download()

    def test_a_slow_source_does_not_hide_the_offer(self):
        helper = self.game/'ArcanumModern/hd/hd-media-helper'
        helper.write_text(helper.read_text().replace('exec', 'sleep .7\nexec', 1))
        self.run_dialog('expect:movies=1', 'key:esc')

    def test_map_failure_and_retry(self):
        self.run_dialog('click:movies', 'click:start', 'wait:maps=running', 'maps:failed', 'wait:maps=failed',
                        'expect:retry=1', self.shot('7-maps-failed'), 'click:retry', 'wait:maps=running', 'maps:done')

    def test_offline_and_unconfigured_sources_leave_only_maps(self):
        self.run_dialog('expect:maps_row=1', 'expect:movies_row=0', self.shot('8-maps-only'), 'key:esc', source='none')
        self.run_dialog('expect:maps_row=1', 'expect:movies_row=0', 'key:esc', source='http://127.0.0.1:9/')
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False, source='none', PROBE_MAPS_READY=1))

    def test_a_larger_screen_is_mentioned_once(self):
        self.run_dialog('click:start', PROBE_MAPS_READY=1)
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False, PROBE_MAPS_READY=1))
        self.run_dialog('expect:suggested=1440', 'expect:maps_row=0', 'key:esc', size=(2560, 1440), PROBE_MAPS_READY=1)
        self.assertIn('never opened', self.run_dialog('key:esc', ok=False, size=(2560, 1440), PROBE_MAPS_READY=1))

    def test_manages_presets_later(self):
        own = self.game/'modern-ui/hd-movies/50000.bik'
        own.parent.mkdir(parents=True, exist_ok=True)
        own.write_bytes(b'player')
        self.run_dialog('wait:idle', 'click:1440', 'wait:ready=1440', 'click:800', 'wait:ready=800', self.shot('9-manage'), 'click:1440', 'expect:confirm=1440',
                        self.shot('10-confirm'), 'key:up', 'expect:confirm=-', 'click:1440', 'click:1440',
                        'wait:idle', 'key:esc', manage=True)
        self.assertEqual(own.read_bytes(), b'player')
        own.unlink()
        self.assert_installed('800')

    def test_cancels_a_download(self):
        with Server(self.source) as server:
            server.stall_after = 60000
            self.run_dialog('wait:idle', 'click:1080', 'wait:bytes=1', self.shot('11-manage-download'),
                            'click:1080', 'wait:movies=off', 'wait:idle', 'key:esc', manage=True, source=server.url)
        self.assertEqual(self.installed(), set())
        self.assertFalse(list((self.game/'modern-ui/hd-media').glob('*.part')))

    def test_every_text_size_fits(self):
        for scale in (75, 125, 150):
            with self.subTest(scale=scale):
                self.run_dialog(self.shot(f'text-{scale}-offer'), 'key:esc', scale=scale)
                self.run_dialog('wait:idle', self.shot(f'text-{scale}-manage'), 'key:esc', scale=scale, manage=True)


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
