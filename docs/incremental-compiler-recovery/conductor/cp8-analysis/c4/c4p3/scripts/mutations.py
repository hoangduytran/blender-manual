"""C4p-3 protection-off proofs: each mutation must make its test fail; the file is restored afterwards."""
import subprocess, sys
from pathlib import Path
R = Path("/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual")
PY = "/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3"
B, X, RJ = "build_files/extensions/repeatable_builder.py", "build_files/extensions/repeatable_extract.py", "build_files/extensions/repeatable_json.py"
PLANT = '''    _settle(app, docname, records, RecordChange.READ)
    from docutils import nodes as _n   # MUTATION: a doctree-read annotation as the retired marking did
    for _p in doctree.findall(_n.paragraph):
        if _p.get("translated") and "[" in _p.astext():
            _w = _n.inline(classes=["planted-hint"]); _w.extend(_p.children); _p.children = []; _p.append(_w)
'''
MUTATIONS = [
    ("M1 doctree-read annotation planted (what the retired MIHR gate guarded): MIHR page != native", B,
     "    _settle(app, docname, records, RecordChange.READ)\n", PLANT,
     ["tests/translations/test_mihr_one_document_native.py::test_a_translation_that_gains_a_reading_hint_publishes_as_native"]),
    ("M2 server pill markup planted in the HTML", B,
     "    _settle(app, docname, records, RecordChange.READ)\n",
     PLANT.replace('classes=["planted-hint"]', 'classes=["i18n-en-hint"]').replace("_n.paragraph", "_n.title"),
     ["tests/repeatable/test_repeatable_sphinx_build.py::test_vi_html_has_no_server_pill_markup_and_keeps_literal_text"]),
    ("M3 code points instead of UTF-16 units (owner 15:52 helper)", RJ,
     "    return len(text.encode(_UTF16)) // _UTF16_UNIT_BYTES", "    return len(text)",
     ["tests/repeatable/test_reading_hints_export.py::test_offsets_count_utf16_code_units",
      "tests/repeatable/test_reading_hints_browser.py::test_the_exporter_and_the_browser_agree_on_ranges_and_provenance"]),
    ("M4 kbd label rule dropped", X,
     "    if shortcut:\n        # The shortcut", "    if False:\n        # The shortcut",
     ["tests/repeatable/test_repeatable_builder.py::test_record_hint_of_a_shortcut_uses_the_label_before_the_key"]),
    ("M5 explicit-link label fallback dropped", X,
     "        if link_label is not None:\n            hint", "        if False:\n            hint",
     ["tests/repeatable/test_repeatable_builder.py::test_record_hint_of_an_explicit_link_uses_its_visible_label",
      "tests/repeatable/test_repeatable_sphinx_build.py::test_vi_reading_hints_carry_the_labels_the_server_used_to_mark"]),
    ("M6 reading-label filter dropped", X,
     "    return hint if is_english_bracket or has_words_in_bracket else None", "    return hint",
     ["tests/repeatable/test_repeatable_builder.py::test_record_hint_must_read_as_a_label",
      "tests/repeatable/test_repeatable_builder.py::test_record_hint_ignores_untranslated_and_unrelated_parentheticals"]),
    ("M7 normalization dropped", X,
     "    text = normalized(msgstr)\n    label, shortcut", "    text = msgstr\n    label, shortcut",
     ["tests/repeatable/test_repeatable_builder.py::test_record_hint_keeps_punctuation_inside_the_label"]),
    ("M8 retired legacy node class kept", B,
     "def _is_translated_html_build(app) -> bool:",
     "from docutils import nodes  # noqa: E402\n\n\nclass i18n_en_hint(nodes.inline):\n    pass\n\n\ndef _is_translated_html_build(app) -> bool:",
     ["tests/repeatable/test_repeatable_sphinx_build.py::test_a_cached_environment_holding_a_retired_pill_node_is_read_again"]),
    ("M9 env_version left at 5 (persisted markers would survive)", B, '"env_version": 6,', '"env_version": 5,',
     ["tests/repeatable/test_repeatable_sphinx_build.py::test_the_extension_env_version_invalidates_marked_doctrees"]),
]
out = []
for name, rel, old, new, tests in MUTATIONS:
    path = R / rel; original = path.read_text()
    assert original.count(old) == 1, (name, original.count(old))
    try:
        path.write_text(original.replace(old, new))
        run = subprocess.run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", *tests], cwd=R, capture_output=True, text=True)
    finally:
        path.write_text(original)
    summary = (run.stdout.strip().splitlines() or ["?"])[-1]
    verdict = "KILLED" if run.returncode != 0 else "SURVIVED"
    out.append(f"{verdict}  {name}\n    {rel}\n    tests: {', '.join(t.split('::')[-1] for t in tests)}\n    result: {summary}")
    print(out[-1], flush=True)
