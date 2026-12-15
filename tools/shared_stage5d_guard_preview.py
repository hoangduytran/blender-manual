"""HTML-only consumer of the marked Stage 5C resource tree (Stage 5D)."""
from pathlib import Path, PurePosixPath
from shared_resource_only_preview import ROOT, MARKER, owned_generated, override_inventory
from shared_unified_preview import load_manifest
from shared_resources_preview import signature, inventory
from shared_direct_urls_preview import page_context


def scope(app):
    out = Path(app.builder.outdir)
    root = out.parent
    code = app.config.language or 'en'
    if (root.name != ROOT or root.is_symlink() or out.is_symlink()
            or out.name != code or app.builder.name != 'html'
            or root.parent.resolve() != Path(app.srcdir).resolve().parent
            or not (root/MARKER).is_file() or (root/MARKER).is_symlink()
            or getattr(app.config, 'shared_assets_enabled', True)):
        raise RuntimeError('Stage 5D refused unmarked, linked or legacy-enabled output')
    return out


def prepared(app):
    out = scope(app); root = out.parent; code = out.name
    shared = root/'shared'
    if shared.is_symlink():
        raise RuntimeError('Linked shared root')
    expected = {}; direct = set()
    for kind in ('_images', '_static'):
        common = load_manifest(root/('.'+kind[1:]+'.json'))
        if not isinstance(common, dict) or not common:
            raise RuntimeError(f'Missing resource manifest: {kind}')
        overrides = override_inventory(root.parent,code,kind)
        for name in common.keys() | overrides.keys():
            rel = PurePosixPath(name)
            if rel.is_absolute() or '..' in rel.parts or not rel.parts:
                raise RuntimeError(f'Unsafe resource name: {name}')
            canonical = shared/kind/name
            if name in common:
                if (not canonical.is_file() or canonical.resolve() != canonical
                        or signature(canonical) != common[name][1]):
                    raise RuntimeError(f'Unprepared shared resource: {canonical}')
            target = overrides.get(name, canonical)
            local = out/kind/name
            if code == 'en' and name not in overrides:
                direct.add(kind+'/'+name)
                if local.exists() or local.is_symlink():
                    raise RuntimeError(f'Unexpected English common alias: {local}')
                actual = canonical
            else:
                actual = local
                if actual.resolve() != target.resolve():
                    raise RuntimeError(f'Incorrect resource link: {actual}')
            if not actual.is_file():
                raise RuntimeError(f'Missing prepared resource: {actual}')
            expected[kind+'/'+name] = actual
    if set(load_manifest(out/'.direct-common.json')) != direct:
        raise RuntimeError('Direct resource inventory mismatch')
    generated = owned_generated(out)
    record = load_manifest(out/'.actual-static.json')
    if not {'documentation_options.js','pygments.css'} <= generated or set(record.get('files',{})) != generated:
        raise RuntimeError('Missing language-owned generated resources')
    for name in generated:
        p=out/'_static'/name
        if not p.is_file() or p.resolve()!=p or signature(p)!=record['files'][name]:
            raise RuntimeError(f'Invalid generated resource: {p}')
        expected['_static/'+name]=p
    return expected


def fingerprint(paths):
    # Metadata only. Includes link identity and resolved target identity.
    return {str(p):(p.lstat().st_ino,p.lstat().st_mtime_ns,signature(p)) for p in paths}


def resource_layout(out):
    return {path.relative_to(out).as_posix()
            for kind in ('_images', '_static')
            for path in (out / kind).rglob('*')}


def install(app):
    expected = prepared(app)
    builder = app.builder
    before = fingerprint(expected.values())
    app._stage5d_resources = (expected, before)
    app._stage5d_resource_layout = resource_layout(scope(app))
    def images():
        for name in builder.images.values():
            if '_images/'+name not in expected:
                raise RuntimeError(f'Unprepared Sphinx image mapping: {name}')
        print('STAGE5D: zero native image copies', flush=True)
    def static():
        if fingerprint(expected.values()) != before:
            raise RuntimeError('Resource inventory changed during document build')
        print('STAGE5D: zero native static copies', flush=True)
    builder.copy_image_files = images
    builder.copy_static_files = static
    original = builder.handle_page
    def handle_page(pagename, addctx, templatename='page.html', **kwargs):
        if pagename == 'opensearch' and templatename == 'opensearch.xml':
            wanted=scope(app)/'_static/opensearch.xml'
            if Path(kwargs.get('outfilename', '')) != wanted or '_static/opensearch.xml' not in expected:
                raise RuntimeError('Unexpected OpenSearch output')
            print('STAGE5D: reuse generated OpenSearch XML', flush=True)
            return None
        return original(pagename,addctx,templatename,**kwargs)
    builder.handle_page = handle_page
    if app.config.html_theme == 'furo':
        from furo import _overwrite_pygments_css
        listeners = [item.id for item in app.events.listeners['build-finished']
                     if item.handler is _overwrite_pygments_css]
        if len(listeners) != 1:
            raise RuntimeError('Unexpected Furo stylesheet handler registration')
        app.disconnect(listeners[0])


def finish(app, exception):
    if exception is not None:
        return
    expected, before = app._stage5d_resources
    # New editor-side overrides belong to the next resource event. The
    # publication lock protects the links that this render actually consumed.
    if (fingerprint(expected.values()) != before
            or resource_layout(scope(app)) != app._stage5d_resource_layout):
        raise RuntimeError('A document build modified prepared resources')
    print('STAGE5D: prepared resource metadata unchanged', flush=True)


def setup(app):
    app.connect('builder-inited', install, priority=9999)
    app.connect('html-page-context', page_context, priority=9999)
    app.connect('build-finished', finish, priority=9999)
    return {'version':'0.1','parallel_read_safe':True,'parallel_write_safe':True}
