"""Neutral scenery pair, a diagonal in physical pixels, and its nearest control."""
import json, os, struct, subprocess, tempfile, zlib
from hashlib import sha256
from pathlib import Path


def png(rows):
    def chunk(t, b):
        return struct.pack(">I",len(b))+t+b+struct.pack(">I",zlib.crc32(t+b))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR",struct.pack(">2I5B",6,8,8,6,0,0,0))
            + chunk(b"sRGB",b"\0") + chunk(b"IDAT",zlib.compress(rows)) + chunk(b"IEND",b""))


def run(probe):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'art').mkdir()
        (root/'first/images').mkdir(parents=True)
        for mode in ('classic','disabled','nearest','key','detail','changed'):
            resources = []
            for part, color in enumerate((0x00ff00 if mode=='key' else 0x884422,0x448822,0x551122)):
                header = [1,12,8,1,0,0,0,-1,1]+[0]*8+[12]*8+[0]*8
                art = struct.pack("<33i",*header)+struct.pack("<I",color)*256
                art += struct.pack("<7i",3,4,12,-1,1,-2,1)+bytes([2]*12)
                path = f'art/part{part}.art'
                (root/path).write_bytes(art + (b'changed' if mode=='changed' and not part else b''))
                if part==2:
                    continue
                def sample(x,y):
                    if mode=='key' and x==6:
                        return b'\0\xff\0\xff'  # green replacement over non-key source
                    if mode in ('nearest','key'):
                        return color.to_bytes(3,'big')+b'\xff'
                    return bytes([x+1,y+1,255 if y==x//2+1 else 7,255 if y else 128])
                rows = b''.join(b'\0'+b''.join(sample(x+part*6,y) for x in range(6)) for y in range(8))
                name = f'images/{part}.png'
                data = png(rows)
                (root/'first'/name).write_bytes(data)
                frame = dict(rotation=0,frame=0,palette=0,logical_size=[3,4],anchor=[-1,1],
                             offset=[-2,1],image=name,image_sha256=sha256(data).hexdigest())
                resources.append(dict(art_path=path,source_sha256=sha256(art).hexdigest(),rotations=1,
                                      frames_per_rotation=1,action_frame=-1,fps=12,scale=2,frames=[frame]))
            (root/'first/manifest.json').write_text(json.dumps(dict(schema_version=1,pack_id='family',
                pack_version='0.1.0',pixel_format='rgba8-srgb-straight',resources=resources)))
            subprocess.run([probe,mode],cwd=root,check=True,env=dict(os.environ,ARC_HD_STATIC=str(int(mode!='disabled'))))
    print("PASS: ordered static family, flip, pan, diagonal join, foreground, controls and replacement")
