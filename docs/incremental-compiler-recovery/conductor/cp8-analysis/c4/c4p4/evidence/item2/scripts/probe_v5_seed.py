#!/usr/bin/env python3
"""Probe: what PreinitializedSphinx._init_env (prewarmed and English renderers) does with a v5 seed at e17494ad5.

_init_env with a seed runs: store.recover(seed revision); recovered.setup(app).
This probe runs the same store.recover() on a retained v5 pin of the disposable
store, and Sphinx 9.1's own BuildEnvironment.setup() against an application
whose extensions are those of the current code (their env_version metadata,
read from the extension modules the renderer loads). It also recovers a v6
pin for contrast. Read-only: recover() reads Git blobs; nothing is written, so
cleanup() has nothing to remove.

Usage: probe_v5_seed.py CHECKOUT PRIVATE_PARENT LANG V5_REVISION V6_REVISION
"""
import sys, traceback
from pathlib import Path
from types import SimpleNamespace

checkout, parent = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
lang, v5, v6 = sys.argv[3:6]
sys.path[:0] = [str(checkout / 'tools'), str(checkout / 'build_files' / 'extensions')]

from sphinx.errors import BuildEnvironmentError
from translations.environment_git import EnvironmentGit
import repeatable_builder

store = EnvironmentGit(parent, checkout, checkout / 'build' / 'tests', lang)
current = store.recover(v6)
print('v6 pin', v6[:8], 'env.version', dict(current.version))
# The application's extensions as Sphinx registers them: name -> metadata with env_version.
extensions = {name: SimpleNamespace(name=name, metadata={'env_version': version})
              for name, version in current.version.items() if name != 'sphinx'}
app = SimpleNamespace(extensions=extensions, srcdir=current.srcdir)
for label, revision in (('v6', v6), ('v5', v5)):
    env = store.recover(revision)
    print(label, revision[:8], 'recovered env.version', dict(env.version))
    try:
        env.setup(app)
    except BuildEnvironmentError as exc:
        print(f'RESULT {label}: recovered.setup(app) raised', type(exc).__module__ + '.' + type(exc).__name__, repr(str(exc)))
    except AttributeError as exc:
        # setup() passed the version and srcdir checks and went on to the (fake) app's project
        print(f'RESULT {label}: version and srcdir checks passed (stopped at the stub app: {exc})')


def cleanup():
    """Nothing to remove: the probe only reads."""


cleanup()
