"""RC-2 negative controls: each mutant of render_acknowledgement must make the new tests fail."""
import subprocess, sys
from pathlib import Path

WT = Path(sys.argv[1])
TARGET = WT / 'tools/translations/render_acknowledgement.py'
TEST = 'tests/translations/test_render_proof_scratch.py'
ORIGINAL = TARGET.read_text()

MUTANTS = {
    'N1 TemporaryDirectory back (no owner)': (
        '        with OwnedScratch(tempfile.gettempdir(), RENDER_PROOF_PREFIX) as scratch:\n            directory = scratch.path\n',
        '        with tempfile.TemporaryDirectory(prefix=RENDER_PROOF_PREFIX) as _t:\n            directory = Path(_t)\n'),
    'N2 no sweep before the render': (
        '    discard_abandoned_render_proofs()\n    for _attempt',
        '    for _attempt'),
    'N3 sweep on every call (no cache)': (
        '@cache\ndef discard_abandoned_render_proofs',
        '@lambda f: setattr(f, "cache_clear", lambda: None) or f\ndef discard_abandoned_render_proofs'),
    'N4 sweep ignores the owner lock': (
        '    return discard_abandoned_scratch(tempfile.gettempdir(), RENDER_PROOF_PREFIX)\n',
        '    import shutil\n    from common.scratch import own_folders\n    found = [p for p in own_folders(tempfile.gettempdir(), RENDER_PROOF_PREFIX) if (p / ".serving-owner").exists()]\n    for p in found: shutil.rmtree(p)\n    return found\n'),
    'N5 owner lock released at creation': (
        '            directory = scratch.path\n',
        '            directory = scratch.path\n            os.close(scratch.owner); scratch.owner = os.open(os.devnull, os.O_RDONLY)\n'),
}

results = []
try:
    for name, (old, new) in MUTANTS.items():
        assert ORIGINAL.count(old) == 1, name
        TARGET.write_text(ORIGINAL.replace(old, new, 1))
        proc = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', TEST],
                              cwd=WT, capture_output=True, text=True)
        tail = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else proc.stderr[-200:]
        verdict = 'KILLED' if proc.returncode else 'SURVIVED'
        results.append(f'{name}: {verdict} ({tail})')
        print(results[-1], flush=True)
finally:
    TARGET.write_text(ORIGINAL)
print('restored:', TARGET.read_text() == ORIGINAL)
