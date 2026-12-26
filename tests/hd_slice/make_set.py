"""The exact bytes of a set.json, pinned. Invented names and digests, no build needed."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import re
import runpy
import tempfile

root = Path(__file__).resolve().parents[2]
tool = runpy.run_path(str(root / 'tools/arc-hd/make_set.py'))
set_bytes, encode, starter_ids = tool['set_bytes'], tool['encode'], tool['starter_ids']


def name(text):
    return sha256(text.encode()).hexdigest()


def refused(reason, call, *args):
    try:
        call(*args)
    except ValueError as exc:
        assert reason in str(exc), (reason, exc)
    else:
        raise AssertionError(reason)


# The serialization of the architect's synthetic T1 set: 291 bytes with the line feed.
a, b, c = (name(f'synthetic part {n}\n') for n in 'abc')
t1 = encode(dict(schema=1, parts=[dict(id=i, starter=i != b) for i in (a, b, c)])) + b'\n'
assert (len(t1), sha256(t1).hexdigest()) == (291, '33b42f42264818cce00e41f3f241bd23729ecaa87bc1ca96df0c760a089f5e14')

# '-' < '.' < '/' < '0' < '_' < 'a': byte order, not the order of folders.
paths = ['art/lamp-post.art', 'art/lamp.art', 'art/lamp/post.art', 'art/lamp0.art', 'art/lamp_post.art', 'art/lampa.art']
parts = [(c, 700, 2, 1701, [(p, name(p)) for p in paths[::2]]), (a, 1, 4097, 9000000000, [(paths[3], name(paths[3]))]),
         (b, 16 << 20, 3, (16 << 20) + 5, [(p, name(p)) for p in (paths[5], paths[1])])]
owner = {p: part for part, *_, rows in parts for p, _ in rows}


def expected(*starter):
    sizes = ((a, 9000000000, 4097, 1), (b, 16777221, 3, 16777216), (c, 1701, 2, 700))
    return ('{"arts":[' + ','.join(f'{{"part":"{owner[p]}","path":"{p}","source_sha256":"{name(p)}"}}' for p in paths)
            + '],"engine":{"below":2,"min":1},"parts":['
            + ','.join(f'{{"bytes":{total},"files":{files},"id":"{i}","manifest_bytes":{n},"starter":{"true" if i in starter else "false"}}}'
                       for i, total, files, n in sizes)
            + '],"schema":1}\n').encode()


assert a < b < c
PINS = {(a, b): '539ed65f1aca12c30a6b8d86d060a85cec43249d104a10e580b06f11e89116bc', (): '4f58827a5d05fb22fe7529a60d5d0ccf0a50ee9ffe806e4f30d07f474ca652d0'}
for starter, pin in PINS.items():
    data = set_bytes(parts, starter)
    assert data == expected(*starter) and set_bytes(parts[::-1], starter) == data
    assert sha256(data).hexdigest() == pin, sha256(data).hexdigest()

refused('one or more', set_bytes, [], ())
refused('without ART', set_bytes, [(a, 1, 2, 3, [])], ())
refused(f"in two places of the set, {owner[paths[0]]} and {name('d')}", set_bytes, [*parts, (name('d'), 5, 2, 6, [(paths[0], name('other'))])], ())
refused('different parts', set_bytes, [parts[0], (c, 700, 2, 1701, [('art/other.art', name('x'))])], ())
refused('not an ART path', set_bytes, [(a, 1, 2, 3, [('art/Lamp.ART', name('x'))])], ())
long = [(f'art/{n:05}' + 'x' * 490 + '.art', name(str(n))) for n in range(30000)]
refused('exceeds 16 MiB', set_bytes, [(a, 1, 2, 3, long)], ())
refused('not a part of this set', set_bytes, parts, (a, name('d')))

# The starter list: taken as it is or refused.
assert starter_ids(b'{"schema": 1, "starter": []}\n') == []
assert starter_ids(encode(dict(schema=1, starter=[a, b, c]))) == [a, b, c]
for ids in ([a, a], [b, a]):
    refused('must ascend', starter_ids, encode(dict(schema=1, starter=ids)))
for wrong in (a.upper(), a[:-1], a + '0', a + '\n', 1, None):
    refused('not a Part ID', starter_ids, encode(dict(schema=1, starter=[wrong])))
for wrong in ([], {}, dict(schema=1), dict(starter=[]), dict(schema=2, starter=[]), dict(schema=True, starter=[]),
              dict(schema=1, starter=None), dict(schema=1, starter=[], more=0)):
    refused('expected the starter list', starter_ids, encode(wrong))
refused('there twice', starter_ids, f'{{"schema":1,"starter":["{a}"],"starter":[]}}'.encode())

# Many runs into one folder: each set is whole under its own hash, and only one record of it stays.
with tempfile.TemporaryDirectory(prefix='arcanum-make-set-') as tmp:
    dest = Path(tmp, 'sets')
    left = dest / '.making-set-left'
    left.mkdir(parents=True)
    left.joinpath('note.txt').write_text('of an interrupted run')

    def run(number):
        files = {'set.json': b'set %d' % (number % 5), 'set.receipt.json': b'list %d' % (number % 10)}
        try:
            tool['write'](dest, files)
        except ValueError as exc:
            assert 'exists and differs' in str(exc), exc
            return number % 5, None
        return number % 5, files['set.receipt.json']

    with ThreadPoolExecutor(8) as pool:
        done = list(pool.map(run, range(200)))
    assert {p.name for p in dest.iterdir()} == {left.name, *(name(f'set {n}') for n in range(5))}
    for n in range(5):
        folder = dest / name(f'set {n}')
        assert {p.name for p in folder.iterdir()} == {'set.json', 'set.receipt.json'}
        assert folder.joinpath('set.json').read_bytes() == b'set %d' % n
        kept = {record for number, record in done if number == n and record}
        assert kept == {folder.joinpath('set.receipt.json').read_bytes()}, kept
    # A run that fails while it writes leaves nothing.
    try:
        tool['write'](dest, {'set.json': b'broken', 'set.receipt.json': None})
    except TypeError:
        assert len(list(dest.iterdir())) == 6
    else:
        raise AssertionError('wrote nothing as a file')

# The set claims the level of the reader in this tree, and the same limits.
header = root.joinpath('source/first_party/tig/src/hd_set.h').read_text()
level = int(re.search(r'#define HD_SET_READER_LEVEL (\d+)', header)[1])
assert tool['ENGINE'] == dict(min=level, below=level + 1)
assert header.count('16 * 1024 * 1024') == 2 and tool['LIMIT'] == 16 << 20
print(f'PASS: set.json form, {len(data)} bytes, {PINS[()]}')
