"""Shared test helper: a tiny vi/en Sphinx project and in-process HTML builds of it.

Used by the REPEAT tests in this directory (the Sphinx build, the derived
``reading_hints.json``, canonical JSON and generated titles), so that no test
module imports another one's private helpers. The ``project`` fixture built
from it lives in this directory's ``conftest.py``.
"""

from __future__ import annotations

import sys
from pathlib import Path
from textwrap import dedent

import pytest

pytest.importorskip("sphinx.application")
from sphinx.application import Sphinx  # noqa: E402
from sphinx import locale  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parents[2]
_EXT_DIR = _REPO_ROOT / "build_files" / "extensions"
_TOOLS_DIR = _REPO_ROOT / "tools"
for _p in (_EXT_DIR, _TOOLS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

INDEX_RST = dedent("""\
    Node Wrangler
    =============

    Intro paragraph that is left untranslated.

    Mask
        The mask description body.

    .. glossary::

       Materials
          The surface appearance of an object.

    `Stable Release <https://www.blender.org/download/>`__
        A stable package.

    .. container:: toc-cards

       .. container:: card

          :doc:`child`

    .. toctree::

       Child Page <child>
    """)

CHILD_RST = dedent("""\
    Child Page
    ==========
    """)

CONF_PY = dedent(f"""\
    import sys
    sys.path.insert(0, {str(_EXT_DIR)!r})
    sys.path.insert(0, {str(_TOOLS_DIR)!r})

    project = "Repeatable Test"
    version = "1.0"
    extensions = ["repeatable_builder"]
    html_theme = "basic"
    locale_dirs = ["locale"]
    gettext_compact = "messages"
    repeatable_po_filename = "repeatable.po"
    """)

PO = dedent("""\
    msgid ""
    msgstr ""
    "Content-Type: text/plain; charset=UTF-8\\n"

    msgid "Node Wrangler"
    msgstr "Trình Thao Tác Nút [Node Wrangler]"

    msgid "Mask"
    msgstr "Màn Chắn Lọc [Mask]"

    msgid "Materials"
    msgstr "Materials [Nguyên Vật Liệu]"

    msgid "`Stable Release <https://www.blender.org/download/>`__"
    msgstr "`Bản Phát Hành Ổn Định (Stable Release) <https://www.blender.org/download/>`__"

    msgid "Child Page"
    msgstr "Trang Con (Child Page)"
    """)


def write_project(root: Path) -> None:
    """Lay out a minimal Sphinx project with a vi catalogue."""
    (root / "conf.py").write_text(CONF_PY, encoding="utf-8")
    (root / "index.rst").write_text(INDEX_RST, encoding="utf-8")
    (root / "child.rst").write_text(CHILD_RST, encoding="utf-8")
    lc_messages = root / "locale" / "vi" / "LC_MESSAGES"
    lc_messages.mkdir(parents=True, exist_ok=True)
    (lc_messages / "messages.po").write_text(PO, encoding="utf-8")


def build_app(root: Path, out_name: str, language: "str | None", fresh: bool = True, builder: str = "html",
              **overrides) -> Sphinx:
    """Run an in-process *builder* build; return the application.

    Sphinx keeps its translators for the whole process: ``sphinx.locale.init``
    only adds a later language as a fallback to the translator an earlier build
    registered, so labels such as "Todo" would come from whichever language was
    built first in this process. Each build here starts from no translators, as
    a separate ``sphinx-build`` process would.
    """
    locale.translators.clear()
    if language:
        overrides["language"] = language
    app = Sphinx(
        srcdir=str(root),
        confdir=str(root),
        outdir=str(root / out_name),
        doctreedir=str(root / f"{out_name}.doctrees"),
        buildername=builder,
        confoverrides=overrides,
        freshenv=fresh,
    )
    app.build()
    return app


def build_outdir(root: Path, out_name: str, language: "str | None") -> Path:
    """Run an in-process HTML build; return the output directory."""
    return Path(build_app(root, out_name, language).outdir)


def fresh_records(root: Path, language: str) -> dict:
    """The records a fresh build keeps in its environment, by document."""
    return build_app(root, language, language).env.repeatable_records
