# Architecture review: CP8 C6-e r2 (base 0e105b8bc)

- Review r1 B1: `threading.active_count() == 1` cannot see execnet's raw `_thread` I/O thread in an xdist worker;
  the owner's suite runs `-n 4`, and the m4/a full run shows Python's OS-thread fork warning at all 3 sites.
- Options weighed:
  - (a) OS thread count before the fork (macOS `task_threads` via ctypes, or `ps -M`; Linux `/proc/self/status`).
    Under `-n 4` the count is > 1 at every site, so the guard would turn the 3 tests (12 nodes) into permanent
    failures of the owner's suite. Detecting the hazard is not removing it, and the count needs per-platform code.
  - (b) Run each forking test alone in a fresh interpreter without xdist. The fork then happens from a process
    with one OS thread, as in the renderer's dedicated worker; the warm-application fork and the kill points are
    unchanged. Chosen.
- Mechanism: one marker, `fresh_interpreter`, and two hooks in `tests/fresh_interpreter.py`
  (registered beside `mihr_fixture` in `tests/conftest.py`). For a marked test the hook re-runs the node with
  `python -m pytest -p no:xdist <nodeid>` under a 300 s limit and
  returns its result (pass, fail with its output, or skip with its reason). In that interpreter
  (`BF_TEST_FRESH_INTERPRETER=1`) the test runs in-process.
  - Python's own warning counts OS threads; in the fresh interpreter a second hook records it (`-W error` cannot
    fail it: os.fork discards the exception, review P2) and fails the test. The time
    limit turns a hung child into a failure instead of a hung worker.
  - The r1 single-thread assertions are dropped: blind to the hazard (B1, review P1: active_count 1, OS threads 2).
- Cost: the parent still sets up the test's fixtures before the hook (a small Sphinx build per node) and pays one
  pytest start per node (12 nodes). Accepted: the alternative hooks that skip setup reach into pytest internals.
- No production change. Prior art for forking in a fresh interpreter: `test_prewarmed_sphinx.py:25`,
  `test_render_acknowledgement_native.py:31` (inline `-c` sources).

## r3 (review r2: ACCEPT WITH FIXES; base cb9a9cbf2, the three lane commits on 7237f0349)
- B1: the child is started with `Popen(start_new_session=True)`; on a time-out the plugin kills the whole process
  group (`os.killpg(pid, SIGKILL)`), the hung forked grandchild included, then collects stdout and stderr; both
  are in the message.
- S1: `fresh_interpreter` with `xfail` is refused at collection (`pytest.UsageError`), naming the nodes.
- N1: the in-process mode is selected by the option `--fresh-interpreter-child`, which only the plugin passes;
  the environment variable is gone, so an exported variable cannot turn isolation off (and nothing inherits it).
- N3: a skip is read from the child's JUnit report (one test case, its only outcome `skipped`), not from the
  summary text.
- N2: the module docstring states what the child does not inherit (the parent's options) and that a setup or
  teardown error in the child is reported as a failure.
