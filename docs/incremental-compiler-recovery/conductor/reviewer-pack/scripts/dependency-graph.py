"""Internal import graph of a Manual tree: records, module edges, SCCs, elementary cycles, private uses.

Usage::

    python3 dependency-graph.py [ROOT]          # ROOT: a checkout or a ``git archive`` export (default: this checkout)

Reproduces the counts of ``cp8-analysis/report-cycles-ab537aa5.md`` on an export of
ab537aa55 (``git archive ab537aa55 tools build_files manual/conf.py | tar -x -C ROOT``)
and the private-name count of the C2 notes. Standard library only. The graph is the
one the permanent check uses: the walker is ``tests/architecture/test_architecture.py``,
loaded from this checkout, so the measurement and the check cannot drift apart.
"""

from __future__ import annotations

from collections import Counter, defaultdict
import importlib.util
from pathlib import Path
import sys

CHECKOUT = Path(__file__).resolve().parents[5]
_CHECK_PATH = CHECKOUT / 'tests' / 'architecture' / 'test_architecture.py'
_spec = importlib.util.spec_from_file_location('architecture_check', _CHECK_PATH)
if _spec is None or _spec.loader is None:
    raise ImportError(f'Cannot load the architecture check from {_CHECK_PATH}')
check = sys.modules[_spec.name] = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)


def elementary_cycles(pairs, component) -> list[list[str]]:
    """Every elementary cycle inside one SCC (each reported once, from its smallest module)."""
    members = sorted(component)
    order = {name: i for i, name in enumerate(members)}
    adjacency = defaultdict(list)
    for a, b in sorted(pairs):
        if a in order and b in order:
            adjacency[a].append(b)
    cycles = []
    for start in members:
        path, on_path = [start], {start}
        stack = [iter(adjacency[start])]
        while stack:
            for following in stack[-1]:
                if order[following] < order[start]:
                    continue
                if following == start:
                    cycles.append(list(path))
                elif following not in on_path:
                    path.append(following)
                    on_path.add(following)
                    stack.append(iter(adjacency[following]))
                    break
            else:
                stack.pop()
                on_path.discard(path.pop())
    return cycles


def main(root: Path) -> None:
    graph = check.build_graph(root)
    kinds = Counter(edge.kind for edge in graph.edges)
    runtime, top = graph.pairs(), graph.pairs({check.TOP})
    print(f'{len(graph.modules)} modules')
    print(f'import records: {len(graph.edges) + len(graph.unresolved_dynamic)} '
          f'({", ".join(f"{kind} {count}" for kind, count in sorted(kinds.items()))}, '
          f'dynamic with a computed name {len(graph.unresolved_dynamic)})')
    print(f'module edges: runtime {len(runtime)}, top-level {len(top)}')
    print(f'top-level SCCs: {[len(c) for c in check.strongly_connected(top)]}')
    for component in check.strongly_connected(runtime):
        cycles = elementary_cycles(runtime, component)
        lengths = Counter(len(cycle) for cycle in cycles)
        print(f'runtime SCC of {len(component)} modules: {len(cycles)} elementary cycles '
              f'(lengths {min(lengths)}-{max(lengths)}), {lengths[2]} two-module')
        print('    ' + ', '.join(component))
    uses = check.private_uses(graph)
    print(f'private cross-module name uses: {len(uses)} '
          f'({len({(src, dst, name) for src, _, dst, name in uses})} distinct names)')
    for src, line, dst, name in uses:
        print(f'    {graph.modules[src].as_posix()}:{line} {dst}.{name}')


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else CHECKOUT)
