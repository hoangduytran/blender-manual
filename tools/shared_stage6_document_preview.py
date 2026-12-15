"""Document-side metadata only. No asset copies or resource preparation."""
from pathlib import Path
from shared_unified_preview import load_manifest, save_manifest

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
    from shared_stage5d_guard_preview import scope
    scope(app)
    expected = app._stage5d_resources[0]
    for node in doctree.findall(nodes.image):
        if 'scale' not in node or ('width' in node and 'height' in node):
            continue
        uri = node['uri']
        name = app.builder.images.get(uri)
        if name is None:
            entry = app.env.images.get(uri)
            if entry is None:
                continue
            name = entry[1]
        path = expected.get('_images/'+name)
        if path is None:
            raise RuntimeError(f'Unprepared image: {name}')
        size = get_image_size(path)
        if size:
            if 'width' not in node: node['width'] = str(size[0])
            if 'height' not in node: node['height'] = str(size[1])


def finish(app, exception):
    if exception is not None:
        return
    from shared_stage5d_guard_preview import scope
    path = scope(app)/REFS
    new = referenced_images(app.env)
    save_manifest(path, load_manifest(path), new)
    from shared_warm_start import record_dependencies
    record_dependencies(app, path.parent)


def setup(app):
    app.connect('doctree-resolved', dimensions, priority=9999)
    app.connect('build-finished', finish, priority=10000)
    return {'version':'0.1','parallel_read_safe':True,'parallel_write_safe':True}
