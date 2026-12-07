"""The one msgid-to-page mapping (common.page_mapping), shared by the PO watcher and the shard compiler.

Each case writes an old and a new PO and reads them the way the server's PO
watcher does (``load_po_entries`` + ``diff_entries``). Before the mapping was
unified the watcher missed fuzzy removal, fuzzy addition and second plural
forms, reported fuzzy edits and new untranslated entries, kept unnormalised or
wrong paths, and (like the compiler) merged entries that differ only in msgctxt.

Run: python3 -m pytest tests/build_config/test_page_mapping.py -q
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sphinx_intl.catalog import load_po

from common import page_mapping as pm  # noqa: E402
from common.po_changes import diff_entries, load_po_entries  # noqa: E402

HEADER = ('msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n'
          '"Plural-Forms: nplurals=2; plural=(n != 1);\\n"\n\n')


def entry(msgid: str, msgstr="", locs=("a.rst",), fuzzy=False, ctx=None, plural=None, obsolete=False) -> str:
    lines = [] if obsolete else [f"#: {loc if loc.startswith(('/', '.')) else '../../manual/' + loc}:1" for loc in locs]
    if fuzzy:
        lines.append("#, fuzzy")
    prefix = "#~ " if obsolete else ""
    if ctx:
        lines.append(f'{prefix}msgctxt "{ctx}"')
    lines.append(f'{prefix}msgid "{msgid}"')
    if plural:
        lines.append(f'{prefix}msgid_plural "{plural}"')
        lines += [f'{prefix}msgstr[{i}] "{form}"' for i, form in enumerate(msgstr)]
    else:
        lines.append(f'{prefix}msgstr "{msgstr}"')
    return "\n".join(lines) + "\n\n"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    for page in ("a.rst", "b.rst", "contribute/manual/c.rst", "x.y.rst"):
        (tmp_path / "manual" / page).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "manual" / page).write_text("x", encoding="utf-8")
    (tmp_path / "manual" / "sub").mkdir()
    (tmp_path / "outside.rst").write_text("x", encoding="utf-8")
    (tmp_path / "locale" / "vi" / "LC_MESSAGES").mkdir(parents=True)
    return tmp_path


def diff(project: Path, old: list[str], new: list[str]) -> tuple[set[str], set[str]]:
    lc = project / "locale" / "vi" / "LC_MESSAGES"
    (lc / "old.po").write_text(HEADER + "".join(old), encoding="utf-8")
    (lc / "blender_manual.po").write_text(HEADER + "".join(new), encoding="utf-8")
    src = (project / "manual").resolve()
    keys, docs = diff_entries(load_po_entries(lc / "old.po", src), load_po_entries(lc / "blender_manual.po", src))
    return set(keys), set(docs)


CASES = {
    # name: (old, new, changed entries, affected pages)
    "translation edited": ([entry("A", "x")], [entry("A", "y")], {"A"}, {"a"}),
    "fuzzy removed from a verified translation": ([entry("A", "x", fuzzy=True)], [entry("A", "x")], {"A"}, {"a"}),
    "fuzzy added": ([entry("A", "x")], [entry("A", "x", fuzzy=True)], {"A"}, {"a"}),
    "fuzzy entry edited (not installed)": ([entry("A", "x", fuzzy=True)], [entry("A", "y", fuzzy=True)], set(), set()),
    "translation cleared": ([entry("A", "x")], [entry("A", "")], {"A"}, {"a"}),
    "empty translation filled": ([entry("A", "")], [entry("A", "x")], {"A"}, {"a"}),
    "untranslated entry added": ([entry("B", "b")], [entry("B", "b"), entry("A", "")], set(), set()),
    "translated entry added": ([entry("B", "b")], [entry("B", "b"), entry("A", "x")], {"A"}, {"a"}),
    "translated entry removed": ([entry("B", "b"), entry("A", "x")], [entry("B", "b")], {"A"}, {"a"}),
    "entry made obsolete": ([entry("A", "x")], [entry("A", "x", obsolete=True)], {"A"}, {"a"}),
    "second plural form edited": ([entry("A", ("x", "x2"), plural="As")], [entry("A", ("x", "y2"), plural="As")],
                                  {"A\x01As"}, {"a"}),
    "same msgid, other msgctxt edited": ([entry("A", "x"), entry("A", "c", ctx="k", locs=("b.rst",))],
                                         [entry("A", "x"), entry("A", "d", ctx="k", locs=("b.rst",))],
                                         {"k\x04A"}, {"b"}),
    "translation moved to another page": ([entry("A", "x", locs=("a.rst",))], [entry("A", "x", locs=("b.rst",))],
                                          {"A"}, {"a", "b"}),
    "moved and edited": ([entry("A", "x", locs=("a.rst",))], [entry("A", "y", locs=("b.rst",))], {"A"}, {"a", "b"}),
    "several and repeated locations": ([entry("A", "x", locs=("a.rst", "b.rst", "a.rst"))],
                                       [entry("A", "y", locs=("a.rst", "b.rst", "a.rst"))], {"A"}, {"a", "b"}),
    "stale reference to a deleted page": ([entry("A", "x", locs=("gone.rst",))], [entry("A", "y", locs=("gone.rst",))],
                                          {"A"}, set()),
    "page deleted after the change": ([entry("A", "x", locs=("gone.rst", "a.rst"))], [entry("A", "y", locs=("a.rst",))],
                                      {"A"}, {"a"}),
    "repeated 'manual' component": ([entry("A", "x", locs=("contribute/manual/c.rst",))],
                                    [entry("A", "y", locs=("contribute/manual/c.rst",))], {"A"}, {"contribute/manual/c"}),
    "'..' inside the path": ([entry("A", "x", locs=("../../manual/sub/../a.rst",))],
                             [entry("A", "y", locs=("../../manual/sub/../a.rst",))], {"A"}, {"a"}),
    "path escaping the source tree": ([entry("A", "x", locs=("../../manual/../../outside.rst",))],
                                      [entry("A", "y", locs=("../../manual/../../outside.rst",))], {"A"}, set()),
    "source-relative './' path": ([entry("A", "x", locs=("./a.rst",))], [entry("A", "y", locs=("./a.rst",))], {"A"}, {"a"}),
    "dotted page name": ([entry("A", "x", locs=("x.y.rst",))], [entry("A", "y", locs=("x.y.rst",))], {"A"}, {"x.y"}),
    "no location": ([entry("A", "x", locs=())], [entry("A", "y", locs=())], {"A"}, set()),
}


@pytest.mark.parametrize("old, new, entries, pages", CASES.values(), ids=CASES.keys())
def test_changed_entries_and_affected_pages(project: Path, old, new, entries, pages) -> None:
    assert diff(project, old, new) == (entries, pages)


def test_affected_pages_map_back_to_existing_sources(project: Path) -> None:
    src = (project / "manual").resolve()
    assert pm.doc_source(src, "x.y") == src / "x.y.rst"            # a dot in the name is kept
    assert pm.doc_source(src, "contribute/manual/c").is_file()


def test_entry_without_context_keys_as_its_bare_msgid(project: Path) -> None:
    """Shard caches store entry keys: a context-free PO keys exactly as before contexts counted."""
    po = project / "locale" / "vi" / "LC_MESSAGES" / "blender_manual.po"
    po.write_text(HEADER + entry("A", "x") + entry("A", "c", ctx="k") + entry("P", ("p", "q"), plural="Ps"), encoding="utf-8")
    assert sorted(pm.effective_translations(load_po(str(po)))) == ["A", "P\x01Ps", "k\x04A"]


def test_plural_entry_with_every_form_empty_is_untranslated(project: Path) -> None:
    po = project / "locale" / "vi" / "LC_MESSAGES" / "blender_manual.po"
    po.write_text(HEADER + entry("P", ("", ""), plural="Ps") + entry("Q", ("q", ""), plural="Qs"), encoding="utf-8")
    assert sorted(pm.effective_translations(load_po(str(po)))) == ["Q\x01Qs"]


def test_unreadable_po_gives_no_baseline(project: Path) -> None:
    bad = project / "locale" / "vi" / "LC_MESSAGES" / "blender_manual.po"
    bad.write_bytes(HEADER.encode() + b'msgid "A"\nmsgstr "\xff\xfe"\n')   # not UTF-8: unreadable
    assert load_po_entries(bad, project / "manual") is None
    assert diff_entries(None, pm.CatalogEntries()) == (frozenset(), frozenset())
