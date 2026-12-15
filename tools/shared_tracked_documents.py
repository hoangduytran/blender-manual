"""Reuse a reconciled Sphinx inventory for watcher's ordinary document edits."""

import json
import os
from pathlib import Path
from stat import S_ISREG

from common.build_commands import ENV_SOURCE_EVENTS, ENV_TRACKED_DOCUMENTS


def _reconcile(reason):
    print(f'STAGE6 using native Sphinx discovery: {reason}', flush=True)
    return False


def install(app):
    if os.environ.get(ENV_TRACKED_DOCUMENTS) != '1':
        return False

    from sphinx import version_info
    from sphinx.builders.html import StandaloneHTMLBuilder
    from sphinx.builders.html._build_info import BuildInfo
    from sphinx.environment import CONFIG_OK
    from shared_warm_start import DEPENDENCIES

    builder, env = app.builder, app.env
    if (version_info[:3] != (9, 1, 0) or type(builder) is not StandaloneHTMLBuilder
            or env.config_status != CONFIG_OK or app.fresh_env_used
            or not env.found_docs or env.found_docs != env.all_docs.keys()
            or env.reread_always or app.config.gettext_auto_build):
        return _reconcile('environment freshness is unproven')

    try:
        dependencies = json.loads((Path(builder.outdir) / DEPENDENCIES).read_bytes())
        if dependencies != []:
            return _reconcile('external dependencies require native checks')
        if builder.build_info != BuildInfo.load(builder.outdir / '.buildinfo'):
            return _reconcile('HTML configuration has changed')
        sources = json.loads(os.environ.get(ENV_SOURCE_EVENTS, '[]'))
    except (OSError, ValueError, TypeError, IndexError):
        return _reconcile('watcher inputs or output metadata could not be read')

    pending = set(getattr(app, '_translation_render_documents', ()))
    changed = set()
    if sources:
        if not isinstance(sources, list) or len(sources) != 1 or not isinstance(sources[0], str):
            return _reconcile('source notification is ambiguous')
        path = Path(sources[0])
        if path.is_absolute() or '..' in path.parts or path.suffix != '.rst':
            return _reconcile('source path is outside the tracked RST inventory')
        doc = env.path2doc(path)
        if doc not in env.found_docs or Path(env.doc2path(doc, False)) != path:
            return _reconcile('source is absent from the previous inventory')
        changed.add(doc)
    documents = changed | pending
    if not documents or not documents <= env.found_docs:
        return _reconcile('pending documents do not match the previous inventory')
    try:
        for doc in documents:
            path = env.doc2path(doc)
            if (not S_ISREG(path.lstat().st_mode) or not os.access(path, os.R_OK)
                    or not (env.doctreedir / f'{doc}.doctree').is_file()
                    or not builder.get_output_path(doc).is_file()):
                return _reconcile('a document source or output is missing or linked')
    except OSError:
        return _reconcile('document metadata could not be read')

    # The existing env-get-outdated hooks still add include owners, pending
    # translations and removals. Sphinx still resolves write-time dependencies.
    # Restore environment methods before Sphinx pickles the updated environment.
    native_read = builder.read

    def tracked_read():
        env.find_files = lambda config, builder: None
        env.get_outdated_files = lambda _: (set(), changed.copy(), set())
        try:
            return native_read()
        finally:
            del env.find_files
            del env.get_outdated_files

    app._tracked_documents_installed = True
    builder.read = tracked_read
    builder.get_outdated_docs = lambda: iter(documents)
    print(f'STAGE6 reused Sphinx inventory for {len(documents)} document(s)', flush=True)
    return True
