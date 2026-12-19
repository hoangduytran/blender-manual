"""The soak harness's verdict on a language's environment pin across a LiveHTML restart (CP8 F2).

A restart recovers a pinned native cache natively by design, so a pin is
either kept or re-anchored as the completed pin; a run with no pin before the
restart has nothing to keep and must not count as a kept pin.
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import soak  # noqa: E402


def _receipt(*, pin=None, completed=None, pending=()):
    receipt = {soak.INVALIDATION_STATE: {'pending': {doc: 1 for doc in pending}}}
    if pin is not None:
        receipt[soak.RECEIPT_PIN] = {'revision': pin}
    if completed is not None:
        receipt[soak.RECEIPT_COMPLETED] = {'revision': completed}
    return receipt


def test_no_pin_before_the_restart_is_not_applicable():
    assert soak.restart_pin_verdict(None, _receipt(completed='c1')) == soak.NOT_APPLICABLE


def test_the_same_receipt_pin_is_kept():
    assert soak.restart_pin_verdict('p1', _receipt(pin='p1')) == soak.PIN_KEPT


def test_a_different_receipt_pin_is_lost():
    assert soak.restart_pin_verdict('p1', _receipt(pin='p2', completed='c1')) == soak.PIN_LOST


def test_a_completed_pin_with_nothing_pending_is_re_anchored():
    assert soak.restart_pin_verdict('p1', _receipt(completed='c1')) == soak.PIN_REANCHORED


def test_a_completed_pin_with_documents_pending_is_lost():
    assert soak.restart_pin_verdict('p1', _receipt(completed='c1', pending=['index'])) == soak.PIN_LOST


def test_neither_pin_is_lost():
    assert soak.restart_pin_verdict('p1', _receipt()) == soak.PIN_LOST
