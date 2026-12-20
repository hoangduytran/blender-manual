#!/usr/bin/env python3
"""C4p-4c protection-off proofs (review-c4p4 S1-S3: discarded seed renders the fresh build; valid seed stays durable).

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
    ('review M1: stop whenever a seed is set (fresh_env_used dropped)', 'tools/translations/render_acknowledgement.py',
     'is_seed_discarded = bool(os.environ.get(NATIVE_SEED)) and app.fresh_env_used',
     'is_seed_discarded = bool(os.environ.get(NATIVE_SEED))',
     ['tests/translations/test_mihr_older_env_version_pins.py::test_a_valid_current_pin_stays_durable_through_recovery']),
    ('review M3: every seeded recovery re-rendered as the fresh build', 'tools/translations/render_acknowledgement.py',
     'is_seed_discarded = (authority.NATIVE_SEED in env and status == SEED_DISCARDED_STATUS\n                                 and marker.is_file())',
     'is_seed_discarded = authority.NATIVE_SEED in env',
     ['tests/translations/test_mihr_older_env_version_pins.py::test_a_valid_current_pin_stays_durable_through_recovery']),
    ('S1: the discarded-seed render keeps its filenames (no -a), as in C4p-4b', 'tools/translations/render_acknowledgement.py',
     'fresh_argv = [arg for arg in argv if arg not in filenames] + list(FULL_REBUILD_OPTIONS)',
     "fresh_argv = list(argv) + (['-E'] if filenames else list(FULL_REBUILD_OPTIONS))",
     ['tests/translations/test_mihr_older_env_version_pins.py::test_a_targeted_recovery_over_a_discarded_seed_writes_every_page']),
    ('S1: the child does not stop over a discarded seed', 'tools/translations/render_acknowledgement.py',
     '    raise SystemExit(SEED_DISCARDED_STATUS)\n',
     '    return\n',
     ['tests/translations/test_mihr_older_env_version_pins.py::test_a_pending_generation_over_an_older_pin_is_acknowledged_natively',
      'tests/translations/test_mihr_older_env_version_pins.py::test_a_targeted_recovery_over_a_discarded_seed_writes_every_page']),
    ('S1: the fresh build keeps the durable proof', 'tools/translations/render_acknowledgement.py',
     'dropped = {MIHR_DURABLE_RENDER, NATIVE_SEED, ENV_TRACKED_DOCUMENTS, ENV_SOURCE_EVENTS}',
     'dropped = {NATIVE_SEED, ENV_TRACKED_DOCUMENTS, ENV_SOURCE_EVENTS}',
     ['tests/translations/test_mihr_older_env_version_pins.py::test_a_targeted_recovery_over_a_discarded_seed_writes_every_page']),
    ('S3: the guard records no reason for its refusal', 'tools/translations/environment_authority.py',
     "            setattr(app, SEED_DISCARD_REASON_ATTR, f'the native recovery guard refused it: {refusal}')\n",
     '',
     ['tests/translations/test_mihr_older_env_version_pins.py::test_a_seed_the_guard_refuses_is_named_and_renders_the_fresh_build']),
    ('S3: Sphinx\'s load error is not recorded', 'tools/translations/environment_authority.py',
     "        if error is not None:\n            setattr(app, SEED_DISCARD_REASON_ATTR, f'Sphinx discarded it: {type(error).__name__}: {error}')\n",
     '',
     ['tests/translations/test_mihr_older_env_version_pins.py::test_a_targeted_recovery_over_a_discarded_seed_writes_every_page']),
    ('R35-2: Sphinx\'s load error is not recorded (pending-generation test)', 'tools/translations/environment_authority.py',
     "        if error is not None:\n            setattr(app, SEED_DISCARD_REASON_ATTR, f'Sphinx discarded it: {type(error).__name__}: {error}')\n",
     '',
     ['tests/translations/test_mihr_older_env_version_pins.py::test_a_pending_generation_over_an_older_pin_is_acknowledged_natively']),
    ('R35-1: no bound on the renders', 'tools/translations/render_acknowledgement.py',
     "    for _attempt in range(_RENDER_ATTEMPTS):\n",
     "    import itertools\n    for _attempt in itertools.count():\n",
     ['tests/translations/test_mihr_older_env_version_pins.py::test_a_recovery_renders_at_most_twice']),
    ('RET-2: the retired-symbol check finds nothing', 'tests/architecture/test_architecture.py',
     "for name in _names(node, docstrings) if _RETIRED_SYMBOL.fullmatch(name)]",
     "for name in _names(node, docstrings) if False]",
     ['tests/architecture/test_architecture.py::NegativeControls::test_h_a_retired_symbol_reintroduced_fails']),
    ('R37-1: the retired-list floor is not enforced', 'tests/architecture/test_architecture.py',
     "    problems = [] if len(symbols) >= floor else [",
     "    problems = [] if True else [",
     ['tests/architecture/test_architecture.py::NegativeControls::test_h_the_retired_list_never_shrinks']),
    ('C1: the PILL pattern needs a middle part again', 'tests/architecture/test_architecture.py',
     "    r'PILL_(?:\\w+_)?CSS_CLASS':", "    r'PILL_\\w+_CSS_CLASS':",
     ['tests/architecture/test_architecture.py::NegativeControls::test_h_a_retired_symbol_reintroduced_fails']),
    ('C2: keyword argument names are not read', 'tests/architecture/test_architecture.py',
     "        name = node.arg if isinstance(node, ast.keyword) else node.name",
     "        name = None if isinstance(node, ast.keyword) else node.name",
     ['tests/architecture/test_architecture.py::NegativeControls::test_h_every_binding_form_of_a_retired_name_fails']),
    ('C2: global and nonlocal names are not read', 'tests/architecture/test_architecture.py',
     "        return tuple(node.names)\n", "        return ()\n",
     ['tests/architecture/test_architecture.py::NegativeControls::test_h_every_binding_form_of_a_retired_name_fails']),
    ('strings: identifier string constants are not read', 'tests/architecture/test_architecture.py',
     "    return (node.value,) if is_identifier else ()", "    return ()",
     ['tests/architecture/test_architecture.py::NegativeControls::test_h_an_identifier_string_naming_a_retired_symbol_fails']),
    ('strings: docstrings are not excluded', 'tests/architecture/test_architecture.py',
     "                     and id(node) not in docstrings)", "                     )",
     ['tests/architecture/test_architecture.py::NegativeControls::test_h_history_in_strings_and_docstrings_is_not_a_symbol']),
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
    header = (f'Disposable copy (every mutant ran here; the main checkout was only read): {copy}\n'
              f'Copied from: {REPO} (tools/, build_files/, tests/ and the pytest configuration of the working tree '
              f'at HEAD {__import__("subprocess").run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()} plus patch5)\n'
              f'After the run cleanup() moved the copy to {WORK / "trash" / copy.name}\n\n')
    OUT.write_text(header + '\n'.join(lines) + '\n')
    print('\n'.join(lines))
finally:
    cleanup()
