"""Time selected Manual phases in benchmark children using CPython monitoring."""
from time import monotonic_ns

_PROFILE_START = monotonic_ns()

import atexit
import json
import os
import sys
import threading


_LOG = os.environ.get('BF_LIVEHTML_PHASE_PROFILE')

# These are actual call boundaries. Nested spans can overlap. The entry in
# each row is a qualified code name followed by its file suffix and label.
_BOUNDARIES = {
    'EventStream._record': ('/tools/shared_stage6_watch_preview.py', 'watchfiles_delivery'),
    'Coordinator.process': ('/tools/shared_stage6_watch_preview.py', 'watcher_dispatch'),
    'Popen.__init__': ('/subprocess.py', 'subprocess_spawn'),
    'PrewarmedRenderer.run': ('/tools/translations/prewarmed_sphinx.py', 'prewarmed_render_command'),
    '_child': ('/tools/translations/prewarmed_sphinx.py', 'prewarmed_native_build'),
    '_atomic_target_page.<locals>.handle_page': (
        '/tools/translations/prewarmed_sphinx.py', 'atomic_html_publication',
    ),
    '_environment_snapshot.<locals>.serialize': (
        '/tools/translations/prewarmed_sphinx.py', 'environment_serialization',
    ),
    'IncrementalCompiler._compile_locked': ('/tools/translations/incremental_compiler.py', 'incremental_compiler'),
    '_read_source': ('/tools/translations/incremental_compiler.py', 'guarded_po_source_read'),
    'CatalogueState.inspect': ('/tools/translations/po_delta.py', 'po_delta_parse'),
    'DeferredCache.persist': ('/tools/translations/incremental_compiler.py', 'deferred_cache_persistence'),
    'run_sphinx': ('/tools/translations/render_acknowledgement.py', 'render_transaction'),
    'load_po': ('/sphinx_intl/catalog.py', 'po_parse'),
    '_index_messages_by_id': ('/tools/translations/smart_mo_compile.py', 'po_identity_index'),
    '_build_msgid_to_docs': ('/tools/translations/smart_mo_compile.py', 'po_source_references'),
    '_hash_shard_layout': ('/tools/translations/smart_mo_compile.py', 'po_layout_hash'),
    'semantic_digest': ('/tools/common/semantic_identity.py', 'semantic_digest'),
    'entries_from_catalog': ('/tools/search/po_parser.py', 'search_projection'),
    '_write_or_delete_doc_shard': ('/tools/translations/smart_mo_compile.py', 'mo_publication'),
    '_publish_po_snapshot': ('/tools/translations/smart_mo_compile.py', 'po_snapshot_publication'),
    'Receipt.before_cache': ('/tools/translations/compiler_receipt.py', 'compiler_cache_projection'),
    'Receipt.finish': ('/tools/translations/compiler_receipt.py', 'compiler_acknowledgement'),
    '_write_cache': ('/tools/translations/smart_mo_compile.py', 'compiler_cache_publication'),
    'durable_json': ('/tools/translations/compiler_receipt.py', 'receipt_write'),
    'Sphinx.__init__': ('/sphinx/application.py', 'sphinx_initialization'),
    'build_main': ('/sphinx/cmd/build.py', 'sphinx_cli'),
    'eval_config_file': ('/sphinx/config.py', 'sphinx_configuration'),
    'SphinxComponentRegistry.load_extension': ('/sphinx/registry.py', 'sphinx_extensions'),
    'Sphinx._init_i18n': ('/sphinx/application.py', 'sphinx_interface_catalogue'),
    'Sphinx._load_existing_env': ('/sphinx/application.py', 'sphinx_environment_load'),
    'BuildEnvironment.find_files': ('/sphinx/environment/__init__.py', 'sphinx_source_inventory'),
    'BuildEnvironment.get_outdated_files': ('/sphinx/environment/__init__.py', 'sphinx_dependencies'),
    'BuildEnvironment.check_consistency': ('/sphinx/environment/__init__.py', 'sphinx_consistency'),
    'prepared': ('/tools/shared_stage5d_guard_preview.py', 'resource_validation'),
    'Builder._read_parallel': ('/sphinx/builders/__init__.py', 'sphinx_parallel_read'),
    'Builder._read_serial': ('/sphinx/builders/__init__.py', 'sphinx_serial_read'),
    'Builder.read_doc': ('/sphinx/builders/__init__.py', 'rst_parse_and_transforms'),
    'Locale.apply': ('/sphinx/transforms/i18n.py', 'rst_translation'),
    'StandaloneHTMLBuilder.prepare_writing': ('/sphinx/builders/html/__init__.py', 'html_prepare_writing'),
    'StandaloneHTMLBuilder.write_doc': ('/sphinx/builders/html/__init__.py', 'html_document_write'),
    '_html_page_context': ('/furo/__init__.py', 'furo_page_context'),
    'StandaloneHTMLBuilder.gen_indices': ('/sphinx/builders/html/__init__.py', 'html_auxiliary_indexes'),
    'StandaloneHTMLBuilder.gen_additional_pages': ('/sphinx/builders/html/__init__.py', 'html_auxiliary_pages'),
    'StandaloneHTMLBuilder.handle_finish': ('/sphinx/builders/html/__init__.py', 'sphinx_search_export'),
    'build_compiled_index': ('/tools/search/index_builder.py', 'search_publication'),
    '_write_artifacts': ('/build_files/extensions/repeatable_builder.py', 'reading_hint_inventory'),
    'DocsHandler._serve_html': ('/tools/serve_docs.py', 'serve_html'),
    'make_repeatable_pills': ('/tools/serve_repeatable.py', 'serve_reading_hints'),
    '_inventory': ('/tools/serve_repeatable.py', 'serve_reading_hint_parse'),
}


def _install():
    monitoring = sys.monitoring
    tool = monitoring.PROFILER_ID
    monitoring.use_tool_id(tool, 'Manual phase timing')
    events = monitoring.events
    positions = threading.local()
    rows = []
    known = {}
    process_start = _PROFILE_START

    def start(code, _offset):
        if code not in known:
            filename = code.co_filename
            name = code.co_qualname
            boundary = _BOUNDARIES.get(name)
            if boundary and filename.endswith(boundary[0]):
                known[code] = boundary[1]
            elif name == 'run' and filename.endswith('/tools/launcher.py'):
                known[code] = 'launcher_command'
            elif name in {'Path.read_bytes', 'PathBase.read_bytes'} and (
                '/pathlib/' in filename or filename.endswith('/pathlib.py')
            ):
                known[code] = 'path_read'
            else:
                return monitoring.DISABLE
            monitoring.set_local_events(tool, code, events.PY_RETURN)

        phase = known[code]
        if phase == 'launcher_command':
            argv = sys._getframe(1).f_locals['argv']
            if os.path.basename(argv[0]) in ('sphinx-build', 'sphinx-build.exe'):
                phase = 'sphinx_command'
            elif any(str(arg).endswith('/smart_mo_compile.py') for arg in argv[1:3]):
                phase = 'compiler_command'
            elif any(str(arg).endswith('/search/index_builder.py') for arg in argv[1:3]):
                phase = 'search_command'
        elif phase == 'path_read':
            if sys._getframe(1).f_locals['self'].name != 'blender_manual.po':
                return
            phase = 'po_source_read'
        frames = getattr(positions, 'frames', None)
        if frames is None:
            frames = positions.frames = {}
        frames.setdefault(code, []).append((phase, monotonic_ns()))

    def finish(code, _offset, _result):
        stack = getattr(positions, 'frames', {}).get(code)
        if stack:
            phase, began = stack.pop()
            rows.append((phase, began, monotonic_ns()))

    @atexit.register
    def flush():
        monitoring.set_events(tool, 0)
        if not rows:
            return
        pid = os.getpid()
        command = sys.argv[0]
        rows.append(('python_profile_entry', process_start, process_start))
        data = ''.join(json.dumps({'pid': pid, 'command': command, 'phase': phase,
                                   'start_ns': start, 'end_ns': end})+'\n'
                       for phase, start, end in rows)
        rows.clear()
        with open(_LOG, 'a', encoding='utf-8') as stream:
            stream.write(data)

    def after_fork():
        nonlocal process_start
        process_start = monotonic_ns()
        positions.frames = {}
        rows.clear()

    exit_process = os._exit

    def exit_with_profile(status):
        try:
            flush()
        finally:
            exit_process(status)

    if hasattr(os, 'register_at_fork'):
        os.register_at_fork(after_in_child=after_fork)
        os._exit = exit_with_profile

    monitoring.register_callback(tool, events.PY_START, start)
    monitoring.register_callback(tool, events.PY_RETURN, finish)
    monitoring.set_events(tool, events.PY_START)


if _LOG:
    _install()
