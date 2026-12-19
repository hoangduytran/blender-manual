"""The derived ``reading_hints.json`` (CP8 C4p-1b; owner rules of 15:00).

The file is a pure function of the REPEAT records: no configuration and no
REPEAT revision. A translated HTML build writes it only when its bytes
change, so an unchanged file keeps its stamp and the ETag it is served with
(304 on revalidation), while a changed one gets a new ETag. Edits that change
the REPEAT revision but no hint (a translation without a hint, shifted lines,
a fresh environment) leave it untouched; the negative control embeds the
revision and shows the same edits would rewrite it.
"""

from __future__ import annotations

import gettext
import json
import os
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from sphinx.util.i18n import CatalogInfo

_REPO_ROOT = Path(__file__).resolve().parents[2]
for _path in (_REPO_ROOT / "build_files" / "extensions", _REPO_ROOT / "tools", Path(__file__).resolve().parent):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import repeatable_builder  # type: ignore[import-not-found]  # noqa: E402
from common.constants import (  # type: ignore[import-not-found]  # noqa: E402
    READING_HINTS_SCHEMA_VERSION,
    REPEATABLE_PO_FORMAT,
    RepeatableEnv,
)
from common.durability import file_stamp, replace_if_changed  # type: ignore[import-not-found]  # noqa: E402
from livehtml.reload_response import serve_revalidated_asset  # type: ignore[import-not-found]  # noqa: E402
from repeatable_json import (  # type: ignore[import-not-found]  # noqa: E402
    encode_reading_hints,
    occurrence_ids,
)
from repeatable_record import RepeatableRecord  # type: ignore[import-not-found]  # noqa: E402
from repeatable_project import CHILD_RST, INDEX_RST, PO, build_app, write_project  # noqa: E402

HINTS = "reading_hints.json"
# Pages of the project and the derived REPEAT files (Sphinx rewrites its own indexes on every build).
OUTPUTS = ("index.html", "child.html", HINTS, "repeatable.po")
PLAIN_LABEL_RST = "\n.. rubric:: Plain Label\n"
PLAIN_LABEL_PO = '\nmsgid "Plain Label"\nmsgstr "Nhãn Thường"\n'


# ---------------------------------------------------------------------------
# The derivation (pure)
# ---------------------------------------------------------------------------


def _record(msgid: str, msgstr: str, ordinal: int, *, tag: str = "title", section: str = "s",
            line: int = 1) -> RepeatableRecord:
    return RepeatableRecord(docname="doc", source_path="manual/doc.rst", source_line=line, node_tagname=tag,
                            msgid=msgid, msgstr=msgstr, html_page="/vi/doc.html", section_id=section,
                            ordinal=ordinal)


def test_only_translated_reading_labels_are_listed_by_occurrence_id() -> None:
    records = [_record("Mask", "Màn Chắn Lọc [Mask]", 0),
               _record("Untranslated", "", 1, line=2),
               _record("Prose", "Văn bản không có gợi ý", 2, line=3, tag="strong"),
               _record("Mask", "Màn Chắn Lọc [Mask]", 3, line=4, tag="strong", section="t"),
               _record("Child Page", "Trang Con (Child Page)", 4, line=5, tag="toctree")]
    document = json.loads(encode_reading_hints("vi", {"doc": records}))
    ids = occurrence_ids("doc", records)
    text = "Màn Chắn Lọc [Mask]"
    assert document["schema"] == READING_HINTS_SCHEMA_VERSION == 1 and document["language"] == "vi"
    assert sorted(document) == ["hints", "language", "pages", "schema"], "no configuration, no revision"
    assert document["hints"] == [["Màn Chắn Lọc [Mask]", text.index("["), len(text), "english_bracket"],
                                 ["Trang Con (Child Page)", 10, 22, "english_bracket"]]
    assert document["pages"] == {"doc.html": {
        "body": {"s": [[ids[0], "title", 0]], "t": [[ids[3], "strong", 0]]},
        "toc": [[ids[4], 1]]}}


def test_the_encoding_is_canonical_and_free_of_line_numbers() -> None:
    first = [_record("Mask", "Màn Chắn Lọc [Mask]", 0, line=1)]
    moved = [_record("Mask", "Màn Chắn Lọc [Mask]", 0, line=40)]
    assert encode_reading_hints("vi", {"doc": first}) == encode_reading_hints("vi", {"doc": moved})
    assert encode_reading_hints("vi", {"doc": first}).endswith(b"\n")


# The bytes of every published schema for _GOLDEN_RECORDS (review-c4p2b F3). An unchanged
# environment keeps a file whose digest it recorded, so an encoder or classifier change that
# alters these bytes must bump READING_HINTS_SCHEMA_VERSION (which makes every environment
# derive and record again) and add the new schema's bytes here; it never edits a published entry.
_GOLDEN_HINTS = {
    1: ('{"hints":[["Màn Chắn Lọc [Mask]",13,19,"english_bracket"],'
        '["Trang Con (Child Page)",10,22,"english_bracket"],["𝔸 Nhãn [Astral]",8,16,"english_bracket"]],'
        '"language":"vi","pages":{"doc.html":{"body":{"s":[["eaaa999df123d111","title",0]],'
        '"t":[["bf63d11424c5d7b3","strong",0],["6004c44616c19609","title",2]]},'
        '"toc":[["4f2a0f4b2275d710",1]]}},"schema":1}\n').encode("utf-8"),
}


def _golden_records() -> dict[str, list[RepeatableRecord]]:
    return {"doc": [_record("Mask", "Màn Chắn Lọc [Mask]", 0),
                    _record("Untranslated", "", 1, line=2),
                    _record("Prose", "Văn bản không có gợi ý", 2, line=3, tag="strong"),
                    _record("Mask", "Màn Chắn Lọc [Mask]", 3, line=4, tag="strong", section="t"),
                    _record("Child Page", "Trang Con (Child Page)", 4, line=5, tag="toctree"),
                    _record("Astral", "𝔸 Nhãn [Astral]", 5, line=6, section="t")]}


def test_the_encoding_of_this_schema_is_frozen() -> None:
    """Any change of the derived bytes needs a schema bump: recorded digests trust unchanged files."""
    assert READING_HINTS_SCHEMA_VERSION in _GOLDEN_HINTS, "a new schema needs its golden bytes"
    assert encode_reading_hints("vi", _golden_records()) == _GOLDEN_HINTS[READING_HINTS_SCHEMA_VERSION], (
        "the reading_hints.json bytes changed: bump READING_HINTS_SCHEMA_VERSION")


def test_offsets_count_utf16_code_units() -> None:
    text = "𝔸 Nhãn [Mask]"
    (row,) = json.loads(encode_reading_hints("vi", {"doc": [_record("Mask", text, 0)]}))["hints"]
    assert row[1:3] == [len("𝔸 Nhãn ") + 1, len(text) + 1], "the astral character is two units"


def test_a_hint_span_that_is_not_one_delimited_group_is_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    """``_hint_row`` exports only a span bounded by one matched delimiter pair (review-cp8-c4p3 S4).

    The classifier's split normally lands on the brackets. The guard is what
    keeps a split that does not (here a lead one character too long, so the
    span starts inside the bracket) from becoming an off-by-one pill range:
    such a record gets no row, so the browser leaves its text unpilled.
    """
    import repeatable_json  # type: ignore[import-not-found]
    from repeatable_extract import TerminalHint  # type: ignore[import-not-found]

    text = "Màn Chắn [Mask]"
    record = _record("Mask", text, 0)
    good = repeatable_json.record_reading_hint("Mask", text)
    assert good is not None and repeatable_json._hint_row(record) is not None
    shifted = TerminalHint(lead=good.lead + "[", bracket=good.bracket, side=good.side, source=good.source)
    monkeypatch.setattr(repeatable_json, "record_reading_hint", lambda msgid, msgstr: shifted)
    assert repeatable_json._hint_row(record) is None
    assert json.loads(encode_reading_hints("vi", {"doc": [record]}))["hints"] == []


# ---------------------------------------------------------------------------
# Sphinx builds of the tiny vi project
# ---------------------------------------------------------------------------


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    """The tiny vi project plus one label whose translation carries no hint."""
    write_project(tmp_path)
    (tmp_path / "index.rst").write_text(INDEX_RST + PLAIN_LABEL_RST, encoding="utf-8")
    (tmp_path / "locale/vi/LC_MESSAGES/messages.po").write_text(PO + PLAIN_LABEL_PO, encoding="utf-8")
    return tmp_path


def _umask() -> int:
    """The process umask (read by setting it and restoring it)."""
    mask = os.umask(0)
    os.umask(mask)
    return mask


def _records(app) -> dict:
    """The REPEAT records the build's environment holds, by document."""
    return getattr(app.env, RepeatableEnv.RECORDS.value)


def _revision(app) -> str:
    """The REPEAT revision of the build's environment."""
    return getattr(app.env, RepeatableEnv.REVISION.value)


def _version(path: Path) -> tuple:
    info = path.stat()
    return file_stamp(info), path.read_bytes()


def _etag(path: Path, validator: str = "") -> tuple[int, str]:
    """``(status, ETag)`` that LiveHTML's static serving answers for *path*."""
    handler = Mock(headers={"If-None-Match": validator} if validator else {})
    serve_revalidated_asset(handler, path, "application/json")
    tag = next(args[1] for args, _ in handler.send_header.call_args_list if args[0] == "ETag")
    return handler.send_response.call_args.args[0], tag


def _set_po(project: Path, old: str, new: str) -> None:
    """Edit the catalogue and compile it, as the Manual's build compiles catalogues before Sphinx runs.

    Sphinx compiles a catalogue only for documents it already rebuilds, and
    re-reads a translated document when its compiled catalogue changes.
    """
    lc_messages = project / "locale/vi/LC_MESSAGES"
    po = lc_messages / "messages.po"
    po.write_text(po.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    CatalogInfo(str(lc_messages), "messages", "utf-8").write_mo("vi")
    # Python's gettext caches a compiled catalogue by path for the process; a
    # separate sphinx-build process would load the new one.
    gettext._translations.clear()  # type: ignore[attr-defined]


def _shift_lines(project: Path) -> None:
    (project / "child.rst").write_text("\n\n" + CHILD_RST, encoding="utf-8")


def _edit_untranslated_paragraph(project: Path) -> None:
    index = project / "index.rst"
    index.write_text(index.read_text(encoding="utf-8").replace("left untranslated", "left alone"), encoding="utf-8")


UNRELATED_EDITS = {
    "paragraph": (_edit_untranslated_paragraph, False),
    "msgstr without a hint": (lambda project: _set_po(project, "Nhãn Thường", "Nhãn Khác"), True),
    "shifted lines": (_shift_lines, True),
    "fresh environment": (lambda _project: None, True),
}


def _rebuild(project: Path, case: str):
    edit, _ = UNRELATED_EDITS[case]
    edit(project)
    return build_app(project, "vi", "vi", fresh=case == "fresh environment")


def test_the_export_equals_the_derivation_from_the_current_records(project: Path) -> None:
    app = build_app(project, "vi", "vi")
    path = Path(app.outdir) / HINTS
    assert path.read_bytes() == encode_reading_hints("vi", _records(app))
    assert path.stat().st_mode & 0o777 == 0o666 & ~_umask(), "served output, created like open() creates files"
    document = json.loads(path.read_bytes())
    assert ["Màn Chắn Lọc [Mask]", 13, 19, "english_bracket"] in document["hints"]
    assert all("Nhãn" not in row[0] for row in document["hints"]), "no hint, no entry"


@pytest.mark.parametrize("case", sorted(UNRELATED_EDITS))
def test_an_unrelated_change_keeps_the_file_and_its_etag(project: Path, case: str) -> None:
    """R2 and R4: the stamp and the ETag survive; the catalogue shows when the revision changed."""
    app = build_app(project, "vi", "vi")
    out = Path(app.outdir)
    revision = _revision(app)
    hints, catalogue = _version(out / HINTS), _version(out / "repeatable.po")
    status, tag = _etag(out / HINTS)
    assert status == 200
    again = _rebuild(project, case)
    assert _version(out / HINTS) == hints
    assert _etag(out / HINTS, tag) == (304, tag)
    revision_changed = UNRELATED_EDITS[case][1]
    assert (_revision(again) != revision) is revision_changed
    assert (_version(out / "repeatable.po") != catalogue) is revision_changed
    assert (out / HINTS).read_bytes() == encode_reading_hints("vi", _records(again))


@pytest.mark.parametrize("case", ["msgstr without a hint", "shifted lines", "fresh environment"])
def test_negative_control_a_file_naming_the_revision_is_rewritten(project: Path, case: str, monkeypatch) -> None:
    """Embedding the REPEAT revision would rewrite the file, and change its ETag, on each of these edits."""
    def export_with_revision(app, store):
        """The export plus the environment's revision."""
        data = encode_reading_hints(app.config.language, store) + _revision(app).encode()
        replace_if_changed(Path(app.outdir) / HINTS, data)

    monkeypatch.setattr(repeatable_builder, "_export_reading_hints", export_with_revision)
    out = Path(build_app(project, "vi", "vi").outdir)
    before = _version(out / HINTS)
    _rebuild(project, case)
    assert _version(out / HINTS) != before


def test_a_changed_hint_gets_a_new_file_and_a_new_etag(project: Path) -> None:
    """R3: the old ETag is answered with the new document."""
    out = Path(build_app(project, "vi", "vi").outdir)
    before = _version(out / HINTS)
    _, tag = _etag(out / HINTS)
    _set_po(project, "Màn Chắn Lọc [Mask]", "Mặt Nạ [Mask]")
    app = build_app(project, "vi", "vi", fresh=False)
    assert _version(out / HINTS) != before
    status, new_tag = _etag(out / HINTS, tag)
    assert status == 200 and new_tag != tag
    assert ["Mặt Nạ [Mask]", 7, 13, "english_bracket"] in json.loads((out / HINTS).read_bytes())["hints"]
    assert (out / HINTS).read_bytes() == encode_reading_hints("vi", _records(app))


def test_a_pilling_setting_is_no_input_of_the_export(project: Path, monkeypatch) -> None:
    """R5: with IS_PILLING_REPEATABLE toggled, nothing is rewritten and no page is written again.

    The setting reaches no Sphinx value (``tests/build_config``); here the
    pages, the hints and the catalogue keep their stamps.
    """
    monkeypatch.setenv("IS_PILLING_REPEATABLE", "0")
    out = Path(build_app(project, "vi", "vi").outdir)
    before = {name: _version(out / name) for name in OUTPUTS}
    monkeypatch.setenv("IS_PILLING_REPEATABLE", "1")
    build_app(project, "vi", "vi", fresh=False)
    assert {name: _version(out / name) for name in OUTPUTS} == before


def test_a_pilling_setting_is_no_input_of_the_derivation(project: Path, monkeypatch) -> None:
    """R5 with a fresh environment, so that the derivation runs again under the other setting."""
    monkeypatch.setenv("IS_PILLING_REPEATABLE", "0")
    out = Path(build_app(project, "vi", "vi").outdir)
    before = _version(out / HINTS)
    monkeypatch.setenv("IS_PILLING_REPEATABLE", "1")
    calls = _count_derivations(monkeypatch)
    build_app(project, "vi", "vi", fresh=True)
    assert calls == ["vi"] and _version(out / HINTS) == before


def test_a_missing_or_damaged_file_is_derived_again(project: Path) -> None:
    out = Path(build_app(project, "vi", "vi").outdir)
    expected = (out / HINTS).read_bytes()
    (out / HINTS).unlink()
    build_app(project, "vi", "vi", fresh=False)
    assert (out / HINTS).read_bytes() == expected
    (out / HINTS).write_bytes(b"{damaged")
    build_app(project, "vi", "vi", fresh=False)
    assert (out / HINTS).read_bytes() == expected


def test_a_stale_file_is_corrected_when_the_catalogue_is_stale(project: Path) -> None:
    """A rolled-back or restored environment no longer matches the catalogue's revision: the hints follow."""
    out = Path(build_app(project, "vi", "vi").outdir)
    expected = (out / HINTS).read_bytes()
    (out / HINTS).write_bytes(encode_reading_hints("vi", {}))
    (out / "repeatable.po").unlink()
    build_app(project, "vi", "vi", fresh=False)
    assert (out / HINTS).read_bytes() == expected


def test_the_export_is_not_gated_by_the_qa_switch(project: Path) -> None:
    app = build_app(project, "vi", "vi", is_check_repeatable=False)
    out = Path(app.outdir)
    assert not (out / "repeatable.po").exists()
    assert (out / HINTS).read_bytes() == encode_reading_hints("vi", _records(app))


def test_a_failed_build_that_changed_records_removes_the_file(project: Path) -> None:
    out = Path(build_app(project, "vi", "vi").outdir)
    _set_po(project, "Màn Chắn Lọc [Mask]", "Mặt Nạ [Mask]")
    app = build_app(project, "vi", "vi", fresh=False)
    assert repeatable_builder._state(app).change
    repeatable_builder.on_build_finished(app, RuntimeError("failed build"))
    assert not (out / HINTS).exists() and not (out / "repeatable.po").exists()


def test_records_without_stable_ids_remove_the_file_with_a_warning(project: Path, monkeypatch) -> None:
    """The ``ValueError`` branch: no hints rather than the previous build's hints for other records.

    The extension logs through Sphinx's logger, which does not propagate to
    pytest's capture, so the logger is replaced by a mock.
    """
    app = build_app(project, "vi", "vi")
    path = Path(app.outdir) / HINTS
    assert path.is_file()
    shared_ordinal = {"doc": [_record("Mask", "Màn Chắn Lọc [Mask]", 0),
                              _record("Mask", "Màn Chắn Lọc [Mask]", 0, line=2)]}
    with pytest.raises(ValueError):
        encode_reading_hints("vi", shared_ordinal)
    logger = Mock()
    monkeypatch.setattr(repeatable_builder, "logger", logger)
    assert repeatable_builder._derive_reading_hints(app, shared_ordinal) is None
    (warning,) = logger.warning.call_args_list
    assert HINTS in warning.args and "share an id or an ordinal" in str(warning.args[-1])
    repeatable_builder._record_hints_digest(app.env, None)
    calls = _count_derivations(monkeypatch)
    repeatable_builder._export_reading_hints(app, shared_ordinal)
    assert not path.exists()
    assert calls == [], "refused records are recorded as no file: nothing is derived again"


OLD_HINT, NEW_HINT = "Màn Chắn Lọc [Mask]", "Mặt Nạ [Mask]"


def _kill_at_the_catalogue(patch) -> None:
    """Stop when the catalogue is about to be written (after the whole export)."""
    def killed(*_args, **_kwargs):
        """A stop between the hints and the catalogue (not an ``Exception``: no failed-build pass)."""
        raise KeyboardInterrupt("stopped before the catalogue is written")
    patch.setattr(repeatable_builder, "_write_artifacts", killed)


def _kill_after_the_hints_write(patch) -> None:
    """Stop inside the export, right after ``reading_hints.json`` is replaced (review C4p-1c F3)."""
    write = repeatable_builder.replace_if_changed

    def write_then_kill(*args, **kwargs):
        """The hints write, then a stop before anything after it in ``build-finished``."""
        write(*args, **kwargs)
        raise KeyboardInterrupt("stopped right after the hints write")
    patch.setattr(repeatable_builder, "replace_if_changed", write_then_kill)


KILL_POINTS = {"at the catalogue write": _kill_at_the_catalogue,
               "right after the hints write": _kill_after_the_hints_write}


def _trust_the_file(patch, app) -> None:
    """Disable the protection: any existing file is taken to hold the digest *app*'s environment recorded."""
    recorded = repeatable_builder._recorded_hints_digest(app.env)
    patch.setattr(repeatable_builder, "_file_digest", lambda path: recorded if path.exists() else None)


# How build B's protection is changed in the crash-then-rollback test: none ("fix"), the
# catalogue removal disabled (hints no longer depend on it), the recorded digest ignored
# (the file trusted as it is: the negative control).
S1_VARIANTS = ("fix", "catalogue-kept", "negative-control")


@pytest.mark.parametrize("kill_point", sorted(KILL_POINTS))
@pytest.mark.parametrize("variant", S1_VARIANTS)
def test_a_stop_before_the_catalogue_then_a_rollback_derives_the_hints_again(
        project: Path, variant: str, kill_point: str, monkeypatch) -> None:
    """Independent review C4p-1 S1: hints of newer records must not outlive a crash and a rollback.

    Build B changes a hint and is killed after the hints are written and
    before the catalogue is: right after the hints file is replaced, or when
    the catalogue is about to be written. Recovery then restores the
    environment pinned after build A (as ``EnvironmentGit.materialize``
    restores a pin) and the edit is reverted, so build C holds build A's
    records, revision and recorded hints digest. C compares the file with
    that digest and derives the hints of the records it holds (C4p-2b:
    the digest, not the catalogue, decides). The stale catalogue is still
    removed before the hints are exported (C4p-1c order). "catalogue-kept"
    disables that removal and shows the hints are corrected all the same.
    The negative control trusts the file (the digest comparison disabled
    in C): B's hints stay.
    """
    first = build_app(project, "vi", "vi")
    out, environment = Path(first.outdir), project / "vi.doctrees" / "environment.pickle"
    revision, first_hints = _revision(first), (out / HINTS).read_bytes()
    pin = environment.read_bytes()
    _set_po(project, OLD_HINT, NEW_HINT)
    with monkeypatch.context() as patch:
        KILL_POINTS[kill_point](patch)
        if variant == "catalogue-kept":
            patch.setattr(repeatable_builder, "_remove_artifacts", lambda _app: None)
        with pytest.raises(KeyboardInterrupt):
            build_app(project, "vi", "vi", fresh=False)
    assert (out / HINTS).read_bytes() != first_hints, "build B wrote the hints of its records"
    catalogue_kept = (out / "repeatable.po").exists()
    assert catalogue_kept is (variant == "catalogue-kept"), "the stale catalogue is removed before the hints"
    environment.write_bytes(pin)
    _set_po(project, NEW_HINT, OLD_HINT)
    with monkeypatch.context() as patch:
        if variant == "negative-control":
            _trust_the_file(patch, first)
        recovered = build_app(project, "vi", "vi", fresh=False)
    assert _revision(recovered) == revision, "build C holds build A's records and revision"
    is_current = (out / HINTS).read_bytes() == encode_reading_hints("vi", _records(recovered))
    assert is_current is (variant != "negative-control"), "reading_hints.json is current after the recovered build"
    if is_current:
        assert (out / HINTS).read_bytes() == first_hints


@pytest.mark.parametrize("removed", [True, False], ids=["fix", "negative-control"])
def test_a_stale_catalogue_is_removed_when_the_check_is_off_and_no_record_changed(
        project: Path, removed: bool, monkeypatch) -> None:
    """Review C4p-1c F2: the removal before the hints depends on the revision, not on changed records.

    The catalogue names another revision (as after an environment rollback),
    the build re-reads nothing and ``is_check_repeatable`` is off, so nothing
    writes it again: it must be gone, not left describing other records. The
    negative control disables the removal and shows the catalogue would stay.
    """
    out = Path(build_app(project, "vi", "vi").outdir)
    catalogue = out / "repeatable.po"
    text = catalogue.read_text(encoding="utf-8")
    revision_line = next(line for line in text.splitlines() if line.startswith(REPEATABLE_PO_FORMAT.revision_comment))
    catalogue.write_text(text.replace(revision_line, REPEATABLE_PO_FORMAT.revision_comment + "another"),
                         encoding="utf-8")
    if not removed:
        monkeypatch.setattr(repeatable_builder, "_remove_artifacts", lambda _app: None)
    app = build_app(project, "vi", "vi", fresh=False, is_check_repeatable=False)
    assert not repeatable_builder._state(app).change, "no record changed"
    assert catalogue.exists() is not removed
    assert (out / HINTS).read_bytes() == encode_reading_hints("vi", _records(app))


def test_english_builds_write_no_hints(project: Path) -> None:
    assert not (Path(build_app(project, "en", None).outdir) / HINTS).exists()


def _count_derivations(monkeypatch) -> list[str]:
    """Record the language of every derivation the build runs."""
    calls: list[str] = []

    def counted(language, records_by_doc):
        """The derivation, counted."""
        calls.append(language)
        return encode_reading_hints(language, records_by_doc)

    monkeypatch.setattr(repeatable_builder, "encode_reading_hints", counted)
    return calls


def test_an_unchanged_build_does_not_derive_again(project: Path, monkeypatch) -> None:
    """The Full Manual derivation costs about 0.3 s: a build whose records and catalogue are current skips it."""
    build_app(project, "vi", "vi")
    calls = _count_derivations(monkeypatch)
    build_app(project, "vi", "vi", fresh=False)
    assert calls == []


def test_negative_control_a_changed_record_is_derived(project: Path, monkeypatch) -> None:
    build_app(project, "vi", "vi")
    calls = _count_derivations(monkeypatch)
    _set_po(project, "Nhãn Thường", "Nhãn Khác")
    build_app(project, "vi", "vi", fresh=False)
    assert calls == ["vi"]


# ---------------------------------------------------------------------------
# C4p-2b: the hints follow the environment's records, not repeatable.po (owner 16:19 item 2)
# ---------------------------------------------------------------------------


def _without_recorded_digest(patch) -> None:
    """Disable the protection: the environment never records what the file must hold."""
    patch.setattr(repeatable_builder, "_recorded_hints_digest", lambda _env: None)


@pytest.mark.parametrize("protected", [True, False], ids=["fix", "negative-control"])
def test_an_unchanged_build_with_the_check_off_does_not_derive_again(
        project: Path, protected: bool, monkeypatch) -> None:
    """With ``is_check_repeatable`` off no catalogue exists, yet an unchanged build derives nothing.

    Fails on dc62b87d9, where a missing catalogue made every build derive
    the hints (about 0.3 s on the full Manual, review C4p-1 N10). The
    negative control removes the recorded digest and shows the build would
    derive them again.
    """
    out = Path(build_app(project, "vi", "vi", is_check_repeatable=False).outdir)
    before = _version(out / HINTS)
    with monkeypatch.context() as patch:
        if not protected:
            _without_recorded_digest(patch)
        calls = _count_derivations(patch)
        build_app(project, "vi", "vi", fresh=False, is_check_repeatable=False)
    assert not (out / "repeatable.po").exists()
    assert (calls == []) is protected
    assert _version(out / HINTS) == before, "the file and its ETag are kept either way"


@pytest.mark.parametrize("protected", [True, False], ids=["fix", "negative-control"])
def test_a_valid_file_of_other_records_is_corrected_while_the_catalogue_is_current(
        project: Path, protected: bool, monkeypatch) -> None:
    """A well-formed file that does not hold the recorded digest is derived again.

    On dc62b87d9 a current catalogue and a parsable file of the right schema
    and language were trusted (review C4p-1 N6). The negative control takes
    any existing file for the recorded one.
    """
    app = build_app(project, "vi", "vi")
    out = Path(app.outdir)
    expected = (out / HINTS).read_bytes()
    (out / HINTS).write_bytes(encode_reading_hints("vi", {}))
    catalogue = _version(out / "repeatable.po")
    with monkeypatch.context() as patch:
        if not protected:
            _trust_the_file(patch, app)
        build_app(project, "vi", "vi", fresh=False)
    assert _version(out / "repeatable.po") == catalogue, "the catalogue was current and is kept"
    assert ((out / HINTS).read_bytes() == expected) is protected


@pytest.mark.parametrize("protected", [True, False], ids=["fix", "negative-control"])
def test_a_rolled_back_environment_with_the_check_off_restores_its_hints(
        project: Path, protected: bool, monkeypatch) -> None:
    """Rollback to an older pin with no catalogue at all: the hints are those of the restored records.

    Build B changes a hint; the environment pinned after build A is then
    restored (as ``EnvironmentGit.materialize`` does) and the edit reverted.
    The digest restored with it names A's hints, so build C writes them
    again. The negative control trusts the file and keeps B's hints.
    """
    first = build_app(project, "vi", "vi", is_check_repeatable=False)
    out, environment = Path(first.outdir), project / "vi.doctrees" / "environment.pickle"
    first_hints, pin = (out / HINTS).read_bytes(), environment.read_bytes()
    _set_po(project, OLD_HINT, NEW_HINT)
    build_app(project, "vi", "vi", fresh=False, is_check_repeatable=False)
    assert (out / HINTS).read_bytes() != first_hints
    environment.write_bytes(pin)
    _set_po(project, NEW_HINT, OLD_HINT)
    with monkeypatch.context() as patch:
        if not protected:
            _trust_the_file(patch, first)
        recovered = build_app(project, "vi", "vi", fresh=False, is_check_repeatable=False)
    assert _revision(recovered) == _revision(first), "build C holds build A's records and revision"
    assert ((out / HINTS).read_bytes() == first_hints) is protected


def test_an_environment_without_the_recorded_digest_gets_it_once_and_keeps_it(
        project: Path, monkeypatch) -> None:
    """An environment pickled before C4p-2b records the digest at its next build and saves it.

    Nothing is read, so the root document is asked for (as for an environment
    from before revisions) and Sphinx pickles the environment; the build
    after that derives nothing. The REPEAT revision is not replaced.
    """
    import pickle

    app = build_app(project, "vi", "vi")
    revision, out = _revision(app), Path(app.outdir)
    hints = _version(out / HINTS)
    delattr(app.env, RepeatableEnv.READING_HINTS.value)
    with open(project / "vi.doctrees" / "environment.pickle", "wb") as stream:
        pickle.dump(app.env, stream, pickle.HIGHEST_PROTOCOL)
    with monkeypatch.context() as patch:
        calls = _count_derivations(patch)
        migrated = build_app(project, "vi", "vi", fresh=False)
    assert calls == ["vi"] and _revision(migrated) == revision
    with monkeypatch.context() as patch:
        calls = _count_derivations(patch)
        build_app(project, "vi", "vi", fresh=False)
    assert calls == []
    assert _version(out / HINTS) == hints


def test_a_recorded_digest_of_another_schema_is_derived_again(project: Path, monkeypatch) -> None:
    """An environment pickled with another schema's digest derives and records its hints again, once.

    The file it has (written under the other schema) is replaced by this
    schema's bytes, and the build after that derives nothing.
    """
    import pickle

    app = build_app(project, "vi", "vi")
    out, expected = Path(app.outdir), (Path(app.outdir) / HINTS).read_bytes()
    _, digest = getattr(app.env, RepeatableEnv.READING_HINTS.value)
    setattr(app.env, RepeatableEnv.READING_HINTS.value, (READING_HINTS_SCHEMA_VERSION + 1, digest))
    with open(project / "vi.doctrees" / "environment.pickle", "wb") as stream:
        pickle.dump(app.env, stream, pickle.HIGHEST_PROTOCOL)
    (out / HINTS).write_bytes(b'{"schema":2}\n')
    with monkeypatch.context() as patch:
        calls = _count_derivations(patch)
        rebuilt = build_app(project, "vi", "vi", fresh=False)
    assert calls == ["vi"]
    assert getattr(rebuilt.env, RepeatableEnv.READING_HINTS.value) == (READING_HINTS_SCHEMA_VERSION, digest)
    assert (out / HINTS).read_bytes() == expected
    with monkeypatch.context() as patch:
        calls = _count_derivations(patch)
        build_app(project, "vi", "vi", fresh=False)
    assert calls == []
