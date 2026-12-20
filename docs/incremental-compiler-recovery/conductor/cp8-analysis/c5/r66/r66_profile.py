"""R66-1: profile the architecture analysis of test_runs_quickly (read-only measurement).

argv: worktree, mode ('timing' | 'counts' | 'cprofile'), repetitions. Mirrors setUpClass exactly."""
import ast, collections, cProfile, io, os, pstats, statistics, sys, time
from pathlib import Path
W = Path(sys.argv[1]).resolve(); MODE = sys.argv[2]; N = int(sys.argv[3])
os.chdir(W); sys.path.insert(0, str(W / 'tests' / 'architecture'))
import test_architecture as A

CHECKS = [
    ('build_graph', lambda g: A.build_graph()),
    ('cycles', lambda g: A.cycle_violations(g)), ('missing', lambda g: A.missing_module_violations(g)),
    ('layers', lambda g: A.layer_violations(g)), ('private', lambda g: A.private_violations(g)),
    ('infrastructure', lambda g: A.infrastructure_violations(g)), ('po_io', lambda g: A.po_io_violations(g)),
    ('switches', lambda g: A.switch_violations(g)),
    ('retired_symbol', lambda g: A.retired_symbol_violations(g)), ('retired_list', lambda g: A.retired_list_violations()),
    ('retired_owner', lambda g: A.retired_owner_violations(g)), ('logging', lambda g: A.logging_violations(g)),
]

def run_once(times=None):
    g = None
    total = time.perf_counter()
    for name, fn in CHECKS:
        t = time.perf_counter()
        out = fn(g)
        if name == 'build_graph':
            g = out
        if times is not None:
            times[name].append(time.perf_counter() - t)
    if times is not None:
        times['TOTAL'].append(time.perf_counter() - total)
    return g

print(f'load: {os.getloadavg()}  python {sys.version.split()[0]}  worktree {W.name}')
if MODE == 'timing':
    run_once()  # warm the import and file caches
    times = collections.defaultdict(list)
    for _ in range(N):
        run_once(times)
    tot = statistics.median(times['TOTAL'])
    for name in [c[0] for c in CHECKS] + ['TOTAL']:
        xs = times[name]
        print(f'{name:16} median {statistics.median(xs)*1000:8.1f} ms  min {min(xs)*1000:8.1f}  '
              f'max {max(xs)*1000:8.1f}  share {statistics.median(xs)/tot*100:5.1f} %')
elif MODE == 'counts':
    parses = collections.Counter(); reads = collections.Counter(); walks = collections.Counter(); nodes = collections.Counter()
    real_parse, real_read, real_walk = ast.parse, Path.read_text, ast.walk
    current = ['?']
    def parse(source, filename='<unknown>', *a, **k):
        parses[(current[0], str(filename))] += 1
        return real_parse(source, filename, *a, **k)
    def read_text(self, *a, **k):
        reads[(current[0], str(self))] += 1
        return real_read(self, *a, **k)
    def walk(node):
        walks[current[0]] += 1
        for n in real_walk(node):
            nodes[current[0]] += 1
            yield n
    ast.parse, Path.read_text, ast.walk = parse, read_text, walk
    A.ast.parse = parse; A.ast.walk = walk
    g = None
    for name, fn in CHECKS:
        current[0] = name
        out = fn(g)
        if name == 'build_graph':
            g = out
    ast.parse, Path.read_text, ast.walk = real_parse, real_read, real_walk
    per_file = collections.Counter(f for (_, f) in parses)
    print(f'modules in graph: {len(g.modules)}; ast.parse calls: {sum(parses.values())}; distinct sources parsed: {len(per_file)}')
    print('files parsed more than once:', sum(1 for c in per_file.values() if c > 1),
          [(f.split("/")[-1], c) for f, c in per_file.most_common(5) if c > 1])
    by_check = collections.Counter(); [by_check.update({c: n}) for (c, _), n in parses.items()]
    print('ast.parse by check:', dict(by_check))
    rb = collections.Counter(); [rb.update({c: n}) for (c, _), n in reads.items()]
    print('Path.read_text by check:', dict(rb), 'distinct files read:', len({f for (_, f) in reads}))
    print('ast.walk calls by check:', dict(walks))
    print('AST nodes visited by check:', dict(nodes), 'total', sum(nodes.values()))
    print('nodes in all graph trees (one full walk):', sum(1 for t in g.trees.values() for _ in real_walk(t)))
else:
    run_once()
    prof = cProfile.Profile(); prof.enable(); run_once(); prof.disable()
    s = io.StringIO(); p = pstats.Stats(prof, stream=s).sort_stats('cumulative'); p.print_stats(35)
    s2 = io.StringIO(); pstats.Stats(prof, stream=s2).sort_stats('tottime').print_stats(25)
    print(s.getvalue()); print(s2.getvalue())
