"""Regression tests: reading-hint group enclosure uses matched delimiter pairs.

Owner instruction 2026-12-19 14:16 UTC: in ``(x) y [z] (w)`` the three groups
are structurally independent; the ``(`` of ``(x)`` and the ``)`` of ``(w)``
are not an enclosing pair. Each case asserts both the enclosure result of
the group (``repeatable_extract._is_inside_outer_group`` over the matched
spans of the text) and the final hint decision
(``repeatable_extract.classify_terminal_hint``). The eligibility rules are
unchanged: an independent group is a hint only when its bracket or lead
matches the source msgid.

Run: python3 -m pytest tests/repeatable/test_repeatable_enclosure.py -q
"""

from __future__ import annotations

import os
import sys

import pytest

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (
    os.path.join(_REPO_ROOT, "build_files", "extensions"),
    os.path.join(_REPO_ROOT, "tools"),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import repeatable_extract as rx  # noqa: E402

from common.constants import HintSide  # noqa: E402  # type: ignore[import-not-found]


def _enclosed(text: str, group: str, occurrence: int = 0) -> bool:
    """Enclosure result of the *occurrence*-th ``group`` substring of *text*."""
    start = -1
    for _ in range(occurrence + 1):
        start = text.index(group, start + 1)
    spans = rx._matched_delimiter_spans(text)
    return rx._is_inside_outer_group(spans, start, start + len(group))


# ---------------------------------------------------------------------------
# Enclosure results
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "group", "expected"),
    [
        # Independent groups: no pair spans from (x) to (w).
        ("(x) y [z] (w)", "(x)", False),
        ("(x) y [z] (w)", "[z]", False),
        ("(x) y [z] (w)", "(w)", False),
        ("(x) y (z) (w)", "(z)", False),
        ("[x] y [z] [w]", "[z]", False),
        # Genuinely nested groups.
        ("(a [b] c)", "[b]", True),
        ("[a (b) c]", "(b)", True),
        ("(a (b) c)", "(b)", True),
        ("[a [b] c]", "[b]", True),
        ("(a [b (c) d] e)", "(c)", True),
        ("(a [b (c) d] e)", "[b (c) d]", True),
        ("(a [b] c)", "(a [b] c)", False),
        # Mixed delimiters, side by side and nested in either order.
        ("Lọc [Mask] (ghi chú)", "[Mask]", False),
        ("Lọc [Mask] (ghi chú)", "(ghi chú)", False),
        ("(p) [q] (r [s] t)", "[q]", False),
        ("(p) [q] (r [s] t)", "[s]", True),
        # Adjacent groups.
        ("(x)(y)", "(y)", False),
        ("(x)[y]", "[y]", False),
        ("(x)[y](z)", "[y]", False),
        ("[x](y)[z]", "(y)", False),
        # Malformed or unmatched delimiters enclose nothing.
        ("(x [y) z]", "[y) z]", False),
        ("(x [y) z]", "(x [y)", False),
        ("( [y]", "[y]", False),
        ("[y] )", "[y]", False),
        ("( [y] (x)", "[y]", False),
        ("((x)", "(x)", False),
        ("(( [y] )", "[y]", True),
        ("( [y] ) )", "[y]", True),
    ],
)
def test_enclosure_uses_matched_pairs(text: str, group: str, expected: bool) -> None:
    assert _enclosed(text, group) is expected


@pytest.mark.parametrize("text", ["(x", "x)", "((x", "x))", ")(", "]["])
def test_unmatched_delimiters_form_no_span(text: str) -> None:
    assert rx._matched_delimiter_spans(text) == ()


def test_matched_spans_of_independent_groups() -> None:
    assert sorted(rx._matched_delimiter_spans("(x) y [z] (w)")) == [(0, 3), (6, 9), (10, 13)]


def test_matched_spans_of_crossing_pairs() -> None:
    # Each pair kind is matched on its own; crossing pairs do not contain each other.
    assert sorted(rx._matched_delimiter_spans("(x [y) z]")) == [(0, 6), (3, 9)]


# ---------------------------------------------------------------------------
# Final hint decisions (eligibility rules unchanged)
# ---------------------------------------------------------------------------


def test_independent_middle_group_is_hint_when_it_matches() -> None:
    hint = rx.classify_terminal_hint("(x) y [z] (w)", "z")
    assert hint is not None
    assert (hint.lead, hint.bracket, hint.trailing) == ("(x) y ", "z", " (w)")
    assert hint.side == HintSide.ENGLISH_BRACKET
    assert hint.exact


def test_independent_middle_group_same_kind_is_hint() -> None:
    hint = rx.classify_terminal_hint("Lọc (x) y (Mask) (w)", "Mask")
    assert hint is not None
    assert (hint.lead, hint.bracket, hint.trailing) == ("Lọc (x) y ", "Mask", " (w)")


def test_independent_group_is_not_a_hint_merely_for_being_bracketed() -> None:
    # Enclosure no longer excludes [z], but nothing matches the source.
    assert rx.classify_terminal_hint("(x) y [z] (w)", "Mask") is None


def test_nested_group_is_never_a_hint() -> None:
    assert rx.classify_terminal_hint("Lọc (a [Mask] c)", "Mask") is None
    assert rx.classify_terminal_hint("Lọc [a (Mask) c]", "Mask") is None
    assert rx.classify_terminal_hint("Giao Cắt [Dao] (Intersect [Knife])", "Intersect (Knife)") is None


def test_mixed_delimiters_keep_terminal_and_middle_choice() -> None:
    middle = rx.classify_terminal_hint("Lọc [Mask] (ghi chú)", "Mask")
    assert middle is not None
    assert (middle.bracket, middle.trailing) == ("Mask", " (ghi chú)")
    terminal = rx.classify_terminal_hint("Режим (старый) (mode)", "Mode")
    assert terminal is not None
    assert (terminal.lead, terminal.bracket) == ("Режим (старый) ", "mode")


def test_adjacent_groups_are_independent() -> None:
    after_paren = rx.classify_terminal_hint("Lọc (x)[Mask](y)", "Mask")
    assert after_paren is not None
    assert (after_paren.lead, after_paren.bracket, after_paren.trailing) == ("Lọc (x)", "Mask", "(y)")
    terminal = rx.classify_terminal_hint("Lọc (x)(Mask)", "Mask")
    assert terminal is not None
    assert (terminal.lead, terminal.bracket) == ("Lọc (x)", "Mask")


def test_malformed_delimiters_keep_their_previous_decisions() -> None:
    # Unmatched openers or closers next to a group do not enclose it.
    assert rx.classify_terminal_hint("Lọc ( [Mask]", "Mask").bracket == "Mask"
    assert rx.classify_terminal_hint("Lọc [Mask] )", "Mask").bracket == "Mask"
    # Unbalanced runs still form no group.
    assert rx.classify_terminal_hint("Lọc (Mask", "Mask") is None
    assert rx.classify_terminal_hint("Lọc Mask)", "Mask") is None
    # "((Mask)" forms no exact group; only the unchanged terminal near-miss
    # path (split_terminal_group) reads it, as before.
    doubled = rx.classify_terminal_hint("Lọc ((Mask)", "Mask")
    assert doubled is not None and not doubled.exact
    assert (doubled.lead, doubled.bracket) == ("Lọc (", "Mask")
    # A genuine pair around the group still excludes it.
    assert rx.classify_terminal_hint("Lọc (( [Mask] )", "Mask") is None


def test_malformed_crossing_pairs_are_not_an_enclosure() -> None:
    hint = rx.classify_terminal_hint("Lọc (x [Mask) z]", "Mask) z")
    assert hint is not None
    assert (hint.lead, hint.bracket) == ("Lọc (x ", "Mask) z")


def test_unmatched_opener_before_independent_pair_does_not_enclose() -> None:
    # The ")" belongs to "(x)", not to the unmatched "(" before [Mask].
    hint = rx.classify_terminal_hint("Lọc ( [Mask] (x)", "Mask")
    assert hint is not None
    assert (hint.lead, hint.bracket, hint.trailing) == ("Lọc ( ", "Mask", " (x)")
