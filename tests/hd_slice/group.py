"""Synthetic ART, DAT and PNG octets only. No display or game installation."""
from copy import deepcopy
from hashlib import sha256
from itertools import product
import json, os, struct, subprocess, sys, tempfile, zlib
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_worlded import archive
probe = str(Path(sys.argv[1]).resolve())
def art(rot):
    header = [rot == 1, 12, 8, 1, 1, 0, 0, -1, 3] + [0]*8 + [6]*8 + [0]*8
    geo = b"".join(struct.pack("<7i",2,1,2,-d,f,-f,-d) for d in range(rot) for f in range(3))
    return struct.pack("<33i", *header) + b"\x44\x88\xcc\0"*512 + geo + bytes([2,3])*3*rot

def png(color, w=4, tag=b"sRGB", depth=8):
    def chunk(t, b):
        return struct.pack(">I",len(b))+t+b+struct.pack(">I",zlib.crc32(t+b))
    data = (b"\0"+bytes([color,5,7,128])*w)*2
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR",struct.pack(">2I5B",w,2,depth,6,0,0,0))
            + chunk(tag,b"\0") + chunk(b"IDAT",zlib.compress(data)) + chunk(b"IEND",b""))

def pack(root, rot, winner, base):
    images = root/'images'; images.mkdir(exist_ok=True,parents=True)
    frames = []
    for p,d,f in product((0,1), range(rot), range(3)):
        name = f"images/{p}_{d}_{f}.png"; data = png(base+p*30+d*3+f)
        (root/name).write_bytes(data)
        frames.append(dict(rotation=d,frame=f,palette=p,logical_size=[2,1],anchor=[-d,f],
            offset=[-f,-d],image=name,image_sha256=sha256(data).hexdigest()))
    return dict(art_path='art/'+winner,source_sha256=sha256(art(rot)).hexdigest(),rotations=rot,
                frames_per_rotation=3,action_frame=-1,fps=12,scale=2,frames=frames)

def manifest(root, r):
    (root/'manifest.json').write_text(json.dumps(dict(schema_version=1,pack_id='fixture',pack_version='0.1.0',
        pixel_format='rgba8-srgb-straight',resources=[r])))

with tempfile.TemporaryDirectory() as tmp:
    os.chdir(tmp); Path('art').mkdir()
    first, second = Path('first'), Path('second')
    for rot, winner in [(1,'unit.art'),(8,'unit.art'),(8,'badart.art')]:
        Path('art/unit.art').write_bytes(b'bad' if winner=='badart.art' else art(rot))
        Path('art/'+winner).write_bytes(art(rot))
        a,b = pack(first,rot,winner,10), pack(second,rot,winner,90)
        manifest(first,a); manifest(second,b)
        if rot == 1:
            version = Path("0"*64)
            manifest(version, pack(version,rot,winner,20))
            Path("active").write_text(json.dumps([str(version)]))
            subprocess.run([probe,"0","1000000","1000000","1024","1"], check=True,
                env=dict(os.environ, ARC_TEST_LIVE="1", ARC_HD_STORE=tmp), capture_output=True)
        def run(base, p=0, cap=1000000, stage=1000000, axis=1024):
            q=subprocess.run([probe,str(p),str(cap),str(stage),str(axis),str(rot)],capture_output=True,check=True)
            expected = ['original'] if base is None else [str(base+i) for i in range(rot*3)]
            assert q.stdout.decode().split()==expected and q.stderr.count(b'HD: original for ') <= 1,(expected,q.stdout,q.stderr)
        run(10); run(40,1); run(10,3); run(None,-1); run(None,axis=3); run(None,stage=800); run(None,stage=3500); run(None,cap=100)
        if rot == 8 and winner == 'unit.art':
            # Exercise the actual native source stamp and manifest-to-source
            # identity check, including a valid but nonmatching marker.
            native_action = bytearray(art(rot))
            struct.pack_into("<i", native_action, 28, 3)
            Path('art/'+winner).write_bytes(native_action)
            native_sha = sha256(native_action).hexdigest()
            final_a = dict(a, source_sha256=native_sha, action_frame=3)
            final_b = dict(b, source_sha256=native_sha, action_frame=3)
            manifest(first, final_a); manifest(second, final_b); run(10)
            for wrong_action in (2, 4):
                manifest(first, dict(final_a, action_frame=wrong_action)); run(90)
            Path('art/'+winner).write_bytes(art(rot))
            manifest(first, a); manifest(second, b)
        collision=Path('art/'+winner.upper()); collision.write_bytes(art(rot)); run(None)
        dat=Path('sample.dat'); entry=('art/'+winner,art(rot),True); dat.write_bytes(archive([entry]))
        run(10); collision.unlink()  # Ambiguity in a lower loose root must not poison the winning archive.
        dat.write_bytes(archive([entry,(entry[0].upper(),art(rot),False)])); run(None); dat.unlink()
        if winner=='unit.art':
            fresh=art(rot)+b'changed'; Path('next.art').write_bytes(fresh)
            manifest(first,dict(a,source_sha256=sha256(fresh).hexdigest()))
            run(None); Path('art/'+winner).write_bytes(art(rot)); manifest(first,a)
        for key,value in [('scale',4),('fps',11),('action_frame',0),('source_sha256','0'*64)]:
            manifest(first,dict(a,**{key:value})); run(90)
        for key,value in [('anchor',[0,0]),('offset',[4,3]),('image_sha256','0'*64),('logical_size',[2,2])]:
            r=deepcopy(a); r['frames'][1][key]=value; manifest(first,r); run(90)
        half=rot*3
        for seq,p in [(a['frames'][:half-1]+a['frames'][half:],0),(a['frames'][:half],1),
                      (a['frames']+[a['frames'][0]],0)]:
            manifest(first,dict(a,frames=seq)); run(90+30*p,p)
        for data in [png(11)[:-10],png(11,w=3),png(11,tag=b'zzZZ'),png(11,depth=16)]:
            r=deepcopy(a); f=r['frames'][1]; (first/f['image']).write_bytes(data)
            f['image_sha256']=sha256(data).hexdigest(); manifest(first,r); run(90)
        Path('art/'+winner).write_bytes(art(rot)+b'new winner'); run(None)
print("PASS: whole ART sequences, source and PNG identity, geometry, budgets, fallback and action pins")

import static_family
static_family.run(probe)

import actor
import budget_fixture
import sequence
actor.run(probe)
sequence.run(probe)
budget_fixture.run(probe)
