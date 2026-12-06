"""Shards keep every entry identity: msgctxt and plural forms are not merged away.

Before common.page_mapping keyed entries by ``[msgctxt\\x04]msgid`` the
compiler indexed effective messages by msgid alone, so an entry with a
msgctxt replaced the context-free entry of the same msgid in the page's shard
and Sphinx (which looks up the plain msgid) rendered the page untranslated.

Run: python3 -m pytest tests/incremental/test_entry_identity.py -q
"""

from __future__ import annotations

from incremental_fixture import entry


def test_context_entry_does_not_replace_the_plain_msgid(project) -> None:
    project.write_po(entry("A", "plain"), entry("A", "with context", ctx="k"))
    assert project.compile() == 0
    shard = project.shard("a")
    assert shard.gettext("A") == "plain"               # what Sphinx looks up
    assert shard.pgettext("k", "A") == "with context"


def test_editing_the_context_entry_rewrites_only_its_page(project) -> None:
    project.write_po(entry("A", "plain"), entry("A", "c1", ctx="k", locs=("b.rst",)))
    project.compile()
    before = project.shard_mtimes()
    project.write_po(entry("A", "plain"), entry("A", "c2", ctx="k", locs=("b.rst",)))
    project.compile()
    after = project.shard_mtimes()
    assert [slug for slug in after if after[slug] != before[slug]] == ["b.mo"]
    assert project.shard("b").pgettext("k", "A") == "c2"
