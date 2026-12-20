"""C5b protection-off mutants, run only in the disposable worktree given as argv[1] (detached f75f32827 + patch)."""
import subprocess, sys
from pathlib import Path
WT = Path(sys.argv[1]).resolve()
assert 'scratchpad/cp8/c5b/mutwt' in str(WT), WT
PY = '/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3'
SAS = 'tools/resources/sphinx_static_assets.py'
BC = 'tools/common/build_config.py'
EQ = 'tests/resources/test_sphinx_static_assets.py'
ARCH = 'tests/architecture/test_architecture.py'
MC = ['tests/resources/test_managed_command.py', 'tests/resources/test_client_configuration_publication.py']
MUTANTS = [
    ('M1 run_native without no_intersphinx', SAS, 'ConfigInput.NO_INTERSPHINX: True', 'ConfigInput.NO_INTERSPHINX: False', [EQ]),
    ('M2 run_native/main live=True', SAS, '{ConfigInput.LIVE: False,', '{ConfigInput.LIVE: True,', [EQ]),
    ('M3 run_native keeps the caller build_root', SAS, 'derive(build_root=scratch,', 'derive(', [EQ]),
    ('M4 prepare_actual refusal removed', SAS, "    if config.project_root != repo:\n", "    if False:\n", [EQ]),
    ('M5 run_native builder check removed', SAS, "    if config.builder != HTML_BUILDER_NAME:\n", "    if False:\n", [EQ]),
    ('M6 derive language guard removed (outside)', BC, 'if not languages or not languages <= set(self.language_codes):',
     'if not languages:', [EQ]),
    ('M7 main without the policy', SAS, 'build_root=managed_root(repo),\n                                                     **BUILD_LOCAL)',
     'build_root=managed_root(repo))', [EQ]),
    ('M8 configure() defined again', SAS, '\ndef input_key(', '\ndef configure(repo, root, codes):\n    return None\n\n\ndef input_key(', [ARCH]),
    ('M9 resources imports the launcher again', SAS, '\ndef input_key(',
     '\ndef _probe():\n    import launcher\n    return launcher.resolve\n\n\ndef input_key(', [ARCH]),
    ('M10 qualified retired matching off', ARCH, '_RETIRED_IN_MODULE = _retired_by_module(RETIRED_SYMBOLS)', '_RETIRED_IN_MODULE = {}', [ARCH]),
    ('S1 derive accepts an empty/None language list', BC, 'if not languages or not languages <= set(self.language_codes):',
     'if languages and not languages <= set(self.language_codes):', [EQ]),
    ('S2 derive accepts any override', BC, '        if refused:\n            raise BuildConfigError(f"derive takes',
     '        if False:\n            raise BuildConfigError(f"derive takes', [EQ]),
    ('S6 missing qualified owner not reported', ARCH, '            if separator and owner not in graph.modules]',
     '            if False]', [ARCH]),
    ('R1 run_managed passes None', 'tools/resources/managed_command.py', 'report=prepare_fn(repo,codes,config,', 'report=prepare_fn(repo,codes,None,', MC),
    ('R2 run_live passes None', 'tools/livehtml/watcher.py', 'return prepare_actual(repo,codes,config,', 'return prepare_actual(repo,codes,None,',
     ['tests/livehtml/test_watcher.py']),
    ('R6 no TEST_MODE default in _from_stored_inputs', BC, '        inputs.setdefault(ConfigInput.TEST_MODE, False)\n', '', [EQ, 'tests/build_config']),
    ('R9 every language keyed from English', SAS, "values={c:config.sphinx_values(c) for c in codes}",
     "values={c:config.sphinx_values(codes[0]) for c in codes}", [EQ]),
]
for name, rel, old, new, tests in MUTANTS:
    path = WT / rel
    original = path.read_text()
    assert original.count(old) == 1, (name, original.count(old))
    path.write_text(original.replace(old, new))
    try:
        proc = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', *tests], cwd=WT,
                              capture_output=True, text=True)
        tail = proc.stdout.strip().splitlines()[-1]
        failed = [l for l in proc.stdout.splitlines() if l.startswith('FAILED')]
        print(f'{name}: {"KILLED" if proc.returncode else "SURVIVED"} ({tail})')
        for line in failed[:4]:
            print('   ', line)
    finally:
        path.write_text(original)
proc = subprocess.run(['git', 'diff'], cwd=WT, capture_output=True, text=True)
print('worktree restored to the patch:', proc.stdout == (Path(__file__).parent / 'patch.patch').read_text())
