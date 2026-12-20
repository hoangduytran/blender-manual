"""C5e-1 negative controls: each edits one file in the worktree, runs the named tests, restores the file.

argv: WORKTREE PYTHON
"""
import subprocess
import sys
from pathlib import Path

W, PY = Path(sys.argv[1]), sys.argv[2]
DUR = 'tools/common/durability.py'
DR = 'tools/incremental_build/document_removals.py'
PW = 'tools/translations/prewarmed_sphinx.py'
I18 = 'build_files/extensions/i18n_shards.py'
SC = 'tools/common/scratch.py'
MR = 'tools/translations/mihr_repository.py'
SD = 'tools/serve_docs.py'
CASES = [
    ('C1 unlink_artifact without its directory sync', DUR,
     '        os.unlink(parts[-1], dir_fd=fd)\n        sync_directory(fd)\n',
     '        os.unlink(parts[-1], dir_fd=fd)\n',
     ['tests/incremental/test_document_removals.py']),
    ('C2 unlink_artifact follows a link in a directory part', DUR,
     '    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW\n    fd = os.open(root, flags)',
     '    flags = os.O_RDONLY | os.O_DIRECTORY\n    fd = os.open(root, flags)',
     ['tests/incremental/test_document_removals.py']),
    ('C3 _stage_owner_alive back to str.isdigit() and int()', PW,
     '    owner = parse_process_id(name[len(kind):].split(_PID_SEPARATOR, 1)[0])\n'
     '    return owner is None or process_exists(owner)\n',
     '    owner = name[len(kind):].split(_PID_SEPARATOR, 1)[0]\n'
     '    return not owner.isdigit() or process_exists(int(owner))\n',
     ['tests/translations/test_prewarmed_sphinx.py']),
    ('P1 parse_process_id without the ASCII test (str.isdigit, then int)', SC,
     '    if not (text.isascii() and text.isdigit()):\n        return None\n    pid = int(text)\n',
     '    if not text.isdigit():\n        return None\n    try:\n        pid = int(text)\n'
     '    except ValueError:\n        return None\n',
     ['tests/test_common_scratch.py', 'tests/translations/test_prewarmed_sphinx.py']),
    ('P2 parse_process_id without the range', SC,
     '    if 0 < pid <= _PID_MAX:\n        return pid\n    return None\n', '    return pid\n',
     ['tests/test_common_scratch.py', 'tests/search/test_reload_marker_lifecycle.py']),
    ('P3 mihr_repository back to int() of the name', MR,
     "            owner = None if named is None else parse_process_id(named['pid'])\n"
     "            if owner is None or process_exists(owner):\n",
     "            if named is None or process_exists(int(named['pid'])):\n",
     ['tests/test_common_scratch.py', 'tests/translations/test_environment_git_abandoned.py']),
    ('P4 serve_docs keeps its own copy of the parse (retired name)', SD,
     'def _write_reload_marker(',
     'def _process_id(text):\n    return parse_process_id(text)\n\n\ndef _write_reload_marker(',
     ['tests/architecture/test_architecture.py::ArchitectureTests']),
    ('C4 document_removals imports from i18n_shards again (back edge)', DR,
     'def _require_lifecycle_html(app):\n',
     'def _require_lifecycle_html(app):\n    from i18n_shards import _write_translation_first  # noqa: F401\n',
     ['tests/architecture/test_architecture.py::ArchitectureTests']),
    ('C5 i18n_shards keeps MIHR_DURABLE_RENDER through render_acknowledgement (forwarding)', I18,
     '    from translations.mihr_reconciliation import MIHR_DURABLE_RENDER\n'
     '    from translations.pending_invalidations import render_lock, render_snapshot_locked\n'
     '    from translations.render_acknowledgement import (\n        PREWARMED_RENDER,',
     '    from translations.pending_invalidations import render_lock, render_snapshot_locked\n'
     '    from translations.render_acknowledgement import (\n        MIHR_DURABLE_RENDER, PREWARMED_RENDER,',
     ['tests/architecture/test_architecture.py::ArchitectureTests']),
]
for name, rel, old, new, tests in CASES:
    path = W / rel
    text = path.read_text()
    assert text.count(old) == 1, name
    path.write_text(text.replace(old, new))
    try:
        r = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', *tests], cwd=W,
                           capture_output=True, text=True)
    finally:
        path.write_text(text)
    failed = [line.split(' - ')[0] for line in r.stdout.splitlines() if line.startswith('FAILED')]
    tail = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr.strip()[-200:]
    print(f'== {name}: {"KILLED" if failed else "SURVIVED"} ({tail})')
    for line in failed:
        print('   ', line)
