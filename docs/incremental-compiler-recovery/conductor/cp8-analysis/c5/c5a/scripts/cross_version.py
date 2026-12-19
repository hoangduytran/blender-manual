"""Evidence: the geometry manifest the moved code writes is byte-identical to the one 01123540e writes for the same files."""
import os, subprocess, sys, tempfile, struct, zlib
from pathlib import Path
base, new, py = sys.argv[1:4]
step = '''
import sys; from pathlib import Path
sys.path.insert(0, sys.argv[1]); repo = Path(sys.argv[2]); kind = sys.argv[3]
from resources.prepared_tree import ROOT
root = repo / ROOT
if kind == 'old':
    import livehtml.watcher as m
else:
    import resources.image_geometry as m
m.image_state(repo, root, ['en', 'vi'], persist=True)
'''
def png(w, h):
    raw = b''.join(b'\x00' + b'\x00\x00\x00' * w for _ in range(h))
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))
with tempfile.TemporaryDirectory() as t:
    repo = Path(t).resolve()
    sys.path.insert(0, base)
    from resources.prepared_tree import prepare, ROOT, MARKER
    root = repo / ROOT; root.mkdir(); (root / MARKER).touch()
    for d in ('manual/images', 'build_files/theme', 'locale/vi/images', 'locale/fr/_images', 'tools'):
        (repo / d).mkdir(parents=True)
    (repo / 'manual/images/a.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="20"/>')
    (repo / 'manual/images/b.png').write_bytes(png(3, 2))
    (repo / 'manual/images/c.svg').write_text('not xml')
    (repo / 'locale/vi/images/b.png').write_bytes(png(5, 4))
    prepare(repo, ['vi', 'en'], roots=[])
    path = root / '.stage6-image-geometry.json'
    subprocess.run([py, '-c', step, base, str(repo), 'old'], check=True)
    old = path.read_bytes(); path.unlink()
    subprocess.run([py, '-c', step, new, str(repo), 'new'], check=True)
    fresh = path.read_bytes()
    # A warm rerun of the new code over the old record must not rewrite it.
    path.write_bytes(old); before = os.stat(path).st_mtime_ns
    subprocess.run([py, '-c', step, new, str(repo), 'new'], check=True)
    print('identical:', old == fresh, len(old), 'bytes;', 'old record kept unchanged:',
          path.read_bytes() == old and os.stat(path).st_mtime_ns == before)
