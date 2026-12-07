"""A two-language (en, vi) Sphinx fixture project for the shared_assets extension.

Layout mirrors the Manual: ``manual/`` (sources + conf.py), ``build_files/theme``
(html_static_path), ``locale/vi/_images|_static`` (overrides) and
``build/<lang>`` + ``build/shared`` (output).
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

EXTENSIONS_DIR = Path(__file__).resolve().parents[2] / "build_files" / "extensions"
LANGS = ("en", "vi")
SUBDIRS = ("_images", "_static")

# Distinct bytes per role, so every resolved file can be traced to its source.
PNG = b"\x89PNG\r\n\x1a\n"
SHARED_PNG = PNG + b"shared"
EN_OVERRIDDEN_PNG = PNG + b"overridden-en"
VI_OVERRIDDEN_PNG = PNG + b"overridden-vi"
VI_ONLY_PNG = PNG + b"vi-only"
THEME_JS = b"/* theme shared */\n"
VI_THEME_JS = b"/* theme vi override */\n"
VI_ONLY_JS = b"/* vi only */\n"

CONF = f'''
import sys
sys.path.insert(0, {str(EXTENSIONS_DIR)!r})
project = "fixture"
extensions = ["shared_assets"]
html_static_path = ["../build_files/theme"]
html_js_files = ["theme.js", "vi_only.js"]
figure_language_filename = "{{root}}{{ext}}"
'''

INDEX = """Fixture
=======

.. image:: images/shared.png
.. image:: images/overridden.png
.. image:: images/vi_only.png
"""


def make_project(root: Path) -> Path:
    """Write the fixture project under *root*; return *root*."""
    files = {
        "manual/conf.py": CONF.encode(),
        "manual/index.rst": INDEX.encode(),
        "manual/images/shared.png": SHARED_PNG,
        "manual/images/overridden.png": EN_OVERRIDDEN_PNG,
        "build_files/theme/theme.js": THEME_JS,
        "locale/vi/_images/overridden.png": VI_OVERRIDDEN_PNG,
        "locale/vi/_images/vi_only.png": VI_ONLY_PNG,
        "locale/vi/_static/theme.js": VI_THEME_JS,
        "locale/vi/_static/vi_only.js": VI_ONLY_JS,
    }
    for rel, data in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return root


def build(root: Path, lang: str) -> subprocess.CompletedProcess:
    """``sphinx-build -b html`` for *lang* into ``build/<lang>`` (separate process, like the Manual)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("BF_")}
    return subprocess.run(
        [sys.executable, "-m", "sphinx", "-b", "html", "-q", "-D", f"language={lang}",
         str(root / "manual"), str(root / "build" / lang), "-d", str(root / "build" / ".doctrees" / lang)],
        capture_output=True, text=True, env=env, check=True)


def resolved(root: Path) -> dict[str, dict[str, object]]:
    """Every output file under ``build/<lang>/_images|_static``: kind, resolved target, content hash."""
    state: dict[str, dict[str, object]] = {}
    for lang in LANGS:
        for subdir in SUBDIRS:
            base = root / "build" / lang / subdir
            for path in sorted(p for p in base.rglob("*") if p.is_file()):
                real = path.resolve()
                state[path.relative_to(root / "build").as_posix()] = {
                    "kind": "link" if path.is_symlink() else "file",
                    "target": os.path.relpath(real, root / "build"),
                    "sha": hashlib.sha256(real.read_bytes()).hexdigest()[:12],
                }
    return state


def read(root: Path, rel: str) -> bytes:
    """Bytes a browser would get for ``build/<rel>`` (links followed)."""
    return (root / "build" / rel).read_bytes()
