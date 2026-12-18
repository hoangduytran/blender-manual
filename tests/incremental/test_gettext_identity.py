"""Checkpoint 7B-01: canonical identity and actual Babel/GNU MO semantics."""
import io
import os
import tempfile
import gettext
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from common.semantic_identity import (message_key, message_value,
    effective_translation, runtime_metadata, semantic_digest, mo_context, search_forms, snapshot_contexts)
from babel.messages.catalog import Catalog, Message
from babel.messages.mofile import write_mo


class SemanticIdentityTests(unittest.TestCase):
    def test_context_and_plural_keys_are_distinct(self):
        cases = [('Add', None), ('Add', ''), ('Add', 'Brush'), ('Add', 'Strip'),
                 (('Add', 'Adds'), None), (('Add', 'Addition'), None),
                 (('Add', 'Adds'), 'Brush'), ('Add\x01Adds', None),
                 ('\x00[null,["Add","Adds"]]', None)]
        keys = [message_key(m, c) for m, c in cases]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(keys[0], 'Add')
        self.assertEqual(message_key(('Add','Adds'), 'Brush'), message_key(['Add','Adds'],'Brush'))

    def test_all_plural_values_and_fuzzy(self):
        self.assertNotEqual(message_value(('A','B')), message_value(('A','C')))
        self.assertNotEqual(message_value(('A','B')), message_value('A\x01B'))
        self.assertNotEqual(message_value(('A','')), message_value(('A',)))
        self.assertFalse(effective_translation(Message(('a','as'), ('',''))))
        self.assertTrue(effective_translation(Message(('a','as'), ('','B'))))
        self.assertFalse(effective_translation(Message(('a','as'), ('A','B'), flags=['fuzzy'])))
        self.assertFalse(effective_translation(Message('a','')))
        self.assertFalse(effective_translation(Message('', 'metadata')))

    def test_framing_and_order(self):
        rows = [(message_key('x','a'), message_value('b')), ('a','x')]
        self.assertEqual(semantic_digest(rows), semantic_digest(list(reversed(rows))))
        self.assertNotEqual(semantic_digest(rows), semantic_digest(rows+[('a','x')]))
        self.assertNotEqual(semantic_digest([('a\x00b','c')]), semantic_digest([('a','b\x00c')]))
        self.assertNotEqual(semantic_digest(rows,metadata='x'), semantic_digest(rows,metadata='y'))

    def test_runtime_metadata_ignores_translator_churn(self):
        c=Catalog(locale='vi'); d=runtime_metadata(c)
        c.last_translator='Changed <test@example.invalid>'
        self.assertEqual(runtime_metadata(c),d)
        self.assertNotEqual(runtime_metadata(Catalog(locale='en')),d)

    def test_real_mo_context_and_plural_roundtrip(self):
        c=Catalog(locale='en')
        for ctx, value in [(None,'plain'), ('','empty context'), ('Brush','brush'), ('Strip','strip')]:
            c.add('Add', value, context=mo_context(ctx))
        c.add(('item','items'), ('one','many'), context=mo_context('Thing'))
        c.add(('item','items'), ('single','multiple'), context=mo_context('Other'))
        buf=io.BytesIO(); write_mo(buf,c); buf.seek(0); t=gettext.GNUTranslations(buf)
        self.assertEqual(t.gettext('Add'),'plain')
        self.assertEqual(t.pgettext('','Add'),'empty context')
        self.assertEqual(t.pgettext('Brush','Add'),'brush')
        self.assertEqual(t.pgettext('Strip','Add'),'strip')
        self.assertEqual(t.npgettext('Thing','item','items',1),'one')
        self.assertEqual(t.npgettext('Thing','item','items',2),'many')
        self.assertEqual(t.npgettext('Other','item','items',2),'multiple')

    def test_snapshot_roundtrip_explicit_empty_context(self):
        from sphinx_intl.catalog import dump_po, load_po
        c = Catalog(locale='vi')
        c.add('Add','plain'); c.add('Add','empty',context='')
        result = snapshot_contexts(c)
        self.assertIsNot(result,c)
        self.assertFalse(c.get('Add',context='').context)
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'roundtrip.po')
            dump_po(path, result)
            r = load_po(path, locale='vi')
        self.assertEqual(r.get('Add').string,'plain')
        self.assertEqual(r.get('Add',context='').string,'empty')
        normal=Catalog(locale='vi'); normal.add('a','b')
        self.assertIs(snapshot_contexts(normal),normal)

    def test_search_views_include_all_plural_forms(self):
        self.assertEqual(search_forms('item','one','items',('one','few','many')),
                         [('item','one',0),('items','few',1),('items','many',2)])
        self.assertEqual(search_forms('item','mục','items',('mục',)),
                         [('item','mục',0),('items','mục',0)])
        self.assertEqual(search_forms('Add','Cộng',None,()), [('Add','Cộng',None)])

if __name__=='__main__': unittest.main()
