"""Prepare Sphinx interface translations inside the managed output root."""
from __future__ import annotations

from enum import StrEnum
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re

from babel.messages.mofile import write_mo

from common.constants import I18N_SHARDS_DIRNAME, LC_MESSAGES, LOCALE_DIR
from common.durability import file_stamp, replace_file
from common.po_catalog import load_po
from resources.prepared_tree import managed_root
from common.build_config import project_layout, project_root_for


class SharedStageTag(StrEnum):
    """Sphinx tags of the managed builds whose interface catalogue this module prepares."""

    STAGE5D = "shared_stage5d"
    STAGE6 = "shared_stage6"
    STAGE5_NATIVE = "shared_stage5_native"


# Tags of every managed one-shot and live render (plain strings: Sphinx keeps them).
RENDER_TAGS = (SharedStageTag.STAGE5D.value, SharedStageTag.STAGE6.value)

# Sphinx's own interface catalogue, source and compiled.
SPHINX_UI_PO = "sphinx.po"
SPHINX_UI_MO = "sphinx.mo"
# Folder of the build root holding the compiled interface catalogues.
SPHINX_UI_DIRNAME = ".sphinx-ui"
# Scratch folder of a native static-resource worker, and its marker file.
STATIC_SCRATCH_PREFIX = ".actual-static-"
STATIC_WORKER_MARKER = ".actual-static-worker-v1"
LANGUAGE_CODE = re.compile(r"[a-zA-Z0-9_-]+")
# Attribute marking Sphinx's ``_init_i18n`` as already replaced by :func:`install`.
MANAGED_UI_ATTRIBUTE = "_blender_managed_ui"
# Separators of a language code and of a Babel locale (``pt-BR`` → ``pt_BR``).
LANGUAGE_SEPARATOR = "-"
LOCALE_SEPARATOR = "_"


def _source_version(source):
    """The file-version stamp (device, inode, size, mtime, ctime) of *source*."""
    return file_stamp(source.stat())


def _source_changed_ns(source_version):
    """The later of the modification and change times of a :func:`_source_version`."""
    _device, _inode, _size, modified_ns, changed_ns = source_version
    return max(modified_ns, changed_ns)


def _prepare(source: Path, target: Path, language: str, fuzzy: bool) -> str:
    """Compile Sphinx's interface PO *source* to the MO file *target* if needed; return its SHA-256.

    *target* is reused as it is when its modification time is not older than
    the later of the source's modification and change times. The currency
    check uses times only: a change of *fuzzy* or *language* alone does not
    recompile. Otherwise the PO is loaded for the Babel locale of *language*
    (``-`` becomes ``_``) and compiled, with fuzzy messages when *fuzzy* is
    true. The file is replaced only when the bytes differ, atomically and
    durably (:func:`~common.durability.replace_file`), creating the parent
    directory if needed.

    Returns the hex SHA-256 of the MO bytes in effect.

    Raises :class:`ValueError` when *target* is a symbolic link or not a
    regular file, or its directory resolves elsewhere; :class:`RuntimeError`
    when *source* changed while it was compiled (nothing is written). No lock
    is taken: concurrent callers for the same target race, and each writes
    complete bytes.
    """
    source_version = _source_version(source)
    is_unsafe_target = target.is_symlink() or (target.exists() and not target.is_file())
    if is_unsafe_target:
        raise ValueError(f"Unsafe Sphinx interface catalog: {target}")
    if target.parent.resolve() != target.parent:
        raise ValueError(f"Linked Sphinx interface catalog directory: {target.parent}")
    previous = target.read_bytes() if target.is_file() else None
    is_current = previous is not None and target.stat().st_mtime_ns >= _source_changed_ns(source_version)
    if is_current:
        return sha256(previous).hexdigest()

    catalog = load_po(str(source), locale=language.replace(LANGUAGE_SEPARATOR, LOCALE_SEPARATOR))
    output = BytesIO()
    write_mo(output, catalog, use_fuzzy=fuzzy)
    payload = output.getvalue()
    if _source_version(source) != source_version:
        raise RuntimeError(f"Sphinx interface catalog changed while compiling: {source}")
    if payload != previous:
        target.parent.mkdir(parents=True, exist_ok=True)
        # Reused by modification time alone, so its bytes must be on storage
        # before the name points at them.
        replace_file(target, payload)
    return sha256(payload).hexdigest()


def _initialize(app, original):
    """Replacement body of ``Sphinx._init_i18n`` for managed builds.

    For a build without a language, or without the ``shared_stage5d`` or
    ``shared_stage5_native`` tag, it simply calls *original*. Otherwise it
    validates the output location: a native static worker's output must be
    in a marked ``.actual-static-*`` scratch directory directly under the
    repository; any other build's root must be the managed root. The output
    directory must be named after the language and neither it nor the root
    may resolve elsewhere.

    If ``locale/<language>/LC_MESSAGES/sphinx.po`` exists it is compiled into
    ``<root>/.sphinx-ui/<language>/LC_MESSAGES/sphinx.mo`` (:func:`_prepare`)
    and the fingerprint is stored as ``app.managed_ui_fingerprint``. Then
    *original* runs with ``locale_dirs`` set to that interface directory
    first, followed by the configured directories minus the per-document MO
    shard tree and (when a ``sphinx.po`` exists) the source locale tree, so
    Sphinx never writes into the sources. ``locale_dirs`` is restored
    afterwards, also on failure.

    Raises :class:`ValueError` for an invalid language code or an invalid or
    linked output location.
    """
    code = app.config.language
    is_native_static_worker = app.tags.has(SharedStageTag.STAGE5_NATIVE)
    is_managed_build = app.tags.has(SharedStageTag.STAGE5D) or is_native_static_worker
    if not code or not is_managed_build:
        return original(app)

    srcdir = Path(app.srcdir)
    repo = project_root_for(srcdir, srcdir.parent)
    source_root = project_layout(repo).locale_root
    if not LANGUAGE_CODE.fullmatch(code):
        raise ValueError(f"Invalid Sphinx language: {code}")
    source = source_root / code / LC_MESSAGES / SPHINX_UI_PO

    out = Path(app.outdir)
    root = out.parent
    if is_native_static_worker:
        marker = root / STATIC_WORKER_MARKER
        is_worker_scratch = root.parent == repo and root.name.startswith(STATIC_SCRATCH_PREFIX)
        has_worker_marker = marker.is_file() and not marker.is_symlink()
        if not (is_worker_scratch and has_worker_marker):
            raise ValueError(f"Invalid Sphinx resource scratch directory: {root}")
    else:
        managed_root(repo, root)
    is_language_output = out.name == code
    is_unlinked_output = out.resolve() == out and root.resolve() == root
    if not (is_language_output and is_unlinked_output):
        raise ValueError(f"Invalid Sphinx interface output: {out}")

    locale_dirs = app.config.locale_dirs
    # Interface initialization never looks up a document's MO shard. Exclude
    # that tree so Sphinx need not walk it looking for a special sphinx.po.
    excluded = {root / I18N_SHARDS_DIRNAME / LOCALE_DIR}
    interface_dirs = []
    if source.is_file():
        ui_root = root / SPHINX_UI_DIRNAME
        target = ui_root / code / LC_MESSAGES / SPHINX_UI_MO
        app.managed_ui_fingerprint = _prepare(
            source, target, code, app.config.gettext_allow_fuzzy_translations
        )
        interface_dirs.append(str(ui_root))
        # Sphinx may otherwise write to the source tree even though
        # gettext_auto_build is disabled for normal document catalogs.
        excluded.add(source_root.resolve())
    app.config.locale_dirs = interface_dirs + [
        directory for directory in locale_dirs if (srcdir / directory).resolve() not in excluded
    ]
    try:
        return original(app)
    finally:
        app.config.locale_dirs = locale_dirs


def install():
    """Install once. Unmanaged Sphinx applications keep their native behavior.

    Replaces ``Sphinx._init_i18n`` in this process with a wrapper around
    :func:`_initialize`. The wrapper is marked, so a second call does nothing.
    Not synchronised: call it before Sphinx applications are created.
    """
    from sphinx.application import Sphinx

    original = Sphinx._init_i18n
    if getattr(original, MANAGED_UI_ATTRIBUTE, False):
        return

    def initialize(app):
        """``Sphinx._init_i18n`` replacement: run :func:`_initialize` with the original method."""
        return _initialize(app, original)

    setattr(initialize, MANAGED_UI_ATTRIBUTE, True)
    Sphinx._init_i18n = initialize
