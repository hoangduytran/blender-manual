#!/bin/zsh
# F1 negative controls by mutation, in the disposable worktree $F/mut only (never wt, never the main checkout).
# Each mutation starts from the F1 files of wt, changes one protection, runs the F1 tests, and must FAIL.
# cleanup(): restores mut's mutated files from wt. Nothing outside $F/mut and $F/nc is written.
set -u
F=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/f1
M=$F/mut; WT=$F/wt; OUT=$F/nc; mkdir -p $OUT
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
FILES=(tools/livehtml/watcher.py tools/launcher.py tools/livehtml/shutdown_signals.py tools/livehtml/source_snapshots.py tests/livehtml/test_shutdown_signals.py tests/livehtml/test_live_session_ownership.py tests/livehtml/test_source_snapshots.py tests/translations/test_render_acknowledgement_native.py)
restore() { for f in $FILES; do cp -p $WT/$f $M/$f; done }
trap restore EXIT
TESTS=(tests/livehtml/test_shutdown_signals.py tests/livehtml/test_source_snapshots.py tests/translations/test_render_acknowledgement_native.py::NativeRenderTests::test_a_render_stopped_by_the_session_stop_request_is_never_acknowledged)
mutate() {   # mutate ID PYTHON-EDIT-SCRIPT
  local id=$1 edit=$2
  restore
  if [[ $id == M1-old-behaviour ]]; then   # the base's watcher, launcher and snapshots; F1's tests and new module
    for f in tools/livehtml/watcher.py tools/launcher.py tools/livehtml/source_snapshots.py; do git -C $M show HEAD:$f > $M/$f; done
  else
    $PY -c "$edit" $M || { echo "$id: mutation did not apply" | tee -a $OUT/summary.txt; return; }
  fi
  diff -ruN -x __pycache__ $WT/tools $M/tools > $OUT/$id.diff.txt   # the whole mutation, against wt (N5)
  (cd $M && $PY -m pytest -q -p no:cacheprovider -n 4 $TESTS) > $OUT/$id.txt 2>&1
  local rc=$? last=$(tail -1 $OUT/$id.txt)
  echo "$id rc=$rc ${last}" | tee -a $OUT/summary.txt
}
: > $OUT/summary.txt
EDIT='import sys, pathlib
def edit(rel, old, new):
    p = pathlib.Path(sys.argv[1]) / rel; s = p.read_text()
    assert s.count(old) == 1, (rel, old); p.write_text(s.replace(old, new))
'
SS=tools/livehtml/shutdown_signals.py
W=tools/livehtml/watcher.py
mutate M0-unmutated "$EDIT"
mutate M1-old-behaviour ""
mutate M2-handlers-not-restored "$EDIT
edit('$SS', 'signal.signal(signum, signal.SIG_DFL if handler is None else handler)', 'pass')"
mutate M3-event-not-set "$EDIT
edit('$SS', '        if is_first:\n            requested.set()\n        elif', '        if')"
mutate M4-ack-on-interrupt "$EDIT
edit('tools/launcher.py', '    return process.returncode\n\n\ndef run(', '    return 0 if stop is not None and stop.is_set() else process.returncode\n\n\ndef run(')
edit('tools/launcher.py', '                terminate_all([process])\n        status = process.returncode\n', '                terminate_all([process])\n        status = 0 if stop.is_set() else process.returncode\n')"
mutate M5-server-without-owner "$EDIT
edit('$W', 'argv = [*argv, ServeOption.EXTERNAL_WATCH.value, ServeOption.SERVING_OWNER.value, str(os.getpid())]', 'argv = [*argv, ServeOption.EXTERNAL_WATCH.value]')"
mutate M6-children-not-stop-aware "$EDIT
edit('$W', 'status = launcher.run(*args, pass_fds=descriptors, stop=stop_requested, **kwargs)', 'status = launcher.run(*args, pass_fds=descriptors, **kwargs)')"
mutate M7-no-main-loop-safe-point "$EDIT
edit('$W', '                while True:\n                    stop_at_safe_point()\n', '                while True:\n')
edit('$W', '                    except queue.Empty:\n                        stop_at_safe_point()\n', '                    except queue.Empty:\n')"
mutate M8-batch-signal-counted-clean "$EDIT
edit('$W', '                    interrupted_batch = stop_requested.is_set()\n', '')"
mutate M9-every-signal-takes-the-event-lock "$EDIT
edit('$SS', '        if is_first:\n            requested.set()\n        elif', '        requested.set()\n        if is_first:\n            pass\n        elif')"
mutate M10-repeated-signal-silent "$EDIT
edit('$SS', '        elif len(received) == 2:\n            _log_repeated_stop(received, frame)\n', '')"
mutate M11-first-decided-after-append "$EDIT
edit('$SS', '        is_first = not received   # decided before the append: a nested signal cannot make it skip set() (S1)\n        received.append(signum)\n        if is_first:', '        received.append(signum)\n        if len(received) == 1:')"
mutate M12-set-unless-already-set "$EDIT
edit('$SS', '        if is_first:\n            requested.set()\n        elif', '        if not requested.is_set():\n            requested.set()\n        if is_first:\n            pass\n        elif')"
mutate M13-no-safe-point-before-spawn "$EDIT
edit('$W', '                stop_at_safe_point()\n                server = (', '                server = (')"
mutate M14-any-failure-after-stop-is-the-stop "$EDIT
edit('$W', '            if not is_stop_outcome:\n', '            if not stop_requested.is_set():\n')"
mutate M15-close-ignores-its-bound "$EDIT
edit('tools/livehtml/source_snapshots.py', '        if timeout is None:\n            self.capture', '        if True:\n            self.capture')"
mutate M16-stopped-child-counts-for-any-step "$EDIT
edit('$W', 'is_stop_outcome = raised_through(exc, stopped_steps)', 'is_stop_outcome = bool(stopped_steps)')"
mutate M17-any-negative-status-is-the-stop "$EDIT
edit('$W', 'if status < 0 and stop_requested.is_set():', 'if status < 0:')"
mutate M18-any-status-after-a-stop-is-the-stop "$EDIT
edit('$W', 'if status < 0 and stop_requested.is_set():', 'if stop_requested.is_set():')"
mutate M19-run-live-close-unbounded "$EDIT
edit('$W', 'snapshots.close(timeout=WATCHER_STOP_TIMEOUT_SECONDS if stop_requested.is_set() else None)', 'snapshots.close()')"
