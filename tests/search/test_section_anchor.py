"""Find's section anchors are the ids Sphinx writes (docutils make_id)."""
import pytest

from search.section_map import heading_to_anchor  # pyright: ignore[reportMissingImports]


@pytest.mark.parametrize('title,anchor', [
    ('limbs.super_palm', 'limbs-super-palm'),
    ('basic.copy_chain', 'basic-copy-chain'),
    ('Bone Roll', 'bone-roll'),
    ('Ánh sáng', 'anh-sang'),
    ('3D Cursor', 'd-cursor'),
    ('Rigify: Metarigs', 'rigify-metarigs'),
])
def test_anchor_matches_sphinx_section_ids(title, anchor):
    assert heading_to_anchor(title) == anchor
