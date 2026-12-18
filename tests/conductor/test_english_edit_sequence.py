"""The live harness's check of a translation's edit order (ENGLISH-RST §6h-2)."""

from english_edit import sequence  # pyright: ignore

IN_ORDER = '''MIHR synchronized native snapshot vi: 3 pages
MIHR English edit published vi interface/selecting: 1 paragraph(s), 160.0 ms
STAGE6 render acknowledged vi
MIHR synchronized native publication vi generation 7
'''


def test_a_published_edit_in_order():
    assert sequence(IN_ORDER) == {'vi': True}


def test_find_committed_before_the_acknowledgement_is_out_of_order():
    lines = IN_ORDER.splitlines()
    assert sequence('\n'.join([lines[0], lines[1], lines[3], lines[2]])) == {'vi': False}


def test_no_hold_before_the_publication_is_out_of_order():
    assert sequence('\n'.join(IN_ORDER.splitlines()[1:])) == {'vi': False}


def test_a_language_not_published_is_not_reported():
    assert sequence('STAGE6 render acknowledged fr\n') == {}
