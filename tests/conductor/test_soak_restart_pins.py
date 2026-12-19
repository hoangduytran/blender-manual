"""The soak harness's verdict on a language's environment pin across a LiveHTML restart (CP8 F2).

A restart recovers a pinned native cache natively by design, so a pin is
either kept or re-anchored as a completed pin that the restart itself
recorded. A completed pin carried forward from an earlier session proves
nothing, and a run with no pin before the restart has nothing to keep: it
must not read as a pass.
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import soak  # noqa: E402

# The restarted session's bootstrap lines, as environment_authority.bootstrap prints them.
RESTART_LOG = (
    'LiveHTML environment Git reused en 3aafa61 (0 bytes, 29.4 ms) work {"lock_wait_ms": 0.2}\n'
    'LiveHTML environment Git prepared vi c1 (655281 bytes, 237.4 ms, completed pin) work {}\n'
    'LiveHTML environment Git prepared fr c2 (619445 bytes, 222.7 ms, completed pin) work {}\n')


def _receipt(*, pin=None, completed=None, pending=()):
    receipt = {soak.INVALIDATION_STATE: {'pending': {doc: 1 for doc in pending}}}
    if pin is not None:
        receipt[soak.RECEIPT_PIN] = {'revision': pin}
    if completed is not None:
        receipt[soak.RECEIPT_COMPLETED] = {'revision': completed}
    return receipt


def test_no_pin_before_the_restart_is_not_applicable():
    assert soak.restart_pin_verdict(None, _receipt(completed='c1'), 'c1') == soak.NOT_APPLICABLE


def test_the_same_receipt_pin_is_kept():
    assert soak.restart_pin_verdict('p1', _receipt(pin='p1'), None) == soak.PIN_KEPT


def test_a_different_receipt_pin_is_lost():
    assert soak.restart_pin_verdict('p1', _receipt(pin='p2', completed='c1'), 'c1') == soak.PIN_LOST


def test_a_completed_pin_the_restart_recorded_with_nothing_pending_is_re_anchored():
    assert soak.restart_pin_verdict('p1', _receipt(completed='c1'), 'c1') == soak.PIN_REANCHORED


def test_a_completed_pin_with_documents_pending_is_lost():
    assert soak.restart_pin_verdict('p1', _receipt(completed='c1', pending=['index']), 'c1') == soak.PIN_LOST


def test_neither_pin_is_lost():
    assert soak.restart_pin_verdict('p1', _receipt(), None) == soak.PIN_LOST


def test_a_stale_completed_pin_carried_forward_is_lost():
    """Review F2: the receipt carries an earlier session's completed pin; the restart recorded none."""
    assert soak.restart_pin_verdict('p_edit', _receipt(completed='c0_stale'), None) == soak.PIN_LOST


def test_a_completed_pin_other_than_the_one_the_restart_recorded_is_lost():
    assert soak.restart_pin_verdict('p_edit', _receipt(completed='c0_stale'), 'c1') == soak.PIN_LOST


def test_completed_pins_reads_each_language_s_bootstrap_line():
    assert soak.completed_pins(RESTART_LOG) == {'vi': 'c1', 'fr': 'c2'}


def test_a_run_without_pins_does_not_read_as_a_pass():
    """Review F1: an all(pins_kept.values()) reader must not pass a run that had nothing to keep."""
    verdicts = {'vi': soak.NOT_APPLICABLE, 'fr': soak.NOT_APPLICABLE}
    assert not all(soak.pins_kept(verdicts).values())
    assert soak.pins_kept(verdicts) == {'vi': None, 'fr': None}


def test_kept_and_re_anchored_pins_read_as_a_pass_and_lost_ones_do_not():
    assert all(soak.pins_kept({'vi': soak.PIN_KEPT, 'fr': soak.PIN_REANCHORED}).values())
    assert soak.pins_kept({'vi': soak.PIN_LOST, 'fr': soak.PIN_KEPT}) == {'vi': False, 'fr': True}
