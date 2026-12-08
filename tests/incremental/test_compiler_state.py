"""The shard compiler's cache tiers, its persistent state, and recovery.

Each test compiles a three-entry PO into per-page MO shards in-process
(:class:`conftest.Project`) and checks what was written, what was left alone
(shard mtimes), and that damaged or missing state falls back to a correct full
run. ``data/cache_v3_before_extraction.pickle`` was written by the compiler as
it was before it moved to ``tools/incremental`` (keys pickled as
``__main__.CacheKey``), for the same PO as :data:`PO`.

Run: python3 -m pytest tests/incremental/test_compiler_state.py -q
"""

from __future__ import annotations

import os
import pickle
import shutil
from pathlib import Path

import pytest

from incremental_fixture import Project, entry  # noqa: E402
from incremental import compiler  # noqa: E402

GOLDEN_OLD_CACHE = Path(__file__).parent / "data" / "cache_v3_before_extraction.pickle"
PO = (entry("A", "x", locs=("a.rst",)), entry("B", "y", locs=("b.rst", "sub/c.rst")), entry("Z", "z", locs=()))
SHARDS = ["__orphan__.mo", "a.mo", "b.mo", "index.mo", "sub/c.mo"]


def _tier(project: Project, capsys) -> str:
    capsys.readouterr()
    assert project.compile() == 0
    return capsys.readouterr().out.strip()


@pytest.fixture
def built(project: Project, capsys) -> Project:
    project.write_po(*PO)
    assert "tier 4" in _tier(project, capsys)
    assert list(project.shard_mtimes()) == SHARDS
    return project


def _translated(project: Project, slug: str, msgid: str) -> str:
    return project.shard(slug).gettext(msgid)


@pytest.mark.parametrize("msgstr_edit", [False, True])
def test_runtime_plural_change_reaches_all_shards(built, capsys, msgstr_edit):
    if msgstr_edit:
        built.write_po(entry("A", "x2", locs=("a.rst",)), *PO[1:])
    text = built.po.read_text(encoding="utf-8")
    assert "plural=(n != 1)" in text
    built.po.write_text(text.replace("plural=(n != 1)", "plural=(n > 1)"), encoding="utf-8")
    assert "selected FULL:" in _tier(built, capsys)
    assert built.shard("a").plural(0) == built.shard("b").plural(0) == 0
    assert _translated(built, "a", "A") == ("x2" if msgstr_edit else "x")
    assert "tier 1" in _tier(built, capsys)


@pytest.mark.parametrize("force", [False, True])
def test_save_during_compile_cannot_be_claimed_as_compiled(built, capsys, monkeypatch, force):
    built.write_po(entry("A", "version A", locs=("a.rst",)), *PO[1:])
    save = compiler.write_po_snapshot

    def edit(*args):
        save(*args)
        built.write_po(entry("A", "version B", locs=("a.rst",)), *PO[1:])
        built.write_po(entry("A", "version C", locs=("a.rst",)), *PO[1:])

    with monkeypatch.context() as patch:
        patch.setattr(compiler, "write_po_snapshot", edit)
        assert built.compile(*(["--force-rebuild"] if force else [])) == 0
    assert _translated(built, "a", "A") == "version A"
    assert "tier 1" not in _tier(built, capsys)
    assert _translated(built, "a", "A") == "version C"


@pytest.mark.parametrize("stage", ["sha256_file", "load_po"])
def test_save_during_input_capture_leaves_old_shards_and_cache(built, capsys, monkeypatch, stage):
    old_cache = built.record.cache_path.read_bytes()
    old_times = built.shard_mtimes()
    built.write_po(entry("A", "version A", locs=("a.rst",)), *PO[1:])
    original = getattr(compiler, stage)

    def edit(*args):
        result = original(*args)
        built.write_po(entry("A", "version B", locs=("a.rst",)), *PO[1:])
        return result

    with monkeypatch.context() as patch:
        patch.setattr(compiler, stage, edit)
        assert built.compile() == 1
    assert "PO changed while" in capsys.readouterr().err
    assert built.record.cache_path.read_bytes() == old_cache
    assert built.shard_mtimes() == old_times
    assert "selected PARTIAL" in _tier(built, capsys)
    assert _translated(built, "a", "A") == "version B"


@pytest.mark.parametrize("tier", [1, 2, 3])
def test_save_during_cached_output_validation(built, capsys, monkeypatch, tier):
    if tier == 2:
        os.utime(built.po)
    elif tier == 3:
        built.po.write_bytes(built.po.read_bytes() + b"\n")
    old_cache = built.record.cache_path.read_bytes()
    original = compiler.cached_outputs_intact

    def edit(*args):
        intact = original(*args)
        built.write_po(entry("A", "latest", locs=("a.rst",)), *PO[1:])
        return intact

    with monkeypatch.context() as patch:
        patch.setattr(compiler, "cached_outputs_intact", edit)
        assert built.compile() == 1
    assert "PO changed while validating cached outputs" in capsys.readouterr().err
    assert built.record.cache_path.read_bytes() == old_cache
    assert "selected PARTIAL" in _tier(built, capsys)
    assert _translated(built, "a", "A") == "latest"


@pytest.mark.parametrize("partial", [False, True])
@pytest.mark.parametrize("change", ["add", "remove", "nested", "rename"])
def test_include_edit_during_compile_is_revalidated(project, capsys, monkeypatch, partial, change):
    src = project.root / "manual"
    fragment = src / "note.rst.frag"
    fragment.write_text("Shared sentence.\n", encoding="utf-8")
    wrapper = src / "wrapper.rst.frag"
    wrapper.write_text(".. include:: note.rst.frag\n", encoding="utf-8")
    (src / "a.rst").write_text(".. include:: wrapper.rst.frag\n", encoding="utf-8")
    (src / "b.rst").write_text(
        ".. include:: note.rst.frag\n" if change == "remove" else "Page b.\n", encoding="utf-8")
    renamed = src / "renamed.rst.frag"
    locations = (fragment.name, renamed.name) if change == "rename" else (fragment.name,)
    translation = entry("Shared sentence.", "Translated.", locs=locations)
    if partial:
        project.write_po(translation, *PO)
        assert "tier 4" in _tier(project, capsys)
    project.write_po(translation, entry("A", "edited", locs=("a.rst",)), *PO[1:])
    original = compiler.write_po_snapshot

    def edit_before_cache(*args):
        original(*args)
        if change == "add":
            (src / "b.rst").write_text(".. include:: note.rst.frag\n", encoding="utf-8")
        elif change == "remove":
            (src / "b.rst").write_text("Page b.\n", encoding="utf-8")
        elif change == "nested":
            wrapper.write_text("No include now.\n", encoding="utf-8")
        else:
            fragment.rename(renamed)
            wrapper.write_text(".. include:: renamed.rst.frag\n", encoding="utf-8")

    with monkeypatch.context() as patch:
        patch.setattr(compiler, "write_po_snapshot", edit_before_cache)
        assert ("partial" in _tier(project, capsys)) == partial
    assert "selected FULL: include routing previously unverified" in _tier(project, capsys)
    msgid = "Shared sentence."
    assert _translated(project, "a", msgid) == (msgid if change == "nested" else "Translated.")
    assert _translated(project, "b", msgid) == ("Translated." if change == "add" else msgid)
    assert "tier 1" in _tier(project, capsys)


# --- tiers: nothing written when nothing changed --------------------------------

def test_an_unchanged_po_is_recognised_at_each_tier_and_no_shard_is_rewritten(built: Project, capsys) -> None:
    before = built.shard_mtimes()
    assert "tier 1" in _tier(built, capsys)
    os.utime(built.po, ns=(built._clock + 10**9, built._clock + 10**9))          # touched, same bytes
    assert "tier 2" in _tier(built, capsys)
    built.write_po("# translator comment\n", *PO)                                 # new bytes, same meaning
    assert "tier 3" in _tier(built, capsys)
    assert built.shard_mtimes() == before


def test_one_edit_rewrites_only_its_page_shard(built: Project, capsys) -> None:
    before = built.shard_mtimes()
    built.write_po(entry("A", "x2", locs=("a.rst",)), *PO[1:])
    log = _tier(built, capsys)
    assert "partial" in log and "selected PARTIAL: effective changes=1 referenced document domains=1" in log
    after = built.shard_mtimes()
    assert [name for name in SHARDS if after[name] != before[name]] == ["a.mo"]
    assert _translated(built, "a", "A") == "x2"


@pytest.mark.parametrize("old, new, installed", [
    (dict(fuzzy=True), dict(), "x"),                 # fuzzy removed: the translation appears
    (dict(), dict(fuzzy=True), "A"),                 # fuzzy added: the page falls back to English
    (dict(), dict(msgstr=""), "A"),                  # cleared
], ids=["fuzzy-removed", "fuzzy-added", "cleared"])
def test_fuzzy_and_cleared_transitions_reach_the_page(project: Project, capsys, old, new, installed) -> None:
    project.write_po(entry("A", **{"msgstr": "x", "locs": ("a.rst",), **old}), *PO[1:])
    _tier(project, capsys)
    before = project.shard_mtimes()
    project.write_po(entry("A", **{"msgstr": "x", "locs": ("a.rst",), **new}), *PO[1:])
    assert "selected FULL: routing fingerprint changed" in _tier(project, capsys)
    assert _translated(project, "a", "A") == installed
    assert project.shard_mtimes()["b.mo"] == before["b.mo"]


# --- missing, corrupt or foreign state ---------------------------------------------

def _damage(path: Path, how: str) -> None:
    if how == "missing":
        path.unlink()
    elif how == "garbage":
        path.write_bytes(b"not a pickle")
    elif how == "truncated":
        path.write_bytes(path.read_bytes()[:40])
    elif how == "future-version":
        data = pickle.loads(path.read_bytes())
        data["version"] = 99
        path.write_bytes(pickle.dumps(data))
    elif how == "field-missing":
        data = pickle.loads(path.read_bytes())
        del data["doc_hashes"]
        path.write_bytes(pickle.dumps(data))


@pytest.mark.parametrize("how", ["missing", "garbage", "truncated", "future-version", "field-missing"])
def test_a_bad_cache_falls_back_to_a_correct_full_run(built: Project, capsys, how: str) -> None:
    _damage(built.record.cache_path, how)
    built.write_po(entry("A", "x2", locs=("a.rst",)), *PO[1:])
    out = _tier(built, capsys)
    assert "tier 4" in out and "partial" not in out
    assert (_translated(built, "a", "A"), _translated(built, "b", "B")) == ("x2", "y")
    assert "tier 1" in _tier(built, capsys)          # and the cache is whole again


def test_cache_written_before_the_extraction_is_verified_once(built: Project, capsys) -> None:
    """A full metadata verification must not replace shards or purge the environment.

    The shards on disk are those the old compiler wrote (the extraction left
    shard bytes unchanged); only the cache is the old file.
    """
    shutil.copyfile(GOLDEN_OLD_CACHE, built.record.cache_path)
    env_pickle = built.record.doctree_dir / "environment.pickle"
    env_pickle.parent.mkdir(parents=True, exist_ok=True)
    env_pickle.write_bytes(b"env")
    before = built.shard_mtimes()
    os.utime(built.po, ns=(built._clock + 10**9, built._clock + 10**9))
    assert "cache lacks runtime MO metadata (one-time verification)" in _tier(built, capsys)
    assert env_pickle.exists() and built.shard_mtimes() == before
    assert b"__main__" not in built.record.cache_path.read_bytes()     # rewritten with plain keys
    assert "tier 1" in _tier(built, capsys)


@pytest.mark.parametrize("lost", ["shard-directory", "one-shard"])
def test_lost_shards_are_rebuilt_even_when_the_po_is_unchanged(built: Project, capsys, lost: str) -> None:
    if lost == "shard-directory":
        shutil.rmtree(built.record.shard_lc_dir)
    else:
        (built.record.shard_lc_dir / "a.mo").unlink()
    out = _tier(built, capsys)
    reason = "shard directory missing" if lost == "shard-directory" else "missing MO shard for a"
    assert "tier 4" in out and reason in out
    assert list(built.shard_mtimes()) == SHARDS and _translated(built, "a", "A") == "x"


def test_corrupt_snapshot_without_cache_still_builds(built: Project, capsys) -> None:
    built.record.cache_path.unlink()
    built.record.snapshot_path.write_bytes(b"\xff\xfe garbage")
    built.write_po(entry("A", "x2", locs=("a.rst",)), *PO[1:])
    assert "tier 4" in _tier(built, capsys)
    assert _translated(built, "a", "A") == "x2"


# --- documents removed or renamed ------------------------------------------------------

def test_removed_page_loses_its_shard(built: Project, capsys) -> None:
    (built.root / "manual" / "b.rst").unlink()
    built.write_po(*PO)                               # PO not yet regenerated: stale b.rst reference
    _tier(built, capsys)
    assert "b.mo" not in built.shard_mtimes() and _translated(built, "sub/c", "B") == "y"


def test_renamed_page_gets_a_shard_under_its_new_name(built: Project, capsys) -> None:
    (built.root / "manual" / "b.rst").rename(built.root / "manual" / "b2.rst")
    built.write_po(PO[0], entry("B", "y", locs=("b2.rst", "sub/c.rst")), PO[2])
    _tier(built, capsys)
    names = built.shard_mtimes()
    assert "b.mo" not in names and _translated(built, "b2", "B") == "y"


# --- a failed run is never recorded as done ---------------------------------------------

def _raise_disk_full(*_args, **_kwargs):
    raise OSError("disk full")


@pytest.mark.parametrize("path, target", [("full", "emit_shards"), ("partial", "write_or_delete_doc_shard")])
def test_a_run_that_fails_midway_leaves_the_cache_and_is_redone(built: Project, capsys, monkeypatch,
                                                                  path: str, target: str) -> None:
    cache_before = built.record.cache_path.read_bytes()
    if path == "full":
        built.record.cache_path.unlink()
    monkeypatch.setattr(compiler, target, _raise_disk_full)
    built.write_po(entry("A", "x2", locs=("a.rst",)), *PO[1:])
    with pytest.raises(OSError):
        built.compile()
    assert (built.record.cache_path.read_bytes() == cache_before) if path == "partial" \
        else not built.record.cache_path.exists()
    monkeypatch.undo()
    assert "tier 4" in _tier(built, capsys)
    assert _translated(built, "a", "A") == "x2"
