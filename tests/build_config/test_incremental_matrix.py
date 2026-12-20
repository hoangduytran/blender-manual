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

Reduced Manual (CP8 RC-6, owner approval 2026-12-20 13:07): set
``BLENDER_MANUAL_MATRIX_ROOT`` to a disposable Reduced Manual clone and
``BLENDER_MANUAL_MATRIX_PROBE`` to one of its RST files, relative to that root
(for example ``tests/manual/addons/scene_gltf2.rst``, the probe of the
recorded RC-6 run). ``make`` then runs in the clone, the probe edit and its
restore touch only the clone, and the edited page is the probe's path below
the folder holding ``conf.py``. The assertions are unchanged; the result is
Reduced Manual evidence, never Full Manual qualification. Both default to this
checkout and the Full Manual probe above. Before any build the test refuses a
probe without its own root (it would edit this checkout) and a probe that
resolves outside its root (an absolute path, ``..`` or a link).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from collections.abc import Mapping
from pathlib import Path

import pytest

ROOT_VAR = "BLENDER_MANUAL_MATRIX_ROOT"
PROBE_VAR = "BLENDER_MANUAL_MATRIX_PROBE"
DEFAULT_ROOT: Path = Path(__file__).resolve().parents[2]
DEFAULT_PROBE = "manual/render/color_management/system_configuration.rst"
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


def _matrix_paths(environ: Mapping[str, str]) -> tuple[Path, Path]:
    """The project root the matrix builds in and the RST that run 3 edits, both resolved.

    Raises ``ValueError`` before any build when a probe is given without its own
    root (the edit would land in this checkout), or when the probe resolves
    outside the root (an absolute path, ``..`` or a link), so the edit and its
    restore can only touch that root. An empty variable counts as unset.
    """
    root_text = environ.get(ROOT_VAR, "")
    probe_text = environ.get(PROBE_VAR, "")
    if probe_text and not root_text:
        raise ValueError(f"{PROBE_VAR} needs {ROOT_VAR}: a probe without its own root would edit this checkout")
    root = Path(root_text or DEFAULT_ROOT).resolve()
    probe = (root / (probe_text or DEFAULT_PROBE)).resolve()
    if probe == root or not probe.is_relative_to(root):
        raise ValueError(f"{PROBE_VAR} {probe_text!r} resolves outside {ROOT_VAR} {root}")
    return root, probe


def _probe_page(probe: Path) -> str:
    """The HTML page of *probe*: its path below the nearest folder holding ``conf.py``."""
    source = next(folder for folder in probe.parents if (folder / "conf.py").is_file())
    return probe.relative_to(source).with_suffix(".html").as_posix()


def _targets_line(count: int) -> str:
    return f"targets for {count} source files that are out of date"


real_builds = pytest.mark.skipif(
    os.environ.get(OPT_IN_VAR) != "1" or shutil.which("make") is None,
    reason=f"integration matrix runs real Sphinx builds (~5 min) with GNU make; set {OPT_IN_VAR}=1 to enable",
)


def _build_env(**extra: str) -> dict[str, str]:
    """The parent environment minus every build variable, plus *extra*."""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("BF_") and key not in {"NO_INTERSPHINX", "IS_PILLING_REPEATABLE", "BUILDDIR"}
    }
    env.update(extra)
    return env


def _run_make(root: Path, build_root: Path, stage: str, **extra_env: str) -> str:
    """Run ``make html-direct BF_LANG=en BUILDDIR=<build_root> local`` and return its output."""
    command = ["make", "html-direct", "BF_LANG=en", f"BUILDDIR={build_root}", "local"]
    started = time.monotonic()
    proc = subprocess.run(
        command,
        cwd=root,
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


@real_builds
def test_incremental_matrix_no_op_rerun_single_edit_and_check_repeatable_toggle(tmp_path: Path) -> None:
    root, probe = _matrix_paths(os.environ)
    build_root = tmp_path / "build_test"
    outdir = build_root / "en"
    assert not build_root.exists()

    # --- run 1: fresh build root -------------------------------------------
    output = _run_make(root, build_root, "run1-fresh")
    assert NEW_CONFIG in output, "[run1] a fresh build root must start with a new environment"
    assert (outdir / "index.html").is_file(), "[run1] no index.html produced"
    assert (outdir / ".buildinfo").is_file(), "[run1] no .buildinfo produced"

    # --- run 2: identical invocation -> no-op --------------------------------
    marker = _marker()
    output = _run_make(root, build_root, "run2-identical")
    assert _targets_line(0) in output, "[run2] identical re-run must have 0 outdated sources"
    for forbidden in (BUILD_INFO_MISMATCH, CONFIG_CHANGED, FULL_REREAD, READING_SOURCES):
        assert forbidden not in output, f"[run2] identical re-run must not log {forbidden!r}"
    assert not (outdir / ".buildinfo.bak").exists(), "[run2] .buildinfo mismatch created .buildinfo.bak"
    rewritten = _html_newer_than(outdir, marker)
    assert len(rewritten) <= 3, f"[run2] {len(rewritten)} HTML files rewritten on a no-op run: {rewritten[:20]}"

    original = probe.read_bytes()
    try:
        # --- run 3: one RST edit -> only that page (+ index/search/genindex/404) --
        probe.write_bytes(original + PROBE_COMMENT)
        marker = _marker()
        output = _run_make(root, build_root, "run3-one-edit")
        assert _targets_line(1) in output, "[run3] exactly one source must be outdated after one edit"
        assert CONFIG_CHANGED not in output, "[run3] an RST edit is not a config change"
        assert not (outdir / ".buildinfo.bak").exists(), "[run3] .buildinfo mismatch created .buildinfo.bak"
        rewritten = _html_newer_than(outdir, marker)
        assert _probe_page(probe) in rewritten, f"[run3] edited page not rewritten: {rewritten}"
        assert len(rewritten) <= 6, f"[run3] {len(rewritten)} HTML files rewritten after one edit: {rewritten[:20]}"

        # --- run 4: BF_CHECK_REPEATABLE=0 -> no re-read, no rewrite -------------
        marker = _marker()
        output = _run_make(root, build_root, "run4-check-repeatable-off", BF_CHECK_REPEATABLE="0")
        assert _targets_line(0) in output, "[run4] BF_CHECK_REPEATABLE=0 must not re-read any source"
        assert CONFIG_CHANGED not in output, "[run4] BF_CHECK_REPEATABLE is post-build, not a CONFIG_CHANGED"
        assert BUILD_INFO_MISMATCH not in output, "[run4] BF_CHECK_REPEATABLE must not change .buildinfo"
        assert not (outdir / ".buildinfo.bak").exists(), "[run4] .buildinfo mismatch created .buildinfo.bak"
        rewritten = _html_newer_than(outdir, marker)
        assert len(rewritten) <= 3, f"[run4] {len(rewritten)} HTML files rewritten on a switch toggle: {rewritten[:20]}"
    finally:
        probe.write_bytes(original)


# --- the path guards: no build, always collected -----------------------------


def test_defaults_are_this_checkout_and_the_full_manual_probe():
    root, probe = _matrix_paths({})
    assert root == DEFAULT_ROOT.resolve()
    assert probe == (DEFAULT_ROOT / DEFAULT_PROBE).resolve()
    assert _probe_page(probe) == "render/color_management/system_configuration.html"


def test_a_probe_inside_its_root_is_accepted(tmp_path):
    (tmp_path / "manual").mkdir()
    root, probe = _matrix_paths({ROOT_VAR: str(tmp_path), PROBE_VAR: "manual/page.rst"})
    assert (root, probe) == (tmp_path.resolve(), (tmp_path / "manual" / "page.rst").resolve())


@pytest.mark.parametrize("environ", [{PROBE_VAR: "tests/manual/addons/index.rst"},
                                     {ROOT_VAR: "", PROBE_VAR: "tests/manual/addons/index.rst"}])
def test_a_probe_without_its_own_root_is_refused(environ):
    """Without a root the probe would edit this checkout's RST: refused before any build."""
    with pytest.raises(ValueError, match=ROOT_VAR):
        _matrix_paths(environ)


@pytest.mark.parametrize("probe", ["../outside.rst", "manual/../../outside.rst", "ABSOLUTE", "link/page.rst", "."])
def test_a_probe_outside_its_root_is_refused(tmp_path, probe):
    """An absolute path, ``..``, a link out of the root, or the root itself: refused before any build."""
    root = tmp_path / "clone"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / "link").symlink_to(outside, target_is_directory=True)
    if probe == "ABSOLUTE":
        probe = str(outside / "page.rst")
    with pytest.raises(ValueError, match="resolves outside"):
        _matrix_paths({ROOT_VAR: str(root), PROBE_VAR: probe})
