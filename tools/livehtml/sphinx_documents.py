"""Document-side metadata only. No asset copies or resource preparation."""
from enum import StrEnum
from pathlib import Path
from common.constants import SphinxEvent
from resources.legacy_preparation import load_manifest, save_manifest

REFS = '.stage6-image-references.json'
# Image geometry manifest beside the language outputs (written by the watcher).
GEOMETRY = '.stage6-image-geometry.json'
IMAGE_SUFFIXES = frozenset({'.png', '.jpg', '.jpeg', '.gif', '.svg', '.svgz', '.webp', '.avif', '.bmp',
                            '.tif', '.tiff', '.ico'})
IMAGES_DIRECTORY = 'images'
BUILD_IMAGES_PREFIX = '_images/'
OWNER_SEPARATOR = '/'
# Positions in a Sphinx env.images entry (docnames, unique output name).
IMAGE_ENTRY_NAME = 1
# Positions in a cached raster geometry (kind, (width, height), ...).
GEOMETRY_KIND = 0
GEOMETRY_SIZE = 1
MIN_RASTER_GEOMETRY = 2
SIZE_DIMENSIONS = 2   # width and height
# Docutils image node attributes. Doctrees are pickled: plain strings only.
NODE_URI = 'uri'
NODE_SCALE = 'scale'
NODE_WIDTH = 'width'
NODE_HEIGHT = 'height'
# Listener priorities: geometry after Sphinx's own resolution; the image
# reference record after document retirement.
DIMENSIONS_PRIORITY = 9999
RETIRE_DOCUMENTS_PRIORITY = 998
FINISH_PRIORITY = 10000
EXTENSION_VERSION = '0.1'


class GeometryField(StrEnum):
    """Keys of one image geometry record (JSON)."""

    SIGNATURE = 'signature'
    GEOMETRY = 'geometry'
    RENDER_SIZE = 'render_size'


class GeometryKind(StrEnum):
    """First item of a cached geometry; stored as ``.value`` (plain string)."""

    RASTER = 'raster'
    SVG = 'svg'


def _is_image_dependency(path):
    return IMAGES_DIRECTORY in path.parts and path.suffix.lower() in IMAGE_SUFFIXES


def _cached_raster_size(cached):
    """The (width, height) a cached raster geometry carries, else None."""
    is_raster = (isinstance(cached, list) and len(cached) >= MIN_RASTER_GEOMETRY
                 and cached[GEOMETRY_KIND] == GeometryKind.RASTER)
    return cached[GEOMETRY_SIZE] if is_raster else None


def _is_pixel_size(size):
    return (isinstance(size, list) and len(size) == SIZE_DIMENSIONS
            and all(type(dimension) is int for dimension in size))


def referenced_images(env):
    """Include missing sources from dependencies, not just collected images."""
    refs = {}
    for src, (docs, name) in env.images.items():
        refs.setdefault(name, set()).update(docs)
    for doc, deps in env.dependencies.items():
        for dep in deps:
            p = Path(str(dep))
            if _is_image_dependency(p):
                refs.setdefault(p.name, set()).add(doc)
    return {name: sorted(docs) for name, docs in sorted(refs.items())}


def dimensions(app, doctree, docname):
    # Sphinx 9.1 HTML5Translator reads source dimensions for :scale:. Use
    # the actual prepared output (including locale overrides) instead.
    from docutils import nodes
    from sphinx.util.images import get_image_size
    from resources.images import signature
    from resources.managed_sphinx_hook import check_rendered_image, scope
    out = scope(app)
    expected = app._stage5d_resources[0]
    for node in doctree.findall(nodes.image):
        uri = node[NODE_URI]
        name = app.builder.images.get(uri)
        if name is None:
            entry = app.env.images.get(uri)
            if entry is None:
                continue
            name = entry[IMAGE_ENTRY_NAME]
        key = BUILD_IMAGES_PREFIX + name
        check_rendered_image(app, key)
        has_explicit_size = NODE_WIDTH in node and NODE_HEIGHT in node
        if NODE_SCALE not in node or has_explicit_size:
            continue
        path = expected.get(key)
        if path is None:
            raise RuntimeError(f'Unprepared image: {name}')
        if not hasattr(app, '_prepared_image_geometry'):
            try:
                records = load_manifest(out.parent / GEOMETRY)
            except (OSError, ValueError):
                records = {}
            app._prepared_image_geometry = records if isinstance(records, dict) else {}
        geometry = app._prepared_image_geometry
        record = geometry.get(out.name + OWNER_SEPARATOR + name, geometry.get(OWNER_SEPARATOR + name, {}))
        missing = object()
        size = missing
        is_current_record = isinstance(record, dict) and record.get(GeometryField.SIGNATURE) == signature(path)
        if is_current_record:
            size = record.get(GeometryField.RENDER_SIZE, missing)
            raster_size = _cached_raster_size(record.get(GeometryField.GEOMETRY))
            if size is missing and raster_size is not None:
                size = raster_size
        needs_measurement = size is not None and not _is_pixel_size(size)
        if needs_measurement:
            size = get_image_size(path)
        if size:
            width, height = size
            if NODE_WIDTH not in node: node[NODE_WIDTH] = str(width)
            if NODE_HEIGHT not in node: node[NODE_HEIGHT] = str(height)


def finish(app, exception):
    if exception is not None:
        return
    from resources.managed_sphinx_hook import scope

    path = scope(app)/REFS
    new = referenced_images(app.env)
    save_manifest(path, load_manifest(path), new)
    from incremental_build.warm_start import record_dependencies
    record_dependencies(app, path.parent)


def setup(app):
    from incremental_build.document_removals import collect, finish as retire_documents

    app.connect(SphinxEvent.DOCTREE_RESOLVED, dimensions, priority=DIMENSIONS_PRIORITY)
    app.connect(SphinxEvent.ENV_GET_OUTDATED, collect)
    app.connect(SphinxEvent.BUILD_FINISHED, retire_documents, priority=RETIRE_DOCUMENTS_PRIORITY)
    app.connect(SphinxEvent.BUILD_FINISHED, finish, priority=FINISH_PRIORITY)
    return {'version': EXTENSION_VERSION, 'parallel_read_safe': True, 'parallel_write_safe': True}
