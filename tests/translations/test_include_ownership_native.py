"""Adding or removing an ``.. include::`` moves PO ownership of included text."""

import contextlib
import io
import unittest

from sphinx.application import Sphinx
from sphinx.util.docutils import docutils_namespace, patch_docutils

import test_gettext_identity_native as base
from translations import fragment_owners
from translations import smart_mo_compile as compiler


INCLUDED = 'Included fragment sentence.'


class IncludeOwnershipTests(unittest.TestCase):
    setUp_base = base.NativeIdentityTests.setUp
    make_catalog = base.NativeIdentityTests.make_catalog
    write = base.NativeIdentityTests.write
    compile = base.NativeIdentityTests.compile
    mo = base.NativeIdentityTests.mo
    translations = base.NativeIdentityTests.translations

    def setUp(self):
        self.setUp_base()
        (self.src / 'conf.py').write_text("html_theme = 'basic'\nroot_doc = 'x'\n", encoding='utf-8')
        (self.src / 'shared.txt').write_text(INCLUDED + '\n', encoding='utf-8')
        self.english = self.config.for_language('en')
        self.catalog.add(INCLUDED, 'Bản dịch đầu tiên.', locations=[('manual/shared.txt', 1)])
        self.write()

    def owners_of(self, include):
        """Point the include at the given owners, rebuild English and publish owners."""
        for doc in ('x', 'y', 'z'):
            path = self.src / (doc + '.rst')
            lines = [line for line in path.read_text(encoding='utf-8').splitlines() if 'include::' not in line]
            if doc in include:
                lines += ['', '.. include:: shared.txt']
            path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        self.source_before = {p.name: base.fingerprint(p) for p in self.src.glob('*.rst')}
        with patch_docutils(self.src), docutils_namespace():
            app = Sphinx(self.src, self.src, self.english.output_dir, self.english.doctree_dir, 'html',
                         status=io.StringIO(), warning=io.StringIO(), parallel=1)
            app.build()
            fragment_owners.publish(app)
        # Each compile resolves owners again from the published record.
        self.cfg = compiler.ShardRunConfig.from_build_config(self.config, 'vi')
        return fragment_owners.read(self.english.doctree_dir)

    def translate(self, value):
        self.catalog.get(INCLUDED).string = value
        self.write()
        with contextlib.redirect_stdout(io.StringIO()):
            self.compile()

    def shard_value(self, doc):
        return self.translations(doc).gettext(INCLUDED)

    def test_adding_and_removing_an_include_retargets_po_changes(self):
        self.assertEqual(self.owners_of({'x'}), {'shared.txt': ['x']})
        self.assertEqual(fragment_owners.discover(self.src), {'shared.txt': ['x']})
        self.translate('Bản dịch thứ nhất.')
        self.assertEqual(self.shard_value('x'), 'Bản dịch thứ nhất.')
        self.assertEqual(self.shard_value('y'), INCLUDED)

        # y gains the include: a later PO change reaches both owners.
        self.assertEqual(self.owners_of({'x', 'y'}), {'shared.txt': ['x', 'y']})
        self.assertEqual(self.cfg.included_sources, {'shared.txt': ['x', 'y']})
        self.translate('Bản dịch thứ hai.')
        self.assertEqual({doc: self.shard_value(doc) for doc in 'xyz'},
                         {'x': 'Bản dịch thứ hai.', 'y': 'Bản dịch thứ hai.', 'z': INCLUDED})

        # x drops the include while the fragment still exists: x is no longer an owner.
        self.assertEqual(self.owners_of({'y'}), {'shared.txt': ['y']})
        self.assertEqual(fragment_owners.discover(self.src), {'shared.txt': ['y']})
        self.translate('Bản dịch thứ ba.')
        self.assertEqual({doc: self.shard_value(doc) for doc in 'xyz'},
                         {'x': INCLUDED, 'y': 'Bản dịch thứ ba.', 'z': INCLUDED})

        # Removing the last include retires the record; no shard carries the text.
        self.assertEqual(self.owners_of(set()), {})
        self.translate('Bản dịch thứ tư.')
        self.assertEqual({doc: self.shard_value(doc) for doc in 'xyz'}, dict.fromkeys('xyz', INCLUDED))

    def test_missing_fragment_keeps_previous_owners_until_restored(self):
        self.owners_of({'x', 'z'})
        (self.src / 'shared.txt').unlink()
        # The include still names the missing file; Docutils forgets the dependency.
        self.assertEqual(self.owners_of({'x', 'z'}), {'shared.txt': ['x', 'z']})
        # While the source is missing, ownership is conservative: x keeps its
        # previous claim even after dropping the directive (over-approximation).
        self.assertEqual(self.owners_of({'z'}), {'shared.txt': ['x', 'z']})
        # Restoring the source lets the native dependencies narrow it again.
        (self.src / 'shared.txt').write_text(INCLUDED + '\n', encoding='utf-8')
        self.assertEqual(self.owners_of({'z'}), {'shared.txt': ['z']})


def test_discover_through_a_linked_source_directory(tmp_path):
    """D1 fix: an unresolved *srcdir* behind a link still finds its include owners."""
    real = tmp_path / 'real'
    (real / 'common').mkdir(parents=True)
    (real / 'page.rst').write_text('Page\n====\n\n.. include:: /common/note.txt\n', encoding='utf-8')
    (real / 'common' / 'note.txt').write_text('Note.\n', encoding='utf-8')
    linked = tmp_path / 'linked'
    linked.symlink_to(real)
    assert fragment_owners.discover(linked) == {'common/note.txt': ['page']}
    assert fragment_owners.discover(real) == fragment_owners.discover(linked)
