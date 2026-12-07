"""Opt-in integration matrix: real ``make html-direct`` runs on a disposable build root.

Invariant protected: **a second identical invocation is a no-op, and a
post-build switch never triggers a re-read or a page rewrite** (design
sections 6 and 9, "Integration").  The acceptance criteria are the
fingerprints that matter, not the literal ``The configuration has changed``
line (which upstream Sphinx/furo/copybutton always emit, design section 1):

1. fresh build root -> ``updating environment: [new config]``;
2. identical re-run -> ``targets for 0 source files that are out of date``,
   no ``[config changed``, no ``build_info mismatch`` / ``.buildinfo.bak``,
   no ``reading sources``, and at most 3 HTML files re-written (Sphinx always
   rewrites ``404``, ``genindex`` and ``search``);
3. one RST edit -> ``targets for 1 source files`` and at most 6 HTML files
   re-written (the page, its section index, the three above, one spare);
4. ``BF_CHECK_REPEATABLE=0`` -> ``targets for 0 source files``, no
   ``[config changed``, at most 3 HTML files re-written.

The matrix drives the real Makefile target ``html-direct`` with ``BF_LANG=en``
and ``BUILDDIR=<tmp_path>/build_test local`` so it never touches ``build/``
and never fetches intersphinx inventories.  The probe RST
(``manual/render/color_management/system_configuration.rst``) is restored
byte-for-byte in a ``finally`` block, after run 4, so the working tree is
left clean and run 4 sees no source change.

Cost: run 1 is a full English build, ~4-5 minutes on a warm machine; the
other runs take tens of seconds each.  Skipped unless the environment sets
``BLENDER_MANUAL_BUILD_TESTS=1``.

Run: BLENDER_MANUAL_BUILD_TESTS=1 python3 -m pytest tests/build_config/test_incremental_matrix.py -q -s
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

REPO_ROOT: Path = Path(__file__).resolve().parents[2]
PROBE_RST: Path = REPO_ROOT / "manual" / "render" / "color_management" / "system_configuration.rst"
PROBE_COMMENT: bytes = (
    b"\n.. build-config incremental-matrix probe (tests/build_config/test_incremental_matrix.py)\n"
)

OPT_IN_VAR = "BLENDER_MANUAL_BUILD_TESTS"
RUN_TIMEOUT_SECONDS = 30 * 60

#: Sphinx log fragments (sphinx/builders/__init__.py, sphinx/environment/__init__.py,
#: sphinx/builders/html/__init__.py).
NEW_CONFIG = "[new config]"
CONFIG_CHANGED = "[config changed"
BUILD_INFO_MISMATCH = "build_info mismatch"
READING_SOURCES = "reading sources... ["
FULL_REREAD = "2295 added"


def _targets_line(count: int) -> str:
    return f"targets for {count} source files that are out of date"


pytestmark = [
    pytest.mark.skipif(
        os.environ.get(OPT_IN_VAR) != "1",
        reason=f"integration matrix runs real Sphinx builds (~5 min); set {OPT_IN_VAR}=1 to enable",
    ),
    pytest.mark.skipif(shutil.which("make") is None, reason="GNU make not on PATH"),
]


def _build_env(**extra: str) -> dict[str, str]:
    """The parent environment minus every build variable, plus *extra*."""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("BF_") and key not in {"NO_INTERSPHINX", "IS_PILLING_REPEATABLE", "BUILDDIR"}
    }
    env.update(extra)
    return env


def _run_make(build_root: Path, stage: str, **extra_env: str) -> str:
    """Run ``make html-direct BF_LANG=en BUILDDIR=<build_root> local`` and return its output."""
    command = ["make", "html-direct", "BF_LANG=en", f"BUILDDIR={build_root}", "local"]
    started = time.monotonic()
    proc = subprocess.run(
        command,
        cwd=REPO_ROOT,
        env=_build_env(**extra_env),
        capture_output=True,
        text=True,
        errors="replace",
        timeout=RUN_TIMEOUT_SECONDS,
    )
    output = proc.stdout + "\n" + proc.stderr
    print(f"[{stage}] {' '.join(command)} -> rc={proc.returncode} in {time.monotonic() - started:.0f}s")
    assert proc.returncode == 0, f"[{stage}] make failed with rc={proc.returncode}; tail:\n{output[-6000:]}"
    return output


def _marker() -> int:
    """A point in time (ns) that every file written afterwards is strictly newer than."""
    time.sleep(1.1)  # tolerate coarse-grained mtimes
    return time.time_ns()


def _html_newer_than(outdir: Path, marker_ns: int) -> list[str]:
    return sorted(
        str(path.relative_to(outdir))
        for path in outdir.rglob("*.html")
        if path.stat().st_mtime_ns > marker_ns
    )


def test_incremental_matrix_no_op_rerun_single_edit_and_check_repeatable_toggle(tmp_path: Path) -> None:
    build_root = tmp_path / "build_test"
    outdir = build_root / "en"
    assert not build_root.exists()

    # --- run 1: fresh build root -------------------------------------------
    output = _run_make(build_root, "run1-fresh")
    assert NEW_CONFIG in output, "[run1] a fresh build root must start with a new environment"
    assert (outdir / "index.html").is_file(), "[run1] no index.html produced"
    assert (outdir / ".buildinfo").is_file(), "[run1] no .buildinfo produced"

    # --- run 2: identical invocation -> no-op --------------------------------
    marker = _marker()
    output = _run_make(build_root, "run2-identical")
    assert _targets_line(0) in output, "[run2] identical re-run must have 0 outdated sources"
    for forbidden in (BUILD_INFO_MISMATCH, CONFIG_CHANGED, FULL_REREAD, READING_SOURCES):
        assert forbidden not in output, f"[run2] identical re-run must not log {forbidden!r}"
    assert not (outdir / ".buildinfo.bak").exists(), "[run2] .buildinfo mismatch created .buildinfo.bak"
    rewritten = _html_newer_than(outdir, marker)
    assert len(rewritten) <= 3, f"[run2] {len(rewritten)} HTML files rewritten on a no-op run: {rewritten[:20]}"

    original = PROBE_RST.read_bytes()
    try:
        # --- run 3: one RST edit -> only that page (+ index/search/genindex/404) --
        PROBE_RST.write_bytes(original + PROBE_COMMENT)
        marker = _marker()
        output = _run_make(build_root, "run3-one-edit")
        assert _targets_line(1) in output, "[run3] exactly one source must be outdated after one edit"
        assert CONFIG_CHANGED not in output, "[run3] an RST edit is not a config change"
        assert not (outdir / ".buildinfo.bak").exists(), "[run3] .buildinfo mismatch created .buildinfo.bak"
        rewritten = _html_newer_than(outdir, marker)
        assert "render/color_management/system_configuration.html" in rewritten, f"[run3] edited page not rewritten: {rewritten}"
        assert len(rewritten) <= 6, f"[run3] {len(rewritten)} HTML files rewritten after one edit: {rewritten[:20]}"

        # --- run 4: BF_CHECK_REPEATABLE=0 -> no re-read, no rewrite -------------
        marker = _marker()
        output = _run_make(build_root, "run4-check-repeatable-off", BF_CHECK_REPEATABLE="0")
        assert _targets_line(0) in output, "[run4] BF_CHECK_REPEATABLE=0 must not re-read any source"
        assert CONFIG_CHANGED not in output, "[run4] BF_CHECK_REPEATABLE is post-build, not a CONFIG_CHANGED"
        assert BUILD_INFO_MISMATCH not in output, "[run4] BF_CHECK_REPEATABLE must not change .buildinfo"
        assert not (outdir / ".buildinfo.bak").exists(), "[run4] .buildinfo mismatch created .buildinfo.bak"
        rewritten = _html_newer_than(outdir, marker)
        assert len(rewritten) <= 3, f"[run4] {len(rewritten)} HTML files rewritten on a switch toggle: {rewritten[:20]}"
    finally:
        PROBE_RST.write_bytes(original)
