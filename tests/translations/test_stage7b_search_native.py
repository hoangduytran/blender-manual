"""Independent search acknowledgements and reuse of compiler/heading inputs."""
import gzip
import json
import pickle
import subprocess
import unittest
from unittest.mock import patch

import test_stage7b_identity_native as base
from shared_resource_only_preview import MARKER
from common import build_commands
from common.build_commands import ENV_SOURCE_EVENTS
from search import index_builder, section_map
from translations import compiler_receipt as receipt
from translations import pending_invalidations, smart_mo_compile


class NativeSearchTests(unittest.TestCase):
    setUp = base.NativeIdentityTests.setUp
    make_catalog = base.NativeIdentityTests.make_catalog
    write = base.NativeIdentityTests.write
    compile = base.NativeIdentityTests.compile
    mo = base.NativeIdentityTests.mo
    mo_state = base.NativeIdentityTests.mo_state

    def state(self):
        return json.loads(receipt.receipt_path(self.cfg).read_text())

    def test_watcher_children_publish_an_rst_edit_and_restore_with_unchanged_po(self):
        self.config = base.MultiLanguageBuildConfig.from_inputs(
            self.root, languages=["en", "vi"], build_root=self.root / "owned-output", no_intersphinx=True,
        )
        self.cfg = smart_mo_compile.ShardRunConfig.from_build_config(self.config, "vi")
        self.config.build_root.mkdir()
        (self.config.build_root / MARKER).touch()
        (self.root / "tools").symlink_to(base.REPO / "tools", target_is_directory=True)
        self.config.write_snapshots()
        compiler = build_commands.smart_mo_argv(self.config, "vi")
        index = [*build_commands.index_builder_argv(self.config, "vi"), "--compiled"]
        source = self.src / "x.rst"
        original = source.read_bytes()

        def run(argv, sources=()):
            env = build_commands.child_environment(self.config, "vi", source_events=sources)
            result = subprocess.run(argv, cwd=self.root, env=env, capture_output=True,
                                    text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

        run(compiler)
        run([*index, "--reconcile-headings"])
        baseline = self.state()
        before = self.mo_state()
        for (contents, restored) in (
            (b"Updated heading\n===============\n\nPlain text.\n", False),
            (original, True),
        ):
            source.write_bytes(contents)
            self.assertIn("tier 1", run(compiler, [source.name]))
            log = run(index, [source.name])
            self.assertIn('"scanned": 1', log)
            self.assertIn('"full_metadata_scan": false', log)
            state = self.state()
            self.assertEqual(state[pending_invalidations.FIELD], baseline[pending_invalidations.FIELD])
            self.assertEqual(state["affected_documents"], [])
            self.assertEqual(self.mo_state(), before)
            self.assertEqual(
                state[receipt.SEARCH_ACK]["section_fingerprint"] ==
                baseline[receipt.SEARCH_ACK]["section_fingerprint"],
                restored,
            )

    def test_search_reuses_catalog_and_headings_and_acknowledges_separately(self):
        self.config = base.MultiLanguageBuildConfig.from_inputs(
            self.root, languages=["vi"], build_root=str(self.root / "owned-output"), no_intersphinx=True,
        )
        self.cfg = smart_mo_compile.ShardRunConfig.from_build_config(self.config, "vi")
        self.config.build_root.mkdir()
        (self.config.build_root / MARKER).touch()
        output = self.config.for_language("vi").output_dir / "searchindex.pkl.gz"
        self.compile()
        before = self.state()[pending_invalidations.FIELD]

        with patch.object(index_builder, "read_po_file", side_effect=AssertionError("redundant PO parse")):
            index_builder.build_compiled_index(self.config, "vi", output)
            self.assertEqual(self.state()[pending_invalidations.FIELD], before)
            old_ack = self.state()[receipt.SEARCH_ACK]
            old_output = base.fingerprint(output)
            self.catalog.get("Add", context="Brush").string = "brush revised"
            self.write()
            self.compile()
            self.assertEqual(self.state()[receipt.SEARCH_ACK], old_ack)
            with (patch.object(section_map, "_scan_rst", side_effect=AssertionError("redundant RST scan")),
                  patch("shared_stage7_section_cache_preview.Path.rglob",
                        side_effect=AssertionError("redundant source discovery"))):
                with patch.object(index_builder, "write_index", side_effect=OSError("injected failure")):
                    with self.assertRaises(OSError):
                        index_builder.build_compiled_index(self.config, "vi", output, source_events=[])
                self.assertEqual(self.state()[receipt.SEARCH_ACK], old_ack)
                self.assertEqual(base.fingerprint(output), old_output)
                index_builder.build_compiled_index(self.config, "vi", output, source_events=[])
                new_output = base.fingerprint(output)
                self.assertNotEqual(new_output, old_output)
                index_builder.build_compiled_index(self.config, "vi", output, source_events=[])
                self.assertEqual(base.fingerprint(output), new_output)
            with patch.object(section_map, "_scan_rst", side_effect=AssertionError("redundant RST scan")):
                index_builder.build_compiled_index(self.config, "vi", output, source_events=None)
                self.assertEqual(base.fingerprint(output), new_output)
        with gzip.open(output, "rb") as stream:
            records = pickle.load(stream)
        self.assertIn("brush revised", [record.msgstr for record in records if record.msgctxt == "Brush"])
        self.assertEqual(self.state()[receipt.SEARCH_ACK]["fingerprint"], self.state()[receipt.SEARCH_FINGERPRINT])
        self.assertFalse(self.state()[pending_invalidations.FIELD]["rendered_generation"])
        self.catalog.get("Add", context="Brush").user_comments.append("translator-only edit")
        self.write()
        self.compile()
        with patch.object(index_builder, "read_po_file", side_effect=AssertionError("redundant PO parse")):
            index_builder.build_compiled_index(self.config, "vi", output, source_events=[])
            self.assertEqual(base.fingerprint(output), new_output)
            scanner = section_map._scan_rst
            (self.src / "y.rst").write_text("Updated heading\n===============\n", encoding="utf-8")
            with patch.object(section_map, "_scan_rst", wraps=scanner) as scan:
                index_builder.build_compiled_index(self.config, "vi", output, source_events=["y.rst"])
                self.assertEqual([call.args[0].name for call in scan.call_args_list], ["y.rst"])
            self.assertNotEqual(base.fingerprint(output), new_output)

    def test_deleted_document_with_po_locations_is_retired_and_restored(self):
        directory = self.src / "temporary"
        directory.mkdir()
        document = directory / "page.rst"
        text = "Removal example\n===============\n"
        document.write_text(text)
        self.catalog.add("Removal example", "Ví dụ xóa",
                         locations=[("manual/temporary/page.rst", 1), ("temporary/page.rst", 1)])
        self.write()
        (self.config.build_root).mkdir()
        (self.config.build_root / MARKER).touch()
        output = self.config.for_language("vi").output_dir / "searchindex.pkl.gz"
        self.compile()
        index_builder.build_compiled_index(self.config, "vi", output)
        shard = self.cfg.shard_lc_dir / "temporary/page.mo"
        self.assertTrue(shard.is_file())

        def pages():
            with gzip.open(output, "rb") as stream:
                return {page for record in pickle.load(stream) for page in record.html_pages}

        self.assertIn("/vi/temporary/page.html", pages())
        old_receipt = self.state()
        del old_receipt[receipt.SEARCH_ACK]["source_ownership_version"]
        receipt.durable_json(receipt.receipt_path(self.cfg), old_receipt)
        with patch.object(section_map, "_scan_rst", side_effect=AssertionError("redundant RST scan")):
            index_builder.build_compiled_index(self.config, "vi", output, source_events=[])
        self.assertEqual(self.state()[receipt.SEARCH_ACK]["source_ownership_version"], 1)
        with patch.dict("os.environ", {ENV_SOURCE_EVENTS: '["temporary/"]'}):
            document.unlink()
            directory.rmdir()
            self.compile()
            index_builder.build_compiled_index(self.config, "vi", output, source_events=["temporary/"])
            self.assertFalse(shard.exists())
            self.assertNotIn("/vi/temporary/page.html", pages())
            directory.mkdir()
            document.write_text(text)
            self.compile()
            index_builder.build_compiled_index(self.config, "vi", output, source_events=["temporary/"])
        self.assertTrue(shard.is_file())
        self.assertIn("/vi/temporary/page.html", pages())

    def test_managed_search_refuses_unmarked_and_linked_ownership(self):
        self.compile()
        output = self.config.for_language("vi").output_dir / "searchindex.pkl.gz"
        with patch.dict("os.environ", {"BF_MANAGED_BUILD": "1"}):
            with self.assertRaisesRegex(ValueError, "unmarked"):
                index_builder.build_compiled_index(self.config, "vi", output)
        (self.config.build_root / MARKER).symlink_to(self.po)
        with self.assertRaisesRegex(ValueError, "unmarked"):
            index_builder.build_compiled_index(self.config, "vi", output)
        self.assertFalse(output.exists())

    def test_damaged_index_and_newer_po_do_not_get_acknowledged(self):
        output = self.config.for_language("vi").output_dir / "searchindex.pkl.gz"
        self.compile()
        index_builder.build_compiled_index(self.config, "vi", output)
        output.write_bytes(b"truncated")
        index_builder.build_compiled_index(self.config, "vi", output, source_events=[])
        with gzip.open(output, "rb") as stream:
            self.assertTrue(pickle.load(stream))
        accepted_output = base.fingerprint(output)
        accepted_ack = self.state()[receipt.SEARCH_ACK]

        self.catalog.get("Add", context="Brush").string = "brush B"
        self.write()
        self.compile()
        serializer = index_builder.pickle.dump

        def edit_during_write(records, stream, **kwargs):
            serializer(records, stream, **kwargs)
            self.catalog.get("Add", context="Brush").string = "brush C"
            self.write()

        with patch.object(index_builder.pickle, "dump", side_effect=edit_during_write):
            with self.assertRaisesRegex(RuntimeError, "PO changed"):
                index_builder.build_compiled_index(self.config, "vi", output, source_events=[])
        self.assertEqual(base.fingerprint(output), accepted_output)
        self.assertEqual(self.state()[receipt.SEARCH_ACK], accepted_ack)
        self.assertFalse(list(output.parent.glob(f".{output.name}.*")))
        self.compile()
        index_builder.build_compiled_index(self.config, "vi", output, source_events=[])
        with gzip.open(output, "rb") as stream:
            self.assertIn("brush C", [record.msgstr for record in pickle.load(stream)])

    def test_background_search_releases_language_lock_and_keeps_old_index(self):
        self.config.build_root.mkdir()
        (self.config.build_root / MARKER).touch()
        output = self.config.for_language('vi').output_dir / 'searchindex.pkl.gz'
        self.compile()
        index_builder.build_compiled_index(self.config, 'vi', output)
        accepted = base.fingerprint(output)
        self.catalog.get('Add', context='Brush').string = 'brush B'
        self.write()
        self.compile()
        serialize = index_builder.pickle.dump

        def replace_generation(records, stream, **kwargs):
            serialize(records, stream, **kwargs)
            self.catalog.get('Add', context='Brush').string = 'brush C'
            self.write()
            self.compile()  # Same thread would deadlock if search still owned the compiler lock.

        with patch.dict('os.environ', {'BF_LIVEHTML_BACKGROUND_SEARCH': '1'}):
            with patch.object(index_builder.pickle, 'dump', side_effect=replace_generation):
                with self.assertRaisesRegex(RuntimeError, 'PO changed'):
                    index_builder.build_compiled_index(self.config, 'vi', output, source_events=[])
            self.assertEqual(base.fingerprint(output), accepted)
            index_builder.build_compiled_index(self.config, 'vi', output, source_events=[])
        with gzip.open(output, 'rb') as stream:
            self.assertIn('brush C', [record.msgstr for record in pickle.load(stream)])
