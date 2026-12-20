"""The managed build mode, resolved once (``common.build_config.ManagedBuildOptions``; CP8 C5c).

``from_environment`` is the one resolver of ``BF_MANAGED_BUILD`` and ``BF_LIVEHTML_MIHR`` for the
launcher, the live watcher and the search indexer; ``validate`` refuses a configuration a managed live
session cannot run, before anything is opened (it took these rules from ``watcher.run_live``).
"""

import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from common.build_config import DESTRUCTIVE_SERVER_OPTIONS, ManagedBuildOptions  # pyright: ignore

MANAGED, MIHR = 'BF_MANAGED_BUILD', 'BF_LIVEHTML_MIHR'
DESTRUCTIVE = 'Destructive server options not allowed in live coordinator'
GIT_MANAGED = 'Private environment Git requires managed LiveHTML (BF_MANAGED_BUILD=1)'
AUTHORITATIVE_MIHR = 'Authoritative environment Git requires managed MIHR'
TOOLS = Path(__file__).resolve().parents[2] / 'tools'


def _config(*, serve_opts=(), git=False, authoritative=False):
    return SimpleNamespace(server=SimpleNamespace(extra_serve_opts=tuple(serve_opts)), environment_git=git,
                           environment_git_authoritative=authoritative)


def _refusal(options, config):
    try:
        options.validate(config)
    except ValueError as exc:
        return str(exc)
    return None


def test_an_unset_environment_is_the_unmanaged_mode():
    options = ManagedBuildOptions.from_environment({})
    assert (options.managed, options.mihr) == (False, False)


@pytest.mark.parametrize('value', ['0', 'true', 'yes', 'on', '', ' 1', '1 ', 'TRUE'])
def test_only_the_value_1_switches_on(value):
    options = ManagedBuildOptions.from_environment({MANAGED: value, MIHR: value})
    assert (options.managed, options.mihr) == (False, False)


def test_mihr_is_a_lane_of_the_managed_build_only():
    assert ManagedBuildOptions.from_environment({MIHR: '1'}).mihr is False
    options = ManagedBuildOptions.from_environment({MANAGED: '1', MIHR: '1'})
    assert (options.managed, options.mihr) == (True, True)
    assert ManagedBuildOptions.from_environment({MANAGED: '1'}).mihr is False


def test_the_retired_stage_aliases_select_nothing():
    """CP8 C5c: BF_SHARED_STAGE5D/6 were aliases of BF_MANAGED_BUILD; set alone they are ignored."""
    options = ManagedBuildOptions.from_environment({'BF_SHARED_STAGE5D': '1', 'BF_SHARED_STAGE6': '1'})
    assert options == ManagedBuildOptions.from_environment({})


def test_a_child_resolving_the_same_environment_gets_the_same_options():
    """Parent and child agreement (C5 plan §6 risk 3): a child process resolves the inherited environment alike."""
    for environment in ({}, {MANAGED: '1'}, {MANAGED: '1', MIHR: '1'}, {MIHR: '1'}):
        env = {key: value for key, value in os.environ.items() if key not in (MANAGED, MIHR)} | environment
        child = subprocess.run(
            [sys.executable, '-B', '-c',
             'import dataclasses, json, os\n'
             'from common.build_config import ManagedBuildOptions\n'
             'print(json.dumps(dataclasses.asdict(ManagedBuildOptions.from_environment(os.environ))))'],
            env=env, cwd=TOOLS, capture_output=True, text=True, check=True)
        parent = ManagedBuildOptions.from_environment(env)
        assert json.loads(child.stdout) == {field: getattr(parent, field) for field in json.loads(child.stdout)}


@pytest.mark.parametrize('option', sorted(DESTRUCTIVE_SERVER_OPTIONS))
def test_destructive_server_options_are_refused(option):
    options = ManagedBuildOptions.from_environment({MANAGED: '1', MIHR: '1'})
    assert _refusal(options, _config(serve_opts=('--port', '8000', option))) == DESTRUCTIVE
    assert _refusal(options, _config(serve_opts=('--port', '8000'))) is None


def test_private_environment_git_needs_a_managed_build():
    assert _refusal(ManagedBuildOptions.from_environment({}), _config(git=True)) == GIT_MANAGED
    assert _refusal(ManagedBuildOptions.from_environment({MANAGED: '1'}), _config(git=True)) is None


def test_the_launcher_check_is_the_validate_rule():
    """M11-F1: validate_environment_git is the environment-Git part of validate, not a second list."""
    def refusal(options, config):
        try:
            options.validate_environment_git(config)
        except ValueError as exc:
            return str(exc)
        return None
    unmanaged, managed = ManagedBuildOptions.from_environment({}), ManagedBuildOptions.from_environment({MANAGED: '1'})
    for options in (unmanaged, managed):
        configs = (_config(), _config(git=True), _config(git=True, authoritative=True), _config(authoritative=True))
        for config in configs:
            assert refusal(options, config) == _refusal(options, config)
    assert refusal(unmanaged, _config(git=True)) == GIT_MANAGED
    assert refusal(unmanaged, _config(serve_opts=('--kill',))) is None   # server options are validate's alone


def test_authoritative_environment_git_needs_mihr():
    config = _config(git=True, authoritative=True)
    assert _refusal(ManagedBuildOptions.from_environment({MANAGED: '1'}), config) == AUTHORITATIVE_MIHR
    assert _refusal(ManagedBuildOptions.from_environment({MANAGED: '1', MIHR: '1'}), config) is None


def test_the_refusals_come_in_their_order():
    """Destructive options first, then environment Git without a managed build, then authoritative without MIHR."""
    unmanaged = ManagedBuildOptions.from_environment({})
    managed = ManagedBuildOptions.from_environment({MANAGED: '1'})
    everything = _config(serve_opts=('--kill',), git=True, authoritative=True)
    assert _refusal(unmanaged, everything) == DESTRUCTIVE
    assert _refusal(unmanaged, _config(git=True, authoritative=True)) == GIT_MANAGED
    assert _refusal(managed, _config(git=True, authoritative=True)) == AUTHORITATIVE_MIHR
    assert _refusal(managed, _config()) is None
