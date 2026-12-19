"""Tests for tools/translations/po_shortcuts.py.

Catalogues are read and written through ``common.po_catalog`` (``load_po`` and
``dump_po``, owner standard §C). The tests cover the msgstr rewrite, plural
forms, obsolete entries, the metadata kept, the report that separates
shortcut changes from formatting, and that a second run changes nothing.

Run: python3 -m pytest tests/translations/test_po_shortcuts.py -q
"""

from __future__ import annotations

import os
import sys

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (
    os.path.join(_REPO_ROOT, "tools"),
    os.path.join(_REPO_ROOT, "tools", "translations"),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import po_shortcuts as ps  # noqa: E402
from common.po_catalog import load_po, serialized  # noqa: E402

HEADER = (
    'msgid ""\n'
    'msgstr ""\n'
    '"Project-Id-Version: Blender Manual\\n"\n'
    '"Language: vi\\n"\n'
    '"Plural-Forms: nplurals=1; plural=0;\\n"\n'
    '"MIME-Version: 1.0\\n"\n'
    '"Content-Type: text/plain; charset=utf-8\\n"\n'
    '"Content-Transfer-Encoding: 8bit\\n"\n'
    '\n'
)
RULES = ps._compile_table([["Ctrl", "Cmd"]])


def _canonical(tmp_path, body: str):
    """A catalogue already in the serialization policy's form."""
    po = tmp_path / "blender_manual.po"
    po.write_text(HEADER + body, encoding="utf-8")
    po.write_bytes(serialized(load_po(str(po))))
    return po


def test_only_msgstr_shortcuts_change(tmp_path):
    po = _canonical(tmp_path, (
        '#: ../../manual/x.rst:1\n'
        'msgctxt "Operator"\n'
        'msgid "Press :kbd:`Ctrl-A`"\n'
        'msgstr "Nhấn :kbd:`Ctrl-A`"\n'
        '\n'
        '#: ../../manual/y.rst:1\n'
        '#, fuzzy\n'
        'msgid "no shortcut here, Ctrl"\n'
        'msgstr "không có phím tắt, Ctrl"\n'
    ))
    before = po.read_bytes()
    applied = ps._apply_to_file(str(po), RULES)
    assert applied == ps.Applied(changes=1, messages=1, reformatted=False)
    after = load_po(str(po))
    message = after.get("Press :kbd:`Ctrl-A`", context="Operator")
    assert message.string == "Nhấn :kbd:`Cmd-A`"
    assert message.locations == [("../../manual/x.rst", 1)]
    other = after.get("no shortcut here, Ctrl")
    assert other.string == "không có phím tắt, Ctrl" and other.fuzzy  # outside :kbd:, kept
    assert str(after.locale) == "vi"
    # Only the changed msgstr differs.
    assert po.read_bytes() == before.replace("Nhấn :kbd:`Ctrl-A`".encode(), "Nhấn :kbd:`Cmd-A`".encode())


def test_every_plural_form_and_no_obsolete_entry(tmp_path):
    po = _canonical(tmp_path, (
        'msgid "one key"\n'
        'msgid_plural "keys"\n'
        'msgstr[0] "phím :kbd:`Ctrl`"\n'
        '\n'
        '#~ msgid "old :kbd:`Ctrl`"\n'
        '#~ msgstr "cũ :kbd:`Ctrl`"\n'
    ))
    applied = ps._apply_to_file(str(po), RULES)
    assert applied.changes == 1
    after = load_po(str(po))
    assert after.get("one key").string == ("phím :kbd:`Cmd`",)
    assert after.obsolete["old :kbd:`Ctrl`"].string == "cũ :kbd:`Ctrl`"


def test_a_second_run_changes_nothing(tmp_path):
    po = _canonical(tmp_path, 'msgid "a"\nmsgstr ":kbd:`Ctrl`"\n')
    assert ps._apply_to_file(str(po), RULES).changes == 1
    written = po.read_bytes()
    identity = po.stat().st_ino, po.stat().st_mtime_ns
    assert ps._apply_to_file(str(po), RULES) == ps.Applied(0, 0, False)
    assert po.read_bytes() == written
    assert (po.stat().st_ino, po.stat().st_mtime_ns) == identity


def test_no_match_leaves_the_file_untouched_whatever_its_formatting(tmp_path):
    po = tmp_path / "blender_manual.po"
    original = HEADER + 'msgid ""\n"wrapped "\n"msgid"\nmsgstr "không có phím tắt"\n'
    po.write_text(original, encoding="utf-8")
    mtime_before = po.stat().st_mtime_ns
    assert ps._apply_to_file(str(po), RULES) == ps.Applied(0, 0, False)
    assert po.read_text(encoding="utf-8") == original
    assert po.stat().st_mtime_ns == mtime_before


def test_formatting_only_differences_are_reported_apart(tmp_path):
    po = tmp_path / "blender_manual.po"
    # Wrapped as a 76-column editor writes it; the policy writes it unwrapped.
    po.write_text(HEADER + 'msgid ""\n"wrapped "\n"msgid"\nmsgstr ""\n":kbd:`Ctrl` "\n"tail"\n',
                  encoding="utf-8")
    applied = ps._apply_to_file(str(po), RULES)
    assert applied == ps.Applied(changes=1, messages=1, reformatted=True)
    assert load_po(str(po)).get("wrapped msgid").string == ":kbd:`Cmd` tail"
