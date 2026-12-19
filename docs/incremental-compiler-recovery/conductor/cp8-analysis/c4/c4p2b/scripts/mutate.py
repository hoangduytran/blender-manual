"""Protection-off proofs: apply one mutation at a time to a scratch copy, run the named tests, restore."""
import json, subprocess, sys
from pathlib import Path

ROOT = Path(sys.argv[1])
ONLY = set(sys.argv[2:])
PY = "/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3"
MUTATIONS = [m for m in [
    ("M1 publishing the configuration writes no manual_config.json", "tools/common/build_config.py",
     "            for record in self.languages:\n                self.write_client_document(record.output_dir)\n",
     "            pass\n",
     ["tests/build_config/test_client_config.py::test_publishing_the_configuration_writes_manual_config_json_without_sphinx"]),
    ("M2 manual_config.json written for every builder", "tools/common/build_config.py",
     "        if self.builder == HTML_BUILDER_NAME:\n            for record", "        if True:\n            for record",
     ["tests/build_config/test_client_config.py::test_publishing_the_configuration_writes_manual_config_json_without_sphinx"]),
    ("M3 manual_config.json rewritten even when unchanged", "tools/common/build_config.py",
     "        durable_json(Path(output_dir) / CLIENT_CONFIG_FILENAME, self.client_document(), mode=OPEN_FILE_MODE)",
     "        (Path(output_dir) / CLIENT_CONFIG_FILENAME).unlink(missing_ok=True); durable_json(Path(output_dir) / CLIENT_CONFIG_FILENAME, self.client_document(), mode=OPEN_FILE_MODE)",
     ["tests/build_config/test_client_config.py::test_publishing_the_configuration_writes_manual_config_json_without_sphinx"]),
    ("M4 serve_docs serves the hints from disk", "tools/serve_docs.py",
     "        if self._serve_generation_resource(lang, fs_path, ctype):\n            return\n", "",
     ["tests/search/test_serving_generation.py::test_native_publication_switches_the_reading_hints_with_the_html[fix]",
      "tests/search/test_serving_generation.py::test_hints_absent_from_the_published_view_stay_absent_until_the_commit",
      "tests/search/test_serving_generation.py::test_hints_removed_by_a_native_render_are_served_until_the_commit"]),
    ("M5 generation_resource ignores the snapshot", "tools/livehtml/serving.py",
     "            if fallback is None:\n                stream = open(state.output / name, \"rb\")",
     "            if True:\n                stream = open(state.output / name, \"rb\")",
     ["tests/search/test_serving_generation.py::test_native_publication_switches_the_reading_hints_with_the_html[fix]"]),
    ("M6 snapshot copy served with its own stamp", "tools/serve_docs.py",
     "send_revalidated(self, resource.stream, ctype, resource.stamp)", "send_revalidated(self, resource.stream, ctype)",
     ["tests/search/test_serving_generation.py::test_unchanged_hints_keep_their_etag_through_a_native_publication",
      "tests/search/test_serving_generation.py::test_native_publication_switches_the_reading_hints_with_the_html[fix]"]),
    ("M7 an absent resource falls back to the live file", "tools/livehtml/serving.py",
     "            if stamp is None:\n                raise FileNotFoundError(name)\n",
     "            if stamp is None:\n                return PublishedResource(open(state.output / name, \"rb\"), (0, 0, 0, 0, 0))\n",
     ["tests/search/test_serving_generation.py::test_hints_absent_from_the_published_view_stay_absent_until_the_commit"]),
    ("M8 no stamp check across the snapshot copy", "build_files/../tools/livehtml/serving.py",
     "    if file_stamp(live.stat()) != before:\n", "    if False:\n",
     ["tests/search/test_serving_generation.py::test_a_linked_or_changing_resource_is_refused_by_the_snapshot"]),
    ("M9 the hints are checked against nothing (always derived)", "build_files/extensions/repeatable_builder.py",
     "    if recorded is not None and _file_digest(path) == recorded:\n        return\n", "",
     ["tests/repeatable/test_reading_hints_export.py::test_an_unchanged_build_with_the_check_off_does_not_derive_again[fix]",
      "tests/repeatable/test_reading_hints_export.py::test_an_unchanged_build_does_not_derive_again"]),
    ("M10 an old environment gets no digest", "build_files/extensions/repeatable_builder.py",
     "    needs_hints = needs_revision or _recorded_hints_digest(env) is None\n", "    needs_hints = needs_revision\n",
     ["tests/repeatable/test_reading_hints_export.py::test_an_environment_without_the_recorded_digest_gets_it_once_and_keeps_it"]),
    ("M11 refused records derived again", "build_files/extensions/repeatable_builder.py",
     "    if recorded == _REFUSED_DIGEST:\n        path.unlink(missing_ok=True)\n        return\n", "",
     ["tests/repeatable/test_reading_hints_export.py::test_records_without_stable_ids_remove_the_file_with_a_warning"]),
    ("M12 the old catalogue gate: trust a valid file while the catalogue is current", "build_files/extensions/repeatable_builder.py",
     "    if recorded is not None and _file_digest(path) == recorded:\n        return\n",
     "    if recorded is not None and path.is_file() and (Path(app.outdir) / 'repeatable.po').is_file():\n        return\n",
     ["tests/repeatable/test_reading_hints_export.py::test_a_valid_file_of_other_records_is_corrected_while_the_catalogue_is_current[fix]"]),
    ("M13 env-updated records no digest with the revision", "build_files/extensions/repeatable_builder.py",
     "    _record_hints_digest(env, state.hints)\n    return None if state.has_read else [app.config.root_doc]\n",
     "    return None if state.has_read else [app.config.root_doc]\n",
     ["tests/repeatable/test_reading_hints_export.py::test_an_unchanged_build_with_the_check_off_does_not_derive_again[fix]",
      "tests/repeatable/test_reading_hints_export.py::test_an_environment_without_the_recorded_digest_gets_it_once_and_keeps_it"]),
] if not ONLY or m[0].split()[0] in ONLY]
results = []
for name, rel, old, new, tests in MUTATIONS:
    path = (ROOT / rel).resolve()
    original = path.read_text(encoding="utf-8")
    assert original.count(old) == 1, (name, original.count(old))
    path.write_text(original.replace(old, new), encoding="utf-8")
    try:
        run = subprocess.run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", *tests], cwd=ROOT,
                             capture_output=True, text=True)
    finally:
        path.write_text(original, encoding="utf-8")
    tail = [line for line in run.stdout.splitlines() if " passed" in line or " failed" in line][-1:]
    killed = run.returncode != 0
    results.append((name, "KILLED" if killed else "SURVIVED", tail))
    print(f"{'KILLED' if killed else 'SURVIVED':8} {name}: {tail}", flush=True)
