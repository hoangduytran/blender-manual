"""``watcher.bootstrap_startup_environments``: the startup Git bootstrap runs inside ``warm_start.preserved``.

Recording a completed pin writes the compile receipt, which the warm-start
receipt covers; outside ``preserved`` the next one-shot build no longer
verifies (CP8 C3 qualification F2, review finding F3).
"""

from contextlib import contextmanager
from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from livehtml import watcher  # noqa: E402


def test_every_language_bootstraps_inside_preserved_with_the_startup_inputs(monkeypatch):
    config = SimpleNamespace()
    shards = {'vi': 'vi-shard', 'fr': 'fr-shard'}
    events = []

    @contextmanager
    def preserved(*args):
        events.append(('enter', args))
        yield
        events.append(('exit',))

    def bootstrap(config_, code, shard, *, startup):
        events.append(('bootstrap', config_, code, shard, startup))

    monkeypatch.setattr(watcher.warm_start, 'preserved', preserved)
    monkeypatch.setattr(watcher.environment_authority, 'bootstrap', bootstrap)
    watcher.bootstrap_startup_environments(config, ['en', 'vi', 'fr'], shards, 'source-digest', ['root'],
                                           startup=True)
    assert events == [
        ('enter', (config, ['en', 'vi', 'fr'], 'source-digest', ['root'])),
        ('bootstrap', config, 'en', None, True),
        ('bootstrap', config, 'vi', 'vi-shard', True),
        ('bootstrap', config, 'fr', 'fr-shard', True),
        ('exit',),
    ]
