"""Differential check: base (a986a089f) watcher geometry vs C5a image_geometry, same inputs.
Usage: python diff_old_new.py <tools_dir> <workdir> <outfile>  (run once per side)."""
import sys, json, random, os, gzip, io, contextlib, shutil
from pathlib import Path
tools, work, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
sys.path.insert(0, str(tools))
from types import SimpleNamespace
from resources.prepared_tree import ROOT, MARKER, prepare
new = (tools/'resources/image_geometry.py').exists()
if new:
    import resources.image_geometry as g
else:
    import livehtml.watcher as g
from PIL import Image
results = {}
if work.exists(): shutil.move(str(work), str(work)+'.old%d' % random.randrange(10**9))
repo = work; root = repo/ROOT
root.mkdir(parents=True); (root/MARKER).touch()
imgs = repo/'manual/images'; imgs.mkdir(parents=True)
(repo/'build_files/theme').mkdir(parents=True); (repo/'tools').mkdir()
own = repo/'locale/vi/images'; own.mkdir(parents=True)
own2 = repo/'locale/vi/_images'; own2.mkdir(parents=True)
(repo/'locale/fr/images').mkdir(parents=True)
def svg(w,h,vb=None): return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}"' + (f' viewBox="{vb}"' if vb else '') + '/>'
(imgs/'a.svg').write_text(svg(10,20,'0 0 10 20'))
with gzip.open(imgs/'z.svgz','wb') as f: f.write(svg(3,4).encode())
Image.new('RGB',(7,5)).save(imgs/'p.png', dpi=(72,96))
Image.new('RGB',(9,9)).save(imgs/'q.jpg')
(imgs/'bad.png').write_bytes(b'notapng')
(imgs/'sub').mkdir(); (imgs/'sub/n.svg').write_text(svg(1,1))
Image.new('RGB',(2,3)).save(own/'p.png')
(own2/'o.svg').write_text(svg(5,5))
(repo/'locale/fr/images/f.svg').write_text(svg(8,8))
prepare(repo, ['vi','fr','en'], roots=[])
for c in ('en','vi','fr'):
    (root/c).mkdir(exist_ok=True)
    (root/c/g.REFS).write_text(json.dumps({'a.svg':['index'],'p.png':['p1','p2'],'bad.png':['b'],'o.svg':['o'],'z.svgz':['z'],'q.jpg':['q'],'gone.png':['g']}))
GEOM = g.GEOMETRY
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    s1 = g.image_state(repo, root, ['en','vi'], persist=True)
    results['state1'] = repr(sorted(s1.items(), key=repr))
    results['bytes1'] = (root/GEOM).read_bytes().decode()
    # startup with fr added, then after edits
    cur, docs, (old, newrec) = g.startup_geometry(repo, root, ['en','vi','fr'])
    results['startup1'] = repr((sorted(cur.items(), key=repr), sorted((k, sorted(v)) for k,v in docs.items()), json.dumps(newrec, sort_keys=True)))
    # Edit images
    (imgs/'a.svg').write_text(svg(11,20,'0 0 11 20'))
    os.utime(imgs/'a.svg', ns=(1,1))
    Image.new('RGB',(3,3)).save(own/'p.png')
    (own2/'o.svg').unlink()
    shared = root/'shared/_images'
    cur2, docs2, recs2 = g.startup_geometry(repo, root, ['en','vi'])
    results['startup2'] = repr((sorted(cur2.items(), key=repr), sorted((k, sorted(v)) for k,v in docs2.items()), json.dumps(recs2[1], sort_keys=True)))
    image_roots = {imgs: None, own: 'vi'}
    locale = repo/'locale'
    paths_sets = [[imgs/'a.svg'], [own/'p.png'], [own2/'o.svg'], [imgs], [imgs/'sub'], [own], [imgs/'readme.txt'], [imgs/'bad.png'], [repo/'locale'], [imgs/'gone.png']]
    for i, paths in enumerate(paths_sets):
        for pub in (None, shared):
            if new:
                ch = g.image_delta(image_roots, locale, paths, s1, published_images=pub)
            else:
                router = SimpleNamespace(image_roots=image_roots, locale=locale)
                ch, removed = g.image_delta(router, paths, s1, published_images=pub)
                results[f'removed{i}{pub is None}'] = 'n/a'
            results[f'delta{i}{pub is None}'] = repr(sorted(ch.items(), key=repr))
            if new:
                ad = g.affected_documents(root, ['en','vi','fr'], ch, s1)
            else:
                ad = g.affected_documents(root, ['en','vi','fr'], ch, removed, s1)
            results[f'aff{i}{pub is None}'] = repr(sorted((k, sorted(v)) for k,v in ad.items()))
    for i, paths in enumerate(paths_sets):
        (root/GEOM).write_text(results['bytes1'])
        if new:
            g.save_geometry_changes(root, image_roots, locale, paths, s1)
        else:
            g.save_geometry_changes(root, SimpleNamespace(image_roots=image_roots, locale=locale), paths, s1)
        results[f'save{i}'] = (root/GEOM).read_text()
results['stdout'] = buf.getvalue().replace(str(repo), '<repo>')
# signatures include inode/mtime -> normalise repo path only
out.write_text(json.dumps(results, indent=1, sort_keys=True).replace(str(repo), '<repo>'))
print('ok', new, len(results))
