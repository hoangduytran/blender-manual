# CP8 C5 LOG-CHK: pre-commit review (on 5260af70e + L3e r3 + L3f r3)

## Revision 3: the review's notes, on e980f5a5c + L3e r5 + L3f r5 (`chk4`)
- **N1:** `test_i_every_module_level_logging_function_is_a_root_call` pins the whole `_LOGGING_ROOT_CALLS` set and
  plants one call of each name. NC9 (review R4: the set reduced to `info`, `warning`, `error`, `log`) fails it.
- **N2:** `test_i_a_logging_import_late_and_deep_in_a_module_is_found` plants `import logging as late_logging` in a
  method, after 40 statements, followed by a root call. A root call is found only through the import, unlike
  `basicConfig`, which is matched by attribute. NC10 (review R6: the import pass reads half the nodes) fails it.
- **N3:** the "Not detectable here" list in the docstring adds `logging` bound only by `import logging.handlers`,
  and, as a false positive, a parameter or local that shadows a name imported by `from logging import info`.
- **N4:** recorded under Remains. It stays an open item, which the Conductor adds to §Q.
- **Negative controls:** 10 of 10 fail (`chk4nc`). The script's nested-definition slip in the first run was
  corrected before the recorded run.
- **Patch:** 1 file, +135/−12. **Collected:** 1681 (1676 + 5). **Architecture report:** no PROBLEM line.

### Remains (revision 3; it replaces the earlier entry)
```
Remains, and why:  the forms listed as not detectable (attribute-held loggers, getattr/importlib, Logger("x"),
                   logging.root used to log, sphinx.util.logging through sphinx/util attributes, logging bound only
                   by import logging.handlers; the shadowed-parameter false positive): reviews cover them.
                   OPEN (review N4): L3b review N5, the load sensitivity of test_runs_quickly, is not addressed by
                   LOG-CHK. It is handled by the serialised runner (run-suite.sh, R74-1/R75-1) and LG-1, and the
                   Conductor tracks it in §Q.
```
- **check_prints (auditor R78-2).** All four increments were rescanned with one checker,
  `.cursor/skills/translation-workflow/check_prints.py`, from the main checkout. `../check_prints_record.zsh` writes
  a header into each record: root, HEAD, uncommitted count and the checker's sha256. Each scan ran from the
  worktree root with explicit paths `tools build_files manual/conf.py`.

  | Tree (worktree) | Record | ERROR | WARN | legitimate |
  |---|---|---|---|---|
  | e980f5a5c, clean (`basee980`) | `L3e/check_prints-base-e980f5a5c.txt` | 28 | 83 | 172 |
  | + L3e (`e6`) | `L3e/check_prints-L3e.txt` | 4 | 83 | 172 |
  | + L3f (`f5`) | `L3f/check_prints-L3f.txt` | 0 | 81 | 172 |
  | + LOG-CHK (`chk4`) | `LOG-CHK/check_prints-LOG-CHK.txt` | 0 | 81 | 172 |
  | + L3g (`g4`) | `L3g/check_prints-L3g.txt` | 0 | 81 | 172 |

  **Why the reviewer saw 28/83/172 on the stack.** With no path arguments, the checker scans its defaults under
  its own repository, which `_find_repo_root(Path(__file__))` resolves to the main checkout, whatever the working
  directory. So the run scanned the main checkout at e980f5a5c, which is the base.
  - `L3g/check_prints-L3g-checker-defaults.txt` (run in `g4` without paths) and
    `L3g/check_prints-main-checkout-defaults.txt` are identical to the clean-base scan, apart from the path
    prefix.
  - The 28 errors are the base's: in `serve_docs`, the `debug_log` definition and its 23 calls (24), which L3e
    retires; and `index_builder`'s 4 prints, which L3f converts. This confirms the auditor's reading. None is
    a real error in the stack.
  - **A caveat for every run:** the checker always computes the Sphinx side from its own repository's
    `manual/conf.py` import closure, not from the scanned tree's. Here the two have the same code tree (e980f5a5c).
  - My earlier records passed `conf.py`, which does not exist at the root and was silently skipped. The figures
    are the same with `manual/conf.py`.


## Revision 2: rebased onto 9aa951936 (L3c-3) + L3e r4 + L3f r4 (offsets only)
- The patch is regenerated in `chk3`. Only the line numbers in its hunk headers changed.
- **Negative controls:** 8 of 8 fail. NC6 now finds the assignment pass by its pattern instead of a fixed line
  number. The fixed number missed after the rebase ("MUTATION DID NOT APPLY" on the first rerun), so it was
  rewritten, and NC6 fails again.
- **check_prints:** 0/81/172. **Architecture report:** no PROBLEM line, so the real tree, with C5e-1, is still
  clean. **Collected:** 1679 = 1676 + 3.
- **Full suite:** the Conductor runs the exact-commit suite.

- **Rebased** from 0639a9e6f + F2 + L3e r2 + L3f r2 to 5260af70e + L3e r3 + L3f r3 (worktrees `chk2` and `chk2nc`). The
  patch is byte-identical, the 8 negative controls were rerun there and all 8 fail again, and the full suite runs
  through `run-suite.sh`.

- **Architecture:** `architecture-review.md`, written before the code.
- **Scan of the real tree:** `scan.txt`. No module outside conf's closure obtains a Sphinx logger, and no module
  calls the root functions.
- **Patch:** `patch.patch`, `tests/architecture/test_architecture.py` only, +107/−12 against L3f.

## 1. Complete diff read
- **Docstring, check i:**
  - the root-call rule;
  - the converse of LR-1;
  - the "Not detectable here" list extended with FN1/FN2, FN3, FN5 and FN6 (L3b N2).
- **`_LOGGING_ROOT_CALLS`:** `debug info warning warn error exception critical log`.
- **`_LoggingNames`:**
  - `root_calls`, the names imported from `logging` (not `logging.config`);
  - `is_root_call`: a level function on a Name bound to `logging`, or an imported name;
  - `is_config` returns True for a root call.
  - `logger.info(...)` on a logger object is not a root call. The test pins that, including a parameter and a
    `getLogger(...)` result.
- **`logging_sites`:**
  - `stdlib` = getLogger or a root call, used for the Sphinx side and for exempt modules;
  - the new `sphinx_logger` kind: a Sphinx `getLogger` outside the closure, in a module no exemption covers.
    Exempt modules keep the single V5 problem.
- **`logging_violations`:** the new message, and the docstring says "the Sphinx logger in Sphinx and only there".
- **Tests:**
  - `test_i_module_level_logging_calls_configure_and_obtain_the_root_logger`;
  - `test_i_a_sphinx_logger_outside_sphinx_fails`;
  - `test_i_a_logger_assigned_late_and_deep_in_a_module_is_found`.

## 2. Inventory
- **Architecture report:** identical to L3f's (`arch-report-chk.txt`). The real tree is clean.
- **Timing of the architecture report** (3 runs each, at a load of 4–5): base 1.52/1.54/1.63 s, LOG-CHK
  1.61/1.69/1.80 s. That is within noise, about +0.1 s.
  - This is indicative only. It was taken before auditor R75-1, outside `run-locked.sh measure`, at a load above
    2.5. If the reviewer needs the figure, it should be re-measured in `measure` mode.
- **check_prints:** not affected, since it is a test-only change.
- **pyflakes:** clean. The two lines over 120 characters (2180, 2306) predate this change.

### 3a. Code-retirement audit
```
Introduced:        _LOGGING_ROOT_CALLS; _LoggingNames.root_calls, is_root_call; the sphinx_logger site kind and its
                   message; 3 tests.
Superseded:        nothing: the rules are extended inside the existing single pass.
Removed:           nothing.
Remains, and why:  the forms listed as not detectable (reviews cover them).
Temporary or experimental code remaining:  none.
Permanent behavioural coverage preserved:  yes; added as listed.
Unnecessary complexity or duplication:  none.
```

## 4. Validation
1. **Full suite** (`full.txt`, complete output, `uptime` before and after): not run by me: the Conductor runs the exact-commit suite (R74-1).
2. **Negative controls** (`negative-controls.txt`, `nc_logchk.zsh`, on chknc): 8 of 8 fail as required, and every
   mutation was reverted.

   | NC | Failing test |
   |---|---|
   | NC1 root calls not configuration | the root-call test |
   | NC2 root calls not a stdlib logger on the Sphinx side | the root-call test |
   | NC3 root calls not a logger in an exempt module | the root-call test |
   | NC4 the Sphinx-outside rule removed | the Sphinx-outside test |
   | NC5 the rule inverted | the real tree (`test_i_logging`) and 5 negative-control tests |
   | NC6 R66 R5: half the nodes in the assignment pass | the late-assignment test |
   | NC7 no imported-name form | the root-call test |
   | NC8 the rule also reports exempt modules | the Sphinx-outside test |

## 5. Independent review
Due. Points to check:
- the root-call predicate's precision: `logging.config` names are in `modules`, but they have no level functions;
- that exempt modules are not double-reported;
- whether NC6's mutant should also cover the first pass (the imports).
