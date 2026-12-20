"""R66-1: the trimmed analysis gives the same results as the base on the real tree, check by check, and its time.
argv: worktree, repetitions. The base module is the a57f6de0c file, loaded from basecopy/ against the same tree."""
import importlib.util, os, statistics, sys, time
from pathlib import Path
W = Path(sys.argv[1]).resolve(); N = int(sys.argv[2]); os.chdir(W)
sys.path.insert(0, str(W / 'tests' / 'architecture'))
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m; spec.loader.exec_module(m); return m
after = load('arch_after', W / 'tests/architecture/test_architecture.py')
base = load('arch_base', Path(__file__).parent / 'basecopy/test_architecture_base.py')
base.ROOT = after.ROOT
def results(A):
    g = A.build_graph(A.ROOT)
    r = {'cycles': A.cycle_violations(g), 'missing': A.missing_module_violations(g), 'layers': A.layer_violations(g),
         'private': A.private_violations(g), 'infrastructure': A.infrastructure_violations(g),
         'po_io': A.po_io_violations(g), 'switches': A.switch_violations(g),
         'retired': A.retired_symbol_violations(g) + A.retired_list_violations() + A.retired_owner_violations(g),
         'logging': A.logging_violations(g),
         # the raw records behind the checks, not only their (empty) violation lists
         'module_reads': sorted(A.module_reads(g)), 'private_uses': sorted(A.private_uses(g)),
         'infrastructure_sites': A.infrastructure_sites(g), 'logging_sites': {k: dict(v) for k, v in A.logging_sites(g).items()},
         'named_namespaces': {k: (v[0], sorted(v[1]) if v[1] else v[1]) for k, v in A._named_namespaces(g).items()}}
    return r
rb, ra = results(base), results(after)
for k in rb:
    print(f'{k:22} identical={rb[k] == ra[k]}  size={len(rb[k]) if hasattr(rb[k], "__len__") else "-"}')
print('ALL IDENTICAL:', rb == ra)
def timed(A):
    t = time.perf_counter(); g = A.build_graph(A.ROOT)
    (A.cycle_violations(g), A.missing_module_violations(g), A.layer_violations(g), A.private_violations(g),
     A.infrastructure_violations(g), A.po_io_violations(g), A.switch_violations(g), A.retired_symbol_violations(g),
     A.retired_list_violations(), A.retired_owner_violations(g), A.logging_violations(g))
    return time.perf_counter() - t
print('load before:', os.getloadavg())
ts = {'base': [], 'after': []}
for _ in range(N):
    ts['base'].append(timed(base)); ts['after'].append(timed(after))
print('load after:', os.getloadavg())
for k, xs in ts.items():
    print(f'{k:5} median {statistics.median(xs):.3f} s  min {min(xs):.3f}  max {max(xs):.3f}  n={N}')
print(f'gain of medians: {(1 - statistics.median(ts["after"]) / statistics.median(ts["base"])) * 100:.1f} %')
