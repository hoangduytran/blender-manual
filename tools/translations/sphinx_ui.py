"""Prepare Sphinx interface translations inside the managed output root."""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import tempfile

from babel.messages.mofile import write_mo
from sphinx_intl.catalog import load_po

from common.constants import I18N_SHARDS_DIRNAME, LOCALE_DIR
from common.durability import sync_directory, sync_fd
from resources.prepared_tree import managed_root
from common.build_config import project_layout, project_root_for


def _source_version(source):
    info = source.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _prepare(source: Path, target: Path, language: str, fuzzy: bool) -> str:
    source_version = _source_version(source)
    if target.is_symlink() or (target.exists() and not target.is_file()):
        raise ValueError(f"Unsafe Sphinx interface catalog: {target}")
    if target.parent.resolve() != target.parent:
        raise ValueError(f"Linked Sphinx interface catalog directory: {target.parent}")
    previous = target.read_bytes() if target.is_file() else None
    if previous is not None and target.stat().st_mtime_ns >= max(source_version[-2:]):
        return sha256(previous).hexdigest()

    catalog = load_po(str(source), locale=language.replace("-", "_"))
    output = BytesIO()
    write_mo(output, catalog, use_fuzzy=fuzzy)
    payload = output.getvalue()
    if _source_version(source) != source_version:
        raise RuntimeError(f"Sphinx interface catalog changed while compiling: {source}")
    if payload != previous:
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            pending = Path(stream.name)
            try:
                stream.write(payload)
                stream.flush()
                # Reused by modification time alone, so its bytes must be on
                # storage before the name points at them.
                sync_fd(stream.fileno())
                stream.close()
                os.replace(pending, target)
                sync_directory(target.parent)
            finally:
                pending.unlink(missing_ok=True)
    return sha256(payload).hexdigest()


def _initialize(app, original):
    code = app.config.language
    if not code or not (
        app.tags.has("shared_stage5d") or app.tags.has("shared_stage5_native")
    ):
        return original(app)

    srcdir = Path(app.srcdir)
    repo = project_root_for(srcdir, srcdir.parent)
    source_root = project_layout(repo).locale_root
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", code):
        raise ValueError(f"Invalid Sphinx language: {code}")
    source = source_root / code / "LC_MESSAGES" / "sphinx.po"

    out = Path(app.outdir)
    root = out.parent
    if app.tags.has("shared_stage5_native"):
        marker = root / ".actual-static-worker-v1"
        if (root.parent != repo or not root.name.startswith(".actual-static-")
                or not marker.is_file() or marker.is_symlink()):
            raise ValueError(f"Invalid Sphinx resource scratch directory: {root}")
    else:
        managed_root(repo, root)
    if out.name != code or out.resolve() != out or root.resolve() != root:
        raise ValueError(f"Invalid Sphinx interface output: {out}")

    locale_dirs = app.config.locale_dirs
    # Interface initialization never looks up a document's MO shard. Exclude
    # that tree so Sphinx need not walk it looking for a special sphinx.po.
    excluded = {root / I18N_SHARDS_DIRNAME / LOCALE_DIR}
    interface_dirs = []
    if source.is_file():
        ui_root = root / ".sphinx-ui"
        target = ui_root / code / "LC_MESSAGES" / "sphinx.mo"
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
    """Install once. Unmanaged Sphinx applications keep their native behavior."""
    from sphinx.application import Sphinx

    original = Sphinx._init_i18n
    if getattr(original, "_blender_managed_ui", False):
        return

    def initialize(app):
        return _initialize(app, original)

    initialize._blender_managed_ui = True
    Sphinx._init_i18n = initialize
