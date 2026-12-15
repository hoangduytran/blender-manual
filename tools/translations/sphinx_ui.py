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

from shared_resource_only_preview import managed_root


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
                stream.close()
                os.replace(pending, target)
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
    repo = srcdir.parent
    source_root = repo / "locale"
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", code):
        raise ValueError(f"Invalid Sphinx language: {code}")
    source = source_root / code / "LC_MESSAGES" / "sphinx.po"
    if not source.is_file():
        return original(app)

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

    ui_root = root / ".sphinx-ui"
    target = ui_root / code / "LC_MESSAGES" / "sphinx.mo"
    app.managed_ui_fingerprint = _prepare(
        source, target, code, app.config.gettext_allow_fuzzy_translations
    )
    locale_dirs = app.config.locale_dirs
    # Sphinx's interface initialization can compile sphinx.po even with
    # gettext_auto_build disabled. Give it only the generated UI catalog here.
    # Restore the document translation fallback before initializing the builder.
    app.config.locale_dirs = [
        str(ui_root), *(directory for directory in locale_dirs
                       if (srcdir / directory).resolve() != source_root.resolve())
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
