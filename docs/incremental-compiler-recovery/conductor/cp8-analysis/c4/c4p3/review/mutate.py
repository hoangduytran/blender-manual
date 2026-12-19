"""Reviewer's own mutations of commit 4f1512040 (run in the wt_mut scratch worktree)."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(sys.argv[1])
PY = sys.argv[2]
EXT = 'build_files/extensions/'
MUTATIONS = [
    ('R1 repeat_unchanged always true (the guard the removed gate relied on for REPEAT records)',
     'tools/translations/mihr_authoritative.py',
     '    if records != getattr(app.env, RepeatableEnv.RECORDS.value).get(doc):\n        return False',
     '    if False:\n        return False',
     ['tests/translations/test_mihr_one_document_native.py', 'tests/translations/test_mihr_english_translated.py']),
    ('R2 kbd label keeps its trailing colon', EXT + 'repeatable_extract.py',
     'label = label.rstrip().removesuffix(_KBD_LABEL_SUFFIX).strip()', 'label = label.strip()',
     ['tests/repeatable/test_repeatable_builder.py']),
    ('R3 native bracket accepted without letters', EXT + 'repeatable_extract.py',
     'any(char.isalpha() for char in hint.bracket)', 'any(not char.isspace() for char in hint.bracket)',
     ['tests/repeatable/test_repeatable_builder.py', 'tests/repeatable/test_reading_hints_export.py']),
    ('R4 _hint_row delimiter check dropped', EXT + 'repeatable_json.py',
     '    if not is_delimited:\n        return None', '    if False:\n        return None',
     ['tests/repeatable/test_reading_hints_export.py', 'tests/repeatable/test_repeatable_sphinx_build.py']),
    ('R5 empty-msgstr early return dropped', EXT + 'repeatable_extract.py',
     '    if not msgstr:\n        return None\n    text = normalized(msgstr)', '    text = normalized(msgstr)',
     ['tests/repeatable/test_repeatable_builder.py', 'tests/repeatable/test_reading_hints_export.py']),
    ('R6 link-label fallback even when the whole msgid matched', EXT + 'repeatable_extract.py',
     'link_label = explicit_reference_label(msgid) if hint is None else None',
     'link_label = explicit_reference_label(msgid)',
     ['tests/repeatable/test_repeatable_builder.py', 'tests/repeatable/test_reading_hints_export.py']),
    ('R7 UTF-16 length counts a BOM (utf-16 with BOM, off by one)', EXT + 'repeatable_json.py',
     'return len(text.encode(_UTF16)) // _UTF16_UNIT_BYTES', 'return len(text.encode("utf-16")) // _UTF16_UNIT_BYTES',
     ['tests/repeatable/test_reading_hints_export.py']),
    ('R8 a gate re-added on the multi lane (refuse a bracketed new translation)',
     'tools/translations/mihr_multi_render.py',
     "    with profile.span('verify_repeat', doc=doc):",
     "    if any('[' in node.astext() for node, _ in update.replacements):\n"
     "        raise RuntimeError(f'A new translation gains a reading hint in {doc}')\n"
     "    with profile.span('verify_repeat', doc=doc):",
     ['tests/translations/test_mihr_one_document_native.py::test_a_translation_that_gains_a_reading_hint_publishes_as_native']),
    ('R9 a gate re-added on the English lane', 'tools/translations/mihr_english.py',
     '    for patch in patches:\n        resolve(tree, patch.path).replace_self(patch.node)',
     "    if any('[' in patch.node.astext() for patch in patches):\n"
     "        raise Refused(f'A changed paragraph of {doc} gains a reading hint')\n"
     '    for patch in patches:\n        resolve(tree, patch.path).replace_self(patch.node)',
     ['tests/translations/test_mihr_english_translated.py::test_a_translated_label_with_a_reading_hint_publishes_as_native_sphinx']),
    ('R10 env_version back to 5 but the retired node test only', EXT + 'repeatable_builder.py',
     '"env_version": 6,', '"env_version": 5,',
     ['tests/repeatable/test_repeatable_sphinx_build.py::test_a_cached_environment_holding_a_retired_pill_node_is_read_again']),
]

for name, rel, old, new, tests in MUTATIONS:
    path = ROOT / rel
    original = path.read_text(encoding='utf-8')
    assert original.count(old) == 1, (name, original.count(old))
    path.write_text(original.replace(old, new), encoding='utf-8')
    try:
        run = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', '-x', *tests], cwd=ROOT,
                             capture_output=True, text=True)
    finally:
        path.write_text(original, encoding='utf-8')
    last = run.stdout.strip().splitlines()[-1] if run.stdout.strip() else run.stderr[-300:]
    failed = [line for line in run.stdout.splitlines() if line.startswith('FAILED')]
    print(f"{'KILLED ' if run.returncode else 'SURVIVED'} {name}\n    {rel}\n    {last}\n    " + '\n    '.join(failed),
          flush=True)
