"""C5e-2 negative controls and mutants: each edit must make at least one named test fail.

Usage: python controls.py <worktree>. Each mutant is applied by exact string replacement, the named tests run,
and the file is restored from its saved bytes (also on failure).
"""
import subprocess
import sys
from pathlib import Path

W = Path(sys.argv[1])
PY = sys.executable
SC = 'tools/common/serving_control.py'
SV = 'tools/livehtml/serving.py'
WA = 'tools/livehtml/watcher.py'
MR = 'tools/translations/mihr_multi_render.py'
MO = 'tools/translations/mihr_multi_occurrences.py'
IL = 'tools/search/index_loader.py'
TA = 'tests/architecture/test_architecture.py'
TLOG = 'tests/test_logging_cli_and_search.py'
TC = 'tests/test_common_serving_control.py'
LIVE = ['tests/translations/test_mihr_partition.py', 'tests/translations/test_mihr_multidoc_native.py',
        'tests/search/test_serving_generation.py']

MUTANTS = [
    ('C1 the renderer imports the server again (forwarding, layering, h, i)', MR,
     'from common.serving_control import ServingOperation, serving_call\n',
     'from livehtml.serving import ServingOperation, serving_call\n', [TA + '::ArchitectureTests']),
    ('C2 any translations -> livehtml import (check b)', MO,
     'from translations.fragments import native_patches\n',
     'from livehtml.serving import PAGE_LIMIT as _planted\nfrom translations.fragments import native_patches\n',
     [TA + '::ArchitectureTests']),
    ('C3 the client defined again in the server (check h, qualified retirement)', SV,
     'class PreparedPublication(NamedTuple):',
     'def serving_call(endpoint, operation, **fields):\n    return None\n\n\nclass PreparedPublication(NamedTuple):',
     [TA + '::ArchitectureTests']),
    ('C4 the watcher reads the client through the server (check h)', WA,
     'from livehtml.serving import render_settled, verified_search_seed\n',
     'from livehtml.serving import render_settled, verified_search_seed\nfrom livehtml import serving as _s\n'
     '_x = _s.serving_call\n',
     [TA + '::ArchitectureTests']),
    ('C5 the Sphinx logger back in index_loader (check i, ruling option A)', IL,
     '_logger = logging.getLogger(__name__)\n',
     'from sphinx.util.logging import getLogger as _get_logger  # noqa: E402\n_logger = _get_logger(__name__)\n',
     [TA + '::ArchitectureTests', TLOG]),
    ('C6 the moved client ignores a server error', SC,
     '    if ControlField.ERROR in reply:\n        raise RuntimeError(reply[ControlField.ERROR])\n', '', [TC, *LIVE]),
    ('C7 the moved client no longer frames its request', SC,
     'separators=COMPACT_JSON_SEPARATORS).encode() + PROTOCOL_LINE_END', 'separators=COMPACT_JSON_SEPARATORS).encode()',
     [TC, *LIVE]),
    ('C9 the moved client sends an oversized request', SC,
     '    if len(request) > PROTOCOL_LIMIT:\n        raise ValueError("Serving generation request is too large")\n', '',
     [TC]),
    ('C8 the renderer no longer bounds the browser proof (MAX_PROOF_BYTES from its new owner)', MR,
     '        fits_proof = len(json.dumps(prepared.patches, ensure_ascii=True)) <= MAX_PROOF_BYTES',
     '        fits_proof = True', LIVE),
]


def run(tests):
    result = subprocess.run([PY, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', *tests], cwd=W,
                            env={'PYTHONPATH': 'tools', 'PATH': '/usr/bin:/bin'}, capture_output=True, text=True)
    last = [line for line in result.stdout.splitlines() if line.strip()][-1:]
    failed = [line for line in result.stdout.splitlines() if line.startswith('FAILED')]
    return result.returncode, (failed[:2] or last)


for label, relative, old, new, tests in MUTANTS:
    path = W / relative
    saved = path.read_bytes()
    text = saved.decode()
    if text.count(old) != 1:
        print(f'{label}: NOT APPLIED (pattern count {text.count(old)})')
        continue
    try:
        path.write_text(text.replace(old, new))
        code, lines = run(tests)
    finally:
        path.write_bytes(saved)
    print(f"{label}: {'KILLED' if code else 'SURVIVED'} {lines}")
