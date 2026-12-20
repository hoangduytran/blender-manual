"""Compiler pickles written by an older writer stay readable (review of ab537aa55 §5, §9.4).

The fixtures in ``data/compiler_pickles_94efaefa3/`` were written by the
compiler of commit 94efaefa3, before CP8 C2 moved the cache keys to enum
members. ``generate.py`` beside them regenerates them from a ``git archive``
of that commit: the tier cache (``vi.pkl``), a compacted recovery baseline and
the receipt that anchors it. Their keys are plain ``str``. The current readers
(``smart_mo_compile._read_cache`` and ``compiler_recovery.replay``) must accept
them unchanged.
"""

import json
import pickle
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from translations import smart_mo_compile as compiler
from translations import compiler_recovery as recovery
from translations import compiler_receipt as receipts
from translations.compiler_keys import CACHE_VERSION, CacheKey, RecoveryKey

FIXTURES = Path(__file__).resolve().parent / 'data' / 'compiler_pickles_94efaefa3'
LANGUAGE = 'vi'


def _non_plain(value) -> int:
    """How many keys or values are an enum member or another ``str`` subclass."""
    if isinstance(value, str):
        return int(type(value) is not str)
    if isinstance(value, dict):
        return sum(_non_plain(key) + _non_plain(item) for key, item in value.items())
    if isinstance(value, (list, tuple, set, frozenset)):
        return sum(_non_plain(item) for item in value)
    return 0


class OldCompilerPickleTests(unittest.TestCase):
    def test_the_fixtures_hold_plain_strings_only(self):
        paths = sorted(FIXTURES.glob('*.pkl'))
        self.assertEqual(2, len(paths))
        for path in paths:
            self.assertEqual(0, _non_plain(pickle.loads(path.read_bytes())), path.name)

    def test_cache_keys_are_their_plain_spellings(self):
        """C5i-h: ``CacheKey`` is a StrEnum: equal, hashed and printed as the plain key an old pickle holds."""
        for member in CacheKey:
            self.assertEqual((member.value, hash(member.value), member.value), (member, hash(member), str(member)))
            self.assertEqual(member.value, f'{member}')
        self.assertEqual({'version': 1}[CacheKey.VERSION], 1)

    def test_the_current_cache_reader_accepts_the_old_tier_cache(self):
        cache = compiler._read_cache(FIXTURES / f'{LANGUAGE}.pkl')
        if cache is None:
            self.fail('The current reader refused the 94efaefa3 tier cache')
        self.assertEqual(CACHE_VERSION, cache[CacheKey.VERSION])
        self.assertTrue(cache[CacheKey.RAW_HASH])
        self.assertTrue(cache[CacheKey.DOC_HASHES])

    def test_replay_accepts_the_old_recovery_baseline_and_its_receipt(self):
        """The real ``replay``: chain checksum, pending state, digest, unpickling, anchor, deltas, shard proofs.

        Only the checks of the writing machine's file identities are replaced:
        the build root's inode (``_root_identity``), the baseline file's stamp
        (``verify_baseline``) and the MO shard files (``_verify_shard_bytes``),
        which are not fixtures.
        """
        receipt = json.loads((FIXTURES / f'{LANGUAGE}{receipts.RECEIPT_SUFFIX}').read_text(encoding='utf-8'))
        chain = receipt[recovery.FIELD]
        baseline, = FIXTURES.glob(f'{LANGUAGE}.recovery-baseline-*.pkl')
        cfg = SimpleNamespace(language=LANGUAGE, cache_dir=FIXTURES)
        with (patch.object(recovery, '_root_identity', return_value=chain[RecoveryKey.ROOT]),
              patch.object(recovery, 'verify_baseline', return_value=baseline),
              patch.object(recovery, '_verify_shard_bytes') as shard_check):
            cache = recovery.replay(cfg, receipt)
        self.assertEqual(chain[RecoveryKey.DELTAS][-1][RecoveryKey.RAW], cache[CacheKey.RAW_HASH])
        self.assertTrue(cache[CacheKey.DOC_HASHES] and cache[receipts.SEARCH_ENTRIES])
        self.assertEqual(len(chain[RecoveryKey.DELTAS]), 1)
        self.assertTrue(shard_check.called)
