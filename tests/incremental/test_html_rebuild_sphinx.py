"""Focused integration: a PO rebuild writes every page whose translation changed (real Sphinx).

A four-page fixture Manual is built for Vietnamese with the ``i18n_shards``
extension. Two pages' translations change; :func:`rebuild_html` runs with the
change reporting only one of them. The shard compiler runs in-process; Sphinx
runs as the real ``sphinx-build`` subprocess the server uses.

Before the fix the rebuild named the reported page on the command line:
Sphinx re-read both pages but wrote only that one, so ``b.html`` kept the old
translation even after later builds.

Run: python3 -m pytest tests/incremental/test_html_rebuild_sphinx.py -q   (a few seconds)
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from incremental_fixture import REPO_ROOT, Project, entry  # noqa: E402
from common import build_commands, shared_resources  # noqa: E402
from common.po_changes import PoChange  # noqa: E402
from incremental.html_rebuild import RebuildRequest, rebuild_html  # noqa: E402

CONF = """
import sys
sys.path[:0] = [{tools!r}, {extensions!r}]
extensions = ['i18n_shards']
locale_dirs = [{shards!r}]
gettext_compact = False
gettext_auto_build = False

import os
def _fail_writing_b(app, pagename, *args):
    if pagename == "b" and os.environ.get("FAIL_WRITING_B"):
        raise RuntimeError("write failure")
def setup(app):
    app.connect("html-page-context", _fail_writing_b)
"""


@pytest.fixture
def manual(project: Project) -> Project:
    src = project.root / "manual"
    for page in ("a", "b"):
        (src / f"{page}.rst").write_text(f"{page.upper()}\n=\n\nText {page}.\n", encoding="utf-8")
    (src / "sub" / "c.rst").write_text("C\n=\n\nText c.\n", encoding="utf-8")
    (src / "index.rst").write_text("Index\n=====\n\n.. toctree::\n\n   a\n   b\n   sub/c\n", encoding="utf-8")
    (src / "conf.py").write_text(CONF.format(tools=str(REPO_ROOT / "tools"),
                                             extensions=str(REPO_ROOT / "build_files" / "extensions"),
                                             shards=str(project.record.translation_shard_root)), encoding="utf-8")
    # English was built earlier and published build/shared (Feature B); without that the rebuild
    # would build English first, which this fixture (no shared_assets extension) cannot publish.
    shared_resources.publish(shared_resources.shared_dir_for(project.config))
    return project


def _run_with_in_process_compiler(project: Project):
    """``subprocess.run`` for :func:`rebuild_html`, with the shard compiler run in-process."""
    def run(argv, **kwargs):
        if "smart_mo_compile" in " ".join(map(str, argv)):
            return subprocess.CompletedProcess(argv, project.compile())
        return subprocess.run(argv, capture_output=True, **kwargs)
    return run


def _po(a: str, b: str) -> tuple[str, str]:
    return entry("Text a.", a, locs=("a.rst",)), entry("Text b.", b, locs=("b.rst",))


def _page(project: Project, name: str) -> str:
    return (project.record.output_dir / f"{name}.html").read_text(encoding="utf-8")


def test_every_page_with_a_changed_translation_is_written(manual: Project) -> None:
    run = _run_with_in_process_compiler(manual)
    request = RebuildRequest("vi", manual.po, manual.config, frozenset({"a"}))   # reports a only
    manual.write_po(*_po("Chữ a v1", "Chữ b v1"))
    assert rebuild_html(request, run=run).ok
    assert "Chữ b v1" in _page(manual, "b")
    manual.write_po(*_po("Chữ a v2", "Chữ b v2"))
    result = rebuild_html(RebuildRequest.from_change(
        PoChange("vi", manual.po, frozenset({"Text a."}), frozenset({"a"}), manual.config)), run=run)
    assert result.ok, result
    assert "Chữ a v2" in _page(manual, "a")
    assert "Chữ b v2" in _page(manual, "b"), "a re-read page was left unwritten (stale HTML)"
    assert "Text c." in _page(manual, "sub/c")


def test_reverting_to_a_targeted_build_reproduces_the_stale_page(manual: Project, monkeypatch) -> None:
    """Guards the test itself: the old targeted command does leave b.html stale."""
    run = _run_with_in_process_compiler(manual)
    request = RebuildRequest("vi", manual.po, manual.config, frozenset({"a"}))
    manual.write_po(*_po("Chữ a v1", "Chữ b v1"))
    assert rebuild_html(request, run=run).ok                    # first build: full
    real, rst = build_commands.sphinx_build_argv, str(manual.root / "manual" / "a.rst")
    monkeypatch.setattr(build_commands, "sphinx_build_argv",
                        lambda cfg, lang, **kw: real(cfg, lang, **kw, filenames=[rst]))
    manual.write_po(*_po("Chữ a v2", "Chữ b v2"))
    assert rebuild_html(request, run=run).ok
    assert "Chữ a v2" in _page(manual, "a") and "Chữ b v1" in _page(manual, "b")


def test_a_build_failing_while_writing_is_reported_and_the_next_build_recovers(manual: Project,
                                                                            monkeypatch) -> None:
    """Sphinx saves its environment before writing; the page that failed must still be written later."""
    run = _run_with_in_process_compiler(manual)
    request = RebuildRequest("vi", manual.po, manual.config, frozenset({"b"}))
    manual.write_po(*_po("Chữ a v1", "Chữ b v1"))
    assert rebuild_html(request, run=run).ok
    manual.write_po(*_po("Chữ a v2", "Chữ b v2"))
    monkeypatch.setenv("FAIL_WRITING_B", "1")
    failed = rebuild_html(request, run=run)
    assert (failed.ok, failed.stage) == (False, "html") and failed.returncode != 0
    monkeypatch.delenv("FAIL_WRITING_B")
    assert rebuild_html(request, run=run).ok
    assert "Chữ a v2" in _page(manual, "a") and "Chữ b v2" in _page(manual, "b")


def test_fixture_output_stays_inside_the_test_directory(manual: Project, tmp_path: Path) -> None:
    assert manual.record.output_dir.is_relative_to(tmp_path)
    assert manual.record.doctree_dir.is_relative_to(tmp_path)
