"""M10 negative control: check g refuses the two names M10 retires, and accepted them before."""
import importlib.util, shutil, subprocess, sys, tempfile
from pathlib import Path
W = Path('/private/tmp/claude-501/s/796286061145/scratchpad/cp8/m10/wt')
spec = importlib.util.spec_from_file_location('arch', W / 'tests/architecture/test_architecture.py')
arch = sys.modules['arch'] = importlib.util.module_from_spec(spec); spec.loader.exec_module(arch)
names = {'BF_STAGE7_SECTION_DIRTY', 'BF_LIVEHTML_ENVIRONMENT_GIT_COMPACT'}
print('retired now:', sorted(names & arch.retired_switches(W)), '| documented now:', sorted(names & arch.documented_switches(W)),
      '| documented count:', len(arch.documented_switches(W)))
for label, text in (('after M10', (W / arch.SWITCH_INVENTORY).read_text()),
                    ('before M10 (HEAD)', subprocess.run(['git', '-C', str(W), 'show', 'HEAD:' + str(arch.SWITCH_INVENTORY)],
                                                         capture_output=True, text=True, check=True).stdout)):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / 'tools').mkdir()
        (root / 'tools/flags.py').write_text("A = 'BF_STAGE7_SECTION_DIRTY'\nB = 'BF_LIVEHTML_ENVIRONMENT_GIT_COMPACT'\n")
        (root / arch.SWITCH_INVENTORY).parent.mkdir(parents=True)
        (root / arch.SWITCH_INVENTORY).write_text(text)
        print(label, arch.switch_violations(arch.build_graph(root)))
