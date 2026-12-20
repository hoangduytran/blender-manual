# CP8 C5 F2: pre-commit review (on 0639a9e6f)

- **Architecture:** `architecture-review.md`, written before the code (Conductor ruling (a): a separate increment
  before L3e).
- **Patch:** `patch.patch`, 2 files, +47/−1.

## 1. Complete diff read
- **`tools/serve_docs.py`, `ThreadedHTTPServer.__init__`:** `serving_owner`, `_pool` and `dom_streams` are assigned
  before `super().__init__(server_address, RequestHandlerClass)`, with a one-line comment giving the reason. There
  is no other change and no guard.
- **`tests/search/test_serve_docs_bind_failure.py`** (new, 1 test):
  - The real script runs without `PYTHONPATH` and with `BF_VERBOSE=1`, on a free port, `--host 192.0.2.1`,
    `--langs en` and a `tmp_path` build root.
  - It asserts exit 1, no `AttributeError` or `Traceback`, and "Cannot bind to 192.0.2.1:<port>" from `main`'s
    report.
  - It skips if that address can be bound on the host.

## 2. Inventory
- **Architecture report:** identical to the base (`arch-report-base.txt`, `arch-report-f2.txt`).
- **check_prints**, from the worktree root: 28/83/172 on both. No print was added or removed.
- **pyflakes:** clean.
- **Consumers:** none. The change only alters an exception path, and nothing matched the `AttributeError` before.

### 3a. Code-retirement audit
```
Introduced:        the ownership order in ThreadedHTTPServer.__init__; tests/search/test_serve_docs_bind_failure.py.
Superseded:        the construct-then-assign order that let server_close() run before _pool existed.
Removed:           nothing else.
Remains, and why:  the "Cannot bind" report is a DEBUG shim call until logging L3e makes it an ERROR record (and adds
                   the ERROR assertion without BF_VERBOSE).
Temporary or experimental code remaining:  none.
Permanent behavioural coverage preserved:  yes; added: a real failed bind exits 1 through main's report.
Unnecessary complexity or duplication:  none.
```

## 4. Validation
1. **Full suite** (`full.txt`, complete output, `uptime` before and after): **1631 passed + 2 skipped = 1633 collected**,
   exit 0. The base 0639a9e6f collects 1632 (`base-collect.txt`); the new test adds 1. The 5-minute load was 9.97 at
   the start and 32.52 at the end, because other lanes' runs started during it.
2. **Negative control** (`negative-controls.txt`, `nc_f2.zsh`, on f2nc = 0639a9e6f + patch): restoring the old
   order makes the test fail with `AttributeError: 'ThreadedHTTPServer' object has no attribute '_pool'`. The
   mutation is reverted.
3. **Existing serving tests:** `test_server_shutdown.py` and `test_serving_generation.py` pass with the new order
   (31 passed, together with the new test).

## 5. Independent review
Due. Points to check:
- the ownership order;
- that `server_close` on a constructed-but-unbound server shuts down an idle executor;
- that the new test cannot start a real server (the skip guard).

## Note on where these records were written
The macOS volume is case-insensitive, so `$S/cp8/logimpl/F2` and the worktree `$S/cp8/logimpl/f2` were the same
directory. These records were therefore first written inside the f2 worktree, as untracked files. They have since
been moved to `$S/cp8/logimpl/L3/F2`, and the negative control was rerun with its output there.
- `patch.patch` (`git diff`) and the full suite were unaffected. The records are not Python and sit at the worktree
  root, outside the collected `tests/` tree; the collect count is base + 1.
- The first mirror copy picked up 12 of the worktree's top-level files (CLAUDE.md, Makefile, the READMEs and
  others). They were moved out of `tests/project_files/c5-logging/F2/` to `$S/trash`.
