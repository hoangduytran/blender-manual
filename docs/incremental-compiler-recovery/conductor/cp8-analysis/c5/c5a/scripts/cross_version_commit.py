"""Evidence (review F3): publish_geometry writes the same bytes as the a986a089f writers.

Old (a986a089f): watcher.run_live saved `save_manifest(root / GEOMETRY, *geometry)`; managed_command.run_managed
filtered shared keys for a single-language build, then saved. New: image_geometry.commit_startup_geometry.
Each case starts from the same saved record (one shared and one vi image changed offline) on the same tree.
"""
import shutil, struct, subprocess, sys, tempfile, zlib
from pathlib import Path
base, new, py = sys.argv[1:4]
step = r'''
import sys; from pathlib import Path
tools, repo, kind, mode = sys.argv[1], Path(sys.argv[2]), sys.argv[3], sys.argv[4]
sys.path.insert(0, tools)
from resources.prepared_tree import ROOT, save_manifest
root = repo / ROOT
if kind == 'old':
    from resources.image_geometry import GEOMETRY, OWNER_SEPARATOR, startup_geometry
    _, _, (old, new) = startup_geometry(repo, root, ['en', 'vi'])
    if mode == 'single':
        new = {k: v for k, v in new.items() if not k.startswith(OWNER_SEPARATOR)}
        new.update({k: v for k, v in old.items() if k.startswith(OWNER_SEPARATOR)})
    save_manifest(root / GEOMETRY, old, new)
else:
    from resources.image_geometry import publish_geometry, startup_geometry
    _, _, records = startup_geometry(repo, root, ['en', 'vi'])
    publish_geometry(root, *records, keep_shared=mode == 'single')
'''
def png(w, h):
    raw = b''.join(b'\x00' + b'\x00\x00\x00' * w for _ in range(h))
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))
results = {}
with tempfile.TemporaryDirectory() as t:
    repo = Path(t).resolve()
    sys.path.insert(0, new)
    from resources.prepared_tree import prepare, ROOT, MARKER
    from resources.image_geometry import image_state, GEOMETRY
    root = repo / ROOT; root.mkdir(); (root / MARKER).touch()
    for d in ('manual/images', 'build_files/theme', 'locale/vi/images', 'tools'):
        (repo / d).mkdir(parents=True)
    (repo / 'manual/images/a.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="20"/>')
    (repo / 'manual/images/b.png').write_bytes(png(3, 2))
    (repo / 'locale/vi/images/c.png').write_bytes(png(5, 4))
    prepare(repo, ['vi', 'en'], roots=[])
    image_state(repo, root, ['en', 'vi'], persist=True)
    saved = (root / GEOMETRY).read_bytes()
    # Offline edits: the published shared image and the vi override change size.
    (root / 'shared/_images/b.png').write_bytes(png(7, 7)); (repo / 'locale/vi/images/c.png').write_bytes(png(9, 9))
    for mode in ('all', 'single'):
        for kind, tools in (('old', base), ('new', new)):
            (root / GEOMETRY).write_bytes(saved)
            # The old tree has image_geometry only under livehtml.watcher: run it through a shim.
            subprocess.run([py, '-c', step.replace('from resources.image_geometry import GEOMETRY, OWNER_SEPARATOR, startup_geometry',
                            'from livehtml.watcher import GEOMETRY, OWNER_SEPARATOR, startup_geometry') if kind == 'old' else step,
                            tools, str(repo), kind, mode], check=True)
            results[(mode, kind)] = (root / GEOMETRY).read_bytes()
    for mode in ('all', 'single'):
        o, n = results[(mode, 'old')], results[(mode, 'new')]
        print(f'{mode}: identical={o == n} bytes={len(o)} changed_from_saved={o != saved}')
    print('single keeps shared, advances vi:', results[('single', 'new')] != results[('all', 'new')])
