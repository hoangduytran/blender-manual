"""R66-1: measure a shared-walk trim *in memory* (no file is changed): the result must equal the unmodified run.

argv: worktree, repetitions. Arms, alternating: 'base' (as committed) and 'shared' (each module tree walked
once per run, the node list reused by every check; module_reads and _docstrings memoised per tree)."""
import ast, functools, os, statistics, sys, time
from pathlib import Path
W = Path(sys.argv[1]).resolve(); N = int(sys.argv[2])
os.chdir(W); sys.path.insert(0, str(W / 'tests' / 'architecture'))
import test_architecture as A

REAL_WALK, REAL_MODULE_READS, REAL_DOCSTRINGS = ast.walk, A.module_reads, A._docstrings

def run():
    t = time.perf_counter()
    g = A.build_graph()
    out = (A.cycle_violations(g) + A.missing_module_violations(g) + A.layer_violations(g) + A.private_violations(g)
           + A.infrastructure_violations(g) + A.po_io_violations(g) + A.switch_violations(g)
           + A.retired_symbol_violations(g) + A.retired_list_violations() + A.retired_owner_violations(g)
           + A.logging_violations(g))
    return time.perf_counter() - t, out

def shared_on():
    cache = {}
    def walk(node):
        if isinstance(node, ast.Module):
            nodes = cache.get(id(node))
            if nodes is None or nodes[0] is not node:
                nodes = cache[id(node)] = [node, list(REAL_WALK(node))]
            return iter(nodes[1])
        return REAL_WALK(node)
    A.ast.walk = walk   # the test module's ``ast`` is the global module: this patches ast.walk for the run
    memo = {}
    def by_identity(fn):
        def wrapper(arg):
            key = (fn, id(arg))
            if key not in memo or memo[key][0] is not arg:
                memo[key] = (arg, fn(arg))
            return memo[key][1]
        return wrapper
    A.module_reads = by_identity(REAL_MODULE_READS)
    A._docstrings = by_identity(REAL_DOCSTRINGS)

def shared_off():
    A.ast.walk = REAL_WALK; A.module_reads = REAL_MODULE_READS; A._docstrings = REAL_DOCSTRINGS

print(f'load before: {os.getloadavg()}')
run(); shared_on(); run(); shared_off()   # warm both
times = {'base': [], 'shared': []}; results = {}
for i in range(N):
    for arm in ('base', 'shared'):
        if arm == 'shared': shared_on()
        elapsed, out = run()
        shared_off()
        times[arm].append(elapsed); results.setdefault(arm, out)
        assert out == results[arm]
print(f'load after: {os.getloadavg()}')
print('results identical (base vs shared):', results['base'] == results['shared'], 'violations:', len(results['base']))
for arm, xs in times.items():
    print(f'{arm:6} median {statistics.median(xs):.3f} s  min {min(xs):.3f}  max {max(xs):.3f}  n={len(xs)}')
print(f'gain of medians: {(1 - statistics.median(times["shared"]) / statistics.median(times["base"])) * 100:.1f} %')
