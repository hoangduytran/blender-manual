"""CP8 C5d: the pending-state model lives in compiler_receipt, with one slug rule.

pending_invalidations kept its own slug rule (``_slug`` and three constants)
next to ``compiler_receipt.safe_slug``. C5d moved the pending-state model to
compiler_receipt and folded the rule onto ``safe_slug``. The first test pins
the equivalence with the rule as it was before the move. The others pin that
the render-side transitions, now pure functions, never change their input:
the receipt rewrite in pending_invalidations persists only what they return.
"""
import uuid

import pytest

from translations import compiler_receipt as receipt
from translations.compiler_keys import ORPHAN, PendingStateKey as Key, ReceiptStatus
from translations.pending_invalidations import RenderTicket

_SEPARATOR = '/'
_UNSAFE_CHARACTERS = ('\\', '\x00')
_UNSAFE_SEGMENTS = frozenset({'', '.', '..'})


def _slug_before_c5d(v):
    """``pending_invalidations._slug`` at b93a55a18, verbatim apart from the names."""
    if not isinstance(v, str) or v == ORPHAN or not v:
        return False
    is_absolute = v.startswith(_SEPARATOR)
    has_unsafe_character = any(character in v for character in _UNSAFE_CHARACTERS)
    has_unsafe_segment = any(x in _UNSAFE_SEGMENTS for x in v.split(_SEPARATOR))
    return not (is_absolute or has_unsafe_character or has_unsafe_segment)


SLUGS = ('', '.', '..', '/', '/a', '//a', 'a/', 'a//b', 'a/./b', 'a/../b', './a', '../a', 'a\\b', 'a\x00b',
         ORPHAN, f'{ORPHAN}/x', 'x/' + ORPHAN, 'index', 'interface/undo_redo', 'a.b/c-d_e', '...', 'a/.../b',
         ' ', 'a b', 'é/ü', 'C:\\x', 'a\nb', None, 0, 1, b'index', ['index'], ('index',))


@pytest.mark.parametrize('value', SLUGS, ids=repr)
def test_the_folded_slug_rule_equals_the_rule_before_c5d(value):
    assert receipt._slug(value) == _slug_before_c5d(value)


def _compiled(pending, *, generation=2, rendered=0):
    return {Key.SCHEMA.value: receipt.PENDING_SCHEMA, Key.EPOCH.value: uuid.uuid4().hex,
            Key.SEQUENCE.value: generation, Key.COMPILED_GENERATION.value: generation,
            Key.COMPILED_FINGERPRINT.value: 'f2', Key.RENDERED_GENERATION.value: rendered,
            Key.RENDERED_FINGERPRINT.value: 'f0' if rendered else None, Key.PENDING.value: dict(pending),
            Key.PREPARED_GENERATION.value: None, Key.OBSERVED_FINGERPRINT.value: 'f2'}


def test_acknowledge_returns_a_new_state_and_leaves_its_input_unchanged():
    state = receipt.validate_pending(_compiled({'a': 2, 'b': 2}), ReceiptStatus.COMPILED)
    before = receipt.validate_pending(state, ReceiptStatus.COMPILED)
    token = RenderTicket('vi', state[Key.EPOCH], 2, 'f2', ('a', 'b'))
    after, whole = receipt.acknowledge_pending(state, token, 'vi', ['a', 'b'])
    assert state == before
    assert whole and after[Key.PENDING] == {} and after[Key.RENDERED_GENERATION] == 2
    partial, whole = receipt.acknowledge_pending(state, token, 'vi', ['a'])
    assert state == before
    assert not whole and partial[Key.PENDING] == {'b': 2} and partial[Key.RENDERED_GENERATION] == 0


@pytest.mark.parametrize('language, documents, error', (
        ('fr', ['a'], RuntimeError),          # another language's ticket
        ('vi', ['c'], ValueError),            # outside the ticket
        ('vi', ['../a'], ValueError),         # unsafe slug
))
def test_acknowledge_refuses_and_leaves_its_input_unchanged(language, documents, error):
    state = receipt.validate_pending(_compiled({'a': 2, 'b': 2}), ReceiptStatus.COMPILED)
    before = receipt.validate_pending(state, ReceiptStatus.COMPILED)
    token = RenderTicket('vi', state[Key.EPOCH], 2, 'f2', ('a', 'b'))
    with pytest.raises(error):
        receipt.acknowledge_pending(state, token, language, documents)
    assert state == before


def test_reopen_adds_only_and_leaves_its_input_unchanged():
    state = receipt.validate_pending(_compiled({'a': 2}, rendered=1), ReceiptStatus.COMPILED)
    before = receipt.validate_pending(state, ReceiptStatus.COMPILED)
    added, after = receipt.reopen_pending(state, ['a', 'b', ORPHAN])
    assert added == {'b'} and after[Key.PENDING] == {'a': 2, 'b': 2}
    assert state == before
    added, same = receipt.reopen_pending(state, ['a'])
    assert added == set() and same is state
