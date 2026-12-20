"""R66-1 mutants: each must make tests/architecture/test_architecture.py fail. argv: worktree, python."""
import subprocess, sys
from pathlib import Path
W = Path(sys.argv[1]); PY = sys.argv[2]; F = W / 'tests/architecture/test_architecture.py'
CASES = [
    ('M1 nodes are the top-level statements only', 'nodes = graph.nodes[current] = list(ast.walk(tree))',
     'nodes = graph.nodes[current] = list(tree.body)'),
    ('M2 module_reads memoised across graphs', '    if graph.reads is None:\n        graph.reads = _module_reads(graph)\n    return graph.reads',
     '    global _MUTANT_READS\n    if "_MUTANT_READS" not in globals():\n        _MUTANT_READS = _module_reads(graph)\n    return _MUTANT_READS'),
    ('M3 no docstrings recorded', 'graph.docstrings[current] = _docstrings(nodes)', 'graph.docstrings[current] = set()'),
    ('M4 one module\'s nodes reused for every module', 'nodes = graph.nodes[current] = list(ast.walk(tree))',
     'nodes = graph.nodes[current] = next(iter(graph.nodes.values()), None) or list(ast.walk(tree))'),
]
original = F.read_text()
for name, old, new in CASES:
    assert original.count(old) == 1, name
    F.write_text(original.replace(old, new))
    try:
        r = subprocess.run([PY, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', str(F.relative_to(W))], cwd=W,
                           capture_output=True, text=True)
        failed = [l.split('::')[-1].split(' - ')[0] for l in r.stdout.splitlines() if l.startswith('FAILED')]
        print((name, 'KILLED' if r.returncode else 'SURVIVED', failed[:4], len(failed)), flush=True)
    finally:
        F.write_text(original)
print(subprocess.run(['git', 'status', '--short'], cwd=W, capture_output=True, text=True).stdout)
