"""Warm startup proof rejects changed inputs and cache artifacts."""
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from common.build_config import MultiLanguageBuildConfig
from common.constants import ENVIRONMENT_PICKLE, TRANSLATION_CACHE_DIRNAME
import incremental_build.warm_start as warm


class WarmStartTests(unittest.TestCase):
    def test_source_and_output_metadata_guard_the_noop(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo = Path(temporary).resolve()
            source = repo / "manual"
            source.mkdir()
            rst = source / "index.rst"
            rst.write_text("old content")
            dependency = repo / "outside.rst"
            dependency.write_text("included content")
            config = MultiLanguageBuildConfig.from_inputs(repo, languages=["en"], no_intersphinx=True)
            record = config.for_language("en")
            record.output_dir.mkdir(parents=True)
            record.doctree_dir.mkdir(parents=True)
            html = record.output_dir / "index.html"
            html.write_text("rendered")
            (record.output_dir / warm.DEPENDENCIES).write_text(f'["{dependency}"]')
            (record.doctree_dir / "environment.pickle").touch()

            def source_snapshot():
                return warm.inputs(config, ["en"], [])

            original = source_snapshot()
            self.assertIsNotNone(original)
            warm.store(config, ["en"], original)
            self.assertTrue(warm.matches(config, ["en"], source_snapshot()))
            stamp = rst.stat()
            rst.write_text("new content")
            os.utime(rst, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            self.assertFalse(warm.matches(config, ["en"], source_snapshot()))

            warm.store(config, ["en"], source_snapshot())
            dependency.write_text("updated include")
            self.assertFalse(warm.matches(config, ["en"], source_snapshot()))

            warm.store(config, ["en"], source_snapshot())
            html.unlink()
            self.assertFalse(warm.matches(config, ["en"], source_snapshot()))

    def test_a_source_file_link_records_its_targets_signature(self):
        """D1: a link's own row also has FILE_SIGNATURE_FIELDS fields; the target's stamp must win."""
        with tempfile.TemporaryDirectory() as temporary:
            repo = Path(temporary).resolve()
            source = repo / "manual"
            source.mkdir()
            (source / "index.rst").write_text("index")
            target = repo / "shared.rst"
            target.write_text("shared")
            (source / "linked.rst").symlink_to(target)
            config = MultiLanguageBuildConfig.from_inputs(repo, languages=["en"], no_intersphinx=True)
            links, signatures = set(), {}
            self.assertIsNotNone(warm.inputs(config, ["en"], [], source_links=links, source_signatures=signatures))
            self.assertEqual(links, {source / "linked.rst"})
            self.assertEqual(signatures["linked.rst"], warm._stat(source / "linked.rst"))
            self.assertEqual(signatures["linked.rst"], warm._stat(target))


def _built(repo):
    """A completed English managed build in *repo* that the warm-start receipt can cover."""
    (repo / "manual").mkdir()
    (repo / "manual" / "index.rst").write_text("index")
    config = MultiLanguageBuildConfig.from_inputs(repo, languages=["en"], no_intersphinx=True)
    record = config.for_language("en")
    record.output_dir.mkdir(parents=True)
    record.doctree_dir.mkdir(parents=True)
    (record.output_dir / "index.html").write_text("rendered")
    (record.output_dir / warm.DEPENDENCIES).write_text("[]")
    (record.doctree_dir / ENVIRONMENT_PICKLE).touch()
    (config.build_root / TRANSLATION_CACHE_DIRNAME).mkdir()
    return config


def _record_completed_pin(config):
    """Write a compile receipt, as ``environment_authority.record_completed`` does at startup."""
    receipt = config.build_root / TRANSLATION_CACHE_DIRNAME / "vi.compile-receipt.json"
    receipt.write_text('{"environment_git_completed": {"revision": "new"}}')


class PreservedReceiptTests(unittest.TestCase):
    """``warm.preserved``: a startup bootstrap's receipt writes keep a matching warm receipt valid (CP8 F2)."""

    def test_a_matching_receipt_still_matches_after_the_block(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = _built(Path(temporary).resolve())
            source = warm.inputs(config, ["en"], [])
            warm.store(config, ["en"], source)
            with warm.preserved(config, ["en"], source, []):
                _record_completed_pin(config)
            self.assertTrue(warm.matches(config, ["en"], source))

    def test_outputs_the_receipt_did_not_certify_are_not_certified(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = _built(Path(temporary).resolve())
            source = warm.inputs(config, ["en"], [])
            warm.store(config, ["en"], source)
            # Changed after the receipt, before the block (a settling render, for example).
            (config.for_language("en").output_dir / "index.html").write_text("rendered again")
            with warm.preserved(config, ["en"], source, []):
                _record_completed_pin(config)
            self.assertFalse(warm.matches(config, ["en"], source))

    def test_inputs_changed_during_the_block_are_not_certified(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = _built(Path(temporary).resolve())
            source = warm.inputs(config, ["en"], [])
            warm.store(config, ["en"], source)
            with warm.preserved(config, ["en"], source, []):
                _record_completed_pin(config)
                (config.source_dir / "index.rst").write_text("saved during the bootstrap")
            self.assertFalse(warm.matches(config, ["en"], warm.inputs(config, ["en"], [])))
            self.assertFalse(warm.matches(config, ["en"], source))

    def test_a_failed_block_stores_nothing(self):
        with tempfile.TemporaryDirectory() as temporary:
            config = _built(Path(temporary).resolve())
            source = warm.inputs(config, ["en"], [])
            warm.store(config, ["en"], source)
            with self.assertRaises(RuntimeError):
                with warm.preserved(config, ["en"], source, []):
                    _record_completed_pin(config)
                    raise RuntimeError("bootstrap failed")
            self.assertFalse(warm.matches(config, ["en"], source))
