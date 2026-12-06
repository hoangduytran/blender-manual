"""Where shared, per-language and override assets live; whether the extension is active."""

from __future__ import annotations

from pathlib import Path

from common.constants import SHARED_ASSETS_OWNER_LANGUAGE  # type: ignore[import-not-found]
from common.shared_resources import resolve_shared_root  # type: ignore[import-not-found]

from .linking import iter_files

_HTML_BUILDERS = frozenset({"html", "dirhtml", "singlehtml"})


def shared_root(app) -> Path:
    """Absolute ``build/shared`` root (configurable; default ``<build_root>/shared``, where the
    build root is the parent of ``build/<lang>``)."""
    return resolve_shared_root(app.config.shared_assets_root, Path(app.confdir), Path(app.outdir).parent)


def override_root(app) -> Path:
    """Absolute root under which ``<lang>/<subdir>`` override files live."""
    configured = app.config.shared_assets_override_root
    root = Path(configured) if configured else Path("../locale")
    if not root.is_absolute():
        root = (Path(app.confdir) / root).resolve()
    return root


def current_lang(app) -> str:
    # The language is whatever Sphinx was told (-D language / conf.py from the
    # resolved build config). Reading BF_LANG here made this extension disagree
    # with the rest of the build under a bare `sphinx-build -D language=vi`.
    return app.config.language or "en"


def owns_shared(app) -> bool:
    """Only the English (source-language) build may create, update or remove anything in build/shared.

    Every other language is a read-only consumer: it links to a shared file whose
    bytes are what it needs and otherwise keeps a language-local file
    (owner decision 2026-12-06, exclusive English ownership).
    """
    return current_lang(app) == SHARED_ASSETS_OWNER_LANGUAGE


def html_static_sources(app):
    """Yield ``(absolute_source_file, relative_path)`` for every html_static_path file.

    These theme/_static assets (CSS/JS/fonts/logo from ``build_files/theme``) are
    language-independent — the same bytes for every language — so the shared copy
    can be refreshed straight from the source.
    """
    for entry in getattr(app.config, "html_static_path", None) or []:
        root = Path(entry)
        if not root.is_absolute():
            root = (Path(app.confdir) / root).resolve()
        if root.is_dir():
            yield from iter_files(root)
        elif root.is_file():
            yield root, Path(root.name)


def is_active(app) -> bool:
    if not app.config.shared_assets_enabled:
        return False
    return app.builder.name in _HTML_BUILDERS
