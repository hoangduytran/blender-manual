"""pytest setup for ``tests/incremental``: small fixture projects for the shard compiler.

Puts ``<repo>/tools`` and ``<repo>/build_files/extensions`` on ``sys.path``.
:class:`Project` writes a tiny Manual (a few RST pages, one Vietnamese PO) under
``tmp_path`` and runs the compiler in-process; no Sphinx build, no subprocess.
"""

from __future__ import annotations

import gettext
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT: Path = Path(__file__).resolve().parents[2]
for _path in (REPO_ROOT / "build_files" / "extensions", REPO_ROOT / "tools"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from common.build_config import MultiLanguageBuildConfig  # noqa: E402
from incremental import compiler  # noqa: E402
from incremental.run_config import ShardRunConfig  # noqa: E402

HEADER = ('msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n'
          '"POT-Creation-Date: 2026-01-01 00:00+0000\\n"\n"Language: vi\\n"\n'
          '"Plural-Forms: nplurals=2; plural=(n != 1);\\n"\n\n')
PAGES = ("a.rst", "b.rst", "sub/c.rst", "index.rst")


def entry(msgid: str, msgstr: str = "", locs=("a.rst",), fuzzy: bool = False, ctx: str | None = None) -> str:
    lines = [f"#: ../../manual/{loc}:1" for loc in locs]
    if fuzzy:
        lines.append("#, fuzzy")
    if ctx:
        lines.append(f'msgctxt "{ctx}"')
    lines += [f'msgid "{msgid}"', f'msgstr "{msgstr}"']
    return "\n".join(lines) + "\n\n"


class Project:
    """A fixture Manual with one translated language and a monotonic PO clock."""

    def __init__(self, root: Path) -> None:
        self.root = root
        for page in PAGES:
            path = root / "manual" / page
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"{page}\n", encoding="utf-8")
        self.po = root / "locale" / "vi" / "LC_MESSAGES" / "blender_manual.po"
        self.po.parent.mkdir(parents=True)
        self.config = MultiLanguageBuildConfig.from_inputs(root, languages=["vi"], _available_languages=("en", "vi"))
        self.config.write_snapshots()
        self.record = self.config.for_language("vi")
        self._clock = 1_700_000_000 * 10**9

    def write_po(self, *entries: str) -> None:
        self.po.write_text(HEADER + "".join(entries), encoding="utf-8")
        self._clock += 10**9
        os.utime(self.po, ns=(self._clock, self._clock))

    def run_config(self, *flags: str) -> ShardRunConfig:
        return compiler.parse_args([f"--build-config={self.config.invocation_snapshot_path}", "--language=vi", *flags])

    def compile(self, *flags: str) -> int:
        return compiler.main_shard(self.run_config(*flags))

    def shard(self, slug: str) -> gettext.GNUTranslations:
        """The shard as Sphinx loads it (stdlib gettext; Babel's read_mo merges contexts)."""
        with open(self.record.shard_lc_dir / f"{slug}.mo", "rb") as f:
            return gettext.GNUTranslations(f)

    def shard_mtimes(self) -> dict[str, int]:
        lc = self.record.shard_lc_dir
        return {str(p.relative_to(lc)): p.stat().st_mtime_ns for p in sorted(lc.rglob("*.mo"))}


@pytest.fixture
def project(tmp_path: Path) -> Project:
    return Project(tmp_path / "proj")
