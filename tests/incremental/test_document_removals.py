"""Sphinx-owned removal, retry and output path safety."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from common.build_commands import ENV_SOURCE_EVENTS
from common.durability import unlink_artifact
from incremental_build.document_removals import ADDITIONS_JOURNAL, JOURNAL
from resources.prepared_tree import MARKER


class DocumentRemovalTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name).resolve()
        self.source = self.repo / "manual"
        self.source.mkdir()
        self.root = self.repo / "arbitrary-build"
        self.root.mkdir()
        (self.root / MARKER).touch()
        self.out = self.root / "en"
        self.trees = self.root / ".doctrees/en"
        self.child = self.source / "chapter.rst"
        self.parent = self.source / "index.rst"
        self.parent.write_text("Parent\n======\n\n.. toctree::\n\n   chapter\n")
        self.child.write_text("Chapter\n=======\n\nSome unique content.\n")
        (self.source / "conf.py").write_text(
            "language = 'en'\n"
            "def setup(app):\n"
            "    from incremental_build.document_removals import collect, finish\n"
            "    app.add_config_value('shared_assets_enabled', False, '')\n"
            "    app.connect('env-get-outdated', collect)\n"
            "    app.connect('build-finished', finish)\n"
        )

    def build(self, *, succeed=True, extra_env=None):
        tools = str(Path(__file__).resolve().parents[2] / "tools")
        result = subprocess.run(
            [sys.executable, "-m", "sphinx", "-b", "html", "-d", str(self.trees),
             str(self.source), str(self.out)],
            capture_output=True, text=True, env={**os.environ, "PYTHONPATH": tools, **(extra_env or {})},
        )
        self.assertEqual(result.returncode == 0, succeed, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_dangling_reference_and_interrupted_retirement(self):
        self.build()
        html = self.out / "chapter.html"
        doctree = self.trees / "chapter.doctree"
        self.assertTrue(html.is_file() and doctree.is_file())
        external = self.repo / "external"
        external.write_bytes(b"keep me")
        html.unlink()
        html.symlink_to(external)
        self.child.unlink()
        first = self.build(succeed=False)
        self.assertIn("toc.not_readable", first)
        self.assertIn("Unsafe generated document artifact", first)
        self.assertTrue((self.trees / JOURNAL).is_file())
        self.assertEqual(external.read_bytes(), b"keep me")
        html.unlink()
        html.write_bytes(b"obsolete")
        self.build()
        self.assertFalse(html.exists() or doctree.exists())
        self.assertNotIn("chapter.html", (self.out / "index.html").read_text())
        index = (self.out / "searchindex.js").read_text()
        self.assertNotIn("chapter", json.loads(index.removeprefix("Search.setIndex(").removesuffix(")"))["docnames"])
        self.child.write_text("Chapter\n=======\n\nRestored with the same reference.\n")
        self.build()
        self.assertTrue(html.is_file() and doctree.is_file())
        self.assertIn("chapter.html", (self.out / "index.html").read_text())

    def test_addition_survives_exit_after_doctree_before_html(self):
        config = self.source / "conf.py"
        config.write_text(config.read_text() + """
original_setup = setup
def setup(app):
    import os
    original_setup(app)
    def inject(app):
        handle = app.builder.handle_page
        def write(page, *args, **kwargs):
            if page == "new":
                if os.environ.get("TEST_ADDITION_FAULT") == "exit":
                    os._exit(87)
                if os.environ.get("TEST_ADDITION_FAULT") == "missing":
                    return
            return handle(page, *args, **kwargs)
        app.builder.handle_page = write
    app.connect("builder-inited", inject)
""")
        self.build()
        (self.source / "new.rst").write_text("New chapter\n===========\n\nNew lifecycle text.\n")
        journal = self.trees / ADDITIONS_JOURNAL
        self.build(succeed=False, extra_env={
            ENV_SOURCE_EVENTS: '["new.rst"]', "TEST_ADDITION_FAULT": "exit",
        })
        self.assertEqual(json.loads(journal.read_text()), ["new"])
        self.assertTrue((self.trees / "environment.pickle").is_file())
        self.assertTrue((self.trees / "new.doctree").is_file())
        self.assertFalse((self.out / "new.html").exists())

        log = self.build(succeed=False, extra_env={"TEST_ADDITION_FAULT": "missing"})
        self.assertIn("Native Sphinx left lifecycle HTML unwritten", log)
        self.assertEqual(json.loads(journal.read_text()), ["new"])
        self.build()
        self.assertIn("New lifecycle text.", (self.out / "new.html").read_text())
        self.assertEqual(json.loads(journal.read_text()), [])

    def test_symlink_ancestor_and_traversal_are_refused(self):
        self.out.mkdir()
        target = self.repo / "external"
        target.mkdir()
        (target / "file.html").write_text("keep me")
        (self.out / "linked").symlink_to(target, target_is_directory=True)
        with self.assertRaises(OSError):
            unlink_artifact(self.out, "linked/file.html")
        with self.assertRaises(ValueError):
            unlink_artifact(self.out, "../external/file.html")
        self.assertEqual((target / "file.html").read_text(), "keep me")

    def test_a_removal_syncs_the_directory_it_unlinks_from(self):
        """C5e-1: the no-follow unlink, now in common.durability, syncs the directory it unlinks from."""
        from unittest import mock

        from common import durability

        page = self.out / "sub" / "page.html"
        page.parent.mkdir(parents=True)
        page.write_text("old")
        synced = []
        real_sync = durability._sync
        with mock.patch.object(durability, "_sync", lambda fd, selected: synced.append(os.fstat(fd).st_ino)
                               or real_sync(fd, selected)):
            self.assertTrue(unlink_artifact(self.out, "sub/page.html"))
            self.assertFalse(unlink_artifact(self.out, "sub/page.html"))   # already gone: nothing to sync
        self.assertFalse(page.exists())
        self.assertEqual(synced, [page.parent.stat().st_ino])

    def test_excluded_source_retires_only_after_physical_deletion(self):
        self.build()
        config = self.source / "conf.py"
        config.write_text(config.read_text() + "\nexclude_patterns = ['chapter.rst']\n")
        log = self.build()
        self.assertIn("toc.excluded", log)
        self.assertTrue(self.child.is_file())
        self.assertTrue((self.out / "chapter.html").is_file())
        self.assertTrue((self.trees / "chapter.doctree").is_file())
        self.child.unlink()
        self.build()
        self.assertFalse((self.out / "chapter.html").exists())
        self.assertFalse((self.trees / "chapter.doctree").exists())
        self.assertTrue((self.out / "index.html").is_file())
