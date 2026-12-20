# Independent review: CP8 C5 LOG-CHK (check i: root logging calls, Sphinx loggers outside Sphinx)

```
Scope:    L3/LOG-CHK/patch.patch sha256 3ebe02463a12acfa81c5e9f896c05cec5fd3a47cdc26e8c666a2e739e8811685 (verified).
          Stack: 5260af70e + L3e r3 (2a7b9eab…) + L3f r3 (84e3d88b…) + LOG-CHK + L3g (4a0f02b5…), every sha verified,
          applied with `git apply --3way` in my own detached worktree $S/cp8/review-logchk/wt (all applied cleanly).
          File: tests/architecture/test_architecture.py only (+107/−12).
Method:   read the whole diff, `_LoggingNames`, `logging_sites` and `logging_violations`; my own scan of the real tree
          (the graph: `is_root_call` / `is_sphinx_get_logger` on every Call of 131 modules, plus a grep over
          tools/, build_files/ and manual/); `sphinx_side_modules` membership; my own probes of `is_config`
          on edge cases; the author's 8 negative controls re-implemented, plus 12 mutants of my own, in an isolated
          copy ($S/cp8/review-logchk/mut-stack); the architecture report and check_prints, run from the worktree root on
          base (5260af70e + L3e + L3f) and on the stack; one full suite of the whole stack via run-suite.sh.
Rules:    .cursor/rules/*.mdc, independent-review, code-retirement, pre-commit-review §3a.
```

## Verdict

**Accept.** Nothing blocks and nothing needs fixing before the commit.
- The four items are implemented as recorded, inside the existing single walk: no second walker, no new baseline,
  exception or ceiling.
- The real tree is clean under the new rules.
- 8 of the author's 8 negative controls and 10 of my 12 mutants are killed. The two survivors are an equivalent mutant
  and a gap I record as a note (N2).

The notes below are for the next check-i increment.

## Findings

| id | sev | where | problem | evidence |
|---|---|---|---|---|
| N1 | note | `_LOGGING_ROOT_CALLS` / the root-call test | Only `info`, `warning`, `error` and `log` are pinned. My R4 (the set reduced to `{info, warning, error, log}`) **survives**. `debug`, `warn`, `exception` and `critical` could fall out unnoticed. | `mutants-logchk.txt` R4 |
| N2 | note | `_LoggingNames.__init__`, first pass (the imports) | The pre-commit review asked whether NC6 should cover the import pass too. My R6 (the import pass reads `nodes[:len(nodes)//2]`) **survives**: every planted `import logging` sits early in the BFS order. R6b (top-level statements only) is killed by 3 tests, so a function-level import is covered, but a *late* one is not. One planted late import (for example, inside the T3 method) would close this. | `mutants-logchk2.txt` |
| N3 | note | `_LoggingNames` | **False negative:** `import logging.handlers` binds `logging`, but only `logging` and `logging.config` are recorded, so `logging.info(...)` after `import logging.handlers` is not seen (probe: `is_config` → `[]`). This predates LOG-CHK (it hides `getLogger` too) and is absent from the "Not detectable here" list. **False positive:** `from logging import info` matches any call to a name `info` in the module, even a parameter that shadows it (probe: `def f(info): info("x")` → config). Neither occurs in the tree. | my probe |
| N4 | note | scope | The brief to me listed L3b review **N5** (the load-sensitive `test_runs_quickly`) among LOG-CHK's items. LOG-CHK's records do not claim it, and `test_runs_quickly` is unchanged. N5 is still open; it should go in the ledger, or in this commit's "Remains", so it is not lost. | the diff, L3b/review-logl3b.md l.155 |
| N5 | note | `logging_sites` | In an exempt module, a root call is reported twice: as a configuration outside the owner and as "Logger obtained" (the test filters on the second). For the Sphinx logger the record says, correctly, that the V5 problem is the only one. Both reports are true, so this is cosmetic. | test l.2075–2079 |

## 1. Correctness of each item

- **L3b N1, root calls.**
  - `is_root_call` matches `<logging-name>.<level>(...)` (a Name in `modules`) and `from logging import <level>`
    names (`root_calls`, `node.module == 'logging'` only).
  - `is_config` returns True for it first. In `logging_sites`, `stdlib` = `getLogger` or a root call feeds the
    Sphinx-side rule and the exempt rule.
  - A logger object's `.info` is not matched. My R1 (any `Name.info()` counts) is killed by the **real tree**
    (`test_i_logging`) as well as by the planted parameter, so the precision matters and it is pinned.
  - `logging.config` names are in `modules`, so `c.info()` would match for `import logging.config as c`. That
    attribute does not exist, so it cannot occur.
  - My R7 (the `from`-import form accepts `logging.config` too) survives for the same reason. It is equivalent:
    `logging.config` exports no level functions.
- **L3b N2, docstring.** FN1/FN2, FN3, FN5 and FN6 are now listed under "Not detectable here". This is accurate: my
  probes confirm that `logging.root.info` and `functools.partial(logging.info, …)` are not seen.
- **L3d N1 / L3f N1, the converse of LR-1.** A `sphinx_logger` site is `is_sphinx_get_logger` in a module outside
  `sphinx_side_modules` and not exempt. It covers both import forms. My R5 (attribute form only) and R10 (module
  scope only) are killed.
  - The rule runs over the same 131-module graph. On the real tree, `sites['sphinx_logger']` is empty.
  - The modules the earlier reviews named (`serve_docs`, `livehtml.watcher`, `livehtml.maintenance`,
    `translations.prewarmed_sphinx`) are all outside the closure (checked with `sphinx_side_modules`).
- **R66 N2.** T3 plants the assignment 3 scopes deep, after 40 statements. NC6 (half the nodes) and my R11
  (top-level statements only) are both killed by it.
- **Real tree:** `logging_violations(build_graph())` → `[]`, and no `is_root_call` hits. A grep over
  tools/, build_files/ and manual/ finds no `logging.<level>(` and no `from logging import <level>`. The tree has 130
  `.py` files in tools/ and build_files/; the graph has 131 modules, conf included.

## 2. Logging architecture

- This is a test-only change. The owner (`common.process_logging`) is unchanged.
- The new rules strengthen the approved architecture: Sphinx-side code uses `sphinx.util.logging`, non-Sphinx code
  uses stdlib loggers, and no module configures logging implicitly through a root call.
- Nothing is suppressed: no exception, baseline or ceiling entry was added (`CEILINGS` and the baselines are
  untouched in the diff).

## 3. Negative controls and mutants (`mutants-logchk.txt`, `mutants-logchk2.txt`)

| Mutant | Result | Killed by |
|---|---|---|
| A1 (NC1) root call not configuration | KILLED | root-call test |
| A2 (NC2) root call not stdlib on the Sphinx side | KILLED | root-call test |
| A3 (NC3) root call not a logger when exempt | KILLED | root-call test |
| A4 (NC4) Sphinx-outside rule removed | KILLED | Sphinx-outside test |
| A5 (NC5) rule inverted | KILLED | real tree `test_i_logging` |
| A6 (NC6) assignment pass reads half the nodes | KILLED | late-assignment test |
| A7 (NC7) no imported-name form | KILLED | root-call test |
| A8 (NC8) rule also on exempt modules | KILLED | Sphinx-outside test |
| R1 any `x.info()` is a root call | KILLED | real tree, `test_i_logging` |
| R2 `log` dropped | KILLED | root-call test |
| R3 `error` dropped | KILLED | root-call test |
| R4 `debug`/`warn`/`exception`/`critical` dropped | **SURVIVED** | N1 |
| R5 Sphinx-outside rule, attribute form only | KILLED | Sphinx-outside test |
| R6 import pass reads half the nodes | **SURVIVED** | N2 |
| R6b import pass, top-level statements only | KILLED | 3 tests |
| R7 `from logging.config import info` also counted | SURVIVED | equivalent (no such function) |
| R8 root call as configuration only through the module | KILLED | root-call test |
| R9 message says "inside Sphinx" | KILLED | Sphinx-outside test |
| R10 Sphinx-outside rule at module scope only | KILLED | Sphinx-outside test |
| R11 assignment pass, top-level statements only | KILLED | late-assignment test |

Every mutation was applied to the isolated copy, one at a time, and restored. The copy equals the worktree after the
runs (`diff -q`).

## 4. §3a fields (commit message)

- All seven fields are present and accurate.
- **Introduced** lists `_LOGGING_ROOT_CALLS`, `root_calls`/`is_root_call`, the site kind, its message and the 3 tests.
- **Superseded / Removed:** nothing. Correct: the rules are extended in place.
- **Remains** lists the not-detectable forms. N4 suggests adding L3b N5, or recording it in the ledger.
- **Duplication:** none. I confirmed that there is one walk and one names object per module.
- Code retirement: there are no shims and nothing is left over. The only new symbols are in use.

## 5. Gates

- **Focused:** `tests/architecture`, plus the two new logging test modules: 66 passed.
- **Architecture report:** base (5260af70e + L3e + L3f) and the stack are **identical**: 131 modules, 451/349 edges,
  the same 2 SCCs, 27 private uses (22 names).
- **check_prints** (`.cursor/skills/translation-workflow/check_prints.py --all`, run from the worktree root):
  identical on base and stack, `28 error(s), 83 warning(s), 172 legitimate print()`. These are the pre-existing
  counts; LOG-CHK touches no production code.
- **Full suite, whole stack** (LOG-CHK + L3g on L3e + L3f), via `run-suite.sh` (`full-stack.txt`):
  - 5260af70e with the 4 patches applied: uncommitted paths 12 (a patch-applied run, not an exact-commit run).
  - **1660 collected. Result: 1658 passed, 2 skipped (the known two), 0 failed**, 50 subtests passed, 220.3 s, exit 0.
  - Load average (1/5/15 min): 4.48/4.84/6.34 at the start (11:20), 5.95/5.88/6.47 at the end.
- **Timing:** not measured. The author's figure (+0.1 s) is self-described as indicative, and was taken outside
  `run-locked.sh measure`. `test_runs_quickly` passed in the suite.

## 6. Rebase to r2 (cf220e01…, on 9aa951936)

- `git diff --no-index` of the r1 patch I reviewed against r2, with hunk headers and index lines ignored, shows **no
  difference**: only offsets changed.
- The NC6 change is in `nc_logchk.zsh`: the mutation now matches the `for node in nodes:` line followed by
  `targets = node.targets`, instead of a line number. That is the same mutation as my A6.

Cleanup: worktrees removed; the copies are in `$S/trash`. I signalled no process.
