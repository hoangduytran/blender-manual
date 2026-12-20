# CP8 C5 R66-1: the architecture analysis's time budget: profile and trim proposal (no code)

- **Auditor item:** R66-1. `test_runs_quickly` (`TIME_LIMIT_SECONDS = 5.0`) fails while other suites run.
  `TIME_LIMIT_SECONDS` stays.
- **Base:** 7d5993e13. Worktree `R66/wt`, clean; read-only plus measurement.
- **Scripts:**
  - `r66_profile.py` repeats `setUpClass` exactly, in three modes: `timing`, `counts` and `cprofile`.
  - `r66_trim_prototype.py` compares the committed analysis with an in-memory shared walk, alternating, and
    asserts that both produce the same result. No file is changed.
- **Code:** waits for logging L3b, which also edits `test_architecture.py` (check i, V5).

## 1. Load during the measurements

| Run | Load (1, 5, 15 min) |
|---|---|
| `timing-quiet.txt`, `prototype-quiet.txt`, `counts-quiet.txt` (08:26–08:27 UTC) | 3.24 / 9.45 / 17.22 → 2.92 / 8.60 / 16.55 (`quiet-load.txt`): 5-min ≤ 10, as ruled |
| `counts-loaded.txt`, `cprofile-loaded.txt`, first prototype | 33–44 / 24–30 / 24–27: kept for comparison only |

## 2. Where the time goes (quiet, n = 7, median; `timing-quiet.txt`)

| Step | ms | Share |
|---|---|---|
| `logging_violations` (check i: `logging_sites`, `_LoggingNames`, `_named_namespaces`, …) | 548 | 27.6 % |
| `infrastructure_violations` (check d/f: `infrastructure_sites`, `_functions`, `_docstrings`) | 442 | 22.3 % |
| `retired_symbol_violations` (check h, including a second `module_reads`) | 391 | 19.7 % |
| `build_graph` (read and parse 131 modules + conf, import visit) | 361 | 18.2 % |
| `private_violations` (check c: `module_reads`) | 162 | 8.1 % |
| `switch_violations` | 76 | 3.8 % |
| cycles, missing, layers, po_io, retired list/owner | < 4 together | 0.2 % |
| **Total** | **1984** (min 1887, max 2078) | |

On a quiet machine the analysis takes **about 2.0 s against the 5.0 s limit**. The 4.45–4.68 s reported in
C5h-0, and the failures, came from runs at loads of 12–45, when pytest-xdist workers and other agents' suites
shared the CPU. So the budget is not consumed by the code alone. It is consumed by **≈ 2.3 × slow-down under load**,
and every new check raises the base.

## 3. Parsing is already once; walking is not (`counts-quiet.txt`)

- `ast.parse`: **132 calls, 132 distinct sources, none parsed twice**. All calls are in `build_graph`, and
  `graph.trees` already shares the ASTs. "Parse each module once" therefore holds today and is not the remedy.
- `Path.read_text`: 132 in `build_graph`, plus 3 small inventory files in check `switches`.
- **`ast.walk` over whole module trees: about 14 full walks of the whole tree per run.** One full walk visits
  230 730 nodes; the run visits 3 252 596 nodes through `ast.walk`, i.e. ×14.1.

| Caller (whole-tree walks per module) | Walks |
|---|---|
| `module_reads`: 2 walks per call, called twice (`private_uses` :926 and `retired_symbol_violations` :1247) | 4 |
| `_docstrings`: called from `infrastructure_sites` :1083 and `retired_symbol_violations` :1245 | 2 |
| `_LoggingNames.__init__` :1285, :1299 | 2 |
| `logging_sites` :1380, :1381 | 2 |
| `infrastructure_sites` :1084 | 1 |
| `switch_violations` :1175 | 1 |
| `retired_symbol_violations` :1246 | 1 |
| `_named_namespaces` :1434 | 1 |

  `build_graph`'s own recursive `visit`, and the `_functions` / `_scoped_nodes` walkers, come on top.
- `cprofile-loaded.txt`: `ast.walk`, `iter_child_nodes` and `iter_fields` take ≈ 55 % of profiled time. The
  profile was taken under load, so it is used for proportions only.

## 4. Proposal: walk each module once per run, and compute the shared derivations once

1. **`Graph.nodes: dict[str, list[ast.AST]]`**, filled in `build_graph` from one `ast.walk(tree)` per module. Every
   whole-module `ast.walk(tree)` in the checks reads `graph.nodes[module]` instead (the 9 sites in §3).
   Sub-tree walks (`ast.walk(node.value)`, `ast.walk(test)`) stay as they are.
2. **`module_reads(graph)` computed once per graph.** Today it is called twice per run, and both calls walk
   twice. Keep it as a function and memoise it on the graph (a `Graph` field filled on first use), not in a global
   cache. The test that calls `module_reads` on a planted graph (:2090) still gets a fresh result for its own graph.
3. **`_docstrings` once per module** (`Graph.docstrings`, or derived from `graph.nodes` in the same pass).
4. **Unchanged:** every check's logic, every allowlist, `TIME_LIMIT_SECONDS`, the parse, and the number of
   modules discovered. No new module, file, cache on disk or dependency.

**Expected gain, measured on the prototype** (`prototype-quiet.txt`, n = 7, alternating, quiet): base median
**2.002 s** → shared **1.105 s**, i.e. **−44.8 %**, with identical results. Under the same slow-down factor as the
failing runs (×2.3), the analysis would take ≈ 2.5 s instead of ≈ 4.6 s, giving about 2 × headroom under the 5 s limit.
- The prototype implements items 1–3 by patching `ast.walk` for module roots and memoising `module_reads` and
  `_docstrings` by identity. The real change would read `graph.nodes` explicitly, without patching.
- The remaining ~1.1 s is `build_graph`'s parse and visit (≈ 0.36 s) plus each check's own per-node work.

## 5. Risks and controls

- **Order of nodes.** `ast.walk` is breadth-first. A list from one walk has the same order, so line-sorted
  outputs and first-match logic are unchanged.
- **A check that mutates a tree.** None does today; the prototype's identical results show it on this tree. A
  check that wrapped synthetic sub-trees (`build_graph`'s TYPE_CHECKING `ast.Module(body=[statement])`) is not a
  module root and keeps `ast.walk`.
- **Equality is shown on a clean tree only** (0 violations). The implementation must also pass every existing
  planted-violation test in `test_architecture.py` (49 tests, among them the check c/d/f/h/i plants), and a
  negative control: a planted violation found only by a node deep in a function body must still be reported
  (proves `graph.nodes` covers the whole tree).
- **Collision:** logging L3b edits `test_architecture.py` (check i). Land the trim after L3b. C5e-1 and C5h
  change only data tables there; sequence them by commit order.

## 6. Recommendation

Implement items 1–3 as one small increment after L3b. Report the before/after medians at 5-min load ≤ 10. Keep
`TIME_LIMIT_SECONDS = 5.0`.
