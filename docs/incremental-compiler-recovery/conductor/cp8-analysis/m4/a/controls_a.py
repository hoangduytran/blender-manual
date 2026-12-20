"""M4-a negative controls: each mutation in the disposable worktree MUT must make its test fail.

Usage: controls_a.py MUT OUT. Every mutated file is restored from the bytes read before the mutation
(cleanup in ``finally``), so the worktree is left as it was.
"""
from pathlib import Path
import subprocess
import sys

MUT, OUT = Path(sys.argv[1]), Path(sys.argv[2])
PY = sys.executable
BC = 'tools/common/build_config.py'
MUTATIONS = [
    ('A1a destructive-options rule removed', BC,
     "        if any(option in DESTRUCTIVE_SERVER_OPTIONS for option in config.server.extra_serve_opts):\n"
     "            raise ValueError('Destructive server options not allowed in live coordinator')\n", "",
     'tests/build_config/test_managed_build_options.py'),
    ('A1b environment-Git-needs-managed rule removed', BC,
     "        if config.environment_git and not self.managed:\n"
     "            raise ValueError('Private environment Git requires managed LiveHTML')\n", "",
     'tests/build_config/test_managed_build_options.py'),
    ('A1c authoritative-needs-MIHR rule removed', BC,
     "        if config.environment_git_authoritative and not self.mihr:\n"
     "            raise ValueError('Authoritative environment Git requires managed MIHR')\n", "",
     'tests/build_config/test_managed_build_options.py'),
    ('A1d run_live no longer validates', 'tools/livehtml/watcher.py', "    options.validate(config)\n", "",
     'tests/livehtml/test_live_validation.py'),
    ('A2 mihr without managed', BC, "mihr=managed and is_on(ENV_LIVEHTML_MIHR)", "mihr=is_on(ENV_LIVEHTML_MIHR)",
     'tests/build_config/test_managed_build_options.py'),
    ('A3 partition without a serving process', 'tools/translations/mihr_multi_render.py',
     "    return bool(endpoint and not single_early_page)", "    return not single_early_page",
     'tests/translations/test_mihr_partition.py::test_without_a_serving_process_the_whole_generation_stays_native'),
    ('A4 retired switch read again (check g)', BC, "class ManagedBuildOptions:\n",
     "class ManagedBuildOptions:\n    _planted = 'BF_SHARED_STAGE5D'\n",
     'tests/architecture/test_architecture.py::ArchitectureTests::test_g_switches'),
    ('A5 retired symbol defined again (check h)', BC, "DESTRUCTIVE_SERVER_OPTIONS = frozenset(",
     "SHARED_STAGE6 = 'shared'\nDESTRUCTIVE_SERVER_OPTIONS = frozenset(",
     'tests/architecture/test_architecture.py::ArchitectureTests::test_h_retired_symbols'),
]

lines = []
for label, rel, old, new, test in MUTATIONS:
    path = MUT / rel
    original = path.read_bytes()
    try:
        text = original.decode()
        assert text.count(old) == 1, (label, 'anchor not unique')
        path.write_text(text.replace(old, new))
        result = subprocess.run([PY, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', test], cwd=MUT,
                                capture_output=True, text=True)
        tail = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else result.stderr[-200:]
        verdict = 'KILLED' if result.returncode else 'SURVIVED'
        lines.append(f'{verdict:8} {label}: rc={result.returncode} {tail}')
    finally:
        path.write_bytes(original)
    print(lines[-1], flush=True)
OUT.write_text('\n'.join(lines) + '\n')
