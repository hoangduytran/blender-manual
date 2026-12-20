# CP8 C5 R66-1: one walk per module in the architecture analysis: pre-commit review

- **Base:** a57f6de0c (C5h-0 4d6f37164 and logging L3b, committed locally). Worktree `R66/wt`, uncommitted.
- **Patch:** `patch.patch` (sha256 13106fc0ae4f195f) and `files.txt`. 1 file: `tests/architecture/test_architecture.py`
  +36/−21.
- **Architecture review:** `architecture-review.md` (profile, counts, prototype, proposal). The Conductor accepted
  it: `Graph.nodes` with one walk per module; `module_reads` and `_docstrings` computed once; limit stays 5.0;
  no check's logic changes; proof by a whole-report diff against the base.

## Changes

- `Graph` gains three fields:
  - `nodes`: every node of each module in `ast.walk` order;
  - `docstrings`: each module's docstring ids;
  - `reads`: `module_reads`, computed on first use.
- `build_graph` fills `nodes` and `docstrings` right after the parse, with one `ast.walk` per module.
- `module_reads(graph)` returns `graph.reads`, computing it once with `_module_reads`, its former body, which now
  iterates `graph.nodes`.
- `_docstrings(nodes)` and `_LoggingNames(nodes)` take the node list.
- The following read `graph.nodes` / `graph.docstrings` instead of walking: `infrastructure_sites`,
  `switch_violations`, `retired_symbol_violations`, `logging_sites`, `_named_namespaces`.
- Sub-tree walks are unchanged (`_is_type_checking`, `_top_level_names` on `__all__`, `_bound_names`), as are
  `_functions` and `_scoped_nodes`, which have their own walkers. `Iterable` is imported.

## §2 addition inventory

| Kind | Item | Why | Why not existing |
|---|---|---|---|
| Fields | `Graph.nodes`, `Graph.docstrings`, `Graph.reads` | one walk and one `module_reads` per run (R66-1) | `Graph.trees` held the ASTs, but every check re-walked them |
| Function | `_module_reads` | the body behind the memoising `module_reads` | it is the former `module_reads` body, unchanged except that it iterates `graph.nodes` |

No new module, check, allowlist entry, ceiling, constant or switch.

## Growth

+36/−21 (net +15), all in the test file: 7 lines of field declarations and comment, 5 for the memoising
`module_reads` wrapper, 2 docstrings, and the rest are one-for-one line replacements. It cannot be smaller
without losing either the per-graph memo (mutant M2) or the shared docstrings.

## Evidence

- **Whole-report diff** (`report-base-a57f6de0c.txt` vs `report-after.txt`, from `python3 -B
  tests/architecture/test_architecture.py .`): **byte-identical** (51 lines).
- **Check by check** (`compare.py`, `compare.txt`; the base file loaded from `basecopy/` against the same tree):
  - every check's violation list is identical (all empty on this tree);
  - so are the raw records behind them: `module_reads` (287), `private_uses` (27), `infrastructure_sites`,
    `logging_sites` and `_named_namespaces`.
- **Tests:** `test_architecture.py` 50 passed, including every planted-violation test of checks a–i.
- **Mutants** (`mutants.py`, `mutants.txt`): **4 of 4 killed**:
  - M1 `nodes` are the top-level statements only: 16 tests fail;
  - M2 `module_reads` memoised across graphs: 4 plant tests fail;
  - M3 no docstrings recorded: 2 fail (d/f plant, h docstring control);
  - M4 one module's nodes reused for all: 17 fail.
- **Time** (`compare.txt`, 5-minute load 8.1, alternating, n = 7): base median **2.392 s** → **1.319 s** (−44.8 %);
  max 2.763 → 1.607 s. This matches the prototype (−44.8 %).
- **Full tree** (`full.txt`, load in `full-load.txt`): **1611 passed, 2 skipped, 48 subtests; 1613 collected** (no test added or
  removed). The 2 skips are the known ones. 5-minute load 7.66 at the start and 19.15 at the end, because other
  suites started during the run; `test_runs_quickly` passed under that load.
- `pyflakes` on the file: clean.

## SCC table

The production graph is unchanged: only a test file changed. The architecture report is byte-identical (above).

## §3a code-retirement assessment

```
Introduced:   Graph.nodes, Graph.docstrings, Graph.reads; _module_reads (the former body of module_reads).
Superseded:   the repeated whole-module ast.walk (9 sites, about 14 walks per run) and the second module_reads.
Removed:      those walks and the repeated computation; no parallel path is kept.
Remains, and why: the L3b review's N1 (module-level logging.<level>() calls as configuration and getLogger
              violations) and N2 (list the undetectable forms in check i's docstring) change check i's logic,
              so they are their own architecture-check item, not part of a no-logic-change trim.
Temporary or experimental code remaining: none.
Permanent behavioural coverage preserved: yes; the 50 architecture tests pass unchanged.
Unnecessary complexity or duplication: none; one walk replaces fourteen.
```

## Lane check

L3b is committed (a57f6de0c), so this rebases on it. C5e-1 and the C5h refactor later edit only the data tables
of the same file; sequence them by commit.
