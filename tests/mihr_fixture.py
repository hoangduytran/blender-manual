"""Shared fixture: a small checkout with English sources, two catalogues,
an upstream repository that must stay untouched, and a private MIHR
repository beside it. Imported by the repository and snapshot tests.
"""

import subprocess

import pytest

from translations.mihr_repository import MihrRepository


ENGLISH = ['manual/**', ':(exclude,glob)manual/images/**']
BUILD = '0123456789abcdef'
OTHER_BUILD = 'fedcba9876543210'


def catalogue(code):
    return f'locale/{code}/LC_MESSAGES/blender_manual.po'


def paths(code):
    return ENGLISH + ([catalogue(code)] if code != 'en' else [])


@pytest.fixture
def setup(tmp_path):
    """``(checkout, private parent, repository)``."""
    checkout = tmp_path / 'blender-manual'
    (checkout / 'manual' / 'a').mkdir(parents=True)
    (checkout / 'manual' / 'conf.py').write_text('project = "x"\n')
    (checkout / 'manual' / 'index.rst').write_text('Index\n=====\n')
    (checkout / 'manual' / 'a' / 'page.rst').write_text('Page\n====\n\nText.\n')
    (checkout / 'manual' / 'images').mkdir()
    (checkout / 'manual' / 'images' / 'x.png').write_bytes(b'\x89PNG')
    for code in ('vi', 'fr'):
        po = checkout / catalogue(code)
        po.parent.mkdir(parents=True)
        po.write_text(f'msgid "Page"\nmsgstr "{code}-page"\n')
    # An upstream repository that must never change.
    subprocess.run(['git', 'init', '-q', str(checkout)], check=True)
    parent = tmp_path / 'livehtml_git_repo'
    return checkout, parent, MihrRepository(parent, checkout)


def upstream_state(checkout):
    git = checkout / '.git'
    return sorted((str(p.relative_to(git)), p.stat().st_mtime_ns) for p in git.rglob('*'))


def tree(repo, revision):
    return repo._git('ls-tree', '-r', '--name-only', revision).stdout.decode().split()
