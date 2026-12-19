"""CP-3 investigation: marker identity and marker-based fragment replacement.

Permanent requirement (Hoang, 2026-12-17): every accepted replacement target is
identified unambiguously; missing, duplicate, unknown or stale markers are
rejected; markers never reach published HTML.
"""
import ast
import hashlib
import os
from pathlib import Path
import sys

import pytest

from translations import mihr_markers as markers  # pyright: ignore
from translations.mihr_markers import (  # pyright: ignore
    DuplicateMarker, Occurrence, Transaction, UnknownMarker, extract,
    make_token, mint_unique_token)

FIND_REPLACE = Path(os.environ.get('FIND_REPLACE_ROOT', '/Volumes/1TB_BK/hoangduytran/Dev/programming/find-replace'))


class Node:
    """Stand-in for a doctree node: identity is all a transaction uses."""


def _find_replace_generator():
    """``_make_token`` and ``mint_unique_token`` exactly as find-replace defines them."""
    source = FIND_REPLACE / 'src' / 'repl' / 'refs' / 'handler_base.py'
    if not source.is_file():
        pytest.skip('find-replace checkout not available')
    tree = ast.parse(source.read_text(encoding='utf-8'))
    keep = [node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name in ('_make_token', 'mint_unique_token')
            or isinstance(node, ast.Assign) and any(getattr(target, 'id', '') in ('TOKEN_PREFIX', 'TOKEN_SUFFIX')
                                                    for target in node.targets)]
    namespace = {'hashlib': hashlib, 'List': list}
    exec(compile(ast.Module(body=keep, type_ignores=[]), str(source), 'exec'), namespace)
    return namespace


def test_generator_follows_the_find_replace_hex_mnemonic_contract():
    original = _find_replace_generator()
    swap = lambda token: token.replace('ZXRST_', markers.TOKEN_PREFIX, 1)  # noqa: E731
    for payload in ('', 'x', 'Chọn tất cả các điểm đỉnh.', '["vi","a/b","m",0]', 'L’objet « x »'):
        assert make_token(payload) == swap(original['_make_token'](payload))
        taken = [make_token(payload), make_token(payload) + '_1']
        assert mint_unique_token(payload, taken) == swap(original['mint_unique_token'](
            payload, [token.replace(markers.TOKEN_PREFIX, 'ZXRST_', 1) for token in taken]))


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


def test_a_translation_the_reading_hint_annotation_would_mark_is_detected():
    """A live update must not produce text the project's doctree-read annotation would mark."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'build_files' / 'extensions'))
    from docutils import nodes
    from translations.mihr_authoritative import gains_reading_hint  # pyright: ignore

    def translated(cls, msgid, text):
        node = cls(msgid, text)
        node['translated'] = True
        node.source, node.line = '/manual/page.rst', 3
        return node

    assert gains_reading_hint(translated(nodes.term, 'Bake', 'Nướng [Bake]'))
    assert not gains_reading_hint(translated(nodes.term, 'Bake', 'Nướng'))
    sentence = 'Bakes surface normal direction differences between the two levels.'
    assert not gains_reading_hint(translated(nodes.paragraph, sentence, 'Nướng chênh lệch hướng pháp tuyến.'))
