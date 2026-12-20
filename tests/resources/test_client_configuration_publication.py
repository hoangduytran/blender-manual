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


class BuildStagesEntered(Exception):
    """Raised by every stand-in for a build stage: the run was not verified."""


def _no_render(*argv, **kwargs):
    raise BuildStagesEntered(f"a child process ran: {argv}")


def _no_preparation(*args, **kwargs):
    raise BuildStagesEntered("resource preparation, the first stage after the warm-start check")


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
        monkeypatch.setattr(warm, "CONFIGURATION_OUTPUT_FILES", frozenset())
    _completed_build(_config(project, False))
    toggled = _config(project, True)
    for _ in range(2):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                status = run_managed(NS(command="build", quiet=False), toggled, _launcher(project),
                                     prepare_fn=_no_preparation)
            except BuildStagesEntered:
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
    launcher_ns.announce.assert_called_once_with(toggled, write=False, create_root=False)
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
        monkeypatch.setattr(warm, "CONFIGURATION_OUTPUT_FILES", frozenset())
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
        status = run_managed(NS(command="build", quiet=False), config, _launcher(project),
                             prepare_fn=_no_preparation)
    assert status == 0
    after = path.stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
    assert _receipt_verifies(config)


def _publish_creating_outputs(self) -> None:
    """The 580345c7f publication: it created a language's output directory, and so the build root."""
    for record in self.languages:
        self.write_client_document(record.output_dir)


@pytest.mark.parametrize("protected", [True, False], ids=["fix", "negative-control"])
def test_a_managed_snapshot_on_a_fresh_root_leaves_no_unmarked_root(project, fixed_inputs, monkeypatch, protected):
    """Review-c4p2b V1: publication never creates a directory, so a fresh root stays absent.

    A managed ``snapshot`` before any build has no output to carry the file.
    The negative control restores the publication that created the output
    directories: it leaves an unmarked root, which every later managed
    command refuses until it is removed by hand.
    """
    from resources.prepared_tree import managed_root

    if not protected:
        monkeypatch.setattr(MultiLanguageBuildConfig, "publish_client_documents", _publish_creating_outputs)
    config = _config(project, True)
    with contextlib.redirect_stdout(io.StringIO()):
        # The real announcement (C5k): a mocked one hid the snapshot write of search-index.
        assert run_managed(NS(command="snapshot", quiet=False), config, _announcing_launcher(project)) == 0
    if not protected:
        with pytest.raises(ValueError, match="Refusing unmarked managed build root"):
            managed_root(project, config.build_root)
        return
    assert not config.build_root.exists()
    assert managed_root(project, config.build_root) == config.build_root


def _announcing_launcher(project: Path, *, announce=launcher.announce) -> NS:
    """The launcher stub with the real announcement and the real ``search-index`` command."""
    return NS(PROJECT_ROOT=project, single_language=lambda args, config: "vi", announce=announce,
              run=_no_render, cmd_search_index=launcher.cmd_search_index, commands=NS())


def _old_announce(config, *, write, verbose=True, create_root=True):
    """The announcement before C5k: ``search-index`` wrote its snapshots into any root, a fresh one included."""
    launcher.announce(config, write=True, verbose=verbose)


@pytest.mark.parametrize("protected", [True, False], ids=["fix", "negative-control"])
def test_a_fresh_root_search_index_then_a_session_is_accepted(project, monkeypatch, protected):
    """C5k (conductor note 20:40; owner 21:32 item 5): ``search-index`` on a fresh root creates no root.

    Before any build there is no output to index, so the command builds
    nothing; its configuration snapshots used to create ``<root>/`` without a
    marker, and the next managed command (``session()``) refused that root
    until it was removed by hand. The negative control writes the snapshots
    unconditionally again: the root it leaves is refused.
    """
    from resources.prepared_tree import session

    monkeypatch.setattr(launcher, "run", Mock(side_effect=AssertionError("no index build on a fresh root")))
    config = _config(project, True)
    stub = _announcing_launcher(project) if protected else _announcing_launcher(project, announce=_old_announce)
    with contextlib.redirect_stdout(io.StringIO()):
        assert run_managed(NS(command="search-index", quiet=False), config, stub) == 0
    if not protected:
        with pytest.raises(ValueError, match="Refusing unmarked managed build root"):
            with session(project, config.build_root):
                pass
        return
    assert not config.build_root.exists()
    with session(project, config.build_root) as root:
        assert root == config.build_root
        assert (root / MARKER).is_file()


def test_a_managed_search_index_on_a_marked_root_still_writes_its_snapshots(project, monkeypatch):
    """C5k does not over-correct: an existing (marked) root gets both snapshots and its index build."""
    config = _config(project, True)
    config.build_root.mkdir(parents=True)
    (config.build_root / MARKER).touch()
    config.for_language("vi").output_dir.mkdir()
    ran = []
    monkeypatch.setattr(launcher, "run", lambda argv, env, **kwargs: ran.append(argv))
    with contextlib.redirect_stdout(io.StringIO()):
        assert run_managed(NS(command="search-index", quiet=False), config, _announcing_launcher(project)) == 0
    assert config.snapshot_path.is_file()
    assert config.invocation_snapshot_path.is_file()
    assert len(ran) == 1, "the vi index was not built"


_REAL_WRITE_SNAPSHOTS = MultiLanguageBuildConfig.write_snapshots


def _write_snapshots_creating_the_root(self, *, create_root=True):
    """The write before review-c5k N1: ``to_json`` created the build root again."""
    return _REAL_WRITE_SNAPSHOTS(self)


@pytest.mark.parametrize("protected", [True, False], ids=["fix", "negative-control"])
@pytest.mark.parametrize("removed", ["before-the-write", "between-the-snapshots"])
def test_a_root_removed_while_search_index_announces_is_not_recreated(project, monkeypatch, removed, protected):
    """Review-c5k N1: the window between ``managed_root``'s check and the snapshot write is closed.

    The marked root is removed after ``run_managed`` has accepted it, either
    before the snapshots are written or after the first of the two. The
    managed write creates no directory, so no unmarked root appears and the
    next ``session()`` is accepted. The negative control writes with the
    default, root-creating ``to_json``: the root it leaves is refused.
    """
    from resources.prepared_tree import session
    import common.build_config as build_config

    if not protected:
        monkeypatch.setattr(MultiLanguageBuildConfig, "write_snapshots", _write_snapshots_creating_the_root)
    monkeypatch.setattr(launcher, "run", Mock(side_effect=AssertionError("no index build without a root")))
    config = _config(project, True)
    config.build_root.mkdir(parents=True)
    (config.build_root / MARKER).touch()
    gone = project.parent / "removed-root"

    def remove_root():
        config.build_root.rename(gone)

    if removed == "before-the-write":
        def announce(cfg, **kwargs):
            remove_root()
            launcher.announce(cfg, **kwargs)
    else:
        announce = launcher.announce
        real_replace = build_config.replace_file
        writes = []

        def replace_then_remove(path, data, **kwargs):
            result = real_replace(path, data, **kwargs)
            writes.append(path)
            if len(writes) == 1:
                remove_root()
            return result
        monkeypatch.setattr(build_config, "replace_file", replace_then_remove)
    with contextlib.redirect_stdout(io.StringIO()):
        assert run_managed(NS(command="search-index", quiet=False), config,
                           _announcing_launcher(project, announce=announce)) == 0
    if not protected:
        with pytest.raises(ValueError, match="Refusing unmarked managed build root"):
            with session(project, config.build_root):
                pass
        return
    assert not config.build_root.exists(), "the removed root was created again"
    with session(project, config.build_root) as root:
        assert (root / MARKER).is_file()


def test_the_root_keeping_write_creates_nothing_and_the_default_still_creates_the_root(project):
    """``write_snapshots(create_root=False)`` leaves a missing root absent; every other caller keeps the default."""
    config = _config(project, True)
    assert config.write_snapshots(create_root=False) is None
    assert not config.build_root.exists()
    assert config.write_snapshots() == (config.invocation_snapshot_path, config.snapshot_path)
    assert config.snapshot_path.is_file() and config.invocation_snapshot_path.is_file()


def test_the_root_keeping_write_does_not_hide_a_missing_file_inside_an_existing_root(project, monkeypatch):
    """Only a missing root means "no snapshot": any other ``FileNotFoundError`` still propagates."""
    import common.build_config as build_config

    config = _config(project, True)
    config.build_root.mkdir(parents=True)

    def missing(path, data, **kwargs):
        raise FileNotFoundError(path)
    monkeypatch.setattr(build_config, "replace_file", missing)
    with pytest.raises(FileNotFoundError):
        config.write_snapshots(create_root=False)


def test_a_preparing_command_writes_the_invocation_snapshot_before_its_first_child(project, fixed_inputs, monkeypatch):
    """Review-c5k S1: a managed ``html`` on a fresh root has written the snapshot its children read.

    Every child gets ``--build-config`` / ``ENV_BUILD_CONFIG``, the invocation
    snapshot. ``launcher.main`` creates and marks the root with ``session()``
    first; the real announcement must then write into it before the first
    ``launcher.run``.
    """
    import resources.managed_command as managed_command
    from resources.prepared_tree import session

    config = _config(project, True)
    seen = []

    def run(argv, env, **kwargs):
        seen.append(config.invocation_snapshot_path.is_file())
        return 0
    monkeypatch.setattr(managed_command, "run_sphinx", lambda cfg, code, argv, env, run_fn: run_fn(argv, env))
    monkeypatch.setattr(managed_command, "startup_geometry", lambda repo, root, documents: (None, {}, None))
    commands = NS(child_environment=lambda cfg, code, **kwargs: {}, smart_mo_argv=lambda cfg, code: ["mo", code],
                  sphinx_build_argv=lambda cfg, code, **kwargs: ["sphinx-build", code])
    stub = NS(PROJECT_ROOT=project, single_language=lambda args, cfg: "vi", announce=launcher.announce,
              run=run, cmd_search_index=Mock(), commands=commands)

    def prepare(repo, codes, configuration, **kwargs):
        return {"producer": "en", "languages": codes, "sphinx_build_calls": 0}
    with session(project, config.build_root):
        with contextlib.redirect_stdout(io.StringIO()):
            assert run_managed(NS(command="html", quiet=False), config, stub, prepare_fn=prepare) == 0
    assert seen and seen[0], "the first child started before its configuration snapshot existed"


def test_a_cold_managed_render_publishes_into_the_outputs_it_created(project, monkeypatch):
    """The publication before the build finds no output; the one after the build stages writes it."""
    import resources.managed_command as managed_command

    config = _config(project, True)
    config.build_root.mkdir(parents=True)
    (config.build_root / MARKER).touch()

    def render(cfg, code, argv, env, run):
        cfg.for_language(code).output_dir.mkdir(parents=True, exist_ok=True)
        return 0

    monkeypatch.setattr(managed_command, "run_sphinx", render)
    monkeypatch.setattr(managed_command, "startup_geometry", lambda repo, root, documents: (None, {}, None))
    commands = NS(child_environment=lambda cfg, code, **kwargs: {}, smart_mo_argv=lambda cfg, code: ["mo", code],
                  sphinx_build_argv=lambda cfg, code, **kwargs: ["sphinx-build", code])
    launcher_ns = NS(PROJECT_ROOT=project, single_language=lambda args, cfg: "vi", announce=Mock(),
                     run=lambda argv, env, **kwargs: 0, cmd_search_index=Mock(), commands=commands)
    received = []

    def prepare(repo, codes, configuration, **kwargs):
        received.append(configuration)
        return {"producer": "en", "languages": codes, "sphinx_build_calls": 0}
    with contextlib.redirect_stdout(io.StringIO()):
        assert run_managed(NS(command="html", quiet=False), config, launcher_ns, prepare_fn=prepare) == 0
    assert received == [config] and received[0] is config, "preparation gets the caller's configuration (S3)"
    assert json.loads((config.for_language("vi").output_dir / CLIENT_CONFIG_FILENAME).read_bytes()
                      )["config"]["pilling_repeatable"] is True
    assert not config.for_language("en").output_dir.exists(), "a language not rendered gets no output"


def test_only_the_top_level_client_document_is_left_out_of_the_receipt(project):
    """Review-c4p2b V2: the exclusion names one file per output, not the name at any depth."""
    config = _config(project, True)
    output = config.for_language("vi").output_dir
    nested = output / "_static" / CLIENT_CONFIG_FILENAME
    nested.parent.mkdir(parents=True)
    nested.write_bytes(b"{}\n")
    _completed_build(config)
    before = warm.outputs(config, CODES)
    (output / CLIENT_CONFIG_FILENAME).write_bytes(b"{}\n")
    assert warm.outputs(config, CODES) == before, "the top-level client document is no build output"
    nested.write_bytes(b'{"changed": true}\n')
    assert warm.outputs(config, CODES) != before, "a nested file of that name is a build output"
