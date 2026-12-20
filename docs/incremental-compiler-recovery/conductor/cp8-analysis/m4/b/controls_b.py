"""M4-b negative controls: each mutation in the disposable worktree MUT must make its test fail.

Usage: controls_b.py MUT OUT. Every mutated file is restored from the bytes read before the mutation
(cleanup in ``finally``), so the worktree is left as it was.
"""
from pathlib import Path
import subprocess
import sys

MUT, OUT = Path(sys.argv[1]), Path(sys.argv[2])
PY = sys.executable
ARCH = 'tests/architecture/test_architecture.py::ArchitectureTests::'
MUTATIONS = [
    ('B1 a retired switch read again in tools (check g)', 'tools/serve_docs.py',
     '\ndef main(', "\ndef _planted():\n    return 'BF_LIVEHTML_FAST'\n\n\ndef main(", ARCH + 'test_g_switches'),
    ('B2a the warm-native writer defined again (check h)', 'tools/translations/prewarmed_sphinx.py',
     '\ndef _child(', '\ndef _environment_snapshot(app, stage):\n    return None\n\n\ndef _child(',
     ARCH + 'test_h_retired_symbols'),
    ('B2b the background Find defined again (check h)', 'tools/livehtml/watcher.py',
     '\nclass Coordinator', '\nclass SearchMaintenance:\n    pass\n\n\nclass Coordinator',
     ARCH + 'test_h_retired_symbols'),
    ('B3 the authoritative-Git rule removed', 'tools/common/build_config.py',
     "        if config.environment_git_authoritative and not self.mihr:\n"
     "            raise ValueError('Authoritative environment Git requires managed MIHR')\n", '',
     'tests/livehtml/test_live_validation.py'),
    ('B4a no browser patches built for a served generation', 'tools/translations/mihr_multi_render.py',
     'browser=synchronized, profile=profile)', 'browser=False, profile=profile)',
     'tests/translations/test_mihr_partition.py::test_a_served_mihr_generation_builds_and_offers_live_dom_patches'),
    ('B4b no partition with a serving process', 'tools/translations/mihr_multi_render.py',
     '    return bool(endpoint and not single_early_page)', '    return False',
     'tests/translations/test_mihr_partition.py::'
     'test_eligible_pages_wait_behind_the_view_until_native_renders_the_refused_one'),
    ('B5 MIHR writes no compact recovery record', 'tools/translations/incremental_compiler.py',
     '            compact = mihr\n', '            compact = False\n',
     'tests/translations/test_incremental_compiler_native.py::IncrementalCompilerTests::'
     'test_compact_recovery_keeps_projection_and_restarts_after_multiple_saves'),
    ('B6 the locked index publication no longer re-checks the PO', 'tools/search/index_builder.py',
     'check_source_ownership=check_source_ownership, before_publish=check_input)',
     'check_source_ownership=check_source_ownership, before_publish=None)',
     'tests/translations/test_search_invalidation_native.py::NativeSearchTests::'
     'test_a_po_change_during_managed_index_preparation_keeps_the_accepted_index'),
    ('B7 the index temporary is not synced before the rename', 'tools/search/index_builder.py',
     '            sync_fd(stream.fileno())\n', '',
     'tests/search/test_index_stage_lifecycle.py::'
     'test_the_index_is_renamed_from_a_durable_temporary_in_a_stage_beside_it'),
    ('B8 a superseded publication is dropped', 'tools/livehtml/watcher.py',
     "                    if is_superseded:\n                        self.pending_po.add(code)\n"
     "                        raise RuntimeError(f'Newer input superseded search publication for {code}')\n", '',
     'tests/livehtml/test_watcher.py::BatchFailureLoggingTests::'
     'test_a_superseded_search_publication_keeps_its_update_and_recompiles_the_po'),
    ('B9 serving without live DOM', 'tools/serve_docs.py',
     '{lang: lang_dirs[lang] for lang in built}, dom=True)', '{lang: lang_dirs[lang] for lang in built}, dom=False)',
     'tests/search/test_serving_generation.py::test_listener_preserves_view_on_reload_and_closes_when_watcher_dies'),
    ('B10 the original search exception is dropped', 'tools/livehtml/watcher.py',
     "raise RuntimeError(' | '.join(map(str, search_failures))) from cause",
     "raise RuntimeError(' | '.join(map(str, search_failures)))",
     'tests/livehtml/test_watcher.py::BatchFailureLoggingTests::'
     'test_a_failed_search_publication_logs_the_original_exception'),
    ('B11 only the first language keeps its original exception', 'tools/livehtml/watcher.py',
     "                cause = (search_failures[0] if len(search_failures) == 1\n",
     "                cause = (search_failures[0] if search_failures\n",
     'tests/livehtml/test_watcher.py::BatchFailureLoggingTests::'
     'test_failed_publications_of_several_languages_keep_every_original_exception'),
]

lines = []
for label, rel, old, new, test in MUTATIONS:
    path = MUT / rel
    original = path.read_bytes()
    try:
        text = original.decode()
        assert text.count(old) == 1, (label, 'anchor not unique', text.count(old))
        path.write_text(text.replace(old, new))
        result = subprocess.run([PY, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', test], cwd=MUT,
                                capture_output=True, text=True)
        out = result.stdout.strip().splitlines()
        tail = out[-1] if out else result.stderr[-200:]
        verdict = 'KILLED' if result.returncode else 'SURVIVED'
        lines.append(f'{verdict:8} {label}: rc={result.returncode} {tail}')
    finally:
        path.write_bytes(original)
    print(lines[-1], flush=True)
OUT.write_text('\n'.join(lines) + '\n')
