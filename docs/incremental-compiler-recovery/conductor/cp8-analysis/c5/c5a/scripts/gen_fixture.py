"""Write a geometry manifest and REFS with the tools tree given in argv[1]; print the manifest bytes and signatures."""
import json, sys, tempfile, struct, zlib
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from resources.prepared_tree import prepare, ROOT, MARKER

def png(w, h):
    raw = b''.join(b'\x00' + b'\x00\x00\x00' * w for _ in range(h))
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))

with tempfile.TemporaryDirectory() as t:
    repo = Path(t).resolve(); root = repo / ROOT
    root.mkdir(); (root / MARKER).touch()
    (repo / 'manual/images').mkdir(parents=True); (repo / 'build_files/theme').mkdir(parents=True)
    (repo / 'locale/vi/images').mkdir(parents=True); (repo / 'tools').mkdir()
    (repo / 'manual/images/a.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="20" viewBox="0 0 10 20"/>')
    (repo / 'manual/images/b.png').write_bytes(png(3, 2))
    (repo / 'locale/vi/images/b.png').write_bytes(png(5, 4))
    prepare(repo, ['vi', 'en'], roots=[])
    import livehtml.watcher as w
    w.image_state(repo, root, ['en', 'vi'], persist=True)
    data = (root / w.GEOMETRY).read_bytes()
    print(data.decode())
