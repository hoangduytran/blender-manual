from pathlib import Path
p=Path('/private/tmp/claude-501/s/796286061145/scratchpad/cp8/f1/wt/tools/livehtml/watcher.py'); s=p.read_text()
def rep(a,b,n=1):
    global s
    assert s.count(a)==n,(a[:80],s.count(a)); s=s.replace(a,b)
rep("import queue\nimport threading\n","import queue\nimport signal\nimport threading\n")
rep("""BATCH_TRACEBACK_MESSAGE = 'Batch error traceback (%s)'
""","""BATCH_TRACEBACK_MESSAGE = 'Batch error traceback (%s)'
# The signals that ask a live session to stop (F1): a user's Ctrl-C, the harnesses' group SIGINT, SIGTERM.
SHUTDOWN_SIGNALS = (signal.SIGINT, signal.SIGTERM)
STOP_SIGNALLED_MESSAGE = 'LiveHTML stop requested by %s; leaving through the clean-exit path'
# A step whose child the stop request stopped; logged with its traceback, the session then ends.
STOPPED_STEP_MESSAGE = 'LiveHTML step ended by the stop request (%s); its work stays pending'
""")
old='''class LanguageRenders:
    """One LiveHTML session's'''
new='''@contextlib.contextmanager
def shutdown_requests():
    """Turn :data:`SHUTDOWN_SIGNALS` into the session's stop request; restore the previous handlers on exit.

    The handler only records the signal number and sets the Event: it raises
    nothing, so no ``KeyboardInterrupt`` lands at an arbitrary bytecode of the
    watcher (for example inside ``socket.SocketIO.__init__``), and it neither
    logs nor takes a lock the main thread could hold. ``run_live`` leaves at its
    own safe points. Same install-and-restore pattern as
    ``serve_docs._serve_until_stopped``; a repeated signal changes nothing.

    Threads: the handler runs on the main thread, so the Event's lock must never
    be held there: every reader, on any thread, uses ``is_set()`` only.

    :yields: ``(requested, received)``: the ``threading.Event`` and the list of
        signal numbers received, in order.
    """
    requested = threading.Event()
    received = []

    def request_stop_on_signal(signum, _frame):
        received.append(signum)
        requested.set()

    previous = {}
    try:
        for signum in SHUTDOWN_SIGNALS:
            previous[signum] = signal.signal(signum, request_stop_on_signal)
        yield requested, received
    finally:
        for signum, handler in previous.items():
            # None: a handler not installed from Python; SIG_DFL is the nearest one signal() accepts.
            signal.signal(signum, signal.SIG_DFL if handler is None else handler)


class LanguageRenders:
    """One LiveHTML session's'''
rep(old,new)
rep("""    root = marked_root(repo, config.build_root)
    with lock(root/SESSION_LOCK, nonblocking=True) as descriptor, contextlib.ExitStack() as serving_stack:
""","""    root = marked_root(repo, config.build_root)
    # SIGINT and SIGTERM only request the stop (F1); the handlers cover the whole session, cleanup included.
    with (shutdown_requests() as (stop_requested, stop_signals),
          lock(root/SESSION_LOCK, nonblocking=True) as descriptor, contextlib.ExitStack() as serving_stack):
""")
rep("""        run_child = partial(launcher.run, pass_fds=descriptors)
""","""        # A child still running when the stop is requested is stopped; its step fails and is not acknowledged.
        run_child = partial(launcher.run, pass_fds=descriptors, stop=stop_requested)
""")
rep("""        # A due baseline is refreshed at shutdown only after a clean exit, never
        # from an environment a failed or interrupted batch may have left.
        clean_exit = False
        in_batch = False
        try:
""","""        # A due baseline is refreshed at shutdown only after a clean exit, never
        # from an environment a failed or interrupted batch may have left.
        clean_exit = False
        interrupted_batch = False

        def stop_at_safe_point():
            \"\"\"Leave through the clean-exit path below once a shutdown signal asked for it (F1).

            Raised here, between the session's steps, never by the signal handler.
            \"\"\"
            if stop_requested.is_set():
                raise KeyboardInterrupt

        try:
            stop_at_safe_point()
""")
p.write_text(s)
