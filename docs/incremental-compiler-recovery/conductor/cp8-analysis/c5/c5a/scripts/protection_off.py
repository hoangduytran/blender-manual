"""Disable one protection at a time, run the test that guards it, require a failure, restore the file."""
import subprocess, sys
from pathlib import Path
wt = Path(sys.argv[1]); py = sys.argv[2]
CASES = [
    ('warm reuse: signature check', 'tools/resources/image_geometry.py',
     '        if previous.get(GeometryField.SIGNATURE) == current_signature:', '        if False:',
     'tests/resources/test_image_geometry.py::GeometryTests::test_warm_geometry_no_header_reads'),
    ('HEAD manifest read unchanged: persisted format', 'tools/resources/images.py',
     "json.dumps(value, sort_keys=True, indent=JSON_INDENT)", "json.dumps(value, sort_keys=True, indent=1)",
     'tests/resources/test_image_geometry.py::GeometryTests::test_manifest_written_at_head_is_read_unchanged'),
    ('single-language shared-key filter', 'tools/resources/image_geometry.py',
     '    if keep_shared:', '    if False:',
     'tests/resources/test_managed_command.py::IntegrationTests::test_single_language_build_keeps_the_shared_geometry_record'),
    ('unreadable header (None) is a change: image_delta', 'tools/resources/image_geometry.py',
     '            is_changed = before != after or after is None', '            is_changed = before != after',
     'tests/resources/test_image_geometry.py::GeometryTests::test_unreadable_header_is_always_a_change'),
    ('unreadable header (None) is a change: affected_documents', 'tools/resources/image_geometry.py',
     '            is_changed = old != new or new is None', '            is_changed = old != new',
     'tests/resources/test_image_geometry.py::GeometryTests::test_unreadable_header_is_always_a_change'),
    ('watcher commits geometry (patch target livehtml.watcher.save_geometry_changes)', 'tools/livehtml/watcher.py',
     '            if self.pending_geometry:\n                save_geometry_changes(',
     '            if False:\n                save_geometry_changes(',
     'tests/livehtml/test_watcher.py::Stage6Tests::test_geometry_is_committed_after_document_retry'),
    ('report check: Sphinx build count', 'tools/resources/prepared_tree.py',
     "            and report[PreparationReport.SPHINX_BUILD_CALLS] == 0\n", '',
     'tests/resources/test_prepared_tree.py::PreparationReportTests::test_english_preparation'),
    ('reload languages: locale event paths', 'tools/resources/prepared_tree.py',
     '        if is_language_path:\n            languages.add(parts[0])', '        pass',
     'tests/resources/test_prepared_tree.py::PreparationReportTests::test_reload_languages'),
    ('reload marker link refusal', 'tools/livehtml/reload_response.py',
     "        if marker.is_symlink():\n            raise ValueError('Linked resource reload marker')\n", '',
     'tests/livehtml/test_watcher.py::Stage6Tests::test_reload_markers_are_touched_and_never_written_through_a_link'),
    ('architecture: planted resources -> watcher import', 'tools/resources/image_geometry.py',
     'from __future__ import annotations\n', 'from __future__ import annotations\nfrom livehtml import watcher  # planted\n',
     'tests/architecture/test_architecture.py'),
]
for name, rel, old, new, test in CASES:
    path = wt / rel; text = path.read_text()
    assert text.count(old) == 1, (name, old)
    path.write_text(text.replace(old, new))
    try:
        r = subprocess.run([py, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', test], cwd=wt, capture_output=True, text=True)
    finally:
        path.write_text(text)
    last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:]
    print(f"{'FAILS (good)' if r.returncode else 'PASSES (BAD)'} | {name} | {last}")
