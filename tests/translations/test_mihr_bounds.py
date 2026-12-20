"""MIHR bounds: 64 documents per generation (``MAX_MIHR_DOCUMENTS``), 256 occurrences and 48,000 baseline characters."""

import json
import unittest
from unittest.mock import patch

import test_gettext_identity_native as base
from common.constants import ENV_LIVEHTML_MIHR, MAX_MIHR_DOCUMENTS
from resources.prepared_tree import MARKER
from translations import compiler_receipt as receipts
from translations import pending_invalidations as pending
from translations.incremental_compiler import IncrementalCompiler
from translations.mihr_multi_occurrences import _bounded, _splice, _valid_table
from translations.mihr_paragraph_group import MAX_BASELINE_CHARACTERS, MAX_MESSAGE_CHARACTERS, MAX_PARAGRAPHS


MIHR = {ENV_LIVEHTML_MIHR: '1'}
# The value, not only the name (C3f mutant M9): markers bind up to 64 documents per generation, and the
# paragraph table's 12 went with it (owner 01:23). Changing it is an owner decision; update this pin then.
DOCUMENT_LIMIT = 64
PAGES = [f'p{index:02}' for index in range(DOCUMENT_LIMIT + 1)]


class DocumentBoundTests(unittest.TestCase):
    """The incremental compiler accepts ``MAX_MIHR_DOCUMENTS`` (64) affected documents and refuses one more."""

    write = base.NativeIdentityTests.write
    compile = base.NativeIdentityTests.compile
    mo = base.NativeIdentityTests.mo
    mo_state = base.NativeIdentityTests.mo_state
    translations = base.NativeIdentityTests.translations

    def make_catalog(self):
        catalog = base.NativeIdentityTests.make_catalog(self)
        for page in PAGES:
            (self.src / f'{page}.rst').write_text(f'{page.upper()}\n===\n\nPage text.\n', encoding='utf-8')
            catalog.add(f'Message of page {page}.', f'Original {page}', locations=[(f'manual/{page}.rst', 4)])
        return catalog

    def setUp(self):
        base.NativeIdentityTests.setUp(self)
        self.compile()
        (self.config.build_root / MARKER).touch()
        ticket = pending.ticket(self.cfg)
        pending.acknowledge(self.cfg, ticket, ticket.documents, success=True)
        self.fast = IncrementalCompiler(self.cfg)
        self.assertTrue(self.fast.prime())

    def receipt(self):
        return json.loads(receipts.receipt_path(self.cfg).read_bytes())

    def change(self, pages, value):
        for page in pages:
            self.catalog.get(f'Message of page {page}.').string = f'{value} {page}'
        self.write()

    def test_the_document_limit_is_64(self):
        self.assertEqual(MAX_MIHR_DOCUMENTS, DOCUMENT_LIMIT)

    def test_documents_within_the_limit_compile_and_one_more_falls_back_to_native(self):
        allowed = PAGES[:DOCUMENT_LIMIT]
        self.change(allowed, 'Updated')
        with patch.dict('os.environ', MIHR):
            job = self.fast.compile()
        self.assertIsNotNone(job)
        self.assertEqual(self.receipt()['planned_shards'], allowed)
        self.assertEqual(pending.ticket(self.cfg).documents, tuple(allowed))
        self.assertTrue(job.persist())
        ticket = pending.ticket(self.cfg)
        self.assertTrue(pending.acknowledge(self.cfg, ticket, ticket.documents, success=True))

        self.change(PAGES, 'Again')
        receipt_before, shards_before = self.receipt(), self.mo_state()
        with patch.dict('os.environ', MIHR):
            self.assertIsNone(self.fast.compile())
        # Nothing of the generation past the limit is published incrementally.
        self.assertEqual(self.receipt(), receipt_before)
        self.assertEqual(self.mo_state(), shards_before)
        # The whole generation goes through the native compiler instead.
        with patch.dict('os.environ', MIHR):
            self.compile()
        self.assertNotEqual(self.receipt().get('compilation_mode'), 'incremental')
        self.assertEqual(sorted(pending.ticket(self.cfg).documents), PAGES)
        for page in PAGES:
            self.assertEqual(self.translations(page).gettext(f'Message of page {page}.'), f'Again {page}')

    def test_pending_mo_tracking_is_disabled_beyond_the_document_limit(self):
        with patch.dict('os.environ', MIHR):
            state = receipts.Receipt(self.cfg, None)
        self.assertTrue(state.track_pending_mo)
        self.assertEqual(len(state.pending_mos(PAGES[:DOCUMENT_LIMIT])), DOCUMENT_LIMIT)
        self.assertEqual(state.pending_mos(PAGES), {})


def sentence(index, width=0):
    words = ' '.join(['word'] * width)
    return f'Paragraph number {index} {words} text.'.replace('  ', ' ')


def _page(texts):
    body = ''.join(f'<p>{text}</p>\n' for text in texts)
    return body, f'<html><body>{body}</body></html>'.encode()


def _element_rows(texts, page, body):
    """The occurrence rows markers bind in *page*: one element per text, in page order."""
    rows, cursor = {}, page.index(body.encode())
    for line, text in enumerate(texts, 1):
        fragment = f'<p>{text}</p>\n'.encode()
        rows[text] = [['page.rst', line, text, cursor, cursor + len(fragment)]]
        cursor += len(fragment)
    return rows


class ParagraphBoundTests(unittest.TestCase):
    """An occurrence table beyond 256 rows or 48,000 characters is refused, and a splice keeps it within both."""

    def test_multi_document_occurrence_table_enforces_both_bounds(self):
        sources = {'page.rst'}

        def table(texts, repeat=1):
            return {text: [['page.rst', line, text, 0, 1]] * repeat for line, text in enumerate(texts, 1)}

        self.assertTrue(_valid_table(table([sentence(i) for i in range(MAX_PARAGRAPHS)]), sources))
        self.assertFalse(_valid_table(table([sentence(i) for i in range(MAX_PARAGRAPHS + 1)]), sources))
        # Repeated occurrences count against the 256 bound, not identities.
        self.assertTrue(_valid_table(table([sentence(i) for i in range(MAX_PARAGRAPHS // 2)], 2), sources))
        self.assertFalse(_valid_table(table([sentence(i) for i in range(MAX_PARAGRAPHS // 2 + 1)], 2), sources))
        long_texts = [sentence(i, 140) for i in range(80)]
        self.assertFalse(_valid_table(table(long_texts), sources))

        # Growth past the character bound releases unchanged rows from the end
        # of the page (CP-4); a changed message alone past the bound is refused.
        fitting = [sentence(i, 140) for i in range(30)]
        body, page = _page(fitting)
        rows, cursor = {}, page.index(body.encode())
        for line, text in enumerate(fitting, 1):
            fragment = f'<p>{text}</p>\n'.encode()
            rows[text] = [['page.rst', line, text, cursor, cursor + len(fragment)]]
            cursor += len(fragment)
        self.assertTrue(_valid_table(rows, sources))
        self.assertIsNotNone(_splice(page, rows, {}))
        # Changed messages alone past the bound are refused.
        grown = fitting[0] + ' ' + ' '.join(['more'] * 12000)
        start, end = rows[fitting[0]][0][3:]
        self.assertIsNone(_splice(page, rows, {fitting[0]: (grown, page[start:end], b'<p>x</p>\n')}))

        # A table filled to the bound: a valid message growing in it releases
        # unchanged rows from the end of the page.
        full, total = [], 0
        while total + 2 * len(sentence(len(full), 140)) + len('page.rst') <= MAX_BASELINE_CHARACTERS - 10:
            full.append(sentence(len(full), 140))
            total += 2 * len(full[-1]) + len('page.rst')
        for width in range(140, -1, -1):           # fill to within a few characters
            filler = sentence(len(full), width)
            if total + 2 * len(filler) + len('page.rst') <= MAX_BASELINE_CHARACTERS - 5:
                full.append(filler)
                break
        body, page = _page(full)
        rows, cursor = {}, page.index(body.encode())
        for line, text in enumerate(full, 1):
            fragment = f'<p>{text}</p>\n'.encode()
            rows[text] = [['page.rst', line, text, cursor, cursor + len(fragment)]]
            cursor += len(fragment)
        self.assertTrue(_valid_table(rows, sources))
        longer = (full[0] + ' longer' * 200)[:MAX_MESSAGE_CHARACTERS]
        start, end = rows[full[0]][0][3:]
        spliced = _splice(page, rows, {full[0]: (longer, page[start:end], b'<p>x</p>\n')})
        self.assertIsNotNone(spliced)
        kept = spliced[1]
        self.assertIn(full[0], kept)
        self.assertTrue(_valid_table(kept, sources))
        self.assertEqual(list(kept), full[:len(kept)])              # released from the end
        self.assertLess(len(kept), len(full))


class OccurrenceBoundTests(unittest.TestCase):
    """The bounds on the occurrence table markers bind (``marker_occurrences`` and ``bind_published``, ``_bounded``).

    Transferred in CP8 C3f from the paragraph table's ``native_occurrences``
    tests (C3b): the same 256-row and 48,000-character caps, in page order;
    plus the marker path's eviction rule (*prefer*). The refusal of an
    over-bound table is ``ParagraphBoundTests.test_multi_document_occurrence_table_enforces_both_bounds``.
    """

    sources = {'page.rst'}

    def table(self, texts, prefer=()):
        """The bounded rows of a page of *texts* (every text one element), and the page."""
        body, page = _page(texts)
        return _bounded(_element_rows(texts, page, body), prefer), page

    def test_occurrence_table_is_capped_at_256_rows(self):
        texts = [sentence(index) for index in range(MAX_PARAGRAPHS + 44)]
        table, page = self.table(texts)
        self.assertEqual(sum(map(len, table.values())), MAX_PARAGRAPHS)
        self.assertEqual(set(table), set(texts[:MAX_PARAGRAPHS]))
        self.assertTrue(_valid_table(table, self.sources))
        # A later edit to a paragraph beyond the bound is not in the table, so
        # prepare_document refuses it (changes.keys() <= table.keys()).
        self.assertNotIn(texts[-1], table)
        # An edit inside the bound still splices, moving every later row.
        inside = texts[0]
        start, end = table[inside][0][3:]
        spliced = _splice(page, table, {inside: ('Replacement value text.', page[start:end],
                                                 b'<p>Replacement value text.</p>\n')})
        self.assertIsNotNone(spliced)
        updated_page, updated = spliced
        self.assertIn(b'<p>Replacement value text.</p>\n', updated_page)
        self.assertEqual(updated[inside][0][2], 'Replacement value text.')
        for text in texts[1:MAX_PARAGRAPHS]:
            row = updated[text][0]
            self.assertEqual(updated_page[row[3]:row[4]], f'<p>{text}</p>\n'.encode())

    def test_occurrence_table_is_capped_at_48000_characters(self):
        texts = [sentence(index, 140) for index in range(80)]
        size = len(texts[0]) + len('page.rst') + len(texts[0])
        self.assertGreater(size * len(texts), MAX_BASELINE_CHARACTERS)
        table, _ = self.table(texts)
        used = sum(len(identity) + sum(len(row[0]) + len(row[2]) for row in rows) for identity, rows in table.items())
        self.assertLessEqual(used, MAX_BASELINE_CHARACTERS)
        self.assertGreater(used + size, MAX_BASELINE_CHARACTERS)
        self.assertEqual(list(table), texts[:len(table)])          # kept in page order
        self.assertLess(len(table), len(texts))
        self.assertTrue(_valid_table(table, self.sources))

    def test_an_evicted_message_is_bound_first_when_a_save_changes_it(self):
        """A message the 48,000-character bound evicts from a large page is bound, ahead of the rest, when changed.

        The marker path binds the page again on demand with the changed
        messages as *prefer* (``bind_published``), so a save that changes an
        evicted message stays on MIHR instead of falling back to native.
        """
        texts = [sentence(index, 140) for index in range(80)]
        table, page = self.table(texts)
        evicted = [text for text in texts if text not in table]
        self.assertTrue(evicted)
        changed = {evicted[-1], evicted[0]}
        rebound, _ = self.table(texts, prefer=changed)
        self.assertLessEqual(changed, rebound.keys())
        self.assertTrue(_valid_table(rebound, self.sources))
        # The rows that make room are released from the end of the page.
        others = [text for text in rebound if text not in changed]
        self.assertEqual(others, texts[:len(others)])
        self.assertLess(len(others), len(table))
        # The rebound rows still splice the changed message in place.
        start, end = rebound[evicted[-1]][0][3:]
        self.assertEqual(page[start:end], f'<p>{evicted[-1]}</p>\n'.encode())
        self.assertIsNotNone(_splice(page, rebound, {evicted[-1]: ('Đoạn đã sửa.', page[start:end],
                                                                   'Đoạn đã sửa.'.join(('<p>', '</p>\n')).encode())}))

    def test_an_identity_is_bound_whole_or_not_at_all(self):
        texts = [sentence(index) for index in range(MAX_PARAGRAPHS - 1)]
        body, page = _page(texts)
        rows = _element_rows(texts, page, body)
        # A last identity with two occurrences would exceed 256 rows: it is left out whole.
        repeated = sentence(9999)
        rows[repeated] = [['page.rst', 9999, repeated, len(page), len(page)]] * 2
        table = _bounded(rows)
        self.assertNotIn(repeated, table)
        self.assertEqual(sum(map(len, table.values())), MAX_PARAGRAPHS - 1)
        self.assertIsNone(_bounded({}))
