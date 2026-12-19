import os, subprocess, sys, json
from pathlib import Path
base, new, py, work = sys.argv[1:5]
step = '''
import sys, json; from pathlib import Path
sys.path.insert(0, sys.argv[1]); repo = Path(sys.argv[2]); kind = sys.argv[3]
from resources.prepared_tree import ROOT
root = repo / ROOT
m = __import__('livehtml.watcher' if kind == 'old' else 'resources.image_geometry', fromlist=['x'])
s = m.image_state(repo, root, ['en', 'vi'], persist=True)
c, d, recs = m.startup_geometry(repo, root, ['en','vi'])
print(repr(sorted(s.items(), key=repr)), repr(sorted((k, sorted(v)) for k, v in d.items())), json.dumps(recs[1], sort_keys=True))
'''
repo = Path(work)
sys.path.insert(0, base)
from resources.prepared_tree import prepare, ROOT, MARKER
from PIL import Image
root = repo / ROOT; root.mkdir(parents=True); (root / MARKER).touch()
for d in ('manual/images', 'build_files/theme', 'locale/vi/images', 'locale/vi/_images', 'tools'):
    (repo / d).mkdir(parents=True)
(repo / 'manual/images/a.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="20"/>')
Image.new('RGB', (3, 2)).save(repo / 'manual/images/b.png', dpi=(300, 300))
(repo / 'manual/images/c.svg').write_text('not xml')
Image.new('RGB', (5, 4)).save(repo / 'locale/vi/images/b.png')
(repo / 'locale/vi/_images/o.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"/>')
prepare(repo, ['vi', 'en'], roots=[])
path = root / '.stage6-image-geometry.json'
# Pre-existing record of another language (fr) must survive both versions.
out_new = subprocess.run([py, '-B', '-c', step, new, str(repo), 'new'], check=True, capture_output=True, text=True).stdout
written = path.read_bytes(); t0 = os.stat(path).st_mtime_ns
out_old = subprocess.run([py, '-B', '-c', step, base, str(repo), 'old'], check=True, capture_output=True, text=True).stdout
print('new->old: old warm run keeps new record bytes:', path.read_bytes() == written, 'mtime unchanged:', os.stat(path).st_mtime_ns == t0)
print('same decoded state/startup output:', out_new == out_old)
path.unlink()
subprocess.run([py, '-B', '-c', step, base, str(repo), 'old'], check=True, capture_output=True)
old_bytes = path.read_bytes(); path.unlink()
subprocess.run([py, '-B', '-c', step, new, str(repo), 'new'], check=True, capture_output=True)
print('cold write byte-identical old vs new:', old_bytes == path.read_bytes(), len(old_bytes))
