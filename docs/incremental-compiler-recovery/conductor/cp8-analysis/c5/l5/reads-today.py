"""S2 check: module_reads, check c and check h on today's tree, with and without the L5 fixes (argv: base wt, fixed wt)."""
import sys, importlib.util
from pathlib import Path
def load(root):
    spec = importlib.util.spec_from_file_location(f'ta_{len(sys.modules)}', Path(root, 'tests/architecture/test_architecture.py'))
    m = importlib.util.module_from_spec(spec); sys.modules[spec.name] = m; spec.loader.exec_module(m); return m
for label, root in (('base (argv[1])', sys.argv[1]), ('L5 with fixes', sys.argv[2])):
    m = load(root); g = m.build_graph(Path(sys.argv[2]))   # the same (fixed) tree, read by each version of the checker
    reads = m.module_reads(g)
    ext = [r for r in reads if r[2].startswith('ext.')]
    print(label, '| reads:', len(reads), '| through ext.*:', len(ext), '| check c:', m.private_violations(g),
          '| check h:', m.retired_symbol_violations(g), '| retired:', len(m.RETIRED_SYMBOLS), m.RETIRED_SYMBOLS_FLOOR)
