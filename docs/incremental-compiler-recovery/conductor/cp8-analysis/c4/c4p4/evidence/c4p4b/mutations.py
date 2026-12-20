#!/usr/bin/env python3
"""C4p-4b protection-off proofs (seed discarded by Sphinx is acknowledged natively).

Copies the working tree's tools/, build_files/, tests/ and top-level config into a
scratch copy, applies one mutant at a time there, runs the named tests, and
records KILLED/SURVIVED. The main checkout is only read. cleanup() moves the
copy to the trash directory (rm is not used).
Usage: mutations.py REPO WORK OUT.txt
"""
import shutil, subprocess, sys, time
from pathlib import Path

REPO, WORK, OUT = map(Path, sys.argv[1:4])
PY = '/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3'
MUTANTS = [
    ('C4p-4b run_sphinx: the seed-discarded record is ignored', 'tools/translations/render_acknowledgement.py',
     'is_seed_discarded = recovering and (directory / SEED_DISCARDED_FILENAME).is_file()',
     'is_seed_discarded = False',
     ['tests/translations/test_mihr_older_env_version_pins.py::test_a_pending_generation_over_an_older_pin_is_acknowledged_natively']),
    ('C4p-4b _start_render: a discarded seed is not recorded', 'build_files/extensions/i18n_shards.py',
     'is_seed_discarded = bool(os.environ.get(NATIVE_SEED)) and app.fresh_env_used',
     'is_seed_discarded = False',
     ['tests/translations/test_mihr_older_env_version_pins.py::test_a_pending_generation_over_an_older_pin_is_acknowledged_natively']),
]
copy = WORK / f'mutcopy-{int(time.time())}'


def cleanup():
    trash = WORK / 'trash'
    if copy.exists():
        trash.mkdir(parents=True, exist_ok=True)
        shutil.move(str(copy), str(trash / copy.name))


def run(tests):
    r = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', *tests], cwd=copy,
                       capture_output=True, text=True)
    return r.returncode, r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-300:]


try:
    copy.mkdir(parents=True)
    for name in ('tools', 'build_files', 'tests'):
        shutil.copytree(REPO / name, copy / name, ignore=shutil.ignore_patterns('__pycache__', 'po_db', 'po_copies'))
    for name in ('conftest.py', 'pyproject.toml', 'pytest.ini', 'setup.cfg'):
        if (REPO / name).is_file():
            shutil.copy2(REPO / name, copy / name)
    lines = []
    for label, rel, old, new, tests in MUTANTS:
        path = copy / rel
        original = path.read_text()
        assert original.count(old) == 1, label
        rc0, tail0 = run(tests)
        path.write_text(original.replace(old, new))
        rc1, tail1 = run(tests)
        path.write_text(original)
        verdict = 'KILLED' if rc0 == 0 and rc1 != 0 else 'SURVIVED' if rc0 == 0 else 'BASELINE-FAILS'
        lines.append(f'{verdict}  {label}\n  unmutated: rc={rc0} {tail0}\n  mutated:   rc={rc1} {tail1}')
    OUT.write_text('\n'.join(lines) + '\n')
    print('\n'.join(lines))
finally:
    cleanup()
