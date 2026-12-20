"""C5d negative controls: each mutant must make the named tests fail."""
import subprocess, sys
from pathlib import Path

WT = Path(sys.argv[1])
R = 'tools/translations/compiler_receipt.py'
P = 'tools/translations/pending_invalidations.py'
MODEL_TEST = 'tests/translations/test_pending_state_model.py'
ARCH = 'tests/architecture/test_architecture.py'

MUTANTS = {
    'K1 the knot returns (receipt imports the render side)': (R, 'def reopen_pending(state, documents):\n',
        'def _k1():\n    from translations.pending_invalidations import render_lock\n    return render_lock\n\n\ndef reopen_pending(state, documents):\n', ARCH),
    'K2 FIELD defined again in pending_invalidations': (P, "_LANGUAGE_PATTERN = ", "FIELD = 'invalidation_state'\n_LANGUAGE_PATTERN = ", ARCH),
    'K3 _slug stops refusing ORPHAN': (R, 'return isinstance(v, str) and v != ORPHAN and safe_slug(v)', 'return isinstance(v, str) and safe_slug(v)', MODEL_TEST),
    'K4 safe_slug accepts an absolute path': (R, '    if not slug or is_absolute:\n        return False\n', '    if not slug:\n        return False\n', MODEL_TEST),
    'K5 a private model helper used across modules': (P, '    added, state = reopen_pending(state, documents)\n',
        '    from translations.compiler_receipt import _docs\n    _docs(documents)\n    added, state = reopen_pending(state, documents)\n', ARCH),
    'K6 acknowledge mutates its input': (R, '    state = deepcopy(state)\n    done = _docs(documents)\n', '    done = _docs(documents)\n', MODEL_TEST),
    'K7 reopen mutates its input': (R, '    state = deepcopy(state)\n    state[Key.PENDING].update(dict.fromkeys(added, state[Key.COMPILED_GENERATION]))\n',
        '    state[Key.PENDING].update(dict.fromkeys(added, state[Key.COMPILED_GENERATION]))\n', MODEL_TEST),
}

originals = {rel: (WT / rel).read_text() for rel in (R, P)}
try:
    for name, (rel, old, new, test) in MUTANTS.items():
        text = originals[rel]
        assert text.count(old) == 1, name
        (WT / rel).write_text(text.replace(old, new, 1))
        proc = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', test],
                              cwd=WT, capture_output=True, text=True)
        tail = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else proc.stderr[-200:]
        print(f"{name}: {'KILLED' if proc.returncode else 'SURVIVED'} ({tail})", flush=True)
        (WT / rel).write_text(text)
finally:
    for rel, text in originals.items():
        (WT / rel).write_text(text)
print('restored:', all((WT / rel).read_text() == text for rel, text in originals.items()))
