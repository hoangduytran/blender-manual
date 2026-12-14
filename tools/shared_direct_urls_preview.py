"""Isolated Stage 4D: direct English resource URLs, no English common links."""
from __future__ import annotations
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from urllib.parse import urlsplit, unquote, urlunsplit

from shared_sphinx_static_guard_preview import inventory, is_common
from shared_sphinx_guard_preview import digest
from shared_generated_preview import validate_language
from shared_resources_preview import BRANCH

ATTR = re.compile(r'''(\b(?:src|href)\s*=\s*)(["'])(.*?)\2''', re.I)


def direct_url(value, page, common):
    """Rewrite only known local resources, preserving query and fragment."""
    parts = urlsplit(value)
    if parts.scheme or parts.netloc or parts.path.startswith('/'):
        return value
    parent = posixpath.dirname(page)
    normalized = posixpath.normpath(posixpath.join(parent, unquote(parts.path)))
    if normalized not in common:
        return value
    # Retain percent escaping from the original URL, if present.
    escaped = posixpath.normpath(posixpath.join(parent, parts.path))
    path = posixpath.relpath('../shared/' + escaped, parent or '.')
    return urlunsplit(('', '', path, parts.query, parts.fragment))


def page_context(app, pagename, templatename, context, doctree):
    out = Path(app.builder.outdir)
    common = set(json.loads((out / '.direct-common.json').read_text()))
    if out.name != 'en':
        return
    page = pagename + '.html'
    original = context['pathto']
    def pathto(*args, **kwargs):
        return direct_url(original(*args, **kwargs), page, common)
    context['pathto'] = pathto
    # Sphinx setup_resource_paths runs before our late page-context hook.
    # Furo consumes these already-relative values directly, not pathto().
    for key in ('logo_url', 'favicon_url'):
        if isinstance(context.get(key), str):
            context[key] = direct_url(context[key], page, common)
    def rewrite_markup(value):
        if not isinstance(value, str):
            return value
        rewritten = ATTR.sub(
            lambda m: m[1]+m[2]+direct_url(m[3],page,common)+m[2], value)
        # Preserve Markup (safe HTML) returned by template helpers.
        return type(value)(rewritten)
    # Sphinx's CSS/JS helpers can close over the original pathto rather
    # than look up the replacement in the page context.
    def wrap_tag(original_tag):
        def tag(*args, **kwargs):
            return rewrite_markup(original_tag(*args, **kwargs))
        return tag
    for key in ('css_tag', 'js_tag'):
        if callable(context.get(key)):
            context[key] = wrap_tag(context[key])
    if isinstance(context.get('body'), str):
        context['body'] = rewrite_markup(context['body'])


def install(app):
    b = app.builder; out = Path(b.outdir)
    if b.name != 'html' or not (out / '.direct-fixture').is_file():
        raise RuntimeError('Not an isolated HTML fixture')
    common = set(json.loads((out / '.direct-common.json').read_text()))
    expected = json.loads((out / '.direct-expected.json').read_text())
    def verify(name):
        target = (out.parent/'shared'/name if out.name == 'en' and name in common else out/name)
        if not target.is_file():
            raise RuntimeError(f'Missing prepared resource: {target}')
    def images():
        for name in b.images.values():
            if Path(name).is_absolute() or '..' in Path(name).parts:
                raise RuntimeError('Unsafe image mapping')
            verify('_images/'+name)
        print('DIRECT GUARD: zero image copies', flush=True)
    def static():
        for name in expected:
            verify(name)
        print('DIRECT GUARD: zero static copies', flush=True)
    b.copy_image_files = images
    b.copy_static_files = static


def setup(app):
    app.connect('builder-inited', install)
    app.connect('html-page-context', page_context, priority=9999)
    return {'version':'0.1','parallel_read_safe':True,'parallel_write_safe':True}


class URLs(HTMLParser):
    def __init__(self):
        super().__init__(); self.paths=[]
    def handle_starttag(self, tag, attrs):
        for key, val in attrs:
            if key in ('src','href') and val:
                p=urlsplit(val)
                if not p.scheme and not p.netloc and any(x in p.path.split('/') for x in ('_static','_images')):
                    self.paths.append(unquote(p.path))


def run_fixture(repo):
    with tempfile.TemporaryDirectory(prefix='shared-direct-') as tmp:
        root=Path(tmp).resolve(); shared=root/'shared'; shared.mkdir()
        report={}; snapshot=None
        for code in ('en','vi'):
            src=root/('src-'+code); src.mkdir(); (src/'nested').mkdir(); (src/'assets').mkdir()
            (src/'probe.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>')
            (src/'assets/probe.css').write_text('body { color: black; }')
            (src/'index.rst').write_text('Fixture\n=======\n\n.. toctree::\n\n   nested/page\n\n.. image:: probe.svg\n')
            (src/'nested/page.rst').write_text('Nested\n======\n\n.. image:: ../probe.svg\n')
            (src/'assets/blender-logo.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>')
            # A valid small PNG, independent of Pillow.
            import base64
            (src/'assets/favicon.png').write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aZ1sAAAAASUVORK5CYII='))
            settings=dict(html_logo='assets/blender-logo.svg',html_favicon='assets/favicon.png',project='Direct fixture',version='5.4',language=code,html_theme='furo',extensions=['sphinx_copybutton'],html_copy_source=False,html_static_path=['assets'],html_css_files=['probe.css'])
            def build(out, guarded):
                config=dict(settings)
                if guarded: config['extensions']=config['extensions']+['shared_direct_urls_preview']
                (src/'conf.py').write_text('import sys\nsys.path.insert(0, '+repr(str(repo/'tools'))+')\n'+'\n'.join(f'{k} = {v!r}' for k,v in config.items()))
                proc=subprocess.run([sys.executable,'-m','sphinx','-b','html','-j','1','-d',str(root/(out.name+'-doctrees')),str(src),str(out)],capture_output=True,text=True)
                log=proc.stdout+proc.stderr
                if proc.returncode or (guarded and not all(x in log for x in ('zero image copies','zero static copies'))): raise RuntimeError(log)
            base=root/('native-'+code); build(base,False)
            out=root/code; out.mkdir(); common=set(); expected={}
            for kind in ('_images','_static'):
                for name, checksum in inventory(base/kind).items():
                    rel=kind+'/'+name; expected[rel]=checksum; source=base/rel; canonical=shared/rel; target=out/rel
                    shareable=kind=='_images' or is_common(name) or name in {'blender-logo.svg','favicon.png'}
                    if shareable and code=='en':
                        canonical.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(source,canonical)
                    if shareable and canonical.is_file() and digest(canonical)==checksum:
                        common.add(rel)
                        if code!='en':
                            target.parent.mkdir(parents=True,exist_ok=True); target.symlink_to(os.path.relpath(canonical,target.parent))
                    else:
                        target.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(source,target)
            (out/'.direct-fixture').touch(); (out/'.direct-common.json').write_text(json.dumps(sorted(common))); (out/'.direct-expected.json').write_text(json.dumps(expected))
            def snap(): return {p.relative_to(shared).as_posix():(digest(p),p.stat().st_mtime_ns,p.stat().st_ino) for p in shared.rglob('*') if p.is_file()}
            if snapshot is None: snapshot=snap()
            if snap()!=snapshot: raise RuntimeError('Foreign preparation modified shared files')
            build(out,True)
            if snap()!=snapshot: raise RuntimeError('Shared files changed during Sphinx')
            counts={}
            for page in ('index.html','nested/page.html'):
                parser=URLs(); parser.feed((out/page).read_text()); native=URLs(); native.feed((base/page).read_text())
                expected_urls=[direct_url(x,page,common) if code=='en' else x for x in native.paths]
                if sorted(parser.paths)!=sorted(expected_urls): raise RuntimeError(f'URL mismatch {code}/{page}: {parser.paths!r} != {expected_urls!r}')
                for brand in ('blender-logo.svg','favicon.png'):
                    expected_brand=direct_url(posixpath.relpath('_static/'+brand,posixpath.dirname(page) or '.'),page,common) if code=='en' else posixpath.relpath('_static/'+brand,posixpath.dirname(page) or '.')
                    if expected_brand not in parser.paths: raise RuntimeError(f'Missing branding URL: {code}/{page}: {brand}')
                if not parser.paths or not all((out/Path(page).parent/x).is_file() for x in parser.paths): raise RuntimeError('Broken resource URL')
                counts[page]=len(parser.paths)
            validate_language(out/'_static/documentation_options.js',code)
            if code=='en' and any(p.is_symlink() for p in out.rglob('*')): raise RuntimeError('English has resource symlinks')
            report[code]={'common_resources':len(common),'urls_verified':counts,'image_copies':0,'static_copy_calls':0,'resource_symlinks':sum(p.is_symlink() for p in out.rglob('*'))}
        return {'producer':'en','shared_unchanged':True,'results':report,'manual_rst_read':0,'manual_html_written':0,'synthetic_builds':4}


def main():
    repo=Path(__file__).resolve().parents[1]
    branch=subprocess.check_output(['git','-C',str(repo),'branch','--show-current'],text=True).strip()
    if branch!=BRANCH: raise SystemExit(f'Expected {BRANCH}, found {branch}')
    print(json.dumps(run_fixture(repo),indent=2))

if __name__=='__main__': main()
