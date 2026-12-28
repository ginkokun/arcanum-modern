"""A retained sector failure must be retried after faded walls release their locks.

wallcheck keeps one sector lock for every wall it fades near an observer and
drops it only when the wall is restored. sector_save_retry refuses any sector
that still has references, so retrying before wallcheck_flush fails whenever
the party stands near a wall: after one failed save, every later save fails
until the party walks away from all walls or the game is reloaded.
"""
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1]
game = root / 'source/src/game'


def body(text, signature):
    start = text.index('\n' + signature)  # the definition, not a prototype
    return text[start:text.index('\n}\n', start)]


wallcheck = (game / 'wallcheck.c').read_text()
# The premise: faded walls hold sector locks until they are restored.
assert re.search(r'if \(!sector_lock\(sector_id, &sector\)\) return;', body(wallcheck, 'void sub_438570(')), \
    'wallcheck no longer locks the sectors of faded walls; revisit this test'
assert 'sector_unlock(stru_5E0E20[idx].sector_id)' in body(wallcheck, 'void sub_438830('), \
    'wallcheck no longer unlocks restored walls; revisit this test'
assert 'sub_438830();' in body(wallcheck, 'void wallcheck_reset('), 'wallcheck_reset must restore faded walls'
assert 'wallcheck_reset();' in body(wallcheck, 'void wallcheck_flush('), 'wallcheck_flush must reset wallcheck'

retry = body((game / 'sector.c').read_text(), 'bool sector_save_retry(')
assert 'sector_flush(1)' in retry
assert 'refcount != 0' in body((game / 'sector.c').read_text(), 'bool sector_flush('), \
    'sector_flush no longer refuses locked sectors; revisit this test'

for path, signature in (('gamelib.c', 'static bool gamelib_save_impl('), ('map.c', 'bool map_flush(')):
    text = body((game / path).read_text(), signature)
    flush = text.find('wallcheck_flush();')
    attempt = text.find('sector_save_retry()')
    assert attempt >= 0, f'{path}: {signature} no longer retries retained sectors'
    assert 0 <= flush < attempt, f'{path}: {signature} retries sectors while faded walls still lock them'

print('PASS: retained sector writes are retried after wallcheck releases its locks')
