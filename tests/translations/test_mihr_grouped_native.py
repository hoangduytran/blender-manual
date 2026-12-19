"""Exercise complete grouped generations with native Sphinx and real MO shards."""

import json
import os
import pickle
from unittest.mock import patch

from docutils import nodes
import pytest
from sphinx.search import js_index

import test_mihr_authoritative_native as baseline
from common.constants import ENV_MIHR_GROUPED
from translations.mihr_reconciliation import ReconciliationError
from translations.pending_invalidations import FRAGMENT_BASE, ticket

# Every test of this module drives the single-document lane.
pytestmark = pytest.mark.skip(reason='C3d: single lane unreachable since C3c; ported in C3b')


class GroupFixture(baseline.AuthoritativeMIHRNativeTests):
    __test__ = False
    extra_paragraphs = tuple((f'This independent paragraph has sequence number {i}.',
                              f'Đây là nội dung riêng mang số thứ tự {i}.') for i in range(50))

    def change_group(self, changes):
        for identity, new_value in changes.items():
            self.catalog.get(identity).string = new_value
        self.write()
        result = self.compiler.compile()
        self.assertIsNotNone(result)
        return result

    def base_table(self):
        return json.loads(self.receipt.read_bytes())[FRAGMENT_BASE]['paragraphs']


@pytest.fixture
def grouped():
    fixture = GroupFixture()
    with patch.dict(os.environ, {ENV_MIHR_GROUPED: '1'}):
        try:
            fixture.setUp()
            yield fixture
        finally:
            fixture.doCleanups()


def artifacts(grouped):
    return {path: path.read_bytes() for path in
            (grouped.html, grouped.parent, grouped.index, grouped.doctree, grouped.environment, grouped.receipt)}


@pytest.mark.parametrize('count', [2, 5, 50])
def test_grouped_edits_match_independent_native_state(grouped, count):
    identities = [identity for identity, _ in grouped.extra_paragraphs]
    selection = (identities[::2] + identities[1::2])[:count]
    original_values = {identity: grouped.catalog.get(identity).string for identity in selection}
    changes = {identity: f'Nội dung mới có dấu và thêm từ xylophon số {index}.'
               for index, identity in enumerate(selection)}
    previous_page = grouped.html.read_bytes()
    previous_table = grouped.base_table()
    assert set(identities) <= previous_table.keys()
    update = grouped.change_group(changes)
    prior = artifacts(grouped)

    assert grouped.render(direct='normal') == 0
    after = artifacts(grouped)
    updated = grouped.base_table()
    previous_ranges, after_ranges = [], []
    for identity in selection:
        previous_ranges.append(tuple(previous_table[identity][2:]))
        after_ranges.append(tuple(updated[identity][2:]))
    for body, ranges in ((previous_page, previous_ranges), (after[grouped.html], after_ranges)):
        for start, end in sorted(ranges, reverse=True):
            body = body[:start] + b'<p>CHANGED</p>' + body[end:]
        if ranges is previous_ranges:
            outside_changes = body
        else:
            assert body == outside_changes
    assert after[grouped.parent] == prior[grouped.parent]
    timings = next(json.loads(line.split('MIHR authoritative timings ', 1)[1])
                   for line in grouped.log.splitlines() if 'MIHR authoritative timings ' in line)
    assert timings['fragment_count'] == timings['node_update_count'] == count
    assert timings['environment_serialization_count'] == timings['html_publication_count'] == 1
    assert timings['doctree_write_count'] == timings['native_index_update_count'] == 1
    assert ticket(grouped.cfg).documents == ()
    assert update.persist()

    for path, content in prior.items():
        path.write_bytes(content)
    assert grouped.render() == 0
    assert grouped.html.read_bytes() == after[grouped.html]
    assert js_index.loads(grouped.index.read_text()) == js_index.loads(after[grouped.index].decode())
    observed = pickle.loads(after[grouped.doctree])
    native = pickle.loads(grouped.doctree.read_bytes())
    assert observed.pformat() == native.pformat()
    for left, right in zip(observed.findall(nodes.paragraph), native.findall(nodes.paragraph), strict=True):
        assert (left.source, left.line, left.rawsource) == (right.source, right.line, right.rawsource)
    for name in ('dependencies', 'files_to_rebuild', 'toctree_includes'):
        assert getattr(pickle.loads(after[grouped.environment]), name) == getattr(
            pickle.loads(grouped.environment.read_bytes()), name)
    grouped.change_group(original_values)
    assert grouped.render(direct='normal') == 0
    assert grouped.html.read_bytes() == previous_page


def test_duplicate_new_text_and_shifted_untouched_span_survive(grouped):
    early, later, untouched = [message for message, _ in grouped.extra_paragraphs[:3]]
    old_untouched_offset = grouped.base_table()[untouched][2]
    duplicate = 'Câu văn đã chỉnh với nhiều dấu tiếng Việt.'
    first = grouped.change_group({early: duplicate, later: duplicate})
    assert grouped.render(direct='normal') == 0
    assert first.persist()
    assert grouped.base_table()[untouched][2] != old_untouched_offset
    assert grouped.html.read_text().count(duplicate) == 2

    second = grouped.change_group({early: 'This is considerably shorter.', untouched: 'Đoạn tiếp theo đã đổi.'})
    assert grouped.render(direct='normal') == 0
    assert second.persist()
    assert grouped.html.read_text().count(duplicate) == 1
    assert 'Đoạn tiếp theo đã đổi.' in grouped.html.read_text()
    prior = artifacts(grouped)
    assert grouped.render(with_ticket=False) == 0
    assert '0 added, 0 changed, 0 removed' in grouped.log
    assert grouped.html.read_bytes() == prior[grouped.html]


def test_one_structural_member_requires_native_for_whole_group(grouped):
    group = {grouped.msgid: 'Đây là nội dung đã sửa.',
             grouped.other_msgid: '*Định dạng* này cần được bảo toàn.'}
    grouped.change_group(group)
    prior = artifacts(grouped)
    pending = ticket(grouped.cfg)
    assert grouped.render(direct='normal', status=84) == 84
    assert artifacts(grouped) == prior
    assert ticket(grouped.cfg) == pending
    assert grouped.render() == 0
    assert 'Đây là nội dung đã sửa.' in grouped.html.read_text()
    assert '<em>Định dạng</em>' in grouped.html.read_text()
    assert ticket(grouped.cfg).documents == ()


@pytest.mark.parametrize('point', ['exit-html', 'exit-index', 'exit-doctree', 'exit', 'exit-before-ack'])
def test_grouped_interruption_keeps_whole_generation_pending(grouped, point):
    changes = {grouped.msgid: 'Một nội dung cập nhật với xylophon.',
               grouped.other_msgid: 'Hai đoạn đã cập nhật cùng nhau.'}
    grouped.change_group(changes)
    old_html = grouped.html.read_bytes()
    pending = ticket(grouped.cfg)
    assert grouped.render(direct=point, status=83) == 83
    assert ticket(grouped.cfg) == pending
    if point == 'exit-html':
        assert grouped.html.read_bytes() == old_html
    else:
        assert all(value in grouped.html.read_text() for value in changes.values())
    assert grouped.render() == 0
    assert all(value in grouped.html.read_text() for value in changes.values())
    assert ticket(grouped.cfg).documents == ()


def test_newer_group_supersedes_published_group_before_acknowledgement(grouped):
    grouped.change_group({grouped.msgid: 'Bản chỉnh sửa trước.', grouped.other_msgid: 'Đoạn khác đã đổi.'})
    previous = ticket(grouped.cfg)
    latest = {grouped.msgid: 'Bản cập nhật hiện hành.', grouped.other_msgid: 'Đoạn thứ hai hiện hành.'}

    def next_save():
        grouped.change_group(latest)

    with pytest.raises(ReconciliationError):
        grouped.render(direct='normal', before_ack=next_save)
    pending = ticket(grouped.cfg)
    assert pending.generation > previous.generation
    assert pending.documents == ('y',)
    assert grouped.render() == 0
    assert all(value in grouped.html.read_text() for value in latest.values())
    assert ticket(grouped.cfg).documents == ()
