# CP8 C5 F2: a failed bind reaches serve_docs' own error path (architecture record, written before the code)

- **Ruling:** Conductor option (a). This is a separate behaviour fix on 0639a9e6f, committed before logging L3e. It
  is not folded into a logging increment.
- **Worktrees:** `$S/cp8/logimpl/f2` (work) and `f2nc` (negative control), both detached at 0639a9e6f.

## Defect
`serve_docs.main` binds with `ThreadedHTTPServer((host, port), …)` inside `try: … except OSError`. That handler
reports "Cannot bind to %s:%s — %s" and exits with `ExitCode.FAILURE`. It never runs on a bind failure:

1. `ThreadedHTTPServer.__init__` calls `super().__init__(server_address, …)` first.
2. When `server_bind()` fails, `socketserver.TCPServer.__init__` calls `self.server_close()` and re-raises.
3. The override `ThreadedHTTPServer.server_close` calls `self._pool.shutdown(wait=True)`. But `_pool` is assigned
   only after `super().__init__` returns, so this raises `AttributeError: … no attribute '_pool'`.
4. The `AttributeError` (with the `OSError` chained as context) is not an `OSError`, so it passes `main`'s handler.
   The process dies with a traceback, and exit status 1 comes from the uncaught exception, not from `main`.

Reproduced on 0639a9e6f + L3e with `--host 192.0.2.1` (TEST-NET-1, `EADDRNOTAVAIL`).

**Root cause, from history (`git log -S"self._pool.shutdown"`):**
- **59931b4d1** (2026-06-20) introduced the order: `_pool` assigned after `super().__init__`, and a `server_close`
  that uses it.
- **cd46bfb0e** (2026-12-16) added `serving_owner` after `super().__init__`.
- **dfc780046** (2026-12-16) added `dom_streams`, also after it, and read it in `server_close`.
- My message to the Conductor named only the last two; the order itself dates from 59931b4d1.

## Fix
Assign `serving_owner`, `_pool` and `dom_streams` before `super().__init__`. This gives one ownership order: the
object's own state exists before the base class can call back into `server_close`. There is no `getattr` guard,
per the ruling.

**Robustness.** On a failed bind, `server_close` now shuts down an executor that has no thread yet (threads start
on first submit), so it returns at once.

**Behaviour change, and only this:** a bind failure now takes `main`'s `OSError` branch, which reports and exits
with `ExitCode.FAILURE` (1). The exit status is still 1, but now with a message instead of a traceback.
- On 0639a9e6f the message is a `debug_log` call, shown only under `BF_VERBOSE`.
- L3e makes it an ERROR record.

## Test (new `tests/search/test_serve_docs_bind_failure.py`)
- **Setup:** the real script runs as `make` runs it (no `PYTHONPATH`), with `--host 192.0.2.1`, a free port,
  `--langs en` and a `tmp_path` build root.
- **Assertions:** exit 1; no `AttributeError` and no `Traceback` on stderr; and, with `BF_VERBOSE=1` so that
  0639a9e6f's DEBUG shim prints, "Cannot bind to 192.0.2.1:<port>" appears on stderr. That shows `main`'s
  `OSError` path ran.
- **The `lsof` lookup:** with nothing listening, `lsof` finds no listener, so the `--kill`/`--restart` paths are
  not taken. That is the reviewer's S-4 point.
- **Skip condition:** if 192.0.2.1 is ever assignable on the host, the bind would succeed and the server would
  start. The test checks first, with a plain socket, that binding 192.0.2.1 fails, and skips otherwise.
- **Negative control:** restore the old order (`_pool` and `dom_streams` after `super().__init__`). The test must
  fail.
- **Later, in L3e:** L3e, stacked on F2, adds the ERROR-level assertion without `BF_VERBOSE`.
