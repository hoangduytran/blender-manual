"""Touching-mode recovery without a usable compiler cache (CP8 C5 L4).

In touching mode (``no_touch_rst`` off) the compiler touches the RST of every document whose translation
changed, besides rewriting its shard, because Sphinx can miss a shard's newer mtime (the module's touch
rationale). Normally the cached per-document hashes say which documents changed. When the cache cannot
(here: a semantic identity migration, a deleted cache or a corrupt cache, each with a previous compilation
recorded and the Sphinx environment kept), the touch must still reach every changed document, and only those. The touch tests pass with the former catalogue-copy diff and with its
replacement (the shards whose bytes this compile changes); the removed-document test pins the replacement's
report, which matches the cached-hash path's.
"""
import contextlib
import io
import os
import pickle
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path

from babel.messages.catalog import Catalog
from sphinx_intl.catalog import dump_po

from common.build_config import MultiLanguageBuildConfig
from translations import smart_mo_compile as compiler

_PAST_NS = 1_000_000_000 * 1_000_000_000   # 2001: older than anything a compile writes
_LEGACY_VERSION = 3


class TouchRecoveryTests(unittest.TestCase):
    """The cache is made unusable by a semantic identity migration; the subclasses delete or corrupt it."""

    CAUSE = 'migrate'
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='c5l4-touch-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.src = self.root / 'manual'
        self.src.mkdir()
        for name in ('x', 'y', 'z'):
            (self.src / f'{name}.rst').write_text(f'{name.upper()}\n=\n\nText {name}.\n', encoding='utf-8')
        self.po = self.root / 'locale/vi/LC_MESSAGES/blender_manual.po'
        self.po.parent.mkdir(parents=True)
        self.catalog = Catalog(locale='vi')
        self.catalog.fuzzy = False
        for name in ('x', 'y', 'z'):
            self.catalog.add(f'Text {name}.', f'Văn bản {name}.', locations=[(f'manual/{name}.rst', 4)])
        self.write()
        config = MultiLanguageBuildConfig.from_inputs(self.root, languages=['vi'], build_root='build',
                                                      no_intersphinx=True)
        config = replace(config, translation=replace(config.translation, no_touch_rst=False))
        self.cfg = compiler.ShardRunConfig.from_build_config(config, 'vi')
        self.assertFalse(self.cfg.no_touch_rst)

    def write(self):
        staged = self.po.with_suffix('.temporary')
        dump_po(str(staged), self.catalog, width=4096)
        staged.replace(self.po)
        now = time.time_ns()
        os.utime(self.po, ns=(now, now))

    def compile(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(compiler._main_shard(self.cfg), 0)
        return out.getvalue()

    def age_sources(self):
        for rst in self.src.glob('*.rst'):
            os.utime(rst, ns=(_PAST_NS, _PAST_NS))

    def touched(self):
        return sorted(rst.stem for rst in self.src.glob('*.rst') if rst.stat().st_mtime_ns != _PAST_NS)

    def migrate_cache(self):
        """Make the cache unusable (no tier and no per-document hash is trusted) while the receipt still records
        the previous compilation, so the Sphinx environment is kept (no purge): by an earlier identity version,
        by deleting the cache, or by corrupting it (review of L4, S3)."""
        self.assertTrue(compiler._receipt.receipt_path(self.cfg).is_file())   # a previous compilation
        if self.CAUSE == 'migrate':
            with open(self.cfg.cache_path, 'rb') as stream:
                cache = pickle.load(stream)
            cache[compiler.CacheKey.VERSION] = _LEGACY_VERSION
            with open(self.cfg.cache_path, 'wb') as stream:
                pickle.dump(cache, stream)
        elif self.CAUSE == 'delete':
            self.cfg.cache_path.unlink()
        else:
            self.cfg.cache_path.write_bytes(b'not a pickle')

    def environment_sentinel(self):
        self.cfg.doctree_dir.mkdir(parents=True, exist_ok=True)
        sentinel = self.cfg.doctree_dir / 'environment.pickle'
        sentinel.write_bytes(b'kept environment')
        return sentinel

    def test_a_document_that_lost_every_translation_is_touched_without_a_cache(self):
        self.compile()
        self.assertTrue(all((self.cfg.shard_lc_dir / f'{n}.mo').is_file() for n in 'xyz'))
        self.migrate_cache()
        sentinel = self.environment_sentinel()
        self.catalog.get('Text y.').string = ''   # y loses its only translation
        self.write()
        self.age_sources()
        log = self.compile()
        if self.CAUSE == 'migrate':
            self.assertIn('identity migration', log)
        # Every source keeps a shard: y's is rewritten empty.
        self.assertEqual(compiler._existing_shard_slugs(self.cfg.shard_lc_dir), {'x', 'y', 'z'})
        # y is touched; x and z are unchanged and untouched.
        self.assertEqual(self.touched(), ['y'])
        # The environment is kept (a previous compilation is recorded): the touch is the signal.
        self.assertEqual(sentinel.read_bytes(), b'kept environment')

    def test_an_unchanged_catalogue_touches_nothing_without_a_cache(self):
        """Negative control: with nothing changed, a migration touches no source."""
        self.compile()
        self.migrate_cache()
        self.age_sources()
        self.compile()
        self.assertEqual(self.touched(), [])

    def test_a_changed_translation_touches_only_its_document_without_a_cache(self):
        self.compile()
        before = {n: (self.cfg.shard_lc_dir / f'{n}.mo').read_bytes() for n in 'xyz'}
        self.migrate_cache()
        self.catalog.get('Text z.').string = 'Văn bản z mới.'
        self.write()
        self.age_sources()
        self.compile()
        after = {n: (self.cfg.shard_lc_dir / f'{n}.mo').read_bytes() for n in 'xyz'}
        self.assertEqual({n for n in 'xyz' if before[n] != after[n]}, {'z'})
        self.assertEqual(self.touched(), ['z'])

    def test_a_moved_translation_touches_both_documents_without_a_cache(self):
        """A message moved from x to y: the documents it left and the one it reached."""
        self.compile()
        self.migrate_cache()
        self.catalog.get('Text x.').locations = [('manual/y.rst', 5)]
        self.write()
        self.age_sources()
        self.compile()
        self.assertEqual(self.touched(), ['x', 'y'])

    def test_a_removed_document_is_reported_like_the_hash_comparison_does(self):
        """A removed document's shard is deleted and counted, as the cached-hash path counts it."""
        self.compile()
        self.migrate_cache()
        (self.src / 'z.rst').unlink()
        self.age_sources()
        log = self.compile()
        self.assertFalse((self.cfg.shard_lc_dir / 'z.mo').exists())
        self.assertEqual(self.touched(), [])
        self.assertIn('touched 0 RST file(s) for 1 changed doc shard(s) (1 had no resolvable RST)', log)

    @unittest.skipIf(hasattr(os, 'geteuid') and os.geteuid() == 0, 'mode 0 does not deny reads to root')
    def test_an_unreadable_shard_on_disk_counts_as_changed(self):
        """Review of L4, S1: like _write_shard_if_changed, an unreadable shard is rewritten and its document touched;
        the compile does not fail. Negative control: test_a_changed_translation_touches_only_its_document_..."""
        self.compile()
        self.migrate_cache()
        shard = self.cfg.shard_lc_dir / 'x.mo'
        os.chmod(shard, 0)
        self.addCleanup(lambda: shard.exists() and os.chmod(shard, 0o644))
        self.catalog.get('Text z.').string = 'Văn bản z mới.'
        self.write()
        self.age_sources()
        self.compile()
        self.assertEqual(self.touched(), ['x', 'z'])
        os.chmod(shard, 0o644)
        self.assertEqual(shard.read_bytes(), compiler._serialize_catalog_to_bytes(
            compiler._catalog_to_shards(self.catalog, self.cfg, compiler._build_msgid_to_docs(self.catalog, self.cfg),
                                        compiler._index_messages_by_id(self.catalog))[0]['x']))

    def test_a_first_run_touches_nothing(self):
        """With no earlier compile there is no baseline: nothing is touched (as before)."""
        self.age_sources()
        self.compile()
        self.assertEqual(self.touched(), [])



class DeletedCacheTouchRecoveryTests(TouchRecoveryTests):
    CAUSE = 'delete'


class CorruptCacheTouchRecoveryTests(TouchRecoveryTests):
    CAUSE = 'corrupt'


if __name__ == '__main__':
    unittest.main()
