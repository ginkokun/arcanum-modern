"""Exercise the real new helper and an exact legacy helper with disposable stores.

Usage: component_compat.py NEW_HELPER OLD_HELPER
The caller must build and identify the old binary from the legacy movie-only
revision, not a substitute. No game files or public sources are involved.
"""
import hashlib
from concurrent.futures import ThreadPoolExecutor
import http.server
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time


def digest(data):
    return hashlib.sha256(data).hexdigest()


def make_source(base, files):
    listing = []
    for preset, name, data in files:
        dest = base/preset/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        listing.append(dict(preset=preset, name=name, bytes=len(data), sha256=digest(data)))
    (base/'manifest.json').write_text(json.dumps(dict(format=1, files=listing)))


def snapshot(root):
    # Include every entry and byte of the picture namespaces and image folders.
    return {str(p.relative_to(root)): None if p.is_dir() else p.read_bytes()
            for p in root.rglob('*')}


def invoke(binary, game, source, *args, expected=0):
    result = subprocess.run([str(binary), *args, '--game', str(game), '--source', str(source)],
                            capture_output=True, timeout=60, text=True)
    assert result.returncode == expected, (args, result.returncode, result.stdout, result.stderr)
    return result.stdout


def pause(binary, game, source, state, preset, name, data, *extra, while_held=None):
    """Stop the actual helper mid-file using its watch-stdin contract."""
    release = threading.Event()
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass
        def do_GET(self):
            path = source/self.path.lstrip('/')
            body = path.read_bytes()
            self.send_response(200)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            try:
                if path.name == name:
                    self.wfile.write(body[:8192])
                    self.wfile.flush()
                    release.wait(25)
                    self.wfile.write(body[8192:])
                else:
                    self.wfile.write(body)
            except OSError:
                pass
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    command = [str(binary), 'install', '--preset', preset, *extra,
               '--game', str(game), '--source', f'http://127.0.0.1:{server.server_port}/', '--watch-stdin']
    part = state/(digest(data)+'.part')
    try:
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
            deadline = time.monotonic()+15
            while not (part.is_file() and part.stat().st_size >= 8192):
                assert p.poll() is None, (command, p.returncode)
                assert time.monotonic() < deadline, 'partial did not arrive'
                time.sleep(.025)
            if while_held:
                while_held()
            p.stdin.close()
            # communicate would flush the now-closed stdin.
            p.stdin = None
            out, err = p.communicate(timeout=10)
            assert p.returncode == 7, (command, p.returncode, out, err)
        assert part.read_bytes() == data[:8192], part
        return part
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def main(new, old):
    with tempfile.TemporaryDirectory(prefix='hd-component-compat-') as tmp:
        root = Path(tmp)
        game = root/'game'
        ui = game/'modern-ui'
        ui.mkdir(parents=True)
        shared = ui/'hd-media'
        slides, portraits, movies = root/'slides-v1', root/'portraits-v1', root/'movies-v1'
        slide_one, slide_two = b'first synthetic picture'*1000, b'paused slide'*40000
        face = b'portrait fixture'*2000
        movie800, movie1080 = b'BIKi small'*2000, b'BIKi bigger'*50000
        make_source(slides, [('slides','arcanum-1.png', slide_one), ('slides','arcanum-2.png', slide_two)])
        make_source(portraits, [('portraits','FACE.png', face)])
        make_source(movies, [('800','50000.bik',movie800),('1080','50000.bik',movie1080)])
        invoke(new, game, portraits, 'install','--component','portraits','--preset','portraits')
        def held():
            before = snapshot(shared/'slides')
            for args in [('install','--preset','800'),('cancel',),('remove','--preset','800')]:
                invoke(old, game, movies, *args, expected=3)
                assert snapshot(shared/'slides') == before
            # Legacy status does not lock. Its refresh can replace only the
            # movie list, not the active picture state.
            ready = json.loads(invoke(old, game, movies, 'status','--refresh','--json'))
            assert ready['source']=='ready' and snapshot(shared/'slides') == before
        pause(new, game, slides, shared/'slides', 'slides','arcanum-2.png',slide_two, '--component','slides', while_held=held)
        pic_roots = [shared/'slides', shared/'portraits', ui/'hd-slides', ui/'hd-portraits']
        picture_bytes = [snapshot(p) for p in pic_roots]
        assert (ui/'hd-slides/arcanum-1.png').read_bytes() == slide_one
        assert (ui/'hd-portraits/FACE.png').read_bytes() == face
        def unchanged():
            assert [snapshot(p) for p in pic_roots] == picture_bytes
            for record in ['manifest.json','installed.json']:
                path = shared/record
                if path.exists():
                    assert all(i['preset'] in ('800','1080','1440') for i in json.loads(path.read_bytes())['files'])
            for note in ['wanted','complete']:
                path = shared/note
                if path.exists():
                    assert set(path.read_text().split()) <= {'800','1080','1440'}
            assert not any(p.name.startswith(('pending-slides','pending-portraits','slides-','portraits-'))
                           for p in shared.iterdir() if p.is_file())
        unchanged()
        paused = json.loads(invoke(new, game, root/'missing', 'status','--component','slides','--refresh','--json'))
        assert paused['source'] == 'offline' and paused['wanted'] == ['slides']
        invoke(new, game, root/'missing', 'install','--component','slides', expected=5)
        unchanged()
        ready = json.loads(invoke(old, game, movies, 'status','--refresh','--json'))
        assert ready['source'] == 'ready' and all(p['preset'] in ('800','1080','1440') for p in ready['presets'])
        unchanged()
        # Same-pin legacy/new refresh can race at the final cache name, but
        # both publish the same bytes from their separate temporary files.
        with ThreadPoolExecutor(2) as pool:
            for _ in range(10):
                checks = [pool.submit(invoke, binary, game, movies, 'status','--refresh','--json')
                          for binary in (old, new)]
                assert all(json.loads(check.result())['source'] == 'ready' for check in checks)
                assert (shared/'manifest.json').read_bytes() == (movies/'manifest.json').read_bytes()
                unchanged()
        invoke(old, game, movies,'install','--preset','800'); unchanged()
        movie_part = pause(old, game, movies, shared,'1080','50000.bik',movie1080)
        unchanged()
        # The new helper resumes a real old-helper partial and preserves old installed ownership.
        resume = json.loads(invoke(new, game, movies,'status','--refresh','--json'))
        assert resume['wanted'] == ['1080']
        assert next(p for p in resume['presets'] if p['preset'] == '800')['needed'] == 0
        invoke(new, game, movies,'install'); unchanged()
        assert not movie_part.exists()
        assert (ui/'hd-movies/1080/50000.bik').read_bytes() == movie1080
        invoke(new, game, movies,'remove','--preset','1080'); unchanged()
        movie_part = pause(old, game, movies, shared,'1080','50000.bik',movie1080)
        unchanged()
        invoke(old, game, movies,'cancel'); unchanged()
        assert not movie_part.exists()
        invoke(old, game, movies,'remove','--preset','800'); unchanged()
        assert not (ui/'hd-movies/800/50000.bik').exists()
        invoke(new, game, movies,'install','--preset','800'); unchanged()
        invoke(old, game, movies,'remove','--preset','800'); unchanged()
        assert not (ui/'hd-movies/800/50000.bik').exists()
        print(json.dumps({'old_over_picture_wip':'pass','new_over_old_partial':'pass',
                          'component_offline_preserved':'pass','picture_namespaces_byte_identical':'pass',
                          'shared_mutation_lock':'pass','same_pin_concurrent_refresh':'pass'}))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(*(Path(p).resolve() for p in sys.argv[1:]))
