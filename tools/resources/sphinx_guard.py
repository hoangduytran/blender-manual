"""Stage 4B: test safe Sphinx image interception and static isolation.

Only synthetic fixtures are built. Never install this guard into production yet.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from common.build_config import OUTPUT_INDEX_PAGE
from common.constants import HTML_BUILDER_NAME, SHARED_ASSETS_DIRNAME, SphinxEvent
from resources.generated_assets import fixture_conf_text, fixture_sphinx_argv, language_codes, validate_language
from resources.images import BRANCH, current_branch, repository_of_tools
from resources.resource_names import (
    DOCUMENTATION_OPTIONS_JS, FIXTURE_LANGUAGES, FIXTURE_VERSION, IMAGES_DIR, JSON_INDENT, STATIC_DIR,
    extension_metadata,
)

GUARD_FIXTURE_MARKER = '.guard-fixture'
_PROBE_IMAGE = 'probe.svg'
_PROBE_SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'
_GUARD_SUCCESS_LINE = 'GUARD: 1 image mappings verified; zero image copies'


def verify_images(builder):
    """Replace copy_image_files only after validating every output mapping."""
    root = Path(builder.outdir) / IMAGES_DIR
    for source, destination in builder.images.items():
        rel = Path(destination)
        if not is_contained_relative(rel) or not (root / rel).is_file():
            raise RuntimeError(f'Unprepared image: {source} -> {destination}')
    return len(builder.images)


def is_contained_relative(path):
    """A relative path that cannot climb out of the directory it is joined to."""
    return not path.is_absolute() and '..' not in path.parts


def has_linked_entry(directory):
    """True when *directory* or anything below it is a symbolic link."""
    return directory.is_symlink() or any(p.is_symlink() for p in directory.rglob('*'))


def install_guard(app):
    builder = app.builder
    if builder.name != HTML_BUILDER_NAME:
        raise RuntimeError('Preview guard supports html only')
    out = Path(builder.outdir)
    if not (out / GUARD_FIXTURE_MARKER).is_file():
        raise RuntimeError('Not an isolated guard fixture')
    if has_linked_entry(out / STATIC_DIR):
        raise RuntimeError('Static output must remain real during native generation')
    if not (out / IMAGES_DIR).is_dir():
        raise RuntimeError('English resource preparation missing')
    def copy_images():
        count = verify_images(builder)
        print(f'GUARD: {count} image mappings verified; zero image copies', flush=True)
    builder.copy_image_files = copy_images


def setup(app):
    app.connect(SphinxEvent.BUILDER_INITED, install_guard)
    return extension_metadata()


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run_fixture(repo, languages=FIXTURE_LANGUAGES):
    # Native Sphinx writes only into real temporary static directories. Never
    # point it at the unified preview's _static links or at production output.
    codes = language_codes(languages)
    with tempfile.TemporaryDirectory(prefix='shared-guard-') as tmp:
        root = Path(tmp).resolve()
        shared = root / SHARED_ASSETS_DIRNAME; shared.mkdir()
        image = shared / _PROBE_IMAGE
        image.write_text(_PROBE_SVG)
        before = digest(image), image.stat().st_mtime_ns
        report = {}
        for code in codes:
            src = root / ('source-' + code); src.mkdir()
            out = root / code; out.mkdir()
            (out / GUARD_FIXTURE_MARKER).touch()
            (out / IMAGES_DIR).symlink_to(shared, target_is_directory=True)
            (src / _PROBE_IMAGE).write_bytes(image.read_bytes())
            (src / 'index.rst').write_text(f'Fixture\n=======\n\n.. image:: {_PROBE_IMAGE}\n')
            settings = dict(project='Guard fixture', version=FIXTURE_VERSION, language=code,
                            html_theme='furo', extensions=['resources.sphinx_guard'],
                            html_copy_source=False)
            (src / 'conf.py').write_text(fixture_conf_text(settings, repo / 'tools'))
            proc = subprocess.run(fixture_sphinx_argv(src, out, root / ('doctrees-' + code)),
                                  capture_output=True, text=True)
            log = proc.stdout + proc.stderr
            if proc.returncode or _GUARD_SUCCESS_LINE not in log:
                raise RuntimeError(log)
            validate_language(out / STATIC_DIR / DOCUMENTATION_OPTIONS_JS, code)
            if (digest(image),image.stat().st_mtime_ns) != before:
                raise RuntimeError('Shared image modified')
            index = out / OUTPUT_INDEX_PAGE
            if not index.is_file() or f'{IMAGES_DIR}/{_PROBE_IMAGE}' not in index.read_text():
                raise RuntimeError('Missing HTML image reference')
            report[code] = {'image_copies':0,'language_options':'correct','fixture_html':1}
        return {'languages':codes,'shared_image_unchanged':True,'manual_rst_read':0,'manual_html_written':0,'results':report}


def main():
    repo = repository_of_tools()
    branch = current_branch(repo)
    if branch != BRANCH:
        raise SystemExit(f'Expected {BRANCH}, found {branch}')
    print(json.dumps(run_fixture(repo), indent=JSON_INDENT))

if __name__ == '__main__':
    main()
