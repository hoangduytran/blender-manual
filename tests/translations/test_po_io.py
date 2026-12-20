"""PO catalogue I/O goes through sphinx_intl's ``load_po``/``dump_po``; po_delta's bounded parse agrees with it.

Owner requirement (2026-12-18): complete catalogue reading and writing use
``sphinx_intl.catalog.load_po`` and ``dump_po`` (the installed, customized
sphinx-intl and Babel); raw-byte change detection and bounded record parsing
in ``po_delta`` stay a separate optimization and must agree with them.
"""

from pathlib import Path

from babel.messages.catalog import Catalog
import pytest
from sphinx_intl.catalog import dump_po, load_po

from translations.po_delta import CatalogueState, Unsupported

HEADER = (b'msgid ""\nmsgstr ""\n"Project-Id-Version: Blender 5.1 Manual\\n"\n'
          b'"Language: vi\\n"\n"MIME-Version: 1.0\\n"\n"Content-Type: text/plain; charset=UTF-8\\n"\n'
          b'"Content-Transfer-Encoding: 8bit\\n"\n"Plural-Forms: nplurals=1; plural=0;\\n"\n')
RECORDS = (
    b'#: ../../manual/a.rst:1\nmsgid "Plain."\nmsgstr "B\xc3\xacnh th\xc6\xb0\xe1\xbb\x9dng."\n',
    b'#: ../../manual/a.rst:2\nmsgctxt "Operator"\nmsgid "Add"\nmsgstr "Th\xc3\xaam"\n',
    b'#: ../../manual/a.rst:3\nmsgctxt "Brush"\nmsgid "Add"\nmsgstr "C\xe1\xbb\x99ng"\n',
    b'#: ../../manual/b.rst:1\nmsgid "%d item"\nmsgid_plural "%d items"\nmsgstr[0] "%d m\xe1\xbb\xa5c"\n',
    b'# translator note\n#. extracted note\n#: ../../manual/b.rst:2\n#, fuzzy\nmsgid "Draft {name}."\n'
    b'msgstr "B\xe1\xba\xa3n nh\xc3\xa1p {name}."\n',
    b'#~ msgid "Gone."\n#~ msgstr "\xc4\x90\xc3\xa3 b\xe1\xbb\x8f."\n',
)


def catalogue_bytes(*records: bytes) -> bytes:
    return HEADER + b'\n' + b'\n'.join(records)


def signature(catalog: Catalog) -> dict:
    """Everything a message carries, keyed by gettext identity."""
    return {(message.id, message.context): (message.string, sorted(message.flags), message.locations,
                                            message.user_comments, message.auto_comments)
            for message in catalog if message.id}


@pytest.fixture()
def po(tmp_path: Path) -> Path:
    path = tmp_path / 'vi.po'
    path.write_bytes(catalogue_bytes(*RECORDS))
    return path


def test_round_trip_keeps_every_message_attribute(po: Path, tmp_path: Path):
    """msgctxt, plural forms, fuzzy flags, comments, references, placeholders, obsolete entries and metadata."""
    catalog = load_po(str(po))
    copy = tmp_path / 'copy' / 'vi.po'
    dump_po(str(copy), catalog, width=4096)
    again = load_po(str(copy))
    assert signature(again) == signature(catalog)
    assert {(m.id, m.context) for m in catalog if m.id} == {
        ('Plain.', None), ('Add', 'Operator'), ('Add', 'Brush'), (('%d item', '%d items'), None), ('Draft {name}.', None)}
    assert catalog.get(('%d item', '%d items')).string == ('%d mục',)
    draft = catalog.get('Draft {name}.')
    assert draft.fuzzy and draft.user_comments == ['translator note'] and draft.auto_comments == ['extracted note']
    assert list(again.obsolete) == list(catalog.obsolete) == ['Gone.']
    assert again.obsolete['Gone.'].string == 'Đã bỏ.'
    assert (again.charset, str(again.locale), again.plural_forms) == ('UTF-8'.lower(), 'vi', catalog.plural_forms)


def test_bounded_parse_agrees_with_the_authoritative_reader(po: Path):
    """po_delta's complete parse of the captured bytes is the catalogue load_po reads."""
    state = CatalogueState.load(po.read_bytes())
    assert signature(state.catalog) == signature(load_po(str(po)))


@pytest.mark.parametrize('index, before, after, key, identity', [
    (0, b'msgstr "B\xc3\xacnh th\xc6\xb0\xe1\xbb\x9dng."', b'msgstr "M\xe1\xbb\x9bi."', 'Plain.', ('Plain.', None)),
    (2, b'msgstr "C\xe1\xbb\x99ng"', b'msgstr "Th\xc3\xaam v\xc3\xa0o"', ('Add', 'Brush'), ('Add', 'Brush')),
    (3, b'msgstr[0] "%d m\xe1\xbb\xa5c"', b'msgstr[0] "%d m\xe1\xbb\xa5c m\xe1\xbb\x9bi"', '%d item',
     (('%d item', '%d items'), None)),
])
def test_an_edited_translation_is_one_bounded_change(po: Path, index, before, after, key, identity):
    """A translation edit: contextual, plural and plain messages, matched to what load_po reads after the save."""
    state = CatalogueState.load(po.read_bytes())
    records = list(RECORDS)
    records[index] = records[index].replace(before, after)
    current = catalogue_bytes(*records)
    delta = state.inspect(current)
    assert [change.key for change in delta.changes] == [key]
    po.write_bytes(current)
    reread = load_po(str(po))
    message = reread.get(identity[0], context=identity[1])
    assert delta.changes[0].after.string == message.string
    state.accept(delta)
    assert signature(state.catalog) == signature(reread)


@pytest.mark.parametrize('index, before, after', [
    (4, b'#, fuzzy\n', b''),  # a flag changed: not a translation-only edit
    (5, b'"\xc4\x90\xc3\xa3 b\xe1\xbb\x8f."', b'"Kh\xc3\xa1c."'),  # an obsolete entry is not an active record
    (1, b'msgctxt "Operator"', b'msgctxt "Other"'),  # identity changed
    (0, b'msgstr "B\xc3\xacnh th\xc6\xb0\xe1\xbb\x9dng."', b'msgstr "Unterminated'),  # malformed record
])
def test_anything_but_a_translation_edit_is_refused(po: Path, index, before, after):
    """The bounded path refuses; the caller then uses the complete reader and full reconciliation."""
    state = CatalogueState.load(po.read_bytes())
    records = list(RECORDS)
    records[index] = records[index].replace(before, after)
    assert records[index] != RECORDS[index]
    with pytest.raises(Unsupported):
        state.inspect(catalogue_bytes(*records))


def test_a_change_inspected_before_a_newer_accepted_generation_is_refused(po: Path):
    """Two saves of the same contextual message inspected against one generation: only the first is accepted.

    The second is refused and the catalogue stays at the first save. Both checks in ``accept`` would refuse it
    (the baseline check fires first); neither is pinned here alone: the disjoint-record test pins the baseline
    check, the A→B→A test the message check.
    """
    state = CatalogueState.load(po.read_bytes())
    brush = RECORDS[2]
    first = state.inspect(catalogue_bytes(*RECORDS[:2], brush.replace(b'C\xe1\xbb\x99ng', b'M\xe1\xbb\x99t'),
                                          *RECORDS[3:]))
    second = state.inspect(catalogue_bytes(*RECORDS[:2], brush.replace(b'C\xe1\xbb\x99ng', b'Hai'), *RECORDS[3:]))
    state.accept(first)
    with pytest.raises(Unsupported, match='stale'):
        state.accept(second)
    assert state.catalog.get('Add', context='Brush').string == 'Một'
    assert state.source is first.source


def test_a_stale_change_to_another_record_is_refused(po: Path):
    """Saves of two different messages inspected against one generation: only the first is accepted.

    The second change's ``before`` is still the trusted message (the first changed another record), so only the
    baseline check in ``accept`` refuses it. Accepted, the trusted bytes would become a catalogue without the
    first save while the trusted catalogue holds it (review of C5i-d, round 2, S1).
    """
    state = CatalogueState.load(po.read_bytes())
    first = state.inspect(catalogue_bytes(*RECORDS[:2], RECORDS[2].replace(b'C\xe1\xbb\x99ng', b'M\xe1\xbb\x99t'),
                                          *RECORDS[3:]))
    plain = RECORDS[0].replace(b'B\xc3\xacnh th\xc6\xb0\xe1\xbb\x9dng.', b'Kh\xc3\xa1c.')
    second = state.inspect(catalogue_bytes(plain, *RECORDS[1:]))
    state.accept(first)
    with pytest.raises(Unsupported, match='stale'):
        state.accept(second)
    assert state.source is first.source
    assert state.catalog.get('Add', context='Brush').string == 'Một'
    assert state.catalog.get('Plain.').string == 'Bình thường.'


def test_a_stale_change_is_refused_when_its_generation_bytes_come_back(po: Path):
    """A→B→A through the same ``bytes`` object: the baseline matches again, the trusted message does not.

    A change inspected against generation A is refused after A→B and B→A were accepted, although the trusted
    source is again the very object it was inspected against: its ``before`` is not the trusted message any
    more, so only the message check in ``accept`` refuses it (review of C5i-d, B1).
    """
    original = po.read_bytes()
    state = CatalogueState.load(original)
    brush = RECORDS[2]
    stale = state.inspect(catalogue_bytes(*RECORDS[:2], brush.replace(b'C\xe1\xbb\x99ng', b'Hai'), *RECORDS[3:]))
    state.accept(state.inspect(catalogue_bytes(*RECORDS[:2], brush.replace(b'C\xe1\xbb\x99ng', b'M\xe1\xbb\x99t'),
                                               *RECORDS[3:])))
    state.accept(state.inspect(original))
    assert state.source is stale.baseline
    with pytest.raises(Unsupported, match='stale'):
        state.accept(stale)
    assert state.catalog.get('Add', context='Brush').string == 'Cộng'
    assert state.source is original


def test_detecting_a_change_never_writes_the_working_catalogue(po: Path):
    """Change detection reads captured bytes only."""
    before = po.stat()
    state = CatalogueState.load(po.read_bytes())
    state.inspect(po.read_bytes().replace(b'Th\xc3\xaam', b'Th\xc3\xaam m\xe1\xbb\x9bi'))
    after = po.stat()
    assert (after.st_mtime_ns, after.st_size, after.st_ino) == (before.st_mtime_ns, before.st_size, before.st_ino)


def test_a_duplicate_identity_is_detected_where_load_po_merges_it_silently(tmp_path: Path):
    """The reason po_delta's startup parse uses Babel's parser classes (Hoang, 16:36 UTC, 2026-12-18)."""
    duplicate = b'#: ../../manual/c.rst:9\nmsgid "Plain."\nmsgstr "Kh\xc3\xa1c."\n'
    path = tmp_path / 'vi.po'
    path.write_bytes(catalogue_bytes(*RECORDS, duplicate))
    merged = load_po(str(path))
    assert merged.get('Plain.').string == 'Bình thường.'  # first string kept, no signal
    state = CatalogueState.load(path.read_bytes())
    assert state.catalog.duplicates == {'Plain.'}
    records = list(RECORDS) + [duplicate.replace(b'Kh\xc3\xa1c.', b'M\xe1\xbb\x9bi.')]
    with pytest.raises(Unsupported):
        state.inspect(catalogue_bytes(*records))


def test_write_po_atomic_keeps_the_mode_of_the_catalogue_it_replaces(tmp_path):
    """D1 fix: a rewritten translator catalogue keeps its permission bits (mkstemp made it 0o600)."""
    import stat

    from common.po_catalog import write_po_atomic

    path = tmp_path / 'blender_manual.po'
    path.write_bytes(catalogue_bytes(*RECORDS[:2]))
    path.chmod(0o644)
    write_po_atomic(path, load_po(str(path)))
    assert stat.S_IMODE(path.stat().st_mode) == 0o644
    path.chmod(0o640)
    write_po_atomic(path, load_po(str(path)), durable=False)
    assert stat.S_IMODE(path.stat().st_mode) == 0o640
    path.chmod(0o444)
    write_po_atomic(path, load_po(str(path)), durable=False)
    assert stat.S_IMODE(path.stat().st_mode) == 0o444
    path.chmod(0o644)
    new = tmp_path / 'new' / 'export.po'
    write_po_atomic(new, load_po(str(path)), durable=False)
    assert stat.S_IMODE(new.stat().st_mode) == 0o600
    assert sorted(p.name for p in tmp_path.iterdir()) == ['blender_manual.po', 'new']
