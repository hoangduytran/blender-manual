"""Native parity for punctuation-rich plain paragraphs on the direct MIHR path.

The fragment renderer does not run the transforms that follow Sphinx's
Locale transform. Punctuation is eligible only when those transforms leave
the text unchanged. Characters that SmartQuotes, roles, reading hints or
REPEAT records can change must use native rendering.
"""

from html import unescape
import json
import pickle

from docutils import nodes
import pytest
from sphinx.search import js_index

from test_mihr_grouped_native import artifacts, grouped  # noqa: F401  (fixture)
from translations import mihr_paragraph_group
from translations.mihr_paragraph_group import is_sentence
from translations.pending_invalidations import ticket


PUNCTUATED = (
    'Chọn đối tượng, rồi nhấn Ctrl+C; sau đó dán vào: cảnh mới!',
    'Tỷ lệ là 50% hoặc 1/2 = 0,5 với bước #3 và ký hiệu @ cùng ~ hay ^ và $9.',
    'Dùng Shift-A để thêm nút – hoặc chọn menu — rồi xác nhận?',
    'Giá trị mặc định · không đổi khi bạn tắt tùy chọn này.',
)

# SmartQuotes rewrites these only in languages with a docutils quote table
# (for example French). Vietnamese has none, so Sphinx leaves them as typed.
QUOTE_SENSITIVE = (
    "Nhấn 'OK' để xác nhận.",
    'Chọn "Áp dụng" để lưu.',
    'Giá trị này -- không đổi.',
)

NATIVE_ONLY = (
    'Xem thêm ... trong phần sau.',
    'Bấm nút (Áp dụng) để lưu.',
    'Mục [Apply] này cần gợi ý.',
)


class _App:
    def __init__(self, language, smartquotes=True, excludes=None):
        from types import SimpleNamespace
        self.config = SimpleNamespace(language=language, smartquotes=smartquotes,
                                      smartquotes_excludes=excludes or {'languages': ['ja'], 'builders': ['man', 'text']})
        self.env = SimpleNamespace(settings={'language_code': language})
        self.builder = SimpleNamespace(name='html')


def test_eligibility_classes(monkeypatch):
    monkeypatch.setattr(mihr_paragraph_group, '_quote_neutral', False)
    assert all(is_sentence(value) for value in PUNCTUATED)
    assert not any(is_sentence(value) for value in QUOTE_SENSITIVE + NATIVE_ONLY)
    assert mihr_paragraph_group.configure_for(_App('vi')) is True
    assert all(is_sentence(value) for value in PUNCTUATED + QUOTE_SENSITIVE)
    assert not any(is_sentence(value) for value in NATIVE_ONLY)
    assert mihr_paragraph_group.configure_for(_App('fr')) is False
    assert not any(is_sentence(value) for value in QUOTE_SENSITIVE)
    assert mihr_paragraph_group.configure_for(_App('fr', smartquotes=False)) is True
    assert mihr_paragraph_group.configure_for(_App('fr', excludes={'languages': ['fr']})) is True


def _restore_and_render_natively(fixture, prior):
    for path, content in prior.items():
        path.write_bytes(content)
    assert fixture.render() == 0


@pytest.mark.parametrize('values', [PUNCTUATED, QUOTE_SENSITIVE], ids=['punctuation', 'vi-quotes'])
def test_punctuated_group_matches_independent_native_state(grouped, values):  # noqa: F811
    identities = [identity for identity, _ in grouped.extra_paragraphs]
    selection = identities[:len(values)]
    original = {identity: grouped.catalog.get(identity).string for identity in selection}
    previous_page = grouped.html.read_bytes()
    update = grouped.change_group(dict(zip(selection, values)))
    prior = artifacts(grouped)

    assert grouped.render(direct='normal') == 0
    direct = artifacts(grouped)
    timings = next(json.loads(line.split('MIHR authoritative timings ', 1)[1])
                   for line in grouped.log.splitlines() if 'MIHR authoritative timings ' in line)
    assert timings['fragment_count'] == len(values)
    assert timings['html_publication_count'] == 1
    assert ticket(grouped.cfg).documents == ()
    assert update.persist()
    # The native writer escapes ``&`` and cloaks ``@`` as a character reference.
    page = unescape(direct[grouped.html].decode('utf-8'))
    for value in values:
        assert f'<p>{value}</p>' in page

    _restore_and_render_natively(grouped, prior)
    assert grouped.html.read_bytes() == direct[grouped.html]
    assert js_index.loads(grouped.index.read_text()) == js_index.loads(direct[grouped.index].decode())
    observed = pickle.loads(direct[grouped.doctree])
    native = pickle.loads(grouped.doctree.read_bytes())
    assert observed.pformat() == native.pformat()
    for left, right in zip(observed.findall(nodes.paragraph), native.findall(nodes.paragraph), strict=True):
        assert (left.source, left.line, left.rawsource) == (right.source, right.line, right.rawsource)

    grouped.change_group(original)
    assert grouped.render(direct='normal') == 0
    assert grouped.html.read_bytes() == previous_page


@pytest.mark.parametrize('value', NATIVE_ONLY)
def test_transform_sensitive_punctuation_uses_native_rendering(grouped, value):  # noqa: F811
    identity = grouped.extra_paragraphs[0][0]
    grouped.change_group({identity: value})
    prior = artifacts(grouped)
    pending = ticket(grouped.cfg)
    assert grouped.render(direct='normal', status=84) == 84
    assert artifacts(grouped) == prior
    assert ticket(grouped.cfg) == pending
    assert grouped.render() == 0
    assert ticket(grouped.cfg).documents == ()
