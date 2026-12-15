"""HTML-only consumer of the marked Stage 5C resource tree (Stage 5D)."""
import os
from pathlib import Path, PurePosixPath
from shared_resource_only_preview import MARKER, owned_generated, override_inventory
from shared_unified_preview import load_manifest
from shared_resources_preview import signature
from shared_resource_urls import page_context


def scope(app):
    out = Path(app.builder.outdir)
    root = out.parent
    code = app.config.language or 'en'
    if (root.is_symlink() or out.is_symlink()
            or out.name != code or app.builder.name != 'html'
            or root.parent.resolve() != Path(app.srcdir).resolve().parent
            or not (root/MARKER).is_file() or (root/MARKER).is_symlink()
            or getattr(app.config, 'shared_assets_enabled', True)):
        raise RuntimeError('Stage 5D refused unmarked, linked or legacy-enabled output')
    return out


TARGETED_RESOURCES = "BF_TARGETED_RENDER_RESOURCES"


def _validate_resource(actual, target, canonical, canonical_signature, direct, local):
    if canonical_signature is not None and (
        not canonical.is_file() or canonical.resolve() != canonical
        or signature(canonical) != canonical_signature
    ):
        raise RuntimeError(f'Unprepared shared resource: {canonical}')
    if direct:
        if local.exists() or local.is_symlink():
            raise RuntimeError(f'Unexpected English common alias: {local}')
    elif actual.resolve() != target.resolve():
        raise RuntimeError(f'Incorrect resource link: {actual}')
    if not actual.is_file():
        raise RuntimeError(f'Missing prepared resource: {actual}')


def prepared(app, *, deferred_images=None, published_overrides=None):
    out = scope(app); root = out.parent; code = out.name
    shared = root/'shared'
    if shared.is_symlink():
        raise RuntimeError('Linked shared root')
    expected = {}; direct = set()
    for kind in ('_images', '_static'):
        common = load_manifest(root/('.'+kind[1:]+'.json'))
        if not isinstance(common, dict) or not common:
            raise RuntimeError(f'Missing resource manifest: {kind}')
        if published_overrides is None:
            overrides = override_inventory(root.parent,code,kind)
        else:
            overrides = published_overrides[kind]
        for name in common.keys() | overrides.keys():
            rel = PurePosixPath(name)
            if rel.is_absolute() or '..' in rel.parts or not rel.parts:
                raise RuntimeError(f'Unsafe resource name: {name}')
            key = kind + '/' + name
            canonical = shared / key
            target = overrides.get(name, canonical)
            local = out / key
            is_direct = code == 'en' and name not in overrides
            actual = canonical if is_direct else local
            if is_direct:
                direct.add(key)
            check = (actual, target, canonical,
                     common[name][1] if name in common else None, is_direct, local)
            if deferred_images is not None and kind == '_images':
                deferred_images[key] = check
            else:
                _validate_resource(*check)
            expected[key] = actual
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
    result = {}
    for path in paths:
        link = path.lstat()
        result[str(path)] = (link.st_ino, link.st_mtime_ns, signature(path))
    return result


def resource_layout(out):
    return {path.relative_to(out).as_posix()
            for kind in ('_images', '_static')
            for path in (out / kind).rglob('*')}


def _published_overrides(out):
    try:
        record = load_manifest(out / '.prepared-overrides.json')
        source = out.parent.parent / 'locale' / out.name
        overrides = {}
        for kind in ('_images', '_static'):
            roots = (source / kind, source / 'images') if kind == '_images' else (source / kind,)
            overrides[kind] = {name: Path(path) for name, path in record[kind].items()}
            for name, path in overrides[kind].items():
                relative = PurePosixPath(name)
                if (relative.is_absolute() or '..' in relative.parts or not relative.parts
                        or not any(path == root / name for root in roots)):
                    return None
        return overrides
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _defer_watched_image_dependencies(env, srcdir):
    """The resource watcher owns freshness for Manual image dependencies."""
    cls = type(env)
    original = cls.get_outdated_files
    image_root = srcdir / 'images'

    def get_outdated_files(current, config_changed):
        cls.get_outdated_files = original
        if current is not env or config_changed:
            return original(current, config_changed)
        dependencies = current.dependencies
        current.dependencies = {
            doc: {path for path in paths
                  if not Path(os.path.normpath(srcdir / path)).is_relative_to(image_root)}
            for doc, paths in dependencies.items()
        }
        try:
            return original(current, config_changed)
        finally:
            current.dependencies = dependencies

    cls.get_outdated_files = get_outdated_files


def install(app):
    out = scope(app)
    overrides = _published_overrides(out) if os.environ.get(TARGETED_RESOURCES) == '1' else None
    deferred = {} if overrides is not None else None
    expected = prepared(app, deferred_images=deferred, published_overrides=overrides)
    builder = app.builder
    checked = {path for key, path in expected.items() if deferred is None or key not in deferred}
    before = fingerprint(checked)
    app._stage5d_resources = (expected, before)
    app._stage5d_deferred_images = deferred
    app._stage5d_page_images = {}
    if deferred is None:
        app._stage5d_resource_layout = resource_layout(out)
    else:
        # The Manual reserves manual/images for assets. Sphinx can check the
        # source documents without enumerating the image directory.
        asset_paths = builder.get_asset_paths
        builder.get_asset_paths = lambda: [*asset_paths(), 'images']
        from common.build_commands import ENV_SOURCE_EVENTS
        if hasattr(app, 'env') and ENV_SOURCE_EVENTS not in os.environ:
            _defer_watched_image_dependencies(app.env, Path(app.srcdir))
    def images():
        for name in builder.images.values():
            if '_images/'+name not in expected:
                raise RuntimeError(f'Unprepared Sphinx image mapping: {name}')
        print('STAGE5D: zero native image copies', flush=True)
    def static():
        if fingerprint(Path(name) for name in before) != before:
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
        result = original(pagename,addctx,templatename,**kwargs)
        page_images = app._stage5d_page_images
        if page_images and fingerprint(Path(name) for name in page_images) != page_images:
            raise RuntimeError('A rendered image changed during document build')
        page_images.clear()
        return result
    builder.handle_page = handle_page
    if app.config.html_theme == 'furo':
        from furo import _overwrite_pygments_css
        listeners = [item.id for item in app.events.listeners['build-finished']
                     if item.handler is _overwrite_pygments_css]
        if len(listeners) != 1:
            raise RuntimeError('Unexpected Furo stylesheet handler registration')
        app.disconnect(listeners[0])


def check_rendered_image(app, key):
    deferred = app._stage5d_deferred_images
    if deferred is None or key not in deferred:
        return
    check = deferred[key]
    path = check[0]
    before = app._stage5d_page_images
    if str(path) not in before:
        _validate_resource(*check)
        before.update(fingerprint((path,)))


def finish(app, exception):
    if exception is not None:
        return
    _, before = app._stage5d_resources
    # New editor-side overrides belong to the next resource event. The
    # publication lock protects the links that this render actually consumed.
    if (fingerprint(Path(name) for name in before) != before
            or (app._stage5d_deferred_images is None
                and resource_layout(scope(app)) != app._stage5d_resource_layout)):
        raise RuntimeError('A document build modified prepared resources')
    print('STAGE5D: prepared resource metadata unchanged', flush=True)


def setup(app):
    app.connect('builder-inited', install, priority=9999)
    app.connect('html-page-context', page_context, priority=9999)
    app.connect('build-finished', finish, priority=9999)
    return {'version':'0.1','parallel_read_safe':True,'parallel_write_safe':True}
