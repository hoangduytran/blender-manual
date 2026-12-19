"""Isolated Stage 4D: direct English resource URLs, no English common links."""
from __future__ import annotations
import base64
import json
import os
from pathlib import Path
import posixpath
import shutil
import subprocess
import tempfile
from html.parser import HTMLParser
from urllib.parse import urlsplit, unquote

from common.constants import DEFAULT_LANGUAGE, HTML_BUILDER_NAME, SHARED_ASSETS_DIRNAME, SphinxEvent
from resources.sphinx_static_guard import URL_ATTRIBUTES, inventory, is_common
from resources.sphinx_guard import digest, is_contained_relative
from resources.generated_assets import fixture_conf_text, fixture_sphinx_argv, validate_language
from resources.images import BRANCH, current_branch, repository_of_tools
from resources.resource_names import (
    DIRECT_COMMON_FILENAME, DIRECT_EXPECTED_FILENAME, DIRECT_FIXTURE_FILENAME, DOCUMENTATION_OPTIONS_JS,
    FIXTURE_VERSION, IMAGES_DIR, JSON_INDENT, LATE_LISTENER_PRIORITY, RESOURCE_KINDS, STATIC_DIR,
    extension_metadata, resource_key,
)
from resources.urls import direct_url, page_context

DIRECT_FIXTURE_LANGUAGES = ('en', 'vi')
BRAND_ASSETS = ('blender-logo.svg', 'favicon.png')
FIXTURE_PAGES = ('index.html', 'nested/page.html')
_PROBE_SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'
# A valid 1x1 PNG, independent of Pillow.
_FAVICON_PNG_BASE64 = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aZ1sAAAAASUVORK5CYII='
_GUARD_SUCCESS_LINES = ('zero image copies', 'zero static copies')
_SYNTHETIC_BUILDS = 4      # native and guarded build for each fixture language


def install(app):
    b = app.builder; out = Path(b.outdir)
    if b.name != HTML_BUILDER_NAME or not (out / DIRECT_FIXTURE_FILENAME).is_file():
        raise RuntimeError('Not an isolated HTML fixture')
    common = set(json.loads((out / DIRECT_COMMON_FILENAME).read_text()))
    expected = json.loads((out / DIRECT_EXPECTED_FILENAME).read_text())
    is_producer = out.name == DEFAULT_LANGUAGE
    def verify(name):
        target = (out.parent/SHARED_ASSETS_DIRNAME/name if is_producer and name in common else out/name)
        if not target.is_file():
            raise RuntimeError(f'Missing prepared resource: {target}')
    def images():
        for name in b.images.values():
            if not is_contained_relative(Path(name)):
                raise RuntimeError('Unsafe image mapping')
            verify(resource_key(IMAGES_DIR, name))
        print('DIRECT GUARD: zero image copies', flush=True)
    def static():
        for name in expected:
            verify(name)
        print('DIRECT GUARD: zero static copies', flush=True)
    b.copy_image_files = images
    b.copy_static_files = static


def setup(app):
    app.connect(SphinxEvent.BUILDER_INITED, install)
    app.connect(SphinxEvent.HTML_PAGE_CONTEXT, page_context, priority=LATE_LISTENER_PRIORITY)
    return extension_metadata()


class URLs(HTMLParser):
    def __init__(self):
        super().__init__(); self.paths=[]
    def handle_starttag(self, tag, attrs):
        for key, val in attrs:
            if key in URL_ATTRIBUTES and val:
                p=urlsplit(val)
                is_local = not p.scheme and not p.netloc
                names_resource = any(kind in p.path.split('/') for kind in RESOURCE_KINDS)
                if is_local and names_resource:
                    self.paths.append(unquote(p.path))


def run_fixture(repo):
    with tempfile.TemporaryDirectory(prefix='shared-direct-') as tmp:
        root=Path(tmp).resolve(); shared=root/SHARED_ASSETS_DIRNAME; shared.mkdir()
        report={}; snapshot=None
        for code in DIRECT_FIXTURE_LANGUAGES:
            is_producer = code == DEFAULT_LANGUAGE
            src=root/('src-'+code); src.mkdir(); (src/'nested').mkdir(); (src/'assets').mkdir()
            (src/'probe.svg').write_text(_PROBE_SVG)
            (src/'assets/probe.css').write_text('body { color: black; }')
            (src/'index.rst').write_text('Fixture\n=======\n\n.. toctree::\n\n   nested/page\n\n.. image:: probe.svg\n')
            (src/'nested/page.rst').write_text('Nested\n======\n\n.. image:: ../probe.svg\n')
            logo, favicon = BRAND_ASSETS
            (src/'assets'/logo).write_text(_PROBE_SVG)
            (src/'assets'/favicon).write_bytes(base64.b64decode(_FAVICON_PNG_BASE64))
            settings=dict(html_logo='assets/'+logo,html_favicon='assets/'+favicon,project='Direct fixture',version=FIXTURE_VERSION,language=code,html_theme='furo',extensions=['sphinx_copybutton'],html_copy_source=False,html_static_path=['assets'],html_css_files=['probe.css'])
            def build(out, guarded):
                config=dict(settings)
                if guarded: config['extensions']=config['extensions']+['resources.direct_urls']
                (src/'conf.py').write_text(fixture_conf_text(config, repo/'tools'))
                proc=subprocess.run(fixture_sphinx_argv(src, out, root/(out.name+'-doctrees')),capture_output=True,text=True)
                log=proc.stdout+proc.stderr
                is_guard_missing = guarded and not all(line in log for line in _GUARD_SUCCESS_LINES)
                if proc.returncode or is_guard_missing: raise RuntimeError(log)
            base=root/('native-'+code); build(base,False)
            out=root/code; out.mkdir(); common=set(); expected={}
            for kind in RESOURCE_KINDS:
                for name, checksum in inventory(base/kind).items():
                    rel=resource_key(kind, name); expected[rel]=checksum; source=base/rel; canonical=shared/rel; target=out/rel
                    shareable=kind==IMAGES_DIR or is_common(name) or name in BRAND_ASSETS
                    if shareable and is_producer:
                        canonical.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(source,canonical)
                    is_identical_shared = shareable and canonical.is_file() and digest(canonical)==checksum
                    if is_identical_shared:
                        common.add(rel)
                        if not is_producer:
                            target.parent.mkdir(parents=True,exist_ok=True); target.symlink_to(os.path.relpath(canonical,target.parent))
                    else:
                        target.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(source,target)
            (out/DIRECT_FIXTURE_FILENAME).touch(); (out/DIRECT_COMMON_FILENAME).write_text(json.dumps(sorted(common))); (out/DIRECT_EXPECTED_FILENAME).write_text(json.dumps(expected))
            def snap(): return {p.relative_to(shared).as_posix():(digest(p),p.stat().st_mtime_ns,p.stat().st_ino) for p in shared.rglob('*') if p.is_file()}
            if snapshot is None: snapshot=snap()
            if snap()!=snapshot: raise RuntimeError('Foreign preparation modified shared files')
            build(out,True)
            if snap()!=snapshot: raise RuntimeError('Shared files changed during Sphinx')
            counts={}
            for page in FIXTURE_PAGES:
                parser=URLs(); parser.feed((out/page).read_text()); native=URLs(); native.feed((base/page).read_text())
                expected_urls=[direct_url(x,page,common) if is_producer else x for x in native.paths]
                if sorted(parser.paths)!=sorted(expected_urls): raise RuntimeError(f'URL mismatch {code}/{page}: {parser.paths!r} != {expected_urls!r}')
                for brand in BRAND_ASSETS:
                    native_brand=posixpath.relpath(resource_key(STATIC_DIR, brand),posixpath.dirname(page) or '.')
                    expected_brand=direct_url(native_brand,page,common) if is_producer else native_brand
                    if expected_brand not in parser.paths: raise RuntimeError(f'Missing branding URL: {code}/{page}: {brand}')
                all_urls_resolve = all((out/Path(page).parent/x).is_file() for x in parser.paths)
                if not parser.paths or not all_urls_resolve: raise RuntimeError('Broken resource URL')
                counts[page]=len(parser.paths)
            validate_language(out/STATIC_DIR/DOCUMENTATION_OPTIONS_JS,code)
            if is_producer and any(p.is_symlink() for p in out.rglob('*')): raise RuntimeError('English has resource symlinks')
            report[code]={'common_resources':len(common),'urls_verified':counts,'image_copies':0,'static_copy_calls':0,'resource_symlinks':sum(p.is_symlink() for p in out.rglob('*'))}
        return {'producer':DEFAULT_LANGUAGE,'shared_unchanged':True,'results':report,'manual_rst_read':0,'manual_html_written':0,'synthetic_builds':_SYNTHETIC_BUILDS}


def main():
    repo=repository_of_tools()
    branch=current_branch(repo)
    if branch!=BRANCH: raise SystemExit(f'Expected {BRANCH}, found {branch}')
    print(json.dumps(run_fixture(repo),indent=JSON_INDENT))

if __name__=='__main__': main()
