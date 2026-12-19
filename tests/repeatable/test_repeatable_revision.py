"""``repeatable.po`` is bound to the REPEAT revision of Sphinx's environment (owner design, 2026-12-19).

Each build runs in its own process, as LiveHTML's renders do. A crash is
``os._exit`` at a chosen point, so nothing is cleaned up: no ``finally``, no
``build-finished`` with the exception, and Sphinx keeps the environment it
pickled. After every crash point a normal build must leave a catalogue that
describes the environment's records, and the build after that must keep it.

Points: before Sphinx pickles the environment, after it (before the export),
during the export before the atomic replace, and after the replace (before the
build acknowledges). Also: a deleted or damaged catalogue, a rollback of the
environment, a restart with matching records and catalogue, and a re-read that
changes no record. Negative control: trusting the existing file instead of the
revision leaves a stale catalogue after the crash between pickle and export.
These are process-kill tests, not proof of durability across power loss.
"""

from __future__ import annotations

from datetime import datetime, timezone
import enum
import os
from pathlib import Path
import pickle
import shutil
import subprocess
import sys
from textwrap import dedent

import pytest

pytest.importorskip("sphinx.application")

_REPO_ROOT = Path(__file__).resolve().parents[2]
_EXT_DIR = _REPO_ROOT / "build_files" / "extensions"
_TOOLS_DIR = _REPO_ROOT / "tools"
for _p in (_EXT_DIR, _TOOLS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from common.constants import REPEATABLE_PO_FORMAT, RepeatableEnv, RepeatableFile  # noqa: E402
from repeatable_extract import build_catalog, group_records_by_doc  # noqa: E402
from sphinx_intl.catalog import load_po  # noqa: E402

REPEATABLE_PO_FILENAME = RepeatableFile.PO.value
REPEATABLE_REVISION_ATTR = RepeatableEnv.REVISION.value
REPEATABLE_REVISION_TIME_ATTR = RepeatableEnv.REVISION_TIME.value
REPEATABLE_REVISION_COMMENT = REPEATABLE_PO_FORMAT.revision_comment
LANGUAGE = "vi"
PROJECT = "Repeatable Test"
VERSION = "1.0"
ENV_PICKLE = "environment.pickle"
CRASH_STATUS = 17  # exit status of a simulated crash (os._exit), told apart from a failed build
BUILD_TIMEOUT_S = 120
CRASH_ENV = "CRASH_AT"
TRUST_ENV = "TRUST_EXISTING_FILE"


class Crash(enum.StrEnum):
    """Points where a build is killed (value of ``CRASH_AT``)."""

    BEFORE_PICKLE = "before-pickle"    # env-updated, after this extension's handler
    AFTER_PICKLE = "after-pickle"      # first page written: environment saved, catalogue not
    BEFORE_REPLACE = "before-replace"  # catalogue staged, not yet renamed into place
    AFTER_REPLACE = "after-replace"    # catalogue in place, build not finished


class Damage(enum.Enum):
    """Ways a catalogue is lost or damaged between builds."""

    DELETED = enum.auto()
    NO_REVISION = enum.auto()
    OTHER_REVISION = enum.auto()
    NOT_TEXT = enum.auto()


_CONF = dedent(f"""\
    import sys
    sys.path.insert(0, {str(_EXT_DIR)!r})
    sys.path.insert(0, {str(_TOOLS_DIR)!r})
    sys.path.insert(0, '.')
    project = {PROJECT!r}
    version = {VERSION!r}
    extensions = ["repeatable_builder", "crash_at"]
    html_theme = "basic"
    locale_dirs = ["locale"]
    gettext_compact = "messages"
    """)

# Loaded in every build; does nothing unless CRASH_AT names a point.
_CRASH_EXT = dedent(f"""\
    import os

    def _crash(*_args):
        os._exit({CRASH_STATUS})

    def setup(app):
        point = os.environ.get({CRASH_ENV!r}, "")
        if os.environ.get({TRUST_ENV!r}):
            import repeatable_builder
            repeatable_builder.exported_revision = lambda path: (
                getattr(app.env, {REPEATABLE_REVISION_ATTR!r}, None) if path.is_file() else None)
        if point == {str(Crash.BEFORE_PICKLE)!r}:
            app.connect("env-updated", _crash, priority=900)
        elif point == {str(Crash.AFTER_PICKLE)!r}:
            app.connect("html-page-context", _crash)
        elif point == {str(Crash.AFTER_REPLACE)!r}:
            app.connect("build-finished", _crash, priority=900)
        elif point == {str(Crash.BEFORE_REPLACE)!r}:
            import common.po_catalog as po_catalog
            replace = os.replace
            def crash_on_catalogue(source, target):
                if str(target).endswith({REPEATABLE_PO_FILENAME!r}):
                    os._exit({CRASH_STATUS})
                replace(source, target)
            po_catalog.os.replace = crash_on_catalogue
        return {{"parallel_read_safe": True, "parallel_write_safe": True}}
    """)

_INDEX = "Node Wrangler\n=============\n\nMask\n    The mask description body.\n\n.. toctree::\n\n   child\n"
_CHILD = "Child Page\n==========\n\nText.\n"
_PO = dedent("""\
    msgid ""
    msgstr ""
    "Content-Type: text/plain; charset=UTF-8\\n"

    msgid "Node Wrangler"
    msgstr "Trình Thao Tác Nút [Node Wrangler]"

    msgid "Mask"
    msgstr "Màn Chắn Lọc [Mask]"

    msgid "Child Page"
    msgstr "Trang Con (Child Page)"
    """)

_BUILD = dedent(f"""\
    import sys
    from sphinx.application import Sphinx
    root = sys.argv[1]
    Sphinx(root, root, root + "/{LANGUAGE}", root + "/{LANGUAGE}.doctrees", "html",
           confoverrides={{"language": {LANGUAGE!r}}}, freshenv=False, status=None).build()
    """)


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    (tmp_path / "conf.py").write_text(_CONF, encoding="utf-8")
    (tmp_path / "crash_at.py").write_text(_CRASH_EXT, encoding="utf-8")
    (tmp_path / "index.rst").write_text(_INDEX, encoding="utf-8")
    (tmp_path / "child.rst").write_text(_CHILD, encoding="utf-8")
    messages = tmp_path / "locale" / LANGUAGE / "LC_MESSAGES"
    messages.mkdir(parents=True)
    (messages / "messages.po").write_text(_PO, encoding="utf-8")
    return tmp_path


def _build(root: Path, crash: str = "", trust_existing: bool = False) -> int:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env[CRASH_ENV] = crash
    env.pop(TRUST_ENV, None)
    if trust_existing:
        env[TRUST_ENV] = "1"
    return subprocess.run([sys.executable, "-c", _BUILD, str(root)], env=env, cwd=root,
                          capture_output=True, timeout=BUILD_TIMEOUT_S).returncode


def _catalogue(root: Path) -> Path:
    return root / LANGUAGE / REPEATABLE_PO_FILENAME


def _env_path(root: Path) -> Path:
    return root / f"{LANGUAGE}.doctrees" / ENV_PICKLE


def _environment(root: Path):
    with open(_env_path(root), "rb") as stream:
        return pickle.load(stream)


def _revision(root: Path):
    return getattr(_environment(root), REPEATABLE_REVISION_ATTR, None)


def _messages(catalog) -> dict:
    return {(m.context, m.id): (m.string, sorted((p, line or 0) for p, line in m.locations))
            for m in catalog if m.id}


def _current(root: Path) -> bool:
    """The catalogue on disk describes the environment's records."""
    po = _catalogue(root)
    if not po.is_file():
        return False
    records = [r for rs in _environment(root).repeatable_records.values() for r in rs]
    expected, _ = build_catalog(group_records_by_doc(records), LANGUAGE, PROJECT, VERSION)
    return _messages(load_po(str(po))) == _messages(expected)


def _identity(path: Path):
    info = path.stat()
    return info.st_ino, info.st_mtime_ns


def _add_record(root: Path) -> None:
    (root / "child.rst").write_text(_CHILD + "\n.. rubric:: Mask\n", encoding="utf-8")


@pytest.mark.parametrize("point", Crash)
def test_a_crash_at_any_point_leaves_a_current_catalogue_after_the_next_build(project: Path, point: str):
    assert _build(project) == 0 and _current(project)
    _add_record(project)
    assert _build(project, crash=point) == CRASH_STATUS
    assert _build(project) == 0
    assert _current(project)
    kept = _identity(_catalogue(project))
    assert _build(project) == 0
    assert _identity(_catalogue(project)) == kept


def test_negative_control_trusting_the_existing_file_leaves_it_stale(project: Path):
    """What happened before the revision: a crash after the pickle, then a build that reads nothing."""
    assert _build(project) == 0
    _add_record(project)
    assert _build(project, crash=Crash.AFTER_PICKLE, trust_existing=True) == CRASH_STATUS
    assert _build(project, trust_existing=True) == 0
    assert not _current(project)


def test_a_rebuild_that_changes_no_record_and_a_restart_keep_the_catalogue(project: Path):
    assert _build(project) == 0
    po = _catalogue(project)
    kept = _identity(po), _revision(project)
    (project / "child.rst").write_text(_CHILD.replace("Text.", "Other text."), encoding="utf-8")
    assert _build(project) == 0  # child re-read, same records
    assert _build(project) == 0  # a new process that reads nothing
    assert (_identity(po), _revision(project)) == kept


def _damage(po: Path, damage: Damage) -> None:
    text = po.read_text(encoding="utf-8")
    if damage is Damage.DELETED:
        po.unlink()
    elif damage is Damage.NO_REVISION:
        po.write_text("".join(line for line in text.splitlines(True)
                              if not line.startswith(REPEATABLE_REVISION_COMMENT)), encoding="utf-8")
    elif damage is Damage.OTHER_REVISION:
        po.write_text(text.replace(REPEATABLE_REVISION_COMMENT, REPEATABLE_REVISION_COMMENT + "0"),
                      encoding="utf-8")
    else:
        po.write_bytes(b"\xff\xfe\x00garbage")


@pytest.mark.parametrize("damage", Damage, ids=lambda damage: damage.name.lower())
def test_a_lost_or_damaged_catalogue_is_regenerated_without_reading_sources(project: Path, damage: Damage):
    assert _build(project) == 0
    po = _catalogue(project)
    expected = po.read_bytes()
    _damage(po, damage)
    environment = _identity(_env_path(project))
    assert _build(project) == 0
    assert po.read_bytes() == expected
    assert _identity(_env_path(project)) == environment  # nothing re-read


def test_a_rolled_back_environment_regenerates_the_catalogue(project: Path):
    """The environment returns to an earlier revision with its sources (as a MIHR Git rollback)."""
    assert _build(project) == 0
    saved = project.parent / (project.name + "-saved")
    shutil.copytree(_env_path(project).parent, saved)
    child = (project / "child.rst").read_bytes(), (project / "child.rst").stat()
    _add_record(project)
    assert _build(project) == 0 and _current(project)
    shutil.rmtree(_env_path(project).parent)
    shutil.copytree(saved, _env_path(project).parent)
    (project / "child.rst").write_bytes(child[0])
    os.utime(project / "child.rst", ns=(child[1].st_atime_ns, child[1].st_mtime_ns))
    assert _build(project) == 0
    assert _current(project)
    mask = load_po(str(_catalogue(project))).get("Mask")
    assert mask is not None
    assert not any("child.rst" in path for path, _ in mask.locations)


@pytest.mark.parametrize("missing", [(REPEATABLE_REVISION_ATTR, REPEATABLE_REVISION_TIME_ATTR),
                                     (REPEATABLE_REVISION_TIME_ATTR,)],
                         ids=["no_revision", "token_without_time"])
def test_an_environment_from_before_revisions_gets_one_and_keeps_it(project: Path, missing):
    """An older environment gets one revision (token and time) and keeps it.

    ``token_without_time`` is an environment written before revision times:
    it gets a new revision once, and the catalogue's ``POT-Creation-Date`` is
    then the revision time, so a later rebuild keeps the file.
    """
    assert _build(project) == 0
    environment = _environment(project)
    for name in missing:
        delattr(environment, name)
    with open(_env_path(project), "wb") as stream:
        pickle.dump(environment, stream, pickle.HIGHEST_PROTOCOL)
    assert _build(project) == 0
    revision = _revision(project)
    assert revision and _current(project)
    made = getattr(_environment(project), REPEATABLE_REVISION_TIME_ATTR)
    stamp = datetime.fromtimestamp(made, timezone.utc).strftime("%Y-%m-%d %H:%M")
    assert f'"POT-Creation-Date: {stamp}+0000' in _catalogue(project).read_text(encoding="utf-8")
    kept = _identity(_catalogue(project))
    assert _build(project) == 0
    assert _revision(project) == revision
    assert _identity(_catalogue(project)) == kept


def test_the_rewrite_reason_names_each_cause(tmp_path: Path):
    from repeatable_builder import PoRewrite, po_rewrite_reason

    po = tmp_path / REPEATABLE_PO_FILENAME
    assert po_rewrite_reason(po, "a", False) is PoRewrite.MISSING
    po.write_text(REPEATABLE_REVISION_COMMENT + "a\nmsgid \"\"\nmsgstr \"\"\n", encoding="utf-8")
    assert po_rewrite_reason(po, "a", False) is PoRewrite.NONE
    assert po_rewrite_reason(po, "b", False) is PoRewrite.STALE
    assert po_rewrite_reason(po, "b", True) == PoRewrite.RECORDS_CHANGED | PoRewrite.STALE
