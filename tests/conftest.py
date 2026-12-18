"""Make the checkout's tools and Sphinx extensions importable for every test.

Several native tests start Sphinx in a subprocess. Those subprocesses
import the Manual's extensions (for example ``translations``) from
``PYTHONPATH``, so the plain ``python -m pytest -q tests`` command must
provide the same import path that ``tests/README-warm-benchmark.md``
documents for focused runs.
"""

import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_PATHS = [str(_ROOT / 'tools'), str(_ROOT / 'build_files' / 'extensions')]

for _path in reversed(_PATHS):
    if _path not in sys.path:
        sys.path.insert(0, _path)

_existing = [p for p in os.environ.get('PYTHONPATH', '').split(os.pathsep) if p]
os.environ['PYTHONPATH'] = os.pathsep.join(
    _PATHS + [p for p in _existing if p not in _PATHS])


# Shared fixtures for the private MIHR repository tests (tests/mihr_fixture.py).
pytest_plugins = ['mihr_fixture']
