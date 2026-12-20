# Pre-commit review: CP8 C6-c with review fixes (base a074575c4)

- Base a074575c4bb9f9ac001183114cb6b59b1224cbf9; worktree S/cp8/deferred/c6c2/wt (detached). Documentation only:
  one new file, tests/conductor/README.md (70 lines).
- The harnesses are unchanged since the index was written (`git diff --stat b93a55a18 HEAD -- tests/conductor
  tests/manual_*.py tests/benchmark_environment_git.py` is empty), so 36 harnesses / 8,391 lines still hold.
- S1: the `marker_probe.py` and `manual_warm_benchmark.py` rows say "Imported by collected test(s): never retire";
  a closing list names the importers (test_mihr_markers.py:104; test_watcher.py:1003, test_prewarmed_sphinx.py:268)
  and the two comment contracts (test_environment_git_startup.py:33 -> soak.py:431;
  test_search_invalidation_native.py:64 -> manual_acceptance_metrics). The opening sentence no longer says
  harnesses are never coverage. Line numbers checked at a074575c4.
- N1: no blank line at EOF; `git diff --check` clean. N2: the code-retirement sentence is added.
- No code or test changed: no test run needed, no lock check needed; collection unchanged.
- §3a: commit-message.txt.
