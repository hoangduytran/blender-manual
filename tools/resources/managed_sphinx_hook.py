"""HTML-only consumer of the marked Stage 5C resource tree (Stage 5D)."""
import os
from enum import StrEnum
from pathlib import Path, PurePosixPath
from stat import S_ISLNK, S_ISREG
from resources.prepared_tree import (
    ACTUAL_MANIFEST, MARKER, REFRESHABLE_STATIC_SUFFIXES, ActualManifestKey, managed_root, owned_generated,
    override_inventory,
)
from resources.generated_assets import is_marked_dir
from resources.legacy_preparation import load_manifest
from resources.images import signature
from resources.resource_names import (
    DIRECT_COMMON_FILENAME, DOCUMENTATION_OPTIONS_JS, IMAGES_DIR, LATE_LISTENER_PRIORITY, MANUAL_IMAGES_DIR,
    OPENSEARCH_PAGENAME, OPENSEARCH_XML, PREPARED_OVERRIDES_FILENAME, PYGMENTS_CSS, RESOURCE_KINDS, STATIC_DIR,
    extension_metadata, resource_key, shared_manifest_filename,
)
from resources.urls import page_context
from common.build_config import project_layout, project_root_for
from common.constants import DEFAULT_LANGUAGE, ENV_FLAG_ON, HTML_BUILDER_NAME, SHARED_ASSETS_DIRNAME, SphinxEvent

FURO_THEME = 'furo'
# Furo registers these in the builder-inited event of the render child.
FURO_ASSETS = ('_static/styles/furo-extensions.css', '_static/scripts/furo.js')
PAGE_TEMPLATE = 'page.html'
OUTFILENAME = 'outfilename'
_STATIC_PREFIX = STATIC_DIR + '/'
# Generated assets every managed language output must own.
REQUIRED_OWNED_GENERATED = frozenset({DOCUMENTATION_OPTIONS_JS, PYGMENTS_CSS})


class ManagedRenderAttr(StrEnum):
    """Application attributes read with ``getattr``/``hasattr`` (pass ``.value``)."""

    WARM_RESOURCES = '_stage5d_warm_resources'
    WARM_CHECKSUMS = '_stage5d_warm_checksums'
    NATIVE_CHECKSUM = '_stage5d_native_checksum'


def _project_of(app):
    """The checkout that owns the sources (its layout locates locale overrides)."""
    srcdir = Path(app.srcdir).resolve()
    return project_root_for(srcdir, srcdir.parent)


def _managed_root_of_project(app, root):
    """*root* is a managed build root of the project that owns the sources
    (directly under the checkout, or the test layout's nested root)."""
    repo = _project_of(app)
    try:
        return managed_root(repo, root.resolve().relative_to(repo)) == root.resolve()
    except ValueError:
        return False


def scope(app):
    out = Path(app.builder.outdir)
    root = out.parent
    code = app.config.language or DEFAULT_LANGUAGE
    is_real_output = not root.is_symlink() and not out.is_symlink()
    is_html_output_of_language = out.name == code and app.builder.name == HTML_BUILDER_NAME
    is_marked_managed_root = _managed_root_of_project(app, root) and is_marked_dir(root, MARKER)
    is_legacy_sharing_enabled = getattr(app.config, 'shared_assets_enabled', True)
    if not (is_real_output and is_html_output_of_language and is_marked_managed_root) or is_legacy_sharing_enabled:
        raise RuntimeError('Stage 5D refused unmarked, linked or legacy-enabled output')
    return out


TARGETED_RESOURCES = "BF_TARGETED_RENDER_RESOURCES"
TRACKED_ASSET_CHECKSUMS = "BF_TRACKED_ASSET_CHECKSUMS"
_WARM_FINGERPRINT = 2      # index of the fingerprint in a warm (expected, deferred, fingerprint) state
# fingerprint() values: (link inode, link mtime_ns, target signature). JSON round trips
# turn them into lists, hence indexes rather than named fields.
_FINGERPRINT_TARGET_SIGNATURE = 2
# Warm stylesheet checksums: name -> (signature, checksum).
_WARM_SIGNATURE, _WARM_CHECKSUM = 0, 1


def _validate_resource(actual, target, canonical, canonical_signature, direct, local):
    if canonical_signature is not None:
        try:
            meta = canonical.stat()
        except FileNotFoundError:
            meta = None
        is_prepared_canonical = (meta is not None and S_ISREG(meta.st_mode) and canonical.resolve() == canonical
                                 and _stat_signature(meta) == canonical_signature)
        if not is_prepared_canonical:
            raise RuntimeError(f'Unprepared shared resource: {canonical}')
    if direct:
        if local.exists() or local.is_symlink():
            raise RuntimeError(f'Unexpected English common alias: {local}')
        if canonical_signature is None and not actual.is_file():
            raise RuntimeError(f'Missing prepared resource: {actual}')
        return
    resolved_target = canonical if target == canonical and canonical_signature is not None else target.resolve()
    if actual.resolve() != resolved_target:
        raise RuntimeError(f'Incorrect resource link: {actual}')
    if (target != canonical or canonical_signature is None) and not actual.is_file():
        raise RuntimeError(f'Missing prepared resource: {actual}')


def prepared(app, *, deferred_images=None, published_overrides=None):
    out = scope(app); root = out.parent; code = out.name
    shared = root/SHARED_ASSETS_DIRNAME
    if shared.is_symlink():
        raise RuntimeError('Linked shared root')
    expected = {}; direct = set()
    for kind in RESOURCE_KINDS:
        common = load_manifest(root/shared_manifest_filename(kind))
        if not isinstance(common, dict) or not common:
            raise RuntimeError(f'Missing resource manifest: {kind}')
        if published_overrides is None:
            # The project, not root.parent: the test layout nests the root
            # (build/tests) and keeps its overrides under tests/locale.
            overrides = override_inventory(_project_of(app),code,kind)
        else:
            overrides = published_overrides[kind]
        for name in common.keys() | overrides.keys():
            if not _is_safe_name(PurePosixPath(name)):
                raise RuntimeError(f'Unsafe resource name: {name}')
            key = resource_key(kind, name)
            canonical = shared / key
            target = overrides.get(name, canonical)
            local = out / key
            is_direct = code == DEFAULT_LANGUAGE and name not in overrides
            actual = canonical if is_direct else local
            if is_direct:
                direct.add(key)
            check = (actual, target, canonical,
                     common[name][1] if name in common else None, is_direct, local)
            if deferred_images is not None and kind == IMAGES_DIR:
                deferred_images[key] = check
            else:
                _validate_resource(*check)
            expected[key] = actual
    if set(load_manifest(out/DIRECT_COMMON_FILENAME)) != direct:
        raise RuntimeError('Direct resource inventory mismatch')
    generated = owned_generated(out)
    record = load_manifest(out/ACTUAL_MANIFEST)
    recorded_files = record.get(ActualManifestKey.FILES, {})
    has_owned_generated = REQUIRED_OWNED_GENERATED <= generated and set(recorded_files) == generated
    if not has_owned_generated:
        raise RuntimeError('Missing language-owned generated resources')
    for name in generated:
        p=out/STATIC_DIR/name
        is_recorded_file = p.is_file() and p.resolve() == p and signature(p) == recorded_files[name]
        if not is_recorded_file:
            raise RuntimeError(f'Invalid generated resource: {p}')
        expected[resource_key(STATIC_DIR, name)]=p
    return expected


def _is_safe_name(relative):
    """A non-empty relative resource name that cannot climb out of its directory."""
    return bool(relative.parts) and not relative.is_absolute() and '..' not in relative.parts


def _stat_signature(info):
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def fingerprint(paths):
    # Metadata only. Includes link identity and resolved target identity.
    result = {}
    for path in paths:
        link = path.lstat()
        target = path.stat() if S_ISLNK(link.st_mode) else link
        result[str(path)] = (link.st_ino, link.st_mtime_ns, _stat_signature(target))
    return result


def resource_layout(out):
    return {path.relative_to(out).as_posix()
            for kind in RESOURCE_KINDS
            for path in (out / kind).rglob('*')}


def _published_overrides(out):
    try:
        record = load_manifest(out / PREPARED_OVERRIDES_FILENAME)
        source = project_layout(project_root_for(out, out.parent.parent)).locale_root / out.name
        overrides = {}
        for kind in RESOURCE_KINDS:
            roots = (source / kind, source / MANUAL_IMAGES_DIR) if kind == IMAGES_DIR else (source / kind,)
            overrides[kind] = {name: Path(path) for name, path in record[kind].items()}
            for name, path in overrides[kind].items():
                is_under_override_root = any(path == root / name for root in roots)
                if not _is_safe_name(PurePosixPath(name)) or not is_under_override_root:
                    return None
        return overrides
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _defer_watched_image_dependencies(env, srcdir):
    """The resource watcher owns freshness for Manual image dependencies."""
    cls = type(env)
    original = cls.get_outdated_files
    image_root = srcdir / MANUAL_IMAGES_DIR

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


def _resource_state(app, overrides):
    deferred = {} if overrides is not None else None
    expected = prepared(app, deferred_images=deferred, published_overrides=overrides)
    checked = {path for key, path in expected.items() if deferred is None or key not in deferred}
    return expected, deferred, fingerprint(checked)


def _stylesheet_checksums(out, names):
    from sphinx.builders.html._assets import _file_checksum, _file_checksum_inner

    values = {}
    _file_checksum_inner.cache_clear()
    try:
        for name in names:
            path = out / name
            try:
                before = signature(path)
                checksum = _file_checksum(out, name)
                if signature(path) == before:
                    values[name] = (before, checksum)
            except FileNotFoundError:
                continue
    finally:
        # Native Sphinx keys this cache only by pathname.
        _file_checksum_inner.cache_clear()
    return values


def published_stylesheet_checksums(out):
    """Prepare process-independent checksum proofs from owned static assets."""
    common = load_manifest(out.parent / shared_manifest_filename(STATIC_DIR))
    local = owned_generated(out)
    overrides = _published_overrides(out)
    if not isinstance(common, dict) or overrides is None:
        return {}
    names = set(common) | local | overrides[STATIC_DIR].keys()
    paths = (PurePosixPath(name) for name in names)
    assets = {resource_key(STATIC_DIR, path.as_posix()) for path in paths
              if _is_safe_name(path) and path.suffix.lower() in REFRESHABLE_STATIC_SUFFIXES}
    return _stylesheet_checksums(out, assets)


def warm_resources(app):
    """Keep prepared resource metadata and native stylesheet hashes in memory."""
    out = Path(app.builder.outdir)
    overrides = _published_overrides(out)
    if overrides is not None:
        app._stage5d_warm_resources = _resource_state(app, overrides)
    names = {asset.filename for asset in (*app.builder._css_files, *app.builder._js_files)}
    if app.config.html_theme == FURO_THEME:
        names.update(FURO_ASSETS)
    app._stage5d_warm_checksums = _stylesheet_checksums(
        out, (name for name in names if isinstance(name, str) and name.startswith(_STATIC_PREFIX)),
    )


def _reuse_stylesheet_checksums(app, expected, before):
    import sphinx.builders.html as html

    native = html._file_checksum
    out = Path(app.builder.outdir)
    warm = getattr(app, ManagedRenderAttr.WARM_CHECKSUMS.value, {})
    values = {}

    def checksum(directory, filename):
        name = os.fspath(filename)
        path = expected.get(name)
        is_checked_local = directory == out and path is not None and path == out / name and str(path) in before
        if not is_checked_local:
            is_checked_direct = (out.name == DEFAULT_LANGUAGE and directory == out
                                 and path == out.parent / SHARED_ASSETS_DIRNAME / name and str(path) in before)
            if is_checked_direct:
                # Direct resources have no local file for the native checksum reader.
                return ''
            return native(directory, filename)
        if name not in values:
            prior = warm.get(name)
            target_signature = before[str(path)][_FINGERPRINT_TARGET_SIGNATURE]
            if prior is not None and prior[_WARM_SIGNATURE] == target_signature:
                values[name] = prior[_WARM_CHECKSUM]
            else:
                values[name] = native(directory, filename)
        return values[name]

    html._file_checksum = checksum
    app._stage5d_native_checksum = native


def install(app):
    out = scope(app)
    builder = app.builder
    from common.build_commands import ENV_TRACKED_DOCUMENTS
    from incremental_build.tracked_documents import install as install_tracked_documents

    targeted = os.environ.get(TARGETED_RESOURCES) == ENV_FLAG_ON
    is_tracked_render = targeted and os.environ.get(ENV_TRACKED_DOCUMENTS) == ENV_FLAG_ON
    warm = getattr(app, ManagedRenderAttr.WARM_RESOURCES.value, None) if is_tracked_render else None
    can_reuse_warm = (warm is not None and not (out.parent/SHARED_ASSETS_DIRNAME).is_symlink()
                      and _still_prepared(warm[_WARM_FINGERPRINT]))
    if can_reuse_warm:
        expected, deferred, before = warm
    else:
        overrides = _published_overrides(out) if targeted else None
        expected, deferred, before = _resource_state(app, overrides)
    tracked = deferred is not None and install_tracked_documents(app)
    if getattr(app.config, 'gettext_auto_build', True) is False:
        # All three native helpers collect catalogues before checking this flag.
        builder.compile_update_catalogs = lambda: None
        builder.compile_all_catalogs = lambda: None
        builder.compile_specific_catalogs = lambda files: None
    if tracked:
        if TRACKED_ASSET_CHECKSUMS in os.environ:
            import json
            app._stage5d_warm_checksums = json.loads(os.environ[TRACKED_ASSET_CHECKSUMS])
        _reuse_stylesheet_checksums(app, expected, before)
    app._stage5d_resources = (expected, before)
    app._stage5d_deferred_images = deferred
    app._stage5d_page_images = {}
    if deferred is None:
        app._stage5d_resource_layout = resource_layout(out)
    else:
        # The Manual reserves manual/images for assets. Sphinx can check the
        # source documents without enumerating the image directory.
        asset_paths = builder.get_asset_paths
        builder.get_asset_paths = lambda: [*asset_paths(), MANUAL_IMAGES_DIR]
        from common.build_commands import ENV_SOURCE_EVENTS
        if hasattr(app, 'env') and not tracked and ENV_SOURCE_EVENTS not in os.environ:
            _defer_watched_image_dependencies(app.env, Path(app.srcdir))
    def images():
        for name in builder.images.values():
            if resource_key(IMAGES_DIR, name) not in expected:
                raise RuntimeError(f'Unprepared Sphinx image mapping: {name}')
        print('STAGE5D: zero native image copies', flush=True)
    def static():
        if not _still_prepared(before):
            raise RuntimeError('Resource inventory changed during document build')
        print('STAGE5D: zero native static copies', flush=True)
    builder.copy_image_files = images
    builder.copy_static_files = static
    original = builder.handle_page
    def handle_page(pagename, addctx, templatename=PAGE_TEMPLATE, **kwargs):
        if pagename == OPENSEARCH_PAGENAME and templatename == OPENSEARCH_XML:
            opensearch_key = resource_key(STATIC_DIR, OPENSEARCH_XML)
            wanted=scope(app)/opensearch_key
            is_prepared_target = Path(kwargs.get(OUTFILENAME, '')) == wanted and opensearch_key in expected
            if not is_prepared_target:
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
    if app.config.html_theme == FURO_THEME:
        from furo import _overwrite_pygments_css
        listeners = [item.id for item in app.events.listeners[SphinxEvent.BUILD_FINISHED]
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


def _still_prepared(before):
    try:
        return fingerprint(Path(name) for name in before) == before
    except FileNotFoundError:
        return False


def finish(app, exception):
    if hasattr(app, ManagedRenderAttr.NATIVE_CHECKSUM.value):
        import sphinx.builders.html as html
        html._file_checksum = app._stage5d_native_checksum
        del app._stage5d_native_checksum
    if exception is not None:
        return
    _, before = app._stage5d_resources
    # New editor-side overrides belong to the next resource event. The
    # publication lock protects the links that this render actually consumed.
    has_layout_changed = (app._stage5d_deferred_images is None
                          and resource_layout(scope(app)) != app._stage5d_resource_layout)
    if not _still_prepared(before) or has_layout_changed:
        raise RuntimeError('A document build modified prepared resources')
    print('STAGE5D: prepared resource metadata unchanged', flush=True)


def setup(app):
    app.connect(SphinxEvent.BUILDER_INITED, install, priority=LATE_LISTENER_PRIORITY)
    app.connect(SphinxEvent.HTML_PAGE_CONTEXT, page_context, priority=LATE_LISTENER_PRIORITY)
    app.connect(SphinxEvent.BUILD_FINISHED, finish, priority=LATE_LISTENER_PRIORITY)
    return extension_metadata()
