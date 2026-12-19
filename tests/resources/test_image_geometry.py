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
GEOMETRY_OWNER = 'resources.image_geometry'
TOP_LEVEL = '<module>'
# Every site that refers to the geometry record (owner 2026-12-19 18:05: exactly one writer; review V1).
# publish_geometry is the writer; every other site only reads the record or names it for reading.
GEOMETRY_SITES = frozenset({
    (GEOMETRY_OWNER, TOP_LEVEL),                     # the definition of GEOMETRY
    (GEOMETRY_OWNER, 'read_geometry'),               # load_manifest
    (GEOMETRY_OWNER, 'publish_geometry'),            # the only writer: save_manifest
    ('incremental_build.warm_start', TOP_LEVEL),     # ROOT_RECORDS, the records outputs() stamps
    ('incremental_build.warm_start', 'outputs'),     # stats each existing ROOT_RECORDS file
    ('livehtml.sphinx_documents', 'dimensions'),     # load_manifest
    ('livehtml.watcher', 'run_live'),                # is_file()
})


class _Module:
    """One parsed module and the local names under which it can reach the record."""

    def __init__(self, name: str, source: str):
        self.name, self.tree = name, ast.parse(source)
        self.exports = {'GEOMETRY'} if name == GEOMETRY_OWNER else set()
        self.names: set[str] = set(self.exports)
        self.modules: dict[str, str] = {}  # local name -> imported dotted module

    def bind_imports(self, exports: dict[str, set[str]]) -> None:
        """Resolve ``import`` and ``from ... import ... [as ...]`` of a module or of a tracked name."""
        for node in ast.walk(self.tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                for alias in node.names:
                    local = alias.asname or alias.name
                    if alias.name in exports.get(node.module, ()) or (alias.name == '*' and node.module in exports):
                        self.names |= exports[node.module] if alias.name == '*' else {local}
                    if f'{node.module}.{alias.name}' in exports:
                        self.modules[local] = f'{node.module}.{alias.name}'
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    self.modules[alias.asname or alias.name] = alias.name

    def mentions(self, node: ast.AST, exports: dict[str, set[str]]) -> bool:
        """Return whether expression *node* reads the record's name, file name, or a name derived from them."""
        for item in ast.walk(node):
            if isinstance(item, ast.Name) and isinstance(item.ctx, ast.Load) and item.id in self.names:
                return True
            if isinstance(item, ast.Attribute) and isinstance(item.ctx, ast.Load):
                module = self.modules.get(ast.unparse(item.value))
                if module is not None and item.attr in exports.get(module, ()):
                    return True
            if isinstance(item, ast.Constant) and isinstance(item.value, str) and GEOMETRY_STEM in item.value:
                return True
        return False

    def derive(self, exports: dict[str, set[str]]) -> bool:
        """Track module-level names assigned from the record's name; return whether any was added."""
        before = len(self.names)
        for node in self.tree.body:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(
                node, (ast.AnnAssign, ast.AugAssign)) else []
            value = getattr(node, 'value', None)
            if value is not None and self.mentions(value, exports):
                self.names |= {target.id for target in targets if isinstance(target, ast.Name)}
        self.exports = set(self.names)
        return len(self.names) > before

    def sites(self, exports: dict[str, set[str]]) -> set[tuple[str, str]]:
        """Return ``(module, innermost function or TOP_LEVEL)`` of every reference to the record."""
        found = set()

        def visit(node: ast.AST, function: str) -> None:
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    visit(child, child.name)  # defaults and decorators count as the function's own
                elif isinstance(child, (ast.Import, ast.ImportFrom)):
                    continue
                elif isinstance(child, ast.expr) and self.mentions(child, exports):
                    found.add((self.name, function))
                else:
                    visit(child, function)
        visit(self.tree, TOP_LEVEL)
        return found


GEOMETRY_STEM = GEOMETRY.removesuffix('.json')


def geometry_sites(sources: dict[str, str]) -> set[tuple[str, str]]:
    """Return every ``(module, function)`` of *sources* ``{module: source}`` that refers to the record.

    A reference is a load of ``GEOMETRY`` under any imported or aliased name (``from ... import
    GEOMETRY as X``, ``import resources.image_geometry as ig; ig.GEOMETRY``), a string holding the
    record's file name, or a load of a module-level name assigned from either, in its own module or
    imported from it (``ROOT_RECORDS = (..., GEOMETRY)``; a loop over it). Each is reported where
    it appears, so a path bound to a local variable, a write through ``shutil``/``os`` or a helper
    receiving the name as an argument is reported at the site that names the record.

    Not seen: a file name built by concatenating pieces that do not hold the stem, names reached
    through ``getattr``/``importlib``/``globals()``, attributes or locals of a class or function
    that carry the name out of the reported site, and code outside ``tools/`` and ``build_files/``.
    """
    modules = {name: _Module(name, source) for name, source in sources.items()}
    exports = {name: module.exports for name, module in modules.items()}
    changed = True
    while changed:
        changed = False
        for module in modules.values():
            module.bind_imports(exports)
            changed |= module.derive(exports)
            exports[module.name] = module.exports
    return set().union(*(module.sites(exports) for module in modules.values()))


def repository_sources() -> dict[str, str]:
    """Return ``{dotted module: source}`` of every Python file below ``tools/`` and ``build_files/``."""
    sources = {}
    for tree in ('tools', 'build_files'):
        for path in sorted((REPOSITORY / tree).rglob('*.py')):
            relative = path.relative_to(REPOSITORY / tree).with_suffix('')
            sources['.'.join(relative.parts)] = path.read_text(encoding='utf-8')
    return sources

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
    """The geometry record has exactly one writer (owner 2026-12-19 18:05; review F3, auditor R12-1, review V1).

    Inverted guard: every reference to the record is listed in :data:`GEOMETRY_SITES`, each a
    read except :func:`publish_geometry`; a new reference anywhere fails until it is reviewed.
    """

    def test_every_reference_to_the_record_is_a_reviewed_site(self):
        self.assertEqual(geometry_sites(repository_sources()), GEOMETRY_SITES)

    def test_planted_references_are_found(self):
        """Negative controls: direct, aliased, variable-bound, looped, module-alias, string and imported-derived."""
        owner = repository_sources()[GEOMETRY_OWNER]
        planted = (
            'import os, shutil\n'
            'import resources.image_geometry as ig\n'
            'from resources import image_geometry\n'
            'from resources.image_geometry import GEOMETRY, GEOMETRY as RECORD\n'
            'RECORDS = ("other.json", GEOMETRY)\n'
            'def direct(root, old, new):\n'
            '    save_manifest(root / GEOMETRY, old, new)\n'
            'def aliased(root, source):\n'
            '    shutil.copyfile(source, root / RECORD)\n'
            'def bound(root):\n'
            '    path = root / ig.GEOMETRY\n'
            '    os.remove(path)\n'
            'def looped(root):\n'
            '    for name in RECORDS:\n'
            '        (root / name).unlink()\n'
            'def module_attribute(root):\n'
            '    return root / image_geometry.GEOMETRY\n'
            'def literal(root):\n'
            '    return root / ".stage6-image-geometry.json"\n'
            'def helper(root, name=GEOMETRY):\n'
            '    return root / name\n'
            'def decoys(record, kind):\n'
            '    open(record["geometry"]); return record[GeometryField.GEOMETRY], kind == "GEOMETRY"\n'
        )
        importer = 'from livehtml.planted import RECORDS as NAMES\ndef elsewhere(root):\n    return [root / n for n in NAMES]\n'
        found = geometry_sites({GEOMETRY_OWNER: owner, 'livehtml.planted': planted, 'search.importer': importer})
        self.assertEqual(found - {site for site in GEOMETRY_SITES if site[0] == GEOMETRY_OWNER}, {
            ('livehtml.planted', TOP_LEVEL), ('livehtml.planted', 'direct'), ('livehtml.planted', 'aliased'),
            ('livehtml.planted', 'bound'), ('livehtml.planted', 'looped'), ('livehtml.planted', 'module_attribute'),
            ('livehtml.planted', 'literal'), ('livehtml.planted', 'helper'), ('search.importer', 'elsewhere'),
        })

if __name__ == '__main__':
    unittest.main()
