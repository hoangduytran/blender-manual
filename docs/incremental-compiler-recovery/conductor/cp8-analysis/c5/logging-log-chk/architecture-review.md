# CP8 C5 LOG-CHK: closing check i's gaps (architecture record, written before the code)

## Scope and base
- **Base:** 5260af70e (F2 committed) + L3e r3 + L3f r3, staged in `$S/cp8/logimpl/chk2` (first written on 0639a9e6f + F2 + L3e r2 + L3f r2). The
  negative controls run in `chknc`.
- **Files:** `tests/architecture/test_architecture.py` only. This is a checker increment: no production code
  changes, and the real tree must stay clean.
- **Items** (Conductor's LOG-CHK list):
  1. **L3b review N1 (FN4).** The module-level calls `logging.debug/info/warning/warn/error/exception/critical/
     log(...)`, through the module or imported by name, are both:
     - a **configuration**: they run `basicConfig()` when the root has no handler, so they are configuration sites
       under the existing rules (at import time; outside the owner);
     - **obtaining a stdlib logger** (the root): they are a `stdlib_logger` site in a Sphinx-side module (LR-1), and
       an `exempt_logger` site in an exempt module (V5).
  2. **L3b review N2.** The "Not detectable here" docstring list gains FN1/FN2 (`sphinx.util.logging` reached
     through `from sphinx import util` or `import sphinx.util`), FN3 (`logging.root` used as a logger to log, not to
     configure), FN5 (`logging.Logger("x")`) and FN6 (`logging.getLoggerClass()("x")`).
  3. **L3d review N1, the converse of LR-1.** A module outside conf's import closure that obtains a Sphinx logger
     (`sphinx.util.logging.getLogger`, in any form `_LoggingNames` recognises) fails. Such a module runs in
     processes that the owner configures. Under a live Sphinx application, its `sphinx.*` records would reach
     Sphinx's `-W` stream (L3f review N1). Exempt modules already fail on any logger (V5), so this rule does not
     report them a second time.
  4. **R66 review N2.** A planted test with logger assignments late in the module's node list:
     - a logger assigned in a method of a class nested in a function, after other code, then configured
       (`addHandler`) in the same scope;
     - the test fails when `_LoggingNames`' second pass (the assignments) reads only part of the nodes (R66 mutant
       R5: the first half).

## Current tree
I checked first (scan in `scan.txt`):
- no module outside the closure obtains a Sphinx logger;
- no module calls the module-level logging functions.

So the new rules need no baseline, no exception entries and no `CEILINGS` change, and the real tree stays clean.

## Design
- `_LoggingNames` gains `root_calls`: names bound by `from logging import info` and the like. It also gains one
  predicate, `is_root_call(call)`, which matches a level function through a stdlib `logging` module name, or a name
  bound to one.
  - `is_config` returns True for a root call.
  - `logging_sites` records a root call as a `stdlib_logger` site (Sphinx side) and as an `exempt_logger` site.
- `logging_sites` gains a `sphinx_logger` kind: `is_sphinx_get_logger` in a module outside `sphinx_side_modules`
  that no exemption covers.
  - `logging_violations` reports it in the same form as the stdlib-logger message, with the direction reversed.
  - The owner is not special-cased: it obtains no Sphinx logger.
- One walk and one names object per module, as before (R66-1); no second walker.
- The check-i docstring states the new rules and extends the "Not detectable here" list.

## Tests (planted trees through `self._tree`, like the existing check-i tests)
- **T1, root calls:**
  - `logging.info(...)` at import time and `from logging import warning as w; w(...)` in a function of a library
    module give "import time" and "outside the owner" problems;
  - `logging.error(...)` in a Sphinx-side module (index_builder) gives a stdlib-logger problem;
  - `logging.warning(...)` in an exempt module gives a "Logger obtained" problem;
  - a same-named method on another object (`log.info()` where `log` is not `logging`) is not counted.
- **T2, a Sphinx logger outside Sphinx:**
  - planted in `serve_docs` and `translations.prewarmed_sphinx` (two import forms): 2 problems;
  - the same in `search.index_builder` (Sphinx side): none;
  - in an exempt module: only the existing V5 problem.
- **T3, late assignments (R66 N2):** a module with a long run of earlier statements, then a function holding a
  class whose method assigns `_late = logging.getLogger("x")` and calls `_late.addHandler(...)`: one "outside the
  owner" problem in that scope.

## Negative controls (planned)
1. Root calls are no longer configuration (`is_config` ignores them).
2. Root calls are no longer a stdlib logger on the Sphinx side.
3. Root calls are no longer a logger in an exempt module.
4. The Sphinx-outside rule is removed.
5. The Sphinx-outside rule also covers the Sphinx side, inverted: then the real tree fails `test_i_logging`.
6. R66 R5: the second pass reads `nodes[:len(nodes) // 2]`.
7. `is_root_call` loses the imported-name form.

## Risks
- The analysis time (`test_runs_quickly`, 5 s): this adds one set lookup per call node, so the cost is negligible.
  I will compare the timing of the architecture report.
- False positives: `logging` rebound to something else. `is_module` already relies on import bindings, so a name
  that is not bound by `import logging` is not matched.
