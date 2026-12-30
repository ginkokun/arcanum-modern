"""Synthetic-only active v1 store. No game, save, network, GPU or installed files."""
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from static_family import png


def run(probe):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'art').mkdir()
        version = 'a'*64
        pack = root/version
        (pack/'images').mkdir(parents=True)
        resources = []
        for actor in (0, 1):
            count = 1+actor
            header = [1,12,8,1,0,0,0,-1,count] + [0]*8 + [12*count]*8 + [0]*8
            art = struct.pack('<33i', *header) + struct.pack('<I', 0x884422)*256
            art += struct.pack('<7i', 3,4,12,-1,1,-2,1)*count
            art += (bytes([0 if actor else 2])+bytes([2])*11)*count
            path = f'art/part{2*actor}.art'
            (root/path).write_bytes(art)
            if not actor:
                (root/'art/mouse.art').write_bytes(art)
            frames = []
            for f in range(count):
                def pixel(x, y):
                    return bytes([211-actor*63, 23+x*31, 255-f*54, (0,128,255)[y%3]])
                data = png(b''.join(b'\0'+b''.join(pixel(x,y) for x in range(6)) for y in range(8)))
                image = f'images/{actor}-{f}.png'
                (pack/image).write_bytes(data)
                frames.append(dict(rotation=0, frame=f, palette=0, logical_size=[3,4], anchor=[-1,1],
                                   offset=[-2,1], image=image, image_sha256=sha256(data).hexdigest()))
            resources.append(dict(art_path=path, source_sha256=sha256(art).hexdigest(), rotations=1,
                                  frames_per_rotation=count, action_frame=-1, fps=12, scale=2, frames=frames))
        (pack/'manifest.json').write_text(json.dumps(dict(schema_version=1, pack_id='ambient',
            pack_version='0.1.0', pixel_format='rgba8-srgb-straight', resources=resources)))
        (root/'active').write_text(json.dumps([version]))
        env = dict(os.environ, ARC_HD_STORE=tmp, ARC_HD_STATIC='1', ARC_HD_ACTOR='1',
                   ARC_HD_AMBIENT='1', ARC_HD_AMBIENT_STATS='1', ARC_BENCH='0', SDL_VIDEO_DRIVER='dummy', SDL_RENDER_DRIVER='software')
        proc = subprocess.run([probe, 'ambient'], env=env, cwd=root, capture_output=True, text=True, timeout=30)
        if proc.returncode:
            sys.stderr.write(proc.stderr)
            proc.check_returncode()
        result = proc.stdout
        if result.strip() != 'classic,classic-marker,prefix,ambient,cool,original,white,override,blend-original,mutated-fallback,stale-fallback,untrusted-fallback,recovered,classic,absent,off,on,bypass,restored,off-again,malformed,mixed-off,mixed-full,mixed-refresh,mixed-off-again':
            raise ValueError('unexpected publication sequence; check HD slice build')
        reports = [json.loads(line) for line in proc.stderr.splitlines() if line.startswith('{"event":"ambient_world"')]
        if len(reports) != 25:
            raise ValueError('missing world present receipts')
        for n, report in enumerate(reports, 1):
            if (report['serial'] != n or report['attempts'] != sum(report['rejected'].values()) + report['sampled']
                    or report['tinted'] > report['sampled']):
                raise ValueError(f'bad receipt: {report}')
        for index in (3, 4, 12, 16, 18):
            r = reports[index]
            if not r['hd'] or r['tinted'] != 2 or not r['peak_backing_bytes']:
                raise ValueError(f'not two tinted replacements on HD: {r}')
        for index in (14, 15, 19, 20):
            r = reports[index]
            if not r['requested'] or r['rejected']['palette'] != 2 or r['sampled']:
                raise ValueError(f'tint was not bypassed: {r}')
        if reports[17]['requested'] or reports[17]['attempts'] or reports[17]['hd']:
            raise ValueError('Classic did not bypass the switch')
        for index, flags, tinted in ((2, 0, 3), (7, 0, 3), (8, 1, 2)):
            r = reports[index]
            if not r['hd'] or r['rejected']['override'] or r['rejected']['flags'] != flags or r['tinted'] != tinted:
                raise ValueError(f'local light or a blend was not counted: {r}')
        for index, samples in ((21, 0), (22, 2), (23, 3), (24, 0)):
            r = reports[index]
            if not r['requested'] or r['sampled'] != samples or r['tinted'] != samples or (samples and not r['hd']):
                raise ValueError(f'wrong mixed cache sample or publication: {r}')
        print(json.dumps(dict(event='ambient_synthetic_pass', frames=result.strip().split(','))))


if __name__ == '__main__':
    run(Path(sys.argv[1]).resolve(strict=True))
