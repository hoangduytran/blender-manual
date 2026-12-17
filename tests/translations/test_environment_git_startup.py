"""Startup policy when the private Git environment store cannot be used."""

from types import SimpleNamespace

import pytest

from translations.environment_authority import (
    BOOTSTRAP_REMEDY, EnvironmentGitStartupError, report_bootstrap_failure)


def _config(authoritative):
    return SimpleNamespace(environment_git=True, environment_git_authoritative=authoritative)


def test_authoritative_startup_refuses_unusable_storage_with_a_remedy():
    cause = ValueError('missing pinned pack')
    with pytest.raises(EnvironmentGitStartupError) as raised:
        report_bootstrap_failure(_config(True), 'vi', cause, startup=True)
    assert raised.value.__cause__ is cause
    assert 'vi' in str(raised.value) and 'missing pinned pack' in str(raised.value)
    assert BOOTSTRAP_REMEDY in str(raised.value)


def test_authoritative_failure_after_startup_is_an_error_on_stderr(capsys):
    report_bootstrap_failure(_config(True), 'fr', OSError('disk full'), startup=False)
    out, err = capsys.readouterr()
    assert err.startswith('ERROR: LiveHTML environment Git unavailable for fr: disk full')
    assert 'LiveHTML environment Git unavailable for fr' in out


@pytest.mark.parametrize('startup', [True, False])
def test_mirror_mode_only_warns(capsys, startup):
    report_bootstrap_failure(_config(False), 'vi', RuntimeError('fast-import failed'), startup=startup)
    _, err = capsys.readouterr()
    assert err.startswith('WARNING: LiveHTML environment Git unavailable for vi: fast-import failed')
