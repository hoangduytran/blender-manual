"""Image geometry of the managed resource tree (``resources.image_geometry``)."""
import ast
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from resources.image_geometry import (
    GEOMETRY, MISSING_IMAGE, REFS, Geometry, GeometryField, ImageKey, affected_documents, decode_geometry,
    image_delta, image_size, image_state, publish_geometry, read_geometry, save_geometry_changes,
    startup_geometry,
)
from resources.images import signature
from resources.prepared_tree import MARKER, ROOT, prepare

# A manifest written by livehtml.watcher.image_state at 01123540e (before the move to resources.image_geometry).
HEAD_MANIFEST = Path(__file__).resolve().parent / 'data' / 'image_geometry_01123540e.json'
REPOSITORY = Path(__file__).resolve().parents[2]
# The one function allowed to write the geometry record (owner 2026-12-19 18:05: exactly one writer).
GEOMETRY_WRITER = ('resources.image_geometry', 'publish_geometry')
# Calls that write a file or manifest.
WRITE_CALLS = frozenset({'save_manifest', 'atomic_json', 'replace_file', 'durable_json', 'write_text', 'write_bytes',
                         'open', 'touch', 'replace', 'rename', 'unlink', 'atomic_copy'})


def _names_geometry(node: ast.AST) -> bool:
    """Return whether *node* mentions the geometry record: ``GEOMETRY`` or its file name."""
    for item in ast.walk(node):
        if isinstance(item, ast.Name) and item.id == 'GEOMETRY':
            return True
        if isinstance(item, ast.Attribute) and item.attr == 'GEOMETRY' and not _is_field(item):
            return True
        if isinstance(item, ast.Constant) and item.value == GEOMETRY:
            return True
    return False


def _is_field(node: ast.Attribute) -> bool:
    """Return whether *node* is ``GeometryField.GEOMETRY`` (a record key, not the record file)."""
    return isinstance(node.value, ast.Name) and node.value.id == 'GeometryField'


def geometry_writes(source: str, module: str) -> list[tuple[str, str | None, int]]:
    """Return ``(module, enclosing function, line)`` of each writing call in *source* that names the record.

    A write through a variable bound earlier (``path = root / GEOMETRY``) is not seen; the record's
    name must appear in the writing call itself.
    """
    found = []

    def visit(node: ast.AST, function: str | None) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.Call):
                callee = child.func.attr if isinstance(child.func, ast.Attribute) else getattr(child.func, 'id', None)
                if callee in WRITE_CALLS and _names_geometry(child):
                    found.append((module, function, child.lineno))
            is_function = isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
            visit(child, child.name if is_function else function)
    visit(ast.parse(source), None)
    return found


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

    def test_an_unchanged_record_is_not_rewritten(self):
        """Auditor R12-2: the writer's JSON normalisation lets an unchanged record compare equal."""
        Image.new('RGB', (3, 2)).save(self.own / 'x.png', dpi=(300, 300))  # a raster record holds tuples
        images = image_state(self.repo, self.root, ['en', 'vi'], persist=True)
        record = self.root / GEOMETRY
        stamp = (record.stat().st_ino, record.stat().st_mtime_ns)
        # A directory event re-records the unchanged override from its decoded (tuple) geometry.
        save_geometry_changes(self.root, self.image_roots, self.repo / 'locale', [self.own], images)
        publish_geometry(self.root, *startup_geometry(self.repo, self.root, ['en', 'vi'])[2])
        self.assertEqual((record.stat().st_ino, record.stat().st_mtime_ns), stamp)

    def saved(self):
        """The persisted geometry record."""
        return json.loads((self.root / GEOMETRY).read_text())

    def test_startup_after_an_offline_image_edit_renders_the_referencing_documents(self):
        """Review F1 M14: an image changed while nothing ran is found at the next startup."""
        image_state(self.repo, self.root, ['en', 'vi'], persist=True)
        for code in ('en', 'vi'):
            (self.root / code / REFS).write_text(json.dumps({'a.svg': ['index'], 'b.svg': ['other']}))
        (self.root / 'shared/_images/a.svg').write_text(svg(30, 40))
        current, documents, _ = startup_geometry(self.repo, self.root, ['en', 'vi'])
        self.assertEqual(documents, {'en': {'index'}, 'vi': {'index'}})
        geometry = current[(None, 'a.svg')]
        assert geometry is not None
        self.assertEqual(geometry[1:3], ('30', '40'))

    def test_a_published_refresh_compares_the_published_bytes(self):
        """Review F1 M13: with *published_images*, the shared copy is measured, not the source."""
        previous = image_state(self.repo, self.root, ['en', 'vi'], persist=True)
        published = self.root / 'shared/_images'
        (published / 'a.svg').write_text(svg(30, 40))
        event = [self.images / 'a.svg']
        locale = self.repo / 'locale'
        self.assertEqual(image_delta(self.image_roots, locale, event, previous), {})
        changes = image_delta(self.image_roots, locale, event, previous, published_images=published)
        self.assertEqual(list(changes), [(None, 'a.svg')])

    def test_records_of_languages_outside_the_build_are_kept(self):
        """Review F1 M2: a build of en and vi keeps the French override records."""
        french = self.repo / 'locale/fr/images'; french.mkdir(parents=True)
        (french / 'a.svg').write_text(svg(5, 5))
        image_state(self.repo, self.root, ['en', 'vi', 'fr'], persist=True)
        french_record = self.saved()['fr/a.svg']
        image_state(self.repo, self.root, ['en', 'vi'], persist=True)
        self.assertEqual(self.saved()['fr/a.svg'], french_record)

    def test_a_removed_override_loses_its_record(self):
        """Review F1 M4: the record of an image event whose file is gone is removed."""
        override = self.own / 'x.svg'; override.write_text(svg(5, 5))
        images = image_state(self.repo, self.root, ['en', 'vi'], persist=True)
        self.assertIn('vi/x.svg', self.saved())
        override.unlink()
        save_geometry_changes(self.root, self.image_roots, self.repo / 'locale', [override], images)
        self.assertNotIn('vi/x.svg', self.saved())

    def test_a_directory_event_records_every_image_of_its_owner_again(self):
        """Review F1 M6: a directory event re-records each known image of that owner."""
        override = self.own / 'x.svg'; override.write_text(svg(5, 5))
        images = image_state(self.repo, self.root, ['en', 'vi'], persist=True)
        override.write_text(svg(6, 6))
        save_geometry_changes(self.root, self.image_roots, self.repo / 'locale', [self.own], images)
        self.assertEqual(self.saved()['vi/x.svg'][GeometryField.SIGNATURE], signature(override))

    def test_a_renamed_parent_directory_removes_its_overrides(self):
        """Review F1 M5: an event on a suffix-less ancestor of an image root expands that root."""
        override = self.own / 'x.svg'; override.write_text(svg(5, 5))
        previous = image_state(self.repo, self.root, ['en', 'vi'], persist=True)
        language = self.repo / 'locale/vi'
        language.rename(self.repo / 'locale/vi-old')
        changes = image_delta(self.image_roots, self.repo / 'locale', [language], previous)
        self.assertEqual(changes, {('vi', 'x.svg'): MISSING_IMAGE})


class SingleWriterTests(unittest.TestCase):
    """The geometry record has exactly one writer (owner 2026-12-19 18:05; review F3, auditor R12-1)."""

    def test_only_publish_geometry_writes_the_record(self):
        writes = []
        for tree in ('tools', 'build_files'):
            for path in sorted((REPOSITORY / tree).rglob('*.py')):
                relative = path.relative_to(REPOSITORY / tree).with_suffix('')
                writes += geometry_writes(path.read_text(encoding='utf-8'), '.'.join(relative.parts))
        self.assertEqual([(module, function) for module, function, _ in writes], [GEOMETRY_WRITER])

    def test_a_planted_writer_is_found(self):
        """Negative control: the scan sees direct writes of the record outside its owner."""
        planted = (
            'def commit(root, old, new):\n'
            '    save_manifest(root / GEOMETRY, old, new)\n'
            '    (root / images.GEOMETRY).write_text("{}")\n'
            '    atomic_json(root / ".stage6-image-geometry.json", new)\n'
            '    load_manifest(root / GEOMETRY)\n'
            '    record[GeometryField.GEOMETRY] = None\n'
        )
        self.assertEqual(geometry_writes(planted, 'livehtml.watcher'),
                         [('livehtml.watcher', 'commit', 2), ('livehtml.watcher', 'commit', 3),
                          ('livehtml.watcher', 'commit', 4)])


if __name__ == '__main__':
    unittest.main()
