"""One three-frame asymmetric action and its single-facing successor."""
from hashlib import sha256
import json, os, struct, subprocess, tempfile
from pathlib import Path
from static_family import png


def run(probe, capture=None):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'art').mkdir()
        (root/'first/images').mkdir(parents=True)
        resources = []
        for action, rotations in enumerate((8, 1)):
            path = f'art/actor{action}.art'
            header = [rotations == 1, 13, 8, 1, 1, 0, 0, 2, 3]+[0]*8+[36]*8+[0]*8
            art = struct.pack('<33i', *header)
            for p in (0, 1):
                art += struct.pack('<256I', *[0x581000 + p*256 + i for i in range(256)])
            art += struct.pack('<7i', 3, 4, 12, -1, 3, -2, 1)*(rotations*3)
            art += bytes([0,1,2, 2,3,0, 0,3,0, 2,3,2])*(rotations*3)
            (root/path).write_bytes(art)
            frames = []
            for p in (0, 1):
                for d in range(rotations):
                    for f in range(3):
                        key = f'images/{action}-{p}-{d}-{f}.png'
                        rows = b''.join(b'\0'+b''.join(bytes([1+action*80+p*32+d*3+f, x+1, y+1, 255])
                                         for x in range(6)) for y in range(8))
                        data = png(rows)
                        (root/'first'/key).write_bytes(data)
                        frames.append(dict(rotation=d, frame=f, palette=p, logical_size=[3,4], anchor=[-1,3],
                                           offset=[-2,1], image=key, image_sha256=sha256(data).hexdigest()))
            resources.append(dict(art_path=path, source_sha256=sha256(art).hexdigest(), rotations=rotations,
                                  frames_per_rotation=3, action_frame=2, fps=13, scale=2, frames=frames))
        original = (root/'art/actor0.art').read_bytes()
        for mode in ('classic', 'off', 'both', 'actor', 'incomplete'):
            if mode == 'incomplete':
                del resources[0]['frames'][4]  # even stored facing 1, normally skipped when mirroring
            (root/'art/actor0.art').write_bytes(original)
            (root/'first/manifest.json').write_text(json.dumps(dict(schema_version=1, pack_id='pilot',
                pack_version='0.1.0', pixel_format='rgba8-srgb-straight', resources=resources)))
            env = dict(os.environ)
            if capture:
                env.update(capture(mode))
            subprocess.run([probe, 'actor', mode], cwd=root, check=True, env=dict(env,
                ARC_HD_STATIC=str(int(mode!='actor')), ARC_HD_ACTOR=str(int(mode!='off'))))
    print("PASS: ordered complete actor action, normalized facings, masks, palette, eviction and whole-group fallback")
