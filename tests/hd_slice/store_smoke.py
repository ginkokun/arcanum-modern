"""Generate and exercise a private, synthetic HD v1 store. No game or display."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile


def smoke(root, builder, probe):
    # Synthetic loose source in the same format as static_family.py.
    data = root / 'scene/data'
    (data / 'art').mkdir(parents=True)
    name = 'art/part0.art'
    header = [1,12,8,1,0,0,0,-1,1] + [0]*8 + [768]*8 + [0]*8
    art = struct.pack('<33i', *header) + struct.pack('<I', 0x884422)*256
    art += struct.pack('<7i', 32,24,768,-1,1,-2,1) + bytes([2])*768
    (data / name).write_bytes(art)
    (data / 'art/mouse.art').write_bytes(art)  # synthetic hidden mouse
    spec = root / 'spec.json'
    witness = hashlib.sha256(art).hexdigest() + '@data/' + name
    spec.write_text(json.dumps([['strip', [[name, witness]]]]))
    rgba = b''.join(b'\x00\xff\xff\xff' if (x+y)%8 < 4 else b'\xff\x00\xff\xff'
                    for y in range(48) for x in range(64))
    store = root / 'store'
    for operation in ('build', 'verify', 'activate'):
        cmd = [sys.executable, '-I', '-B', builder, operation, store, data.parent,
               'Arcanum', 'editor', spec, '--owned-local']
        version = subprocess.check_output(cmd, input=rgba).decode().strip()
        if operation == 'build':
            built = version
        if version != built:
            raise ValueError(f'{operation}: version mismatch')
    if json.loads((store / 'active').read_bytes()) != [built]:
        raise ValueError('active version mismatch')

    def check(folder, mode, expected):
        env = dict(os.environ, ARC_HD_STORE=str(folder), ARC_HD_STATIC='1', ARC_HD_ACTOR='0',
                   ARC_BENCH='0', SDL_VIDEO_DRIVER='dummy', SDL_RENDER_DRIVER='software')
        result = subprocess.check_output([probe, 'store', mode], env=env, cwd=data, text=True, timeout=30)
        if result.strip() != expected:
            raise ValueError(f'{mode}: unexpected probe output; rebuild check-hd-group')
        return result.strip().split(',')

    positive = check(store, 'valid', 'classic,detail,classic')
    reads = check(store, 'reads', 'classic,detail,reads-preserve-detail,classic')
    pair = check(store, 'pair', 'classic,detail,classic')
    override = check(store, 'override', 'classic,override-fallback,classic')
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        broken = shutil.copytree(store, Path(tmp)/'copy')
        image, = (broken / built / 'images').glob('*.png')
        image.write_bytes(b'bad')
        negative = check(broken, 'corrupt', 'classic,original-sequence,classic')
    return dict(event='synthetic_store_pass', version=built, valid=positive, corrupt=negative,
                pair=pair, override=override, reads=reads)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('builder', type=Path)
    parser.add_argument('probe', type=Path)
    parser.add_argument('--out', type=Path, help='preserve in a NEW directory outside installations')
    args = parser.parse_args()
    try:
        builder, probe = args.builder.resolve(strict=True), args.probe.resolve(strict=True)
        if args.out:
            args.out.mkdir(mode=0o700)
            result = smoke(args.out.resolve(), builder, probe)
        else:
            with tempfile.TemporaryDirectory() as tmp:
                result = smoke(Path(tmp).resolve(), builder, probe)
        print(json.dumps(result))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(json.dumps(dict(event='synthetic_store_error', error=str(exc))), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
