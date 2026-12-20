# C5 logging L3f: architecture review (written before the code)

- **Scope:**
  - LOG-2 (the "environment Git unavailable" message printed three times) by the Conductor's ruling (b);
  - the L3c review's N5 (`index_builder`'s four `print()` calls), to be decided here.
- **Base:** d8c2bdacb + L3c (`../L3c/patch.patch`, bc72eb2d…) + L3e (`../L3e/patch.patch`, 45e01a3c…), both staged
  in the worktree index. The L3f patch is the unstaged diff on top. Commit order: L3c, L3d, L3e, then L3f. L3f
  touches no file that L3d touches.
- **Worktrees:** `$S/cp8/logimpl/l3f` (work) and `l3fnc` (negative controls).
- **Avoided region:** C5e-1 (the lifecycle lane) edits `prewarmed_sphinx.py:44–45`, its imports. L3f edits only
  `:588–589`, 540 lines away, and adds no import.

## 1. LOG-2, ruling (b)
**Today**
- `environment_authority.report_bootstrap_failure` prints the message twice:
  - `f'{level}: {message}'` to stderr;
  - `message` to stdout.
- `prewarmed_sphinx.py:589` prints the same text a third way, from the renderer, when `for_language(config, code)`
  raises.

**Ruling (b), as given:**
- the stdout line stays, as the contract line, marked `# stdout-contract`, naming its consumer
  `tests/conductor/soak.py:431` (`'environment Git unavailable' in log`);
- the stderr copy is removed;
- the print at `prewarmed_sphinx.py:589` is removed;
- `tests/translations/test_environment_git_startup.py` changes with it.

**Consumers, by grep** of `*.py`, `*.sh`, the Makefile and `*.bat` for "Git unavailable":
- `soak.py:431` is the only reader outside the tests;
- the four tests in `test_environment_git_startup.py` read it, through `err.startswith('LEVEL: …')` and
  `'…' in out`.

**Two consequences of the ruling, checked before coding and reported to the Conductor:**
1. **The severity goes.** The stderr copy is the only one carrying ERROR (authoritative after startup) or WARNING
   (mirror mode). The stdout contract line has no level, so after (b) an authoritative failure after startup and a
   mirror-mode warning print the same bare line.
   - Behaviour does not change: authoritative startup still raises `EnvironmentGitStartupError`.
   - Only the label is lost. The ruling accepts this as written.
   - A one-line alternative within (b): keep a single stdout line, `f'{level}: {message}'`. It would still satisfy
     `soak.py:431`, which matches a substring. I implement the ruling as given and offer this as an option.
2. **`prewarmed_sphinx.py:589` is a duplicate in all but one path.**
   - `for_language` is just the `EnvironmentGit` constructor, whose inputs are the configured private parent, the
     checkout, the build root and the code. The watcher's `environment_authority.bootstrap` calls the same
     `for_language(config, code)` under the same `config.environment_git`, and `report_bootstrap_failure` reports
     its failure. So the renderer's line repeats a failure that the watcher also reports.
   - **The exception:** a guarded language whose receipt pin is present. `bootstrap` then opens `store_for_pin`,
     with the pin's parent, and never calls `for_language`. If the configured parent is unusable but the pin's
     parent works, only the renderer's line reported the configured-parent failure, and it now goes.
   - The renderer then runs without environment Git for that language. That is today's behaviour, now silent.
   - This is recorded as a risk (F-R1), not changed: the ruling removes the line.

**Not a Sphinx record.** No `_logger` call is added. The L3-R2 precondition holds: no renderer record becomes a
Sphinx warning.

## 2. N5: `index_builder`'s four `print()` calls. Decision: **convert them to `_logger.info`**
- **Where they are:**
  - `UNCHANGED_INDEX_MESSAGE` ("SEARCH unchanged; index not written") ×2;
  - "SEARCH inputs parsed from PO (compiler projection unavailable)";
  - "SEARCH inputs reused from compiler".
  - All four are inside `build_compiled_index.prepare`.
- **Who runs them:** only `_main` calls `build_compiled_index`. `_main` is the `--compiled` CLI, run as a child by
  the launcher (`cmd_search_index`), the watcher (`watcher.py:1318`, `run_child`) and `po_watcher._rebuild_index`.
  `_main` calls `configure_process_logging()` first, so INFO is shown in that process, on stderr in `LOG_FORMAT`.
- **Consumers:** none. `git grep` over `*.py`, `*.sh`, `*.zsh`, `*.js`, the Makefile and `*.bat` finds no reader of
  these texts or of `UNCHANGED_INDEX_MESSAGE` outside `index_builder`.
  - They appear only in archived evidence logs under `docs/…/reviewer-pack/data/`: build logs, and the
    "last_lines" diagnostic snippets of `partition-interrupt.json`. Those are historical and are not re-parsed.
  - `test_search_invalidation_native.py` reads the child's stdout, but for `"scanned"` and
    `"full_metadata_scan"`, which come from other output.
  - So they are diagnostics, not contracts. By the approved architecture, a diagnostic goes to the logger, not to
    stdout.
- **Logger:** `index_builder` is on the Sphinx side and keeps its Sphinx adapter (LR-1). INFO cannot fail `-W` (S1),
  and `build_compiled_index` is not reached from Sphinx anyway.
- **Level:** INFO, so the lines stay visible by default, as today. They are once-per-index-run, not per request.
- **Channel change:** stdout becomes stderr, with the record prefix, in the child's output. The watcher and the
  launcher pass the child's output through, so the text stays in the merged session log.
- `UNCHANGED_INDEX_MESSAGE` stays a module constant: the docstring names it, and the record uses it.
- `check_prints`: the four WARNs on `index_builder` go.

## 3. Tests
- **`test_environment_git_startup.py`** (4 tests change):
  - the failure prints exactly one line, on stdout, `LiveHTML environment Git unavailable for <code>: <exc>`;
  - stderr is empty, in both modes and at both stages;
  - the authoritative-startup raise is unchanged.
- **`prewarmed_sphinx`:** the renderer's `for_language` failure prints nothing. The setup function is large, so
  the test is a source-level assertion on the AST: no print of that text remains in `prewarmed_sphinx`. That, and
  the full suite, are the coverage.
- **`index_builder`:** `build_compiled_index` on an unchanged acknowledged index logs INFO "SEARCH unchanged; index
  not written" and prints nothing on stdout. A real child run through `tests/test_logging_cli_and_search.py`'s
  helpers would need a compiled receipt, so I reuse the fixture of `test_search_invalidation_native.py` if it can
  be done cheaply. Otherwise, the test monkeypatches `prepare`'s inputs. To be decided while writing.
- **Negative controls:**
  - the stderr copy restored;
  - the stdout contract line removed;
  - the `# stdout-contract` marker removed (`check_prints` classification);
  - the `prewarmed_sphinx` print restored;
  - an `index_builder` message back to `print`;
  - an `index_builder` message at DEBUG.

## Risks
- **F-R1:** the guarded-pin path above loses its only report of an unusable configured parent. Raised with the
  Conductor; it can be undone by a one-line restore.
- **F-R2:** severity is no longer printed for LOG-2. Raised with the Conductor; the alternative is above.
- **F-R3:** the C5e-1 collision. Avoided: L3f edits lines 588–589 only.

## Addendum: the Conductor's rulings on this record (received before the code was finished)
1. **Keep the severity.** The single stdout line is `f'{level}: {message}'`, marked `# stdout-contract` with
   `tests/conductor/soak.py:431` named as the consumer.
   - Consumers checked with `git grep -n "Git unavailable"` over the whole tree, excluding `docs`. The only readers:
     - `soak.py:431`, a substring match (`'environment Git unavailable' in log`), not anchored;
     - `test_environment_git_startup.py`, whose `err.startswith('LEVEL: …')` assertions move to stdout.
   - No acceptance or soak script anchors at the line start. So F-R2 is closed: the severity stays.
   - Tests pin both levels as exact single lines on stdout with an empty stderr, and a negative control swaps the
     levels.
2. **No silent loss.** `prewarmed_sphinx.py:589` is not removed. It becomes `_logger.warning(…, exc_info=exc)` on a
   new stdlib logger.
   - `prewarmed_sphinx` is not on the Sphinx side: check i's `sphinx_side_modules` does not contain it, so LR-1
     gives it a stdlib logger. Its `__main__` calls `configure_process_logging()` first.
   - The record is emitted before any `Sphinx` object exists, and it goes to the process handler, not through
     Sphinx's warning stream, so it cannot count as a Sphinx warning.
   - In the common path it duplicates the watcher's line. That is a known, accepted duplicate: losing the pin-path
     report would be worse. F-R1 is closed by this ruling.
   - The edit adds `import logging` at `:12`, `_logger` at new `:52–54` (after `RENDERER_TIMEOUT_SECONDS`, outside a
     3-line context of `:44–45`), and the record at new `:593–596`. The `import logging` line shifts `:44–45` down by one; no edited line overlaps that region (not checked against C5e-1's patch, which I do not have).
3. **N5: converting the prints is accepted.** Reviewer V1 is recorded: `check_prints` must be run from the worktree
   root. Run from elsewhere it misses the Sphinx-side classification.
