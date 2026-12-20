"""C3f negative controls on the disposable copy $S/cp8/c3f/phase2/mut/tree (never the worktree or the main checkout).

Each mutant: replace one exact text, run the named tests, expect at least one failure, restore the file
byte for byte. Writes results.json. Usage: mutants.py TREE OUT.json
"""
import json, subprocess, sys
from pathlib import Path

tree, out = Path(sys.argv[1]), Path(sys.argv[2])
assert (tree / '.c3f-disposable-mutants').is_file(), 'not the disposable mutant tree'
PY = sys.executable
T = 'tests/translations/'
MUTANTS = [
    ('M1 production reads the retired switch again', 'tools/translations/prewarmed_sphinx.py',
     "        if os.environ.get(ENV_LIVEHTML_MIHR) == ENV_FLAG_ON:\n            from translations.mihr_marker_render import warm",
     "        if os.environ.get(ENV_LIVEHTML_MIHR) == ENV_FLAG_ON and os.environ.get('BF_LIVEHTML_MIHR_MARKERS') != '0':\n            from translations.mihr_marker_render import warm",
     ['tests/architecture']),
    ('M2 a retired table symbol is defined again', 'tools/translations/mihr_multi_occurrences.py',
     "def _bounded(table, prefer=()):",
     "def native_occurrences(*args):\n    return None\n\n\ndef _bounded(table, prefer=()):",
     ['tests/architecture']),
    ('M3 the bound ignores prefer (evicted messages not recovered)', 'tools/translations/mihr_multi_occurrences.py',
     "key=lambda item: (item[0] not in prefer, item[1][0][3])", "key=lambda item: item[1][0][3]",
     [T + 'test_mihr_bounds.py']),
    ('M4 the splice drops the whitespace tail of a bound row (old table rows)', 'tools/translations/mihr_multi_occurrences.py',
     "        new = new[0].encode('utf-8') + tail", "        new = new[0].encode('utf-8')",
     [T + 'test_mihr_markers_native.py']),
    ('M5 no on-demand binding (the old markers-off branch)', 'tools/translations/mihr_multi_render.py',
     "        if proof.native_only:\n            return None\n        candidates = dict(candidates)",
     "        return None\n        candidates = dict(candidates)",
     [T + 'test_mihr_markers_native.py', T + 'test_mihr_multidoc_native.py::test_direct_subsets_keep_pool_and_native_reseed_evicts_older_pages']),
    ('M6 translated_paragraph back to plain text only', 'tools/translations/mihr_parse.py',
     "            or not local_inline(patch)\n", "            or not (len(patch) == 1 and type(patch[0]) is nodes.Text and patch.astext() == translation)\n",
     [T + 'test_mihr_paragraph_parents.py', T + 'test_mihr_one_document_native.py::test_fragment_inline_markup']),
    ('M7 eligibility back to the standalone-paragraph parents', 'tools/translations/mihr_paragraph_group.py',
     "    return ((type(node) is nodes.paragraph or _unreferenced_caption(node) or _plain_label(node))",
     "    return ((type(node) is nodes.paragraph and type(node.parent) in (nodes.section, nodes.document, nodes.definition)"
     " or _unreferenced_caption(node) or _plain_label(node))",
     [T + 'test_mihr_paragraph_parents.py', T + 'test_mihr_markers_native.py::test_list_item_field_body_table_cell_caption_and_term_edits_match_native']),
    ('M8 a retired-symbol entry is dropped (floor)', 'tests/architecture/test_architecture.py',
     "        ('_plain_parent', 'mihr_paragraph_group', 'its parent test'),\n", "",
     ['tests/architecture']),
    ('M9 the document limit back to 12 (survival expected: no test pins the value)', 'tools/common/constants.py',
     "MAX_MIHR_DOCUMENTS: int = 64", "MAX_MIHR_DOCUMENTS: int = 12",
     [T + 'test_mihr_bounds.py', T + 'test_incremental_compiler_native.py']),
]
results = []
for name, rel, old, new, tests in MUTANTS:
    path = tree / rel
    original = path.read_bytes()
    text = original.decode()
    assert text.count(old) == 1, (name, 'anchor not unique')
    path.write_text(text.replace(old, new), encoding='utf-8')
    try:
        run = subprocess.run([PY, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', *tests], cwd=tree,
                             capture_output=True, text=True)
    finally:
        path.write_bytes(original)
    tail = (run.stdout + run.stderr).strip().splitlines()[-3:]
    failed = [line for line in (run.stdout).splitlines() if line.startswith('FAILED')][:3]
    results.append(dict(mutant=name, file=rel, tests=tests, rc=run.returncode, killed=run.returncode != 0,
                        failed=failed, tail=tail))
    print(name, 'KILLED' if run.returncode else 'SURVIVED', tail[-1] if tail else '', flush=True)
for rel in {m[1] for m in MUTANTS}:
    assert b'MUTANT' not in (tree / rel).read_bytes()
out.write_text(json.dumps(results, indent=1) + '\n')
