"""The prewarmed renderer reports an unusable environment Git store as a WARNING record (C5 logging L3f).

Conductor ruling 2: the renderer's report is kept, as a record carrying the exception, not removed. In the common
path it duplicates the watcher's ``environment_authority.report_bootstrap_failure`` line, a known and accepted
duplicate: under a receipt pin the watcher opens the pin's store instead, and this record is then the only report.
``_work`` runs here up to the report: its collaborators are stubs, and the next step after it stops the run.
"""
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from common.constants import ENV_BUILD_CONFIG  # type: ignore[import-not-found]
from resources import prepared_tree  # type: ignore[import-not-found]
from translations import environment_authority, environment_git, prewarmed_sphinx  # type: ignore[import-not-found]
from translations import smart_mo_compile  # type: ignore[import-not-found]


class _StopAfterReport(Exception):
    """Raised by the first step after the report, so _work goes no further."""


def test_the_renderer_logs_through_the_standard_library_not_sphinx():
    """Review N1: the renderer is outside conf's import closure (LR-1); a ``sphinx.*`` logger would put its records
    on Sphinx's ``-W`` stream once an application is live in the process."""
    assert prewarmed_sphinx._logger.name == 'translations.prewarmed_sphinx'
    assert isinstance(prewarmed_sphinx._logger, logging.Logger)


def test_an_unusable_store_is_a_warning_record_with_the_exception(tmp_path, monkeypatch, caplog):
    failure = ValueError('The private Git parent must be separate from the build root')
    record = SimpleNamespace(doctree_dir=tmp_path / 'doctrees')
    config = SimpleNamespace(project_root=tmp_path, build_root=tmp_path / 'build', environment_git=True,
                             environment_git_authoritative=True, for_language=lambda code: record)

    def unusable(config, code):
        raise failure

    def stop(cfg):
        raise _StopAfterReport

    monkeypatch.setenv(ENV_BUILD_CONFIG, '{}')
    monkeypatch.setattr(prewarmed_sphinx, '_is_qualified_sphinx', lambda version: True)
    monkeypatch.setattr(prewarmed_sphinx.MultiLanguageBuildConfig, 'from_json', staticmethod(lambda text: config))
    monkeypatch.setattr(prepared_tree, 'managed_root', lambda project, build: Path(build))
    monkeypatch.setattr(smart_mo_compile.ShardRunConfig, 'from_build_config',
                        classmethod(lambda cls, config, code: SimpleNamespace()))
    monkeypatch.setattr(environment_git, 'for_language', unusable)
    monkeypatch.setattr(environment_authority, 'read_pin', stop)
    with caplog.at_level(logging.DEBUG, logger=prewarmed_sphinx._logger.name), pytest.raises(_StopAfterReport):
        prewarmed_sphinx._work('vi', None)
    records = [r for r in caplog.records if r.name == prewarmed_sphinx._logger.name]
    assert [(r.levelno, r.getMessage()) for r in records] == [
        (logging.WARNING, f'LiveHTML environment Git unavailable for vi: {failure}')]
    assert records[0].exc_info[1] is failure
