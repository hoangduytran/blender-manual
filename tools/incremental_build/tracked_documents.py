"""Apply exact source changes to a reconciled Sphinx inventory."""

import json
import os
from pathlib import Path
from stat import S_ISREG
from unicodedata import normalize

from common.build_commands import ENV_SOURCE_EVENTS, ENV_TRACKED_DOCUMENTS
from common.constants import ENV_FLAG_ON, RST_SUFFIX, RenderAppAttr

VERIFIED_SPHINX_VERSION = (9, 1, 0)
_NO_SOURCE_EVENTS = '[]'
BUILDINFO_FILENAME = '.buildinfo'
DOCTREE_SUFFIX = '.doctree'


def _reconcile(reason):
    print(f'STAGE6 using native Sphinx discovery: {reason}', flush=True)
    return False


def _source_delta(app, sources):
    from sphinx.project import EXCLUDE_PATHS
    from sphinx.util.matching import compile_matchers

    env = app.env
    project = env.project
    if project.source_suffix != (RST_SUFFIX,):
        raise ValueError('source suffixes require native discovery')
    exclude = compile_matchers([*app.config.exclude_patterns, *app.config.templates_path,
                                *app.builder.get_asset_paths(), *EXCLUDE_PATHS])
    include = compile_matchers(app.config.include_patterns)
    added, changed, removed = {}, set(), set()
    for name in sources:
        if not isinstance(name, str):
            raise ValueError('invalid source notification')
        path = Path(name)
        if (not path.parts or path.is_absolute() or '..' in path.parts or name != path.as_posix()
                or normalize('NFC', name) != name):
            raise ValueError('source notification requires native discovery')
        source = Path(app.srcdir) / path
        try:
            info = source.lstat()
        except FileNotFoundError:
            exists = False
        else:
            exists = True
            if not S_ISREG(info.st_mode) or source.resolve() != source or not os.access(source, os.R_OK):
                raise ValueError('source is unreadable or linked')
        doc = env.path2doc(path)
        if doc is None:
            # The existing env-get-outdated listener resolves include owners.
            continue
        if doc in env.found_docs:
            if Path(env.doc2path(doc, False)) != path:
                raise ValueError('source does not match the known document path')
            (changed if exists else removed).add(doc)
        elif exists:
            parts = [name, *(parent.as_posix() for parent in path.parents if parent.parts)]
            if any(matcher(part) for matcher in exclude for part in parts):
                continue
            if any(matcher(name) for matcher in include):
                if doc.casefold() in {old.casefold() for old in env.found_docs | added.keys()}:
                    raise ValueError('possible document name collision')
                added[doc] = path
    return added, changed, removed


def _apply_delta(project, added, removed):
    docnames = project.docnames - removed
    path_to_docname = project._path_to_docname.copy()
    docname_to_path = project._docname_to_path.copy()
    for doc in removed:
        del path_to_docname[docname_to_path.pop(doc)]
    for doc, path in added.items():
        docnames.add(doc)
        path_to_docname[path] = doc
        docname_to_path[doc] = path
    project.docnames = docnames
    project._path_to_docname = path_to_docname
    project._docname_to_path = docname_to_path


def _has_readable_source_and_outputs(env, builder, doc):
    """The document's source is a readable regular file and its doctree and page exist."""
    path = env.doc2path(doc)
    is_readable_source = S_ISREG(path.lstat().st_mode) and os.access(path, os.R_OK)
    return (is_readable_source and (env.doctreedir / f'{doc}{DOCTREE_SUFFIX}').is_file()
            and builder.get_output_path(doc).is_file())


def install(app):
    if os.environ.get(ENV_TRACKED_DOCUMENTS) != ENV_FLAG_ON:
        return False

    from sphinx import version_info
    from sphinx.builders.html import StandaloneHTMLBuilder
    from sphinx.builders.html._build_info import BuildInfo
    from sphinx.environment import CONFIG_OK
    from incremental_build.warm_start import DEPENDENCIES

    builder, env = app.builder, app.env
    is_verified_builder = (version_info[:3] == VERIFIED_SPHINX_VERSION
                           and type(builder) is StandaloneHTMLBuilder)
    is_fresh_environment = (env.config_status == CONFIG_OK and not app.fresh_env_used
                            and bool(env.found_docs) and env.found_docs == env.all_docs.keys()
                            and not env.reread_always and not app.config.gettext_auto_build)
    if not (is_verified_builder and is_fresh_environment):
        return _reconcile('environment freshness is unproven')

    try:
        dependencies = json.loads((Path(builder.outdir) / DEPENDENCIES).read_bytes())
        if dependencies != []:
            return _reconcile('external dependencies require native checks')
        if builder.build_info != BuildInfo.load(builder.outdir / BUILDINFO_FILENAME):
            return _reconcile('HTML configuration has changed')
        sources = json.loads(os.environ.get(ENV_SOURCE_EVENTS, _NO_SOURCE_EVENTS))
        if not isinstance(sources, list):
            return _reconcile('source notifications are ambiguous')
        added, changed, removed = _source_delta(app, sources) if sources else ({}, set(), set())
    except (OSError, ValueError, TypeError, IndexError) as exc:
        return _reconcile(str(exc))

    pending = set(getattr(app, RenderAppAttr.DOCUMENTS.value, ()))
    documents = changed | (pending - removed - added.keys())
    has_work = bool(documents or sources)
    if not has_work or not documents <= env.found_docs:
        return _reconcile('pending documents do not match the previous inventory')
    try:
        for doc in documents:
            if not _has_readable_source_and_outputs(env, builder, doc):
                return _reconcile('a document source or output is missing or linked')
    except OSError:
        return _reconcile('document metadata could not be read')

    # Keep native purge, reverse dependencies, glob toctrees and build hooks.
    native_read = builder.read

    def tracked_read():
        if added or removed:
            _apply_delta(env.project, added, removed)
        env.find_files = lambda config, builder: None
        env.get_outdated_files = lambda _: (set(added), changed.copy(), removed.copy())
        try:
            return native_read()
        finally:
            del env.find_files
            del env.get_outdated_files

    app._tracked_documents_installed = True
    builder.read = tracked_read
    builder.get_outdated_docs = lambda: iter(documents | added.keys())
    print(f'STAGE6 reused Sphinx inventory for {len(documents | added.keys() | removed)} document(s)', flush=True)
    return True
