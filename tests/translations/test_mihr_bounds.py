"""MIHR bounds: 12 documents per generation, 256 paragraphs and 48,000 baseline characters."""

import json
import unittest
from unittest.mock import patch

from docutils import nodes
from docutils.frontend import get_default_settings
from docutils.parsers.rst import Parser
from docutils.utils import new_document

import test_gettext_identity_native as base
from common.constants import ENV_LIVEHTML_MIHR, ENV_MIHR_MARKERS, ENV_MIHR_MULTIDOC, mihr_document_limit

MAX_MIHR_DOCUMENTS = mihr_document_limit()
from resources.prepared_tree import MARKER
from translations import compiler_receipt as receipts
from translations import pending_invalidations as pending
from translations.incremental_compiler import IncrementalCompiler
from translations.mihr_multi_occurrences import _splice, _valid_table, native_occurrences
from translations.mihr_paragraph_group import (
    MAX_BASELINE_CHARACTERS, MAX_MESSAGE_CHARACTERS, MAX_PARAGRAPHS, assemble_page, native_paragraphs,
)


MULTIDOC = {ENV_LIVEHTML_MIHR: '1', ENV_MIHR_MULTIDOC: '1'}
PAGES = [f'p{index:02}' for index in range(MAX_MIHR_DOCUMENTS + 1)]


class DocumentBoundTests(unittest.TestCase):
    """The incremental compiler accepts 12 affected documents and refuses 13."""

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

    def test_twelve_documents_compile_and_thirteen_fall_back_to_native(self):
        allowed = PAGES[:MAX_MIHR_DOCUMENTS]
        self.change(allowed, 'Updated')
        with patch.dict('os.environ', MULTIDOC):
            job = self.fast.compile()
        self.assertIsNotNone(job)
        self.assertEqual(self.receipt()['planned_shards'], allowed)
        self.assertEqual(pending.ticket(self.cfg).documents, tuple(allowed))
        self.assertTrue(job.persist())
        ticket = pending.ticket(self.cfg)
        self.assertTrue(pending.acknowledge(self.cfg, ticket, ticket.documents, success=True))

        self.change(PAGES, 'Again')
        receipt_before, shards_before = self.receipt(), self.mo_state()
        with patch.dict('os.environ', MULTIDOC):
            self.assertIsNone(self.fast.compile())
        # Nothing of the 13-document generation is published incrementally.
        self.assertEqual(self.receipt(), receipt_before)
        self.assertEqual(self.mo_state(), shards_before)
        # The whole generation goes through the native compiler instead.
        with patch.dict('os.environ', MULTIDOC):
            self.compile()
        self.assertNotEqual(self.receipt().get('compilation_mode'), 'incremental')
        self.assertEqual(sorted(pending.ticket(self.cfg).documents), PAGES)
        for page in PAGES:
            self.assertEqual(self.translations(page).gettext(f'Message of page {page}.'), f'Again {page}')

    def test_pending_mo_tracking_is_disabled_beyond_twelve_documents(self):
        with patch.dict('os.environ', MULTIDOC):
            state = receipts.Receipt(self.cfg, None)
        self.assertTrue(state.track_multidoc_mo)
        self.assertEqual(len(state.pending_mos(PAGES[:MAX_MIHR_DOCUMENTS])), MAX_MIHR_DOCUMENTS)
        self.assertEqual(state.pending_mos(PAGES), {})


def sentence(index, width=0):
    words = ' '.join(['word'] * width)
    return f'Paragraph number {index} {words} text.'.replace('  ', ' ')


def _doctree(texts, source):
    settings = get_default_settings(Parser)
    document = new_document(str(source), settings)
    for line, text in enumerate(texts, 1):
        paragraph = nodes.paragraph(text, text)
        paragraph.source, paragraph.line = str(source), line
        paragraph['translated'] = True
        document += paragraph
    return document


class _Builder:
    @staticmethod
    def render_partial(node):
        return {'fragment': f'<p>{node.astext()}</p>\n'}


def _page(texts):
    body = ''.join(f'<p>{text}</p>\n' for text in texts)
    return body, f'<html><body>{body}</body></html>'.encode()


class ParagraphBoundTests(unittest.TestCase):
    """A document beyond the bound cannot extend a fragment table past 256 rows or 48,000 characters."""

    def setUp(self):
        from pathlib import Path
        self.source = Path('/fixture/manual/page.rst')

    def table(self, texts):
        tree = _doctree(texts, self.source)
        captured = {text: line for line, text in enumerate(texts, 1)}
        body, page = _page(texts)
        return native_paragraphs(_Builder, tree, self.source, captured, body, page), page

    def test_paragraph_table_is_capped_at_256_rows(self):
        texts = [sentence(index) for index in range(MAX_PARAGRAPHS + 44)]
        table, page = self.table(texts)
        self.assertEqual(len(table), MAX_PARAGRAPHS)
        self.assertEqual(set(table), set(texts[:MAX_PARAGRAPHS]))
        # A later edit to a paragraph beyond the bound cannot use the table.
        beyond = texts[-1]
        before = f'<p>{beyond}</p>\n'.encode()
        self.assertIsNone(assemble_page(page, table, {beyond: ('Replacement value text.', before, b'<p>x</p>\n')}))
        # An edit inside the bound still assembles.
        inside = texts[0]
        start, end = table[inside][2:]
        result = assemble_page(page, table, {inside: ('Replacement value text.', page[start:end],
                                                       b'<p>Replacement value text.</p>\n')})
        self.assertIsNotNone(result)

    def test_paragraph_table_is_capped_at_48000_characters(self):
        texts = [sentence(index, 140) for index in range(80)]
        size = 2 * len(texts[0])
        self.assertGreater(size * len(texts), MAX_BASELINE_CHARACTERS)
        table, _ = self.table(texts)
        used = sum(len(identity) + len(row[1]) for identity, row in table.items())
        self.assertLessEqual(used, MAX_BASELINE_CHARACTERS)
        self.assertGreater(used + size, MAX_BASELINE_CHARACTERS)
        self.assertLess(len(table), len(texts))

    def test_assemble_page_refuses_tables_beyond_either_bound(self):
        texts = [sentence(index) for index in range(MAX_PARAGRAPHS + 1)]
        body, page = _page(texts)
        rows, cursor = {}, page.index(body.encode())
        for line, text in enumerate(texts, 1):
            fragment = f'<p>{text}</p>\n'.encode()
            rows[text] = [line, text, cursor, cursor + len(fragment)]
            cursor += len(fragment)
        bounded = dict(list(rows.items())[:MAX_PARAGRAPHS])
        self.assertIsNotNone(assemble_page(page, bounded, {}))
        self.assertIsNone(assemble_page(page, rows, {}))

        long_texts = [sentence(index, 140) for index in range(80)]
        body, page = _page(long_texts)
        rows, cursor = {}, page.index(body.encode())
        for line, text in enumerate(long_texts, 1):
            fragment = f'<p>{text}</p>\n'.encode()
            rows[text] = [line, text, cursor, cursor + len(fragment)]
            cursor += len(fragment)
        self.assertGreater(sum(2 * len(text) for text in long_texts), MAX_BASELINE_CHARACTERS)
        self.assertIsNone(assemble_page(page, rows, {}))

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
    """CP8 C3b: the paragraph-table bounds on the multi lane's occurrence table (``native_occurrences``).

    Ports of the first two :class:`ParagraphBoundTests` (``native_paragraphs``
    and ``assemble_page``, which retire with the single-document lane). The
    third, the refusal of an over-bound table, is
    ``test_multi_document_occurrence_table_enforces_both_bounds`` already.
    """

    def setUp(self):
        from pathlib import Path
        self.root = Path('/fixture/manual')
        self.source = self.root / 'page.rst'
        self.sources = {'page.rst'}

    def table(self, texts):
        """The paragraph-table occurrence rows ``native_occurrences`` binds in a page of *texts*."""
        tree = _doctree(texts, self.source)
        captured = {text: [['page.rst', line]] for line, text in enumerate(texts, 1)}
        body, page = _page(texts)
        with patch.dict('os.environ', {ENV_MIHR_MARKERS: '0'}):
            table = native_occurrences(_Builder, tree, self.root, self.sources, captured, body, page)
        return table, page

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
        self.assertLess(len(table), len(texts))
        self.assertTrue(_valid_table(table, self.sources))
