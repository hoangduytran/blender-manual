"""``make update_po`` must produce the aggregate ``blender_manual.pot``.

Runtime builds use ``gettext_compact = False`` (one catalogue per document,
for Incremental LiveHTML's shards); only with ``-t legacy_gettext`` does
manual/conf.py switch back to the single ``blender_manual`` domain that
sphinx-intl merges into ``locale/<lang>/LC_MESSAGES/blender_manual.po``.
update_po.py ran ``sphinx-build -b gettext`` without that tag, so it produced
one ``.pot`` per document and then failed copying ``blender_manual.pot``.

The gettext build here runs the real manual/conf.py (``-c``) on a three-page
fixture source tree; nothing touches locale/ or git.

Run: python3 -m pytest tests/translations/test_update_po.py -q
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
for _p in (REPO_ROOT / "tools" / "translations", REPO_ROOT / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

_CWD_BEFORE = os.getcwd()
_LANG_BEFORE = os.environ.get("LANG")
import update_po  # noqa: E402


def test_importing_the_script_changes_nothing() -> None:
    assert (os.getcwd(), os.environ.get("LANG")) == (_CWD_BEFORE, _LANG_BEFORE)


def _fixture_source(root: Path) -> Path:
    src = root / "src"
    (src / "sub").mkdir(parents=True)
    (src / "index.rst").write_text("Index\n=====\n\n.. toctree::\n\n   a\n   sub/b\n", encoding="utf-8")
    (src / "a.rst").write_text("A\n=\n\nAlpha text.\n", encoding="utf-8")
    (src / "sub" / "b.rst").write_text("B\n=\n\nBeta text.\n", encoding="utf-8")
    return src


def test_gettext_build_writes_one_aggregate_template(tmp_path: Path) -> None:
    out = tmp_path / "gettext"
    argv = update_po.gettext_build_argv(_fixture_source(tmp_path), out, jobs=1, conf_dir=REPO_ROOT / "manual")
    env = {k: v for k, v in os.environ.items() if not k.startswith("BF_")} | {"NO_INTERSPHINX": "1"}
    subprocess.run([sys.executable, "-m", "sphinx", "-q", *argv[1:]], check=True, env=env,
                   cwd=REPO_ROOT, capture_output=True)
    assert sorted(p.name for p in out.rglob("*.pot")) == [update_po.POT_FILENAME]
    pot = (out / update_po.POT_FILENAME).read_text(encoding="utf-8")
    assert 'msgid "Alpha text."' in pot and 'msgid "Beta text."' in pot
