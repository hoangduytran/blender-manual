"""Warm startup proof rejects changed inputs and cache artifacts."""
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from common.build_config import MultiLanguageBuildConfig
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
