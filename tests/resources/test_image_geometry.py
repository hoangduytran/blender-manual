"""Image geometry of the managed resource tree (``resources.image_geometry``)."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from resources.image_geometry import (
    GEOMETRY, MISSING_IMAGE, REFS, Geometry, ImageKey, affected_documents, decode_geometry, image_delta, image_size,
    image_state, read_geometry,
)
from resources.prepared_tree import MARKER, ROOT, prepare

# A manifest written by livehtml.watcher.image_state at 01123540e (before the move to resources.image_geometry).
HEAD_MANIFEST = Path(__file__).resolve().parent / 'data' / 'image_geometry_01123540e.json'


def svg(w=10, h=10):
    """A minimal SVG of *w* x *h*."""
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}"/>'


class GeometryTests(unittest.TestCase):
    """Geometry records of a prepared root with shared images and a Vietnamese override."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name).resolve(); self.root = self.repo / ROOT
        self.root.mkdir(); (self.root / MARKER).touch()
        self.images = self.repo / 'manual/images'; self.images.mkdir(parents=True)
        (self.repo / 'build_files/theme').mkdir(parents=True)
        self.own = self.repo / 'locale/vi/images'; self.own.mkdir(parents=True)
        (self.repo / 'tools').mkdir()
        (self.images / 'a.svg').write_text(svg()); (self.images / 'b.svg').write_text(svg())
        prepare(self.repo, ['vi', 'en'], roots=[])
        self.image_roots = {self.images: None, self.own: 'vi'}

    def test_warm_geometry_no_header_reads(self):
        first = image_state(self.repo, self.root, ['en', 'vi'], persist=True)
        with patch('resources.image_geometry.image_size', side_effect=AssertionError('unexpected header read')):
            self.assertEqual(first, image_state(self.repo, self.root, ['en', 'vi'], persist=True))

    def test_corrupt_geometry_is_rebuilt(self):
        expected = image_state(self.repo, self.root, ['en', 'vi'], persist=True)
        path = self.root / GEOMETRY
        for bad_record in ('{', '{"invalid": 1}'):
            path.write_text(bad_record)
            self.assertEqual(image_state(self.repo, self.root, ['en', 'vi'], persist=True), expected)
            self.assertTrue(json.loads(path.read_text()))

    def test_geometry_with_rational_dpi_round_trips(self):
        from PIL.TiffImagePlugin import IFDRational
        raster = self.images / 'raster.tiff'
        raster.touch()
        with patch('PIL.Image.open') as opened:
            image = opened.return_value.__enter__.return_value
            image.size = (300, 200)
            image.info = {'dpi': (IFDRational(299, 2), IFDRational(301, 2))}
            image.getexif.return_value = {274: 1}
            geometry = image_size(raster)
        self.assertEqual(geometry, ('raster', (300, 200), (149.5, 150.5), 1))
        self.assertEqual(json.loads(json.dumps(geometry))[2], [149.5, 150.5])

    def test_manifest_written_at_head_is_read_unchanged(self):
        """A record written before the move is decoded, reused without header reads and never rewritten."""
        data = HEAD_MANIFEST.read_bytes()
        records = json.loads(data)
        path = self.root / GEOMETRY
        path.write_bytes(data)
        self.assertEqual(read_geometry(self.root), records)
        self.assertEqual(decode_geometry(records), {
            (None, 'a.svg'): ('svg', '10', '20', '0 0 10 20', None),
            (None, 'b.png'): ('raster', (3, 2), None, None),
            ('vi', 'b.png'): ('raster', (5, 4), None, None),
        })
        # The same files, identified by the signatures recorded at that revision.
        shared = self.root / 'shared/_images'
        (shared / 'b.png').write_bytes(b'png'); (self.own / 'b.png').write_bytes(b'png')
        (shared / 'b.svg').unlink()
        (self.repo / 'manual/images/b.svg').unlink()
        (self.root / '.images.json').write_text(json.dumps({'a.svg': [], 'b.png': []}))
        recorded = {shared / 'a.svg': records['/a.svg'], shared / 'b.png': records['/b.png'],
                    self.own / 'b.png': records['vi/b.png']}
        with patch('resources.image_geometry.signature', side_effect=lambda p: recorded[p]['signature']), \
             patch('resources.image_geometry.image_size', side_effect=AssertionError('unexpected header read')):
            state = image_state(self.repo, self.root, ['en', 'vi'], persist=True)
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(state, decode_geometry(records))
        # Written afresh from the same headers, the record has the same bytes.
        (shared / 'a.svg').write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="20" viewBox="0 0 10 20"/>')
        owners = {shared / 'a.svg': (None, 'a.svg'), shared / 'b.png': (None, 'b.png'),
                  self.own / 'b.png': ('vi', 'b.png')}
        path.unlink()
        with patch('resources.image_geometry.signature', side_effect=lambda p: recorded[p]['signature']), \
             patch('resources.image_geometry.image_size', side_effect=lambda p: state[owners[p]]):
            image_state(self.repo, self.root, ['en', 'vi'], persist=True)
        self.assertEqual(path.read_bytes(), data)

    def test_unreadable_header_is_always_a_change(self):
        """``None`` (header not readable) is never treated as the same geometry."""
        name = self.images / 'a.svg'
        previous: dict[ImageKey, Geometry] = {(None, 'a.svg'): None}
        with patch('resources.image_geometry.image_size', return_value=None):
            changes = image_delta(self.image_roots, self.repo / 'locale', [name], previous)
        self.assertEqual(changes, {(None, 'a.svg'): None})
        (self.root / 'en' / REFS).write_text(json.dumps({'a.svg': ['index']}))
        self.assertEqual(affected_documents(self.root, ['en'], changes, previous), {'en': {'index'}})

    def test_removed_image_affects_no_document(self):
        (self.root / 'en' / REFS).write_text(json.dumps({'a.svg': ['index']}))
        changes: dict[ImageKey, Geometry] = {(None, 'a.svg'): MISSING_IMAGE}
        previous: dict[ImageKey, Geometry] = {(None, 'a.svg'): ('svg',)}
        with contextlib.redirect_stdout(io.StringIO()) as out:
            result = affected_documents(self.root, ['en'], changes, previous)
        self.assertEqual(result, {'en': set()})
        self.assertIn('unresolved image en/a.svg', out.getvalue())


if __name__ == '__main__':
    unittest.main()
