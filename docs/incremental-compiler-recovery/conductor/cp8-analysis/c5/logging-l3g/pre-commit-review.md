# C5 logging L3g: pre-commit review (on 5260af70e + L3e r3 + L3f r3 + LOG-CHK)

## Revision 3: the review's S-1 and S-2, on e980f5a5c + L3e r5 + L3f r5 + LOG-CHK r3 (`g4`)
- **S-1:** the comment in `maintenance.py`, the message, this record and Remains are corrected.
  - `publish_search` returns False when its input was superseded: the compiler cache's `persist()` no longer owns
    the receipt (`token != self.token`), its PO is no longer current (`_is_current_input`), or the PO changed
    under the index.
  - Only a compact-mode `recovery.REPLAY_ERRORS` replay is a real failure. I/O errors and unsafe paths raise,
    and are then the watcher's failed batch.
  - The message now reads "did not complete (superseded or not current); its update is held until the next
    batch retries it".
- **S-2:** `test_the_publication_logger_is_the_modules_own_project_logger` asserts that the logger is named
  `livehtml.maintenance` and is a stdlib `Logger`. NC6 (review G11: the root logger) and NC7 (G6:
  `getLogger('maintenance')`) fail it.
- **N1**, recorded: no test asserts that the exception path logs nothing from `maintenance` (review G8 survives).
  The exception is the watcher's failed batch (L3d).
- **N2**, recorded: while the same update stays pending and keeps returning False, each `retry=True` batch logs one
  more WARNING. This is bounded by batches, and it ends when the update is superseded.
- **Negative controls:** 7 of 7 fail (`g4nc`). NC4's pattern follows the new message.
- **Patch:** 2 files, +87/−2 (was +78/−2). **Collected:** 1685 (1681 + 4). **Architecture report:** no PROBLEM
  line.

### Remains (revision 3; it replaces the earlier entry)
```
Remains, and why:  the record does not say which False case occurred: input superseded (most), or a compact-mode
                   replay error (a real failure). That would need publish to return a reason, a behaviour change.
                   G8 is not pinned (N1); there is one WARNING per retried batch while the update is pending (N2).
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


## Revision 2: rebased onto 9aa951936 (L3c-3) + L3e r4 + L3f r4 + LOG-CHK (byte-identical patch)
- **Negative controls:** 5 of 5 fail (`l3g3nc`).
- **check_prints:** 0/81/172. **Architecture report:** no PROBLEM line. **Collected:** 1682 = 1679 + 3.
- **Full suite:** the Conductor runs the exact-commit suite.

- **Rebased** to 5260af70e + L3e r3 + L3f r3 + LOG-CHK (worktrees `l3g2` and `l3g2nc`). The patch is byte-identical,
  the 5 negative controls were rerun there and all 5 fail again, and the full suite runs through `run-suite.sh`.

- **Architecture:** `architecture-review.md`, written before the code.
- **Consumers:** `consumers.txt`. Nothing parses the path.
- **Patch:** `patch.patch`, 2 files, +78/−2.

## 1. Complete diff read
- **`tools/livehtml/maintenance.py`:**
  - `import logging`, and `_logger = logging.getLogger(__name__)`. The module is not on the Sphinx side
    (`sphinx_side_modules`), so LR-1 calls for the stdlib logger.
  - In `step`'s `completed is False` and still-pending branch, before `blocked.add`, there is one
    `_logger.warning(...)`, with the language as its argument and a comment giving the reason.
  - The docstring says that `False` is logged as a WARNING.
- **`tests/livehtml/test_maintenance_logging.py`** (new, 3 tests):
  - a held `False`: exactly one WARNING, with the raw `msg`, the args and no `exc_info`; the language is
    blocked; `retry=True` resubmits the same update;
  - a superseded `False`: silent and not blocked. The pending update is replaced on the test (owning) thread
    before the result is collected, to respect the class's single-thread contract;
  - success: silent, and nothing stays pending.

## 2. Inventory
- **Architecture report:** identical to LOG-CHK's. The real tree is clean.
- **check_prints**, from the root: 0/81/172, unchanged, since no print was touched.
- **pyflakes:** clean. No line is over 120 characters.
- **stdout:** unchanged. The record goes to stderr through the process handler. `manual_warm_benchmark`'s
  `'WARNING:'` count does not match `LOG_FORMAT` records (L3e S-6), so the benchmark counters are unchanged.

### 3a. Code-retirement audit
```
Introduced:        livehtml.maintenance._logger and one WARNING; tests/livehtml/test_maintenance_logging.py.
Superseded:        the silent block of a pending publication that returned False.
Removed:           nothing else.
Remains, and why:  the record does not distinguish publish_search's two False cases (cache not installed; input
                   changed under the index): that needs publish to return a reason, a behaviour change.
Temporary or experimental code remaining:  none.
Permanent behavioural coverage preserved:  yes; added as listed.
Unnecessary complexity or duplication:  none.
```

## 4. Validation
1. **Full suite** (`full.txt`, complete output, `uptime` before and after): not run by me: the Conductor runs the exact-commit suite (R74-1).
2. **Negative controls** (`negative-controls.txt`, `nc_l3g.zsh`, on l3gnc): 5 of 5 fail as required, and every
   mutation was reverted.
   - NC1: the warning removed.
   - NC2: the warning at DEBUG.
   - NC3: a superseded `False` logs too.
   - NC4: `exc_info=True`.
   - NC5: the Sphinx adapter. This fails `test_i_logging` through LOG-CHK's new rule.
3. **`tests/livehtml/test_watcher.py`** passes with the change (56 passed together with the new tests), including
   `test_background_search_coalesces_rapid_po_events`, which takes the superseded-`False` path.

## 5. Independent review
Due. Points to check:
- the level for the benign case (input changed under the index): WARNING per the Conductor, or INFO;
- that no parser counts the record.
