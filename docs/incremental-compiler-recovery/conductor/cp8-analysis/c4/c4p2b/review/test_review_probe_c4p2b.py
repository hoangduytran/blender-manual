"""Reviewer probes (not for commit)."""
from __future__ import annotations
from pathlib import Path
import pytest
from test_reading_hints_export import (  # noqa
    project, build_app, _set_po, OLD_HINT, NEW_HINT, HINTS, _records, _count_derivations, repeatable_builder,
)
from repeatable_json import encode_reading_hints  # noqa


def test_probe_kill_before_the_hints_write_no_rollback(project: Path, monkeypatch) -> None:
    """New revision+digest pickled, build stopped before the hints write; next unchanged build corrects."""
    first = build_app(project, "vi", "vi", is_check_repeatable=False)
    out = Path(first.outdir)
    old = (out / HINTS).read_bytes()
    _set_po(project, OLD_HINT, NEW_HINT)
    with monkeypatch.context() as patch:
        def killed(*_a, **_k):
            raise KeyboardInterrupt("stop before export")
        patch.setattr(repeatable_builder, "_export_reading_hints", killed)
        with pytest.raises(KeyboardInterrupt):
            build_app(project, "vi", "vi", fresh=False, is_check_repeatable=False)
    assert (out / HINTS).read_bytes() == old
    again = build_app(project, "vi", "vi", fresh=False, is_check_repeatable=False)
    assert (out / HINTS).read_bytes() == encode_reading_hints("vi", _records(again))
    assert (out / HINTS).read_bytes() != old


def test_probe_encoder_change_without_schema_bump(project: Path, monkeypatch) -> None:
    """An encoder output change with the same schema: is the old file kept (trusted)?"""
    first = build_app(project, "vi", "vi", is_check_repeatable=False)
    out = Path(first.outdir)
    old = (out / HINTS).read_bytes()

    def new_encoder(language, records):
        return encode_reading_hints(language, records).replace(b'"', b'"', 1) + b"\n"
    monkeypatch.setattr(repeatable_builder, "encode_reading_hints", new_encoder)
    build_app(project, "vi", "vi", fresh=False, is_check_repeatable=False)
    print("KEPT_OLD" if (out / HINTS).read_bytes() == old else "REWRITTEN")
    assert (out / HINTS).read_bytes() == old  # documents the behaviour: old encoder output trusted
