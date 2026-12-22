"""Authored H8/P2 singleton near 64 MiB one-palette resident charge; no activation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

from budget_fixture import chunk

ART = 'art/unit.art'
PALETTES = (0, 2, 3)
GEOMETRY = ((1024, 1024),)*3 + ((1024, 1023), (487, 2), (1, 1))
CAP = 64 << 20
sha = lambda b: hashlib.sha256(b).hexdigest()


def run(argv, cwd, refusal=None, *, env=None, diagnostic=None):
    p = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=180, env=env)
    if refusal is not None:
        assert p.returncode and not p.stdout and refusal in p.stderr, (p.returncode, p.stdout, p.stderr)
        return
    assert p.returncode == 0, (argv, p.returncode, p.stdout, p.stderr)
    if diagnostic is not None:
        assert p.stderr.count(diagnostic) == 1 and p.stderr.count('HD: original for ') == 1, p.stderr
    return p.stdout


def art(install, spec, geometry, *, family='prepared-shard', other=None):
    source = install/'data'/ART
    source.parent.mkdir(parents=True, exist_ok=True)
    records = [struct.pack('<7i', w, h, w*h, -1, 1, -2, 1) for w,h in geometry]
    pixels = [bytes([2])*(w*h) for w,h in geometry]
    header = [1, 13, 8, 1, 0, 1, 1, 6, 6] + [0]*8 + [sum(map(len,pixels))] + [0]*7 + [0]*8
    raw = struct.pack('<33i', *header)
    raw += b''.join(struct.pack('<256I', *[0x581000+i+256*p for i in range(256)]) for p in PALETTES)
    raw += b''.join(records+pixels)
    source.write_bytes(raw)
    members = [[ART, sha(raw)+'@data/'+ART]]
    if other:
        members.append(other)
    spec.write_text(json.dumps([[family, members]]))
    return members


def prepared(frames):
    expected=[]
    # Deliberately reverse input order to ensure manifest order is canonical.
    for p in PALETTES:
        for f, (w,h) in enumerate(GEOMETRY):
            rgba = bytes([p*16+f, 0x7e, 0x92, 0xff])
            expected.append(sha(rgba*(w*h*4)))
    for p in reversed(PALETTES):
        for f, (w,h) in reversed(list(enumerate(GEOMETRY))):
            rgba = bytes([p*16+f, 0x7e, 0x92, 0xff])
            path = frames/ART/f'rgba/p{p}/r0/{f:04d}.png'
            path.parent.mkdir(parents=True, exist_ok=True)
            pixels = zlib.compress((b'\0'+rgba*(2*w))*(2*h))
            path.write_bytes(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR', struct.pack('>2I5B', 2*w, 2*h, 8,6,0,0,0))
                             +chunk(b'sRGB', b'\0')+chunk(b'IDAT',pixels)+chunk(b'IEND',b''))
    return expected


def exercise(work, builder, manifest_probe, group_probe, planner):
    install, spec, frames = work/'game',work/'spec.json',work/'frames'
    store=work/'store'; other=work/'refused'; scanner=builder.with_name('arc-hd')
    members=art(install,spec,GEOMETRY)
    expected=prepared(frames)
    report=json.loads(run([scanner,'plan',install,'Arcanum','prepared-shard',*sum(members,[])],work))
    resource,=report['resources']; assert report['runtime_verified'] and tuple(resource['palettes'])==PALETTES
    assert sum(16*w*h for w,h in GEOMETRY)+520+44*len(GEOMETRY)==CAP
    catalogue=work/'catalogue.jsonl'; catalogue.write_text(json.dumps(dict(group='unit',resources=[resource]))+'\n')
    command=[sys.executable,'-I','-B',planner,catalogue]
    first_plan=run(command,work); assert first_plan==run(command,work)
    part,=json.loads(first_plan)['parts']; assert part['members']==1 and part['images']==18
    assert part['decoded_bytes']==(CAP-520-44*len(GEOMETRY))*len(PALETTES)
    assert part['resident_share_bytes']==CAP; spec.write_text(json.dumps(part['spec']))
    def h8(op, dest=store, recipe='prepared-deflate', error=None):
        args=[sys.executable,'-I','-B',builder,op,dest,install,'Arcanum',recipe,spec]
        if recipe in ('prepared','prepared-deflate'):
            args.append(frames)
        args.append('--owned-local')
        return run(args,work,error)
    # The unprepared nearest path may NOT claim P2's exception.
    h8('build',other,'nearest','pilot pack budget'); assert not other.exists()
    # Missing a prepared tuple refuses the complete ART before even creating STORE.
    missing=frames/ART/'rgba/p3/r0/0005.png'; hidden=work/'missing.png'; missing.rename(hidden)
    h8('build',other,error='missing or non-regular prepared PNG'); assert not other.exists(); hidden.rename(missing)
    version=h8('build').strip(); assert len(version)==64
    assert h8('verify').strip()==version
    manifest=store/version/'manifest.json'; saved=manifest.read_bytes(); m=json.loads(saved)
    assert h8('build').strip()==version and manifest.read_bytes()==saved and not (store/'active').exists()
    (r,)=m['resources']; assert len(r['frames'])==18
    assert [(f['palette'], f['rotation'], f['frame']) for f in r['frames']]==[(p,0,f) for p in PALETTES for f in range(6)]
    assert manifest.stat().st_size<=part['manifest_bytes']
    report=json.loads(run([manifest_probe,'--verify-part',store/version],work))
    assert report==dict(event='verified_v1_part',resources=1,images=18,decoded_bytes=part['decoded_bytes'],rgba_sha256=expected)
    env=dict(os.environ)
    env.update(ARC_HD_ACTOR='1', ARC_HD_STATIC='0', ARC_HD_AMBIENT='0')
    native=run([group_probe,'resident-share',store/version],install/'data',env=env,
               diagnostic='HD: original for art/unit.art palette 3 (sequence resident budget)')
    assert 'Original pixels on pressure, stable action then HD reload' in native and str(CAP) in native
    print(native.strip())
    # The smallest representable changed dimension increases the exact charge
    # by 16, not by one byte (whole RGBA pixels). H8 must reject from the ART
    # witness before reading mismatched prepared data or creating a store.
    over=GEOMETRY[:-1]+((2,1),); art(install,spec,over)
    h8('build',other,error='unit-over-resident-share'); assert not other.exists()
    art(install,spec,GEOMETRY,family='not-prepared-shard')
    h8('build',other,error='pilot pack budget'); assert not other.exists()
    assert not (store/'active').exists()
    print(json.dumps(dict(event='synthetic_oversize_admission_pass',images=18,decoded_bytes=part['decoded_bytes'],resident_share_bytes=CAP,active_slot_present=False)))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('builder','manifest_probe','group_probe','planner'):
        p.add_argument(arg,type=Path)
    o=p.parse_args()
    with tempfile.TemporaryDirectory(prefix='hd-synthetic-resident-share-') as name:
        exercise(Path(name).resolve(), *(getattr(o,k).resolve(strict=True) for k in ('builder','manifest_probe','group_probe','planner')))
