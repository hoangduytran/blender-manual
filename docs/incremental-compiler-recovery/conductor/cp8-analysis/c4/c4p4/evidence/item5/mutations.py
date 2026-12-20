#!/usr/bin/env python3
"""C4p-4 protection-off proofs (review-cp8-c4p3 S4, owner S2 test).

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
    ('S4-kbd: the :kbd: label keeps its trailing colon', 'build_files/extensions/repeatable_extract.py',
     'label = label.rstrip().removesuffix(_KBD_LABEL_SUFFIX).strip()', 'label = label.rstrip().strip()',
     ['tests/repeatable/test_repeatable_builder.py::test_record_hint_of_a_shortcut_uses_the_label_before_the_key']),
    ('S4-delim: _hint_row delimiter check removed', 'build_files/extensions/repeatable_json.py',
     '    if not is_delimited:\n        return None\n', '',
     ['tests/repeatable/test_reading_hints_export.py::test_a_hint_span_that_is_not_one_delimited_group_is_left_out']),
    ('S2-version: repeatable_builder env_version kept at 5', 'build_files/extensions/repeatable_builder.py',
     '"env_version": 6,', '"env_version": 5,',
     ['tests/translations/test_mihr_older_env_version_pins.py']),
    ('S2-prewarmed: _work accepts an environment of another version', 'tools/translations/prewarmed_sphinx.py',
     "            recovered = store.recover(environment_seed[PinKey.REVISION])\n            recovered.setup(self)\n",
     "            recovered = store.recover(environment_seed[PinKey.REVISION])\n"
     "            recovered.version = self.registry.get_envversion(self)\n            recovered.setup(self)\n",
     ['tests/translations/test_mihr_older_env_version_pins.py::test_a_renderer_refuses_a_receipt_pin_of_an_older_env_version[prewarmed]']),
    ('S2-english: _start_english accepts an environment of another version', 'tools/translations/prewarmed_sphinx.py',
     "            recovered = store.recover(seed[PinKey.REVISION])\n            recovered.setup(self)\n",
     "            recovered = store.recover(seed[PinKey.REVISION])\n"
     "            recovered.version = self.registry.get_envversion(self)\n            recovered.setup(self)\n",
     ['tests/translations/test_mihr_older_env_version_pins.py::test_a_renderer_refuses_a_receipt_pin_of_an_older_env_version[english]']),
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
