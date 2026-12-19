"""The extensions and listeners a MIHR direct publication supports (``mihr_authoritative._supported``).

The native comparisons of direct publication with independent native Sphinx
builds are ``test_mihr_one_document_native`` and ``test_mihr_multidoc_native``
(ported from this module in CP8 C3b; the single-document lane retired in C3d).
"""

from types import SimpleNamespace

from incremental_build.document_removals import ADDITIONS_JOURNAL
from livehtml.sphinx_documents import finish
from resources.managed_sphinx_hook import check_rendered_image
from translations.mihr_authoritative import _supported
from translations.mihr_keys import NATIVE_INDEX


def test_additions_journal_must_be_a_valid_empty_list(tmp_path):
    app = SimpleNamespace(
        builder=SimpleNamespace(searchindex_filename=NATIVE_INDEX),
        config=SimpleNamespace(
            extensions=['shared_stage5d_guard_preview', 'shared_stage6_document_preview'],
            html_theme='basic',
        ),
        doctreedir=tmp_path,
        env=SimpleNamespace(reread_always=set()),
        events=SimpleNamespace(listeners={
            'build-finished': [SimpleNamespace(handler=finish)],
            'doctree-resolved': [SimpleNamespace(handler=check_rendered_image)],
        }),
    )
    journal = tmp_path / ADDITIONS_JOURNAL
    assert _supported(app)
    journal.write_text('[]', encoding='utf-8')
    assert _supported(app)
    for contents in ('{}', 'null', '["pending"]'):
        journal.write_text(contents, encoding='utf-8')
        assert not _supported(app)
    journal.write_text('[]', encoding='utf-8')
    unapproved = SimpleNamespace(__module__='resources.unqualified_extension')
    app.events.listeners['build-finished'].append(SimpleNamespace(handler=unapproved))
    assert not _supported(app)
