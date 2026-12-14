"""Stage 4C: isolated, native Sphinx static-copy suppression experiment.

No production paths are accepted. The baseline is built by native Sphinx using
exactly the same synthetic config as the guarded run. Only ordinary, explicitly
allowed assets are shared; all generated/unknown outputs stay language-local.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

from shared_generated_preview import language_codes, validate_language
from shared_resources_preview import BRANCH
from shared_sphinx_guard_preview import digest

COMMON_FILES = frozenset({'doctools.js', 'file.png', 'minus.png', 'plus.png',
    'searchtools.js', 'sphinx_highlight.js', 'debug.css', 'skeleton.css',
    'check-solid.svg', 'clipboard.min.js', 'copy-button.svg', 'copybutton.css',
    'copybutton_funcs.js', 'probe.css'})
COMMON_DIRS = frozenset({'scripts', 'styles'})


def inventory(root):
    return {p.relative_to(root).as_posix(): digest(p)
            for p in root.rglob('*') if p.is_file()}


def verify_static(out):
    out = Path(out)
    if not (out / '.static-guard-fixture').is_file() or (out / '.static-guard-fixture').is_symlink():
        raise RuntimeError('Not an isolated static guard fixture')
    expected = json.loads((out / '.static-expected.json').read_text())
    for name, checksum in expected.items():
        rel = Path(name)
        if rel.is_absolute() or '..' in rel.parts:
            raise RuntimeError(f'Invalid static mapping: {name}')
        target = out / '_static' / rel
        # No content reads of shared assets during guarded Sphinx copy phase.
        if not target.is_file():
            raise RuntimeError(f'Missing prepared static resource: {name}')
        if not is_common(name) and (target.is_symlink() or any(p.is_symlink() for p in target.parents if p != out and out in p.parents)):
            raise RuntimeError(f'Generated static resource must be local: {name}')
    return len(expected)


def install_guard(app):
    builder = app.builder
    if builder.name != 'html':
        raise RuntimeError('Static guard only supports html')
    verify_static(builder.outdir)
    if not callable(getattr(builder, 'copy_static_files', None)):
        raise RuntimeError('Unsupported Sphinx static-copy API')
    def skip():
        count = verify_static(builder.outdir)
        print(f'STATIC GUARD: {count} prepared files; zero native static-copy calls', flush=True)
    builder.copy_static_files = skip


def setup(app):
    app.connect('builder-inited', install_guard)
    return {'version': '0.1', 'parallel_read_safe': True, 'parallel_write_safe': True}


def is_common(name):
    p = Path(name)
    return name in COMMON_FILES or (len(p.parts) > 1 and p.parts[0] in COMMON_DIRS)


def prepare_static(baseline, out, shared, code):
    """English seeds common files. Foreign languages only link identical files."""
    expected = inventory(baseline)
    dest = out / '_static'
    dest.mkdir(parents=True)
    counts = {'shared_copies': 0, 'links': 0, 'local_copies': 0}
    for name, checksum in sorted(expected.items()):
        src = baseline / name
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        common = shared / name
        if is_common(name) and code == 'en':
            common.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, common)
            counts['shared_copies'] += 1
        if is_common(name) and common.is_file() and digest(common) == checksum:
            target.symlink_to(os.path.relpath(common, target.parent))
            counts['links'] += 1
        else:
            shutil.copy2(src, target)
            counts['local_copies'] += 1
    (out / '.static-guard-fixture').touch()
    (out / '.static-expected.json').write_text(json.dumps(expected))
    return counts


class ResourceURLs(HTMLParser):
    def __init__(self):
        super().__init__(); self.urls = []
    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in ('src', 'href') and value:
                path = unquote(urlsplit(value).path)
                if path.startswith('_static/'):
                    self.urls.append(path)


def run_fixture(repo, languages=('en', 'vi')):
    with tempfile.TemporaryDirectory(prefix='shared-static-guard-') as tmp:
        root = Path(tmp).resolve(); shared = root / 'shared'; shared.mkdir()
        report = {}
        shared_before = None
        for code in language_codes(languages):
            src = root / ('src-' + code); src.mkdir()
            (src / 'index.rst').write_text('Fixture\n=======\n\nStatic resource probe.\n')
            (src / 'assets').mkdir(); (src / 'assets/probe.css').write_text('body { color: black; }\n')
            settings = dict(project='Static guard fixture', version='5.4', language=code,
                html_theme='furo', extensions=['sphinx_copybutton'], html_copy_source=False,
                html_static_path=['assets'], html_css_files=['probe.css'])
            conf = src / 'conf.py'
            def build(out, guarded):
                config = dict(settings)
                if guarded:
                    config['extensions'] = config['extensions'] + ['shared_sphinx_static_guard_preview']
                conf.write_text('import sys\nsys.path.insert(0, '+repr(str(repo/'tools'))+')\n' + '\n'.join(f'{k} = {v!r}' for k,v in config.items()))
                proc = subprocess.run([sys.executable,'-m','sphinx','-b','html','-j','1','-d',str(root/(out.name+'-doctrees')),str(src),str(out)],capture_output=True,text=True)
                log = proc.stdout + proc.stderr
                if proc.returncode or (guarded and 'zero native static-copy calls' not in log):
                    raise RuntimeError(log)
            baseline = root / ('native-' + code); build(baseline, False)
            out = root / ('guarded-' + code); out.mkdir()
            counts = prepare_static(baseline/'_static',out,shared,code)
            def snapshot():
                return {p.relative_to(shared).as_posix():(digest(p),p.stat().st_mtime_ns,p.stat().st_ino) for p in shared.rglob('*') if p.is_file()}
            if shared_before is None:
                shared_before = snapshot()
            elif snapshot() != shared_before:
                raise RuntimeError('Foreign preparation modified common files')
            build(out, True)
            if snapshot() != shared_before:
                raise RuntimeError('Sphinx modified shared static files')
            if inventory(baseline/'_static') != inventory(out/'_static'):
                raise RuntimeError(f'Native and guarded static output differ for {code}')
            validate_language(out/'_static/documentation_options.js',code)
            parser = ResourceURLs(); parser.feed((out/'index.html').read_text())
            native = ResourceURLs(); native.feed((baseline/'index.html').read_text())
            if sorted(parser.urls) != sorted(native.urls) or not parser.urls or any(not (out/p).is_file() for p in parser.urls):
                raise RuntimeError(f'Static URL mismatch for {code}')
            report[code] = {**counts,'static_copy_calls':0,'static_inventory_equal':True,'urls_verified':len(parser.urls)}
        return {'producer':'en','results':report,'shared_unchanged':True,'manual_rst_read':0,'manual_html_written':0,'synthetic_builds':2*len(report)}


def main():
    repo = Path(__file__).resolve().parents[1]
    branch = subprocess.check_output(['git','-C',str(repo),'branch','--show-current'],text=True).strip()
    if branch != BRANCH:
        raise SystemExit(f'Expected {BRANCH}, found {branch}')
    print(json.dumps(run_fixture(repo),indent=2))

if __name__ == '__main__':
    main()
