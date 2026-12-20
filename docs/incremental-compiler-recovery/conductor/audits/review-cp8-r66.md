# Independent review: CP8 C5 R66-1 (one walk per module in the architecture analysis)

```
Scope:    uncommitted patch on a57f6de0c. Patch sha256 13106fc0ae4f195f…5fcaf, verified; the mirror in
          tests/project_files/c5-r66/ is identical. One file: tests/architecture/test_architecture.py.
          The origin, d8c2bdacb, adds only documentation on top of a57f6de0c (38 files, all .md or docs/).
Reviewer: independent lane. I used a fresh detached worktree, $S/cp8/r66-review/wt, with the patch applied,
          and removed it at the end. I did not use the author's compare.py, mutants.py or r66_profile.py.
Verdict:  ACCEPT. There is no blocking or should-fix finding; the notes below need no action.
```

## Method
1. **Results.** I loaded the base checker (from `a57f6de0c`) and the patched checker side by side. Each
   built its own graph of the same tree, and I compared the JSON-normalised output of all 19 analysis
   functions: every `*_violations`, plus `private_uses`, `module_reads`, `infrastructure_sites`,
   `logging_sites`, `project_logger_namespaces`, `_named_namespaces` and `all_violations`.
   - I did this on the real tree, and on a planted tree: the real tree plus
     `tools/common/planted_r66.py`. The planted module contains:
     - retired names in module, class and nested-function docstrings, which must stay excluded;
     - retired names in code, a lambda, an async function and a string key;
     - flat and package-path extension reads;
     - private reads through an alias and through `getattr`;
     - an undocumented `BF_` switch, `logging.basicConfig` and `getLogger`;
     - a bare `replace`, `os.replace`, `flock` and `git` subprocess calls, all inside nested classes and
       functions.
   - I compared the architecture report produced by the base and patched scripts.
2. **Walk order and identity.** I read every changed site and every remaining `ast.walk` or `ast.parse`
   in the file. I searched for any construction of `Graph(` outside `build_graph`, and for any change to
   a graph after it is built.
3. **Mutants.** I wrote my own versions of the author's 4 mutants and 6 more. They ran on
   `pytest tests/architecture -k "not runs_quickly"`, with the file restored afterwards (sha256 checked).
4. **Timing.** An alternating base/new harness ran the exact `setUpClass` sequence, in separate
   processes, 8 runs each. It started only once the 5-minute load was ≤ 10.
5. **Full suite.** From the repo root, with no path arguments, plus the collection count.

## Results

**1. Results are unchanged.**
- **Real tree:** all 19 functions give identical output (0 differences). Sizes: module_reads 287,
  private_uses 27, infrastructure_sites 3 kinds, logging_sites 6 kinds, project_logger_namespaces 9,
  and 0 violations.
- **Planted tree:** 0 differences, with non-empty results: 17 violations in `all_violations`
  (2 layer, 3 private, 5 infrastructure, 1 switch, 5 retired-symbol, 1 logging), 291 reads and 30
  private uses. The docstring exclusions behave identically at module, class and nested level.
- **Report:** the base and patched scripts produce byte-identical reports (51 lines), identical to the
  author's `report-after.txt`.

**2. Walk order, coverage and identity.**
- `Graph.nodes[m] = list(ast.walk(tree))` is the same sequence every replaced site walked before. Every
  replaced site used `ast.walk` (no `NodeVisitor` was replaced), so order and coverage are unchanged.
  Nested functions, classes, lambdas and async functions are all included, as the planted tree shows.
- `docstrings` holds node `id()`s. They are taken from the same `graph.trees[m]` objects that every
  consumer later walks. `_functions(tree)`, `_scoped_nodes(tree)` and `_is_git_command` all use
  `graph.trees`, and no tree is parsed again. Ids therefore stay valid, because the trees live as long
  as the graph.
- The only other `ast.parse` calls are the inventory parse in `_manual_extensions` and the stand-alone
  `test_d_the_rename_matcher`. Neither uses `Graph.docstrings`.
- Scope-aware traversals (`_functions`, `_scoped_nodes`) are correctly left as they were.

**3. Memoisation.**
- `Graph.reads` is a dataclass field that defaults to `None` on each instance. No state is shared
  between graphs, and no module-level cache exists.
- `Graph(` is constructed only in `build_graph`, so `nodes` and `docstrings` are always filled.
- Nothing changes a graph after `build_graph` returns. The `edges.append` and `imports.append` calls are
  all inside it, so the memo cannot go stale.
- Callers do not change the shared list: `private_uses` builds a new list, `retired_symbol_violations`
  takes a `set()`, and the test only iterates.
- Planted graphs built after the real graph got their own reads (291 against 287). A second call on the
  same graph returns an identical result.

**4. Mutants.** The test run deselects `test_runs_quickly`.

| Mutant | Result |
|---|---|
| A1 nodes are the top-level statements only (author M1) | KILLED (16 failures) |
| A2 module_reads memoised across graphs in a module global (M2) | KILLED (4) |
| A3 no docstrings recorded (M3) | KILLED (2) |
| A4 one module's nodes reused for every module (M4) | KILLED (17) |
| R1 the module docstring only (`_docstrings([tree])`) | KILLED (2: the d/f planted test and `test_h_history_in_strings_and_docstrings_is_not_a_symbol`) |
| R2 nodes skip function and class bodies | KILLED (10) |
| R3 nodes in reverse `ast.walk` order | SURVIVED (N1) |
| R4 memo set to an empty list | KILLED (5) |
| R5 check i's second pass (logger assignments) reads only half the nodes | SURVIVED (N2) |
| R6 switch check reads `tree.body` only | KILLED (3) |

**5. Timing.**
- Conditions: alternating base/new, separate processes, n = 8 each, 08:52 GMT. The 5-minute load was
  9.93 at start and 9.34 at the end, and stayed ≤ 9.82 for the whole run.
- **Base (a57f6de0c):** median 1.895 s (min 1.835, max 1.956).
- **R66:** median 0.994 s (min 0.966, max 1.002). That is **−47.5 %**, which agrees with the author's
  −44.8 % (at load 8).
- `TIME_LIMIT_SECONDS` is unchanged at 5.0.

**6. Full suite.**
- **1611 passed, 2 skipped** (the matrix opt-in and the re-wrap skip), 0 failed, exit 0, 319.3 s.
  `test_runs_quickly` passed in that run.
- **Collected: 1613.**

**7. Records.** The commit message and `pre-commit-review.md` carry all seven §3a fields. Their claims
match what I measured: report identical, raw records identical, mutants M1–M4 killed, no change to any
limit, and no parallel path. The "9 sites" counts call sites; module_reads and `_LoggingNames` each have
two loops. "Remains, and why" lists the L3b N1/N2 logic items, correctly kept out of a change that must
not alter logic.

## Findings
| ID | Severity | Where | Note |
|---|---|---|---|
| N1 | note | `NegativeControls`, generally | The tests do not pin walk order: R3 (reversed nodes) survives. This does not affect R66, which keeps `ast.walk` order exactly, as the identical raw outputs show. It does mean a future change of order would be caught only by output comparison, not by the tests. |
| N2 | note | `_LoggingNames.__init__` second pass, check i | Logger-assignment detection is not pinned for assignments late in a module: R5 survives. The gap existed before R66, because the same truncation of the old second `ast.walk` would also pass. A planted test whose logger assignment sits in a nested function after other code would close it. This belongs with the L3b N1/N2 check-i item, not in R66. |
| N3 | note | `missing_module_violations` → `_bound_names(graph.trees[dotted])` | One whole-tree `ast.walk` is left. It runs per import record of a package `__init__`, so it is small, and the commit's "every whole-module walk" is slightly broad. It could read `graph.nodes[dotted]`. No action is needed for R66. |
| N4 | note | `Graph` | Holding every node list (about 231k nodes) for the graph's life is a deliberate memory-for-time trade, and harmless for a test-only analysis. |

No blocking or should-fix findings. No conflicting instruction and no architectural blocker were found.

## Verdict
**ACCEPT.** R66-1 changes no check's results. It keeps walk order and node identity, scopes the memo to one
graph, kills all 4 of the author's mutants and 5 of my 6 (the 2 survivors are pre-existing test gaps,
notes N1 and N2), and roughly halves the analysis time at a 5-minute load ≤ 10.

Reviewer artefacts (scratch): `$S/cp8/r66-review/{cmp.py,mut.py,timeit.py,runtiming.sh,timing.txt,full.txt,rep-base.txt,rep-new.txt}`.
