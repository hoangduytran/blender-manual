"""Managed static output carries the current browser configuration without a render (review-c4p2b B1/B2).

``manual_config.json`` is the configuration owner's file
(``MultiLanguageBuildConfig.write_client_document``), not a build output. A
browser-setting toggle must reach it on every managed path (the verified
one-shot return, ``snapshot`` and the live startup) while the warm-start
receipt still verifies, so no sphinx-build runs (owner 14:52).

The managed paths are driven for real: ``run_managed`` with the real
configuration record and the real warm-start receipt functions, and the live
startup's own sequence (``warm.inputs``, ``warm.matches``, then
``launcher.announce(config, write=True)``, as ``watcher.run_live`` orders
them). Only the child-process runner is replaced, by one that fails the test.
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import incremental_build.warm_start as warm  # type: ignore[import-not-found]  # noqa: E402
import launcher  # type: ignore[import-not-found]  # noqa: E402
from common.build_config import OUTPUT_INDEX_PAGE, MultiLanguageBuildConfig  # type: ignore[import-not-found]  # noqa: E402
from common.constants import CLIENT_CONFIG_FILENAME, ENVIRONMENT_PICKLE  # type: ignore[import-not-found]  # noqa: E402
from resources.managed_command import run_managed  # type: ignore[import-not-found]  # noqa: E402
from resources.prepared_tree import MARKER, load_manifest, save_manifest  # type: ignore[import-not-found]  # noqa: E402

CODES = ("en", "vi")
# Stands in for warm.inputs: the client projection is no warm-start input (R18-1), so a
# toggle leaves the real inputs equal; the receipt's outputs half is computed for real.
INPUTS = "inputs-of-the-completed-build"


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    root = tmp_path.resolve() / "repo"
    (root / "manual").mkdir(parents=True)
    (root / "manual" / "conf.py").write_text('project = "fake manual"\n', encoding="utf-8")
    po = root / "locale" / "vi" / "LC_MESSAGES"
    po.mkdir(parents=True)
    (po / "blender_manual.po").write_text("", encoding="utf-8")
    return root


def _config(project: Path, pilling: bool) -> MultiLanguageBuildConfig:
    return MultiLanguageBuildConfig.from_inputs(project, languages=CODES, build_root="build",
                                                no_intersphinx=True, pilling_repeatable=pilling)


def _completed_build(config: MultiLanguageBuildConfig) -> None:
    """What a finished managed build leaves: outputs, its client documents, then its receipt."""
    config.build_root.mkdir(parents=True, exist_ok=True)
    (config.build_root / MARKER).touch()
    for code in CODES:
        record = config.for_language(code)
        record.output_dir.mkdir(parents=True, exist_ok=True)
        record.doctree_dir.mkdir(parents=True, exist_ok=True)
        (record.output_dir / OUTPUT_INDEX_PAGE).write_text("<html></html>", encoding="utf-8")
        (record.output_dir / warm.DEPENDENCIES).write_text("[]", encoding="utf-8")
        (record.doctree_dir / ENVIRONMENT_PICKLE).write_bytes(b"environment")
    config.write_snapshots()   # as the build's launcher.announce did
    outputs = warm.outputs(config, CODES)
    assert outputs is not None
    save_manifest(config.build_root / warm.RECEIPT, {},
                  {warm.ReceiptKey.INPUTS: INPUTS, warm.ReceiptKey.OUTPUTS: outputs})


def _published(config: MultiLanguageBuildConfig) -> dict[str, bool]:
    return {code: json.loads((config.for_language(code).output_dir / CLIENT_CONFIG_FILENAME).read_bytes())
            ["config"]["pilling_repeatable"] for code in CODES}


def _no_render(*argv, **kwargs):
    raise AssertionError(f"a child process ran: {argv}")


def _launcher(project: Path) -> NS:
    return NS(PROJECT_ROOT=project, single_language=lambda args, config: "vi", announce=Mock(),
              run=_no_render, cmd_search_index=_no_render, commands=NS())


def _receipt_verifies(config: MultiLanguageBuildConfig) -> bool:
    return warm.matches(config, CODES, INPUTS)


@pytest.fixture()
def fixed_inputs(monkeypatch):
    monkeypatch.setattr(warm, "inputs", lambda config, codes, roots, **kwargs: INPUTS)
    monkeypatch.setattr("resources.static_assets.package_roots", lambda: ())


@pytest.mark.parametrize("protected", [True, False], ids=["fix", "negative-control"])
def test_a_verified_managed_build_publishes_a_toggled_setting_without_rendering(
        project, fixed_inputs, monkeypatch, protected):
    """B1 and B2 through ``run_managed``: a toggle, then ``build`` twice, both verified.

    Fails on cee5462b0: the verified return published nothing (the file kept
    the old value). The negative control puts the file back into the
    warm-start fingerprint: after the publication the receipt no longer
    verifies and the next build renders (B2).
    """
    if not protected:
        monkeypatch.setattr(warm, "UNBUILT_OUTPUT_FILES", frozenset(), raising=False)
    _completed_build(_config(project, False))
    toggled = _config(project, True)
    for _ in range(2):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                status = run_managed(NS(command="build", quiet=False), toggled, _launcher(project))
            except (AssertionError, ValueError):
                # Not verified: the build went on to its stages (geometry, then sphinx-build).
                assert not protected, "the protected build was not verified"
                return
        assert status == 0 and "Managed build verified" in out.getvalue()
        assert _published(toggled) == {"en": True, "vi": True}
    assert protected, "the negative control must render on the second build"
    assert _receipt_verifies(toggled)


def test_a_managed_snapshot_publishes_the_setting(project, fixed_inputs):
    """B1: managed ``snapshot`` (which writes no configuration snapshots) still publishes the client document."""
    _completed_build(_config(project, True))
    receipt = load_manifest(project / "build" / warm.RECEIPT)
    toggled = _config(project, False)
    launcher_ns = _launcher(project)
    with contextlib.redirect_stdout(io.StringIO()):
        assert run_managed(NS(command="snapshot", quiet=False), toggled, launcher_ns) == 0
    assert _published(toggled) == {"en": False, "vi": False}
    launcher_ns.announce.assert_called_once_with(toggled, write=False)
    assert load_manifest(project / "build" / warm.RECEIPT) == receipt and _receipt_verifies(toggled)


@pytest.mark.parametrize("protected", [True, False], ids=["fix", "negative-control"])
def test_the_live_startup_publication_keeps_the_receipt_verified(project, fixed_inputs, monkeypatch, protected):
    """B2 at the live startup: ``run_live`` checks the receipt, then announces (which publishes).

    Its verified branch does not store the receipt again, so the publication
    must not change what the receipt covers: the next start (or managed
    build) is verified too. Fails on cee5462b0, and with the file back in the
    fingerprint (negative control).
    """
    if not protected:
        monkeypatch.setattr(warm, "UNBUILT_OUTPUT_FILES", frozenset(), raising=False)
    _completed_build(_config(project, True))
    toggled = _config(project, False)
    for start in range(2):
        source = warm.inputs(toggled, CODES, ())
        verified = warm.matches(toggled, CODES, source)
        launcher.announce(toggled, write=True, verbose=False)
        if not protected and start == 1:
            assert not verified, "the negative control's second start renders"
            return
        assert verified, f"start {start} would render"
        assert _published(toggled) == {"en": False, "vi": False}
    assert protected


def test_an_unchanged_setting_keeps_the_file_and_the_receipt(project, fixed_inputs):
    """No toggle: the verified build leaves the file (and its ETag) as it was."""
    config = _config(project, True)
    _completed_build(config)
    path = config.for_language("vi").output_dir / CLIENT_CONFIG_FILENAME
    before = path.stat()
    with contextlib.redirect_stdout(io.StringIO()):
        assert run_managed(NS(command="build", quiet=False), config, _launcher(project)) == 0
    after = path.stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
    assert _receipt_verifies(config)
