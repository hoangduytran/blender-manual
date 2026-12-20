from pathlib import Path
p=Path('/private/tmp/claude-501/s/796286061145/scratchpad/cp8/f1/wt/tools/livehtml/watcher.py'); s=p.read_text()
def rep(a,b,n=1):
    global s
    assert s.count(a)==n,(a[:90],s.count(a)); s=s.replace(a,b)
rep("""                launcher.announce(config,write=True)
                if verified:
""","""                launcher.announce(config,write=True)
                stop_at_safe_point()
                if verified:
""")
rep("""                    for code in codes:
                        update = build(code, sorted(docs[code]) or None, po=False)
""","""                    for code in codes:
                        stop_at_safe_point()
                        update = build(code, sorted(docs[code]) or None, po=False)
""")
rep("""                    for code, update in search_updates.items():
                        publish_search(code, update)
""","""                    for code, update in search_updates.items():
                        stop_at_safe_point()
                        publish_search(code, update)
""")
rep("""                    for _ in range(STARTUP_SETTLE_ATTEMPTS):
                        if settled(code):
                            break
""","""                    for _ in range(STARTUP_SETTLE_ATTEMPTS):
                        stop_at_safe_point()
                        if settled(code):
                            break
""")
rep("""                if config.environment_git:
                    bootstrap_startup_environments(""","""                stop_at_safe_point()
                if config.environment_git:
                    bootstrap_startup_environments(""")
rep("""                    for code in codes:
                        if config.for_language(code).is_translated:
                            prime(code)
""","""                    for code in codes:
                        stop_at_safe_point()
                        if config.for_language(code).is_translated:
                            prime(code)
""")
rep("""                # Existing HTTP implementation, without its competing PO watcher.
                argv=launcher.commands.serve_argv(config,no_search_html_rebuild=True)
                argv = [*argv, ServeOption.EXTERNAL_WATCH.value]
                if endpoint:
                    if not all(verified_search_seed(config, code) for code in codes):
                        raise RuntimeError('Managed outputs changed while preparing the serving baseline')
                    argv.extend((ServeOption.SERVING_SOCKET.value, endpoint,
                                 ServeOption.SERVING_OWNER.value, str(os.getpid())))
                # Only a synchronized server exits when it loses the watcher (--serving-owner), so
                # only it may hold the session lock: an orphaned unsynchronized server would keep
                # every later session out.
""","""                # Existing HTTP implementation, without its competing PO watcher. Every server
                # exits once it loses this watcher (--serving-owner), also after a SIGKILL (RC-1).
                argv=launcher.commands.serve_argv(config,no_search_html_rebuild=True)
                argv = [*argv, ServeOption.EXTERNAL_WATCH.value, ServeOption.SERVING_OWNER.value, str(os.getpid())]
                if endpoint:
                    if not all(verified_search_seed(config, code) for code in codes):
                        raise RuntimeError('Managed outputs changed while preparing the serving baseline')
                    argv.extend((ServeOption.SERVING_SOCKET.value, endpoint))
                # Only the synchronized server holds the session lock (unchanged by RC-1): an
                # unsynchronized one still answers for up to its poll interval after a watcher's
                # SIGKILL, and an immediate restart must not be refused for that.
                stop_at_safe_point()
""")
rep("""                    while True:
                        has_given_up = server.poll() is not None or time.monotonic() > deadline
""","""                    while True:
                        stop_at_safe_point()
                        has_given_up = server.poll() is not None or time.monotonic() > deadline
""")
rep("""                while True:
                    if server.poll() is not None: raise RuntimeError(f'HTTP server exited {server.returncode}')
""","""                while True:
                    stop_at_safe_point()
                    if server.poll() is not None: raise RuntimeError(f'HTTP server exited {server.returncode}')
""")
rep("""                    except queue.Empty:
                        coordinator.poll_maintenance()
""","""                    except queue.Empty:
                        stop_at_safe_point()
                        coordinator.poll_maintenance()
""")
rep("""                    in_batch = True
                    if not coordinator.process(batch): break
                    in_batch = False
                print('STAGE6 counters '+json.dumps(coordinator.counters),flush=True)
                clean_exit = True
        except KeyboardInterrupt:
            clean_exit = not in_batch
        finally:
""","""                    if not coordinator.process(batch): break
                    # A stop signalled during the batch may have stopped its children: not a clean exit.
                    interrupted_batch = stop_requested.is_set()
                print('STAGE6 counters '+json.dumps(coordinator.counters),flush=True)
                clean_exit = True
        except KeyboardInterrupt:
            # Only from stop_at_safe_point: the handlers never raise.
            clean_exit = not interrupted_batch
        except Exception as exc:
            if not stop_requested.is_set():
                raise
            # A step whose child the stop request stopped (for example a startup render): its work
            # stays pending for the next session; the traceback is kept.
            _logger.warning(STOPPED_STEP_MESSAGE, type(exc).__name__, exc_info=exc)
        finally:
            if stop_signals:
                _logger.info(STOP_SIGNALLED_MESSAGE, ', '.join(signal.Signals(signum).name for signum in stop_signals))
""")
p.write_text(s)
