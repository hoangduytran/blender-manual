"""Independent search acknowledgements and reuse of compiler/heading inputs."""
import gzip
import json
import pickle
import unittest
from unittest.mock import patch

import test_stage7b_identity_native as base
from shared_resource_only_preview import MARKER, ROOT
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

    def test_search_reuses_catalog_and_headings_and_acknowledges_separately(self):
        self.config = base.MultiLanguageBuildConfig.from_inputs(
            self.root, languages=["vi"], build_root=ROOT, no_intersphinx=True,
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
            with patch.object(section_map, "_scan_rst", side_effect=AssertionError("redundant RST scan")):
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
