"""Document-side metadata only. No asset copies or resource preparation."""
from pathlib import Path
from resources.legacy_preparation import load_manifest, save_manifest

REFS = '.stage6-image-references.json'


def referenced_images(env):
    """Include missing sources from dependencies, not just collected images."""
    refs = {}
    for src, (docs, name) in env.images.items():
        refs.setdefault(name, set()).update(docs)
    for doc, deps in env.dependencies.items():
        for dep in deps:
            p = Path(str(dep))
            if 'images' in p.parts and p.suffix.lower() in {'.png','.jpg','.jpeg','.gif','.svg','.svgz','.webp','.avif','.bmp','.tif','.tiff','.ico'}:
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
        uri = node['uri']
        name = app.builder.images.get(uri)
        if name is None:
            entry = app.env.images.get(uri)
            if entry is None:
                continue
            name = entry[1]
        key = '_images/' + name
        check_rendered_image(app, key)
        if 'scale' not in node or ('width' in node and 'height' in node):
            continue
        path = expected.get(key)
        if path is None:
            raise RuntimeError(f'Unprepared image: {name}')
        if not hasattr(app, '_prepared_image_geometry'):
            try:
                records = load_manifest(out.parent / '.stage6-image-geometry.json')
            except (OSError, ValueError):
                records = {}
            app._prepared_image_geometry = records if isinstance(records, dict) else {}
        geometry = app._prepared_image_geometry
        record = geometry.get(out.name + '/' + name, geometry.get('/' + name, {}))
        missing = object()
        size = missing
        if isinstance(record, dict) and record.get('signature') == signature(path):
            size = record.get('render_size', missing)
            cached = record.get('geometry')
            if size is missing and isinstance(cached, list) and len(cached) >= 2 and cached[0] == 'raster':
                size = cached[1]
        if size is not None and not (isinstance(size, list) and len(size) == 2
                                     and all(type(dimension) is int for dimension in size)):
            size = get_image_size(path)
        if size:
            if 'width' not in node: node['width'] = str(size[0])
            if 'height' not in node: node['height'] = str(size[1])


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

    app.connect('doctree-resolved', dimensions, priority=9999)
    app.connect('env-get-outdated', collect)
    app.connect('build-finished', retire_documents, priority=998)
    app.connect('build-finished', finish, priority=10000)
    return {'version':'0.1','parallel_read_safe':True,'parallel_write_safe':True}
