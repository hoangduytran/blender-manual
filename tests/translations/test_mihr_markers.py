"""CP-3 investigation: marker identity and marker-based fragment replacement.

Permanent requirement (Hoang, 2026-12-17): every accepted replacement target is
identified unambiguously; missing, duplicate, unknown or stale markers are
rejected; markers never reach published HTML.
"""
from pathlib import Path
import sys

import pytest

from translations import mihr_markers as markers  # pyright: ignore
from translations.mihr_markers import (  # pyright: ignore
    DuplicateMarker, Occurrence, Transaction, UnknownMarker, extract,
    make_token, mint_unique_token)

# The find-replace hex-mnemonic contract, frozen from find-replace's ``_make_token`` and
# ``mint_unique_token`` (src/repl/refs/handler_base.py, find-replace commit
# 1cf9e549e733488b1035545d71b03b2ecb084748). Owner 2026-12-20 02:25: copied, never read
# from that project at test time. Tokens are written with find-replace's ``ZXRST_`` prefix.
FIND_REPLACE_PREFIX = 'ZXRST_'
FIND_REPLACE_TOKENS = (
    ('', 'ZXRST_DA39A3EE_QXZ', 'ZXRST_DA39A3EE_QXZ_2'),
    ('x', 'ZXRST_11F6AD8E_QXZ', 'ZXRST_11F6AD8E_QXZ_2'),
    ('Chọn tất cả các điểm đỉnh.', 'ZXRST_711F49CD_QXZ', 'ZXRST_711F49CD_QXZ_2'),
    ('["vi","a/b","m",0]', 'ZXRST_F41B50C3_QXZ', 'ZXRST_F41B50C3_QXZ_2'),
    ('L’objet « x »', 'ZXRST_59C2EE55_QXZ', 'ZXRST_59C2EE55_QXZ_2'),
)


class Node:
    """Stand-in for a doctree node: identity is all a transaction uses."""


def test_generator_follows_the_find_replace_hex_mnemonic_contract():
    """``make_token`` and ``mint_unique_token`` give find-replace's tokens with this project's prefix."""
    swap = lambda token: token.replace(FIND_REPLACE_PREFIX, markers.TOKEN_PREFIX, 1)  # noqa: E731
    for payload, token, next_unique in FIND_REPLACE_TOKENS:
        assert make_token(payload) == swap(token)
        taken = [make_token(payload), make_token(payload) + '_1']
        assert mint_unique_token(payload, taken) == swap(next_unique)


def test_token_is_safe_in_an_attribute_and_a_selector():
    token = make_token(Occurrence('vi', 'a/b', 'msg', 0).payload())
    assert markers.TOKEN.fullmatch(token)
    assert set(token) <= set('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_') and token[0].isalpha()


def test_repeated_occurrences_get_distinct_stable_tokens():
    first, second = (Transaction('vi', 'doc', 'g1') for _ in range(2))
    tokens = [[transaction.mark(Node(), Occurrence('vi', 'doc', 'same text', ordinal)) for ordinal in (0, 1)]
              for transaction in (first, second)]
    assert tokens[0][0] != tokens[0][1]
    assert tokens[0] == tokens[1]          # deterministic: restart re-derives the same identity


def test_same_occurrence_or_node_twice_is_rejected():
    transaction, node = Transaction('vi', 'doc', 'g1'), Node()
    transaction.mark(node, Occurrence('vi', 'doc', 'm', 0))
    with pytest.raises(DuplicateMarker):
        transaction.mark(Node(), Occurrence('vi', 'doc', 'm', 0))
    with pytest.raises(DuplicateMarker):
        transaction.mark(node, Occurrence('vi', 'doc', 'm', 1))


def test_hash_collision_is_detected_and_resolved(monkeypatch):
    monkeypatch.setattr(markers, 'make_token', lambda payload: 'ZXMIHR_00000000_QXZ')
    transaction = Transaction('vi', 'doc', 'g1')
    tokens = [transaction.mark(Node(), Occurrence('vi', 'doc', message, 0)) for message in ('a', 'b', 'c')]
    assert tokens == ['ZXMIHR_00000000_QXZ', 'ZXMIHR_00000000_QXZ_1', 'ZXMIHR_00000000_QXZ_2']
    assert transaction.collisions == 2


def test_concurrent_languages_never_share_a_token_or_a_binding():
    vi, fr = Transaction('vi', 'doc', 'g1'), Transaction('fr', 'doc', 'g1')
    vi_token = vi.mark(Node(), Occurrence('vi', 'doc', 'm', 0))
    fr_token = fr.mark(Node(), Occurrence('fr', 'doc', 'm', 0))
    assert vi_token != fr_token
    with pytest.raises(markers.MarkerError):
        vi.mark(Node(), Occurrence('fr', 'doc', 'm', 1))
    body = f'<p data-mihr-id="{vi_token}">vi</p>\n'
    _, spans = extract(body)
    with pytest.raises(UnknownMarker):
        fr.verify(spans)


def test_extract_rejects_duplicate_and_malformed_markers_and_reports_missing():
    token = make_token('x')
    with pytest.raises(DuplicateMarker):
        extract(f'<p data-mihr-id="{token}">a</p><p data-mihr-id="{token}">b</p>')
    with pytest.raises(UnknownMarker):
        extract('<p data-mihr-id="M0001">a</p>')
    transaction = Transaction('vi', 'doc', 'g1')
    present = transaction.mark(Node(), Occurrence('vi', 'doc', 'm', 0))
    absent = transaction.mark(Node(), Occurrence('vi', 'doc', 'm', 1))
    _, spans = extract(f'<p data-mihr-id="{present}">a</p>')
    assert transaction.verify(spans) == [absent]     # caller widens the boundary


def test_sphinx_renders_every_structure_with_markers_and_without_change(tmp_path):
    """Through Sphinx's own translator: markers change no byte, and changed elements splice to native."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'conductor'))
    import marker_probe  # pyright: ignore
    from sphinx.application import Sphinx

    source = tmp_path / 'src'
    source.mkdir()
    marker_probe.project(source)
    app = Sphinx(source, source, tmp_path / 'html', tmp_path / 'doctrees', 'html',
                 status=None, warning=None, freshenv=True)
    app.build(force_all=True)
    report = {'documents': {}}
    for doc in ('index', 'other'):
        marker_probe.run(app, doc, report)
    for doc, row in report['documents'].items():
        assert all(value for key, value in row.items() if key != 'targets'), (doc, row)
        assert all(item['found'] for rows in row['targets'].values() for item in rows), doc

