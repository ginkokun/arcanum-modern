"""Synthetic only. Compare exact PNG octets, then exercise the real v1 reader."""
import hashlib, json, os, runpy, struct, subprocess, sys, tempfile, zlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_worlded import archive

if len(sys.argv)>3:  # disposable worker for interruption, rename failure or a different decoder build
    builder, inject, *args = sys.argv[1:]
    run, replace = runpy.run_path(builder)['run'], Path.replace
    def rename(self, path):
        if inject in (path.name,path.suffix): raise OSError('injected')
        replace(self,path)
        if inject=='kill' and path.suffix=='.json' and json.loads(path.read_bytes()).get('hashes'): os._exit(9)
    Path.replace = rename
    if inject=='decoder':
        run.__globals__['reader'].native_id = lambda: b'0'*64
    sys.exit(run(*args))
builder, probe = sys.argv[1:]
west = bytes([2,3,3, 1,2,2, 0,2,2])
east = bytes([3,3,3, 3,3,3, 2,2,2])
def art(*frames):
    actor = len(frames)==2
    header = [not actor,12,8,1,0,0,actor,0,len(frames)] + [0]*8 + [9*len(frames)]*8 + [0]*8
    palette = b''.join(struct.pack('<I',i<<16) for i in range(256))
    cells = [frames[0]]*14+list(frames) if actor else frames
    return (struct.pack('<33i', *header) + palette*(2 if actor else 1)
            + struct.pack('<7i',3,3,9,-2,7,-4,5)*len(cells) + b''.join(cells))

with tempfile.TemporaryDirectory() as tmp:
    root,store,spec = (Path(tmp)/s for s in ('game','versions','groups'))
    (root/'data/art').mkdir(parents=True)
    pointer = store/'active'
    def setup(tile=east, last=east, chart=False, archived=False):
        def member(name,*frames):
            path = 'art/'+name+'.art'
            data = art(*frames)
            if archived and name=='east':
                (root/'arcanum1.dat').write_bytes(archive([(r'art\east.art',data,True)]))
                origin = 'arcanum1.dat'
            else:
                origin = 'data/'+path
                (root/origin).write_bytes(data)
            return [path, hashlib.sha256(data).hexdigest()+'@'+origin]
        groups = [['strip',[member('west',west)]]]
        if not chart:
            groups[0][1].append(member('east',tile))
            groups.append(['action',[member('walk',west,last)]])
        spec.write_text(json.dumps(groups))
    def run(op, recipe='nearest', fail=False, inject='', target=store, reused=0):
        prefix = [__file__,builder,inject] if inject else [builder]
        args = [recipe] if op=='uninstall' else [root,'Arcanum',recipe,spec,'--owned-local']
        p = subprocess.run([sys.executable,*prefix,op,target,*args],capture_output=True,text=True)
        assert bool(p.returncode)==fail and p.stderr.count('reuse ')==reused, p.stderr
        return p.stdout.strip()
    def frames(version):
        manifest = store/version/'manifest.json'
        return [f for r in json.loads(manifest.read_bytes())['resources'] for f in r['frames']]
    setup(archived=True)
    run('build',fail=True,inject='kill')
    a = run('build',reused=1)
    for s in ('clean','second'):
        assert a==run('build',target=store.parent/s)==run('verify',target=store.parent/s)
    assert a==run('verify')==run('activate')
    assert subprocess.check_output([probe,store/a],input=b'').startswith(b'arc-pilot\n')
    assert frames(a)[0]['image_sha256']=='09a62ba7834b63977b7991757d3c6f23e9f362796e42e5ba8937d4f6f527bb4b'
    assert len(frames(a))==34 and frames(a)[-1]['palette']==3 and frames(a)[-1]['rotation']==7
    newer = run('build',inject='decoder')
    assert all(l['image']!=r['image'] for l,r in zip(frames(a),frames(newer)))
    before = pointer.read_bytes()
    # Same path and bytes in a higher loose layer: require its new witness but keep the pack.
    tile_path = root/'data/art/east.art'
    tile_path.write_bytes(art(east))
    run('verify',fail=True)
    run('activate',fail=True)
    setup()
    assert a==run('verify')==run('build')==run('activate')
    assert a==run('build',target=store.parent/'clean',reused=2)==run('build',target=store.parent/'loose')
    assert pointer.read_bytes()==before
    run('build','corners',fail=True,inject='.png')
    assert pointer.read_bytes()==before
    b = run('build','corners')
    for alias in ('Manifest.json','Images','images/'+Path(frames(b)[0]['image']).name.upper()):
        extra = store/b/alias
        if extra.exists(): continue  # case-insensitive host
        extra.write_bytes(b'copy')
        for op in ('verify','activate'):
            run(op,'corners',fail=True)
        assert pointer.read_bytes()==before and extra.read_bytes()==b'copy'
        extra.unlink()
    def pixels(version):
        data = (store/version/frames(version)[0]['image']).read_bytes()
        return zlib.decompress(data[data.index(b'IDAT')+4:-16])
    assert pixels(a)[2*25+21]==2 and pixels(b)[2*25+21]==3  # east neighbour across seam
    assert pixels(b)[101:105]==bytes(4) and pixels(b)[51]==1  # mask indices 0 and 1
    (store/b/frames(b)[1]['image']).write_bytes(b'bad')
    run('activate','corners',fail=True)
    run('build','corners',reused=1)
    run('activate','corners',fail=True,inject='active')
    assert pointer.read_bytes()==before
    run('activate','corners')
    run('rollback')
    assert json.loads(pointer.read_bytes())==[a,b]
    other = bytes([4])+east[1:]
    before = pointer.read_bytes()
    tile_path.write_bytes(art(other))
    run('verify',fail=True)  # same origin, stale digest
    for tile,last,changed in ((other,east,[0,1]),(east,other,list(range(2,34)))):
        setup(tile,last)
        run('verify',fail=True)
        c = run('build',reused=1)
        assert c!=a and run('verify')==c and pointer.read_bytes()==before
        assert [i for i,(l,r) in enumerate(zip(frames(a),frames(c))) if l['image']!=r['image']]==changed
    # The ART Editor sends its one decoded RGBA8 item through the same pack writer.
    def authored(data, success=True):
        p = subprocess.run([sys.executable,builder,'build',store,root,'Arcanum','editor',spec,'--owned-local'],
                           input=data,capture_output=True)
        assert (p.returncode==0)==success, p.stderr
        return p.stdout.decode().strip()
    rgba = bytes(range(144))
    authored(rgba,False)  # multiple resources
    setup(chart=True)
    authored(rgba[:-1],False)
    authored(rgba+b'x',False)
    version = authored(rgba)
    assert subprocess.check_output([probe,store/version],input=b'').startswith(b'arc-pilot\n')
    assert pixels(version) == b''.join(b'\0'+rgba[i:i+24] for i in range(0,144,24))
    assert authored(rgba[::-1]) != version
    # The CI-built v1 reader must also accept a complete single-rotation action.
    path = root/'data/art/loop.art'
    data = art(west,east,west)
    path.write_bytes(data)
    original_spec = spec.read_bytes()
    spec.write_text(json.dumps([['item', [['art/loop.art',hashlib.sha256(data).hexdigest()+'@data/art/loop.art']]]]))
    authored(rgba*2,False)
    authored(rgba*3+b'x',False)
    version = authored(rgba*3)
    assert [f['frame'] for f in frames(version)] == [0,1,2]
    assert subprocess.check_output([probe,store/version],input=b'').startswith(b'arc-pilot\nready\n')
    assert authored(rgba*2+rgba[::-1]) != version
    spec.write_bytes(original_spec)
    d = run('build','chart')
    assert pixels(d)[1]==4 and pixels(d)[5]==2 and run('verify','chart')==d
    (root/'data/art/west.art').write_bytes(art(other))
    run('activate','chart',fail=True)
    assert json.loads(pointer.read_bytes())==[a,b]
    keep = store/b/'images/user.png'
    keep.write_bytes(b'mine')
    run('uninstall',b)
    assert keep.read_bytes()==b'mine' and not (store/b/'manifest.json').exists()
    assert json.loads(pointer.read_bytes())==[a]
print('PASS: offline pack, deterministic control, seam/sequence reuse, resume, activation and rollback')
