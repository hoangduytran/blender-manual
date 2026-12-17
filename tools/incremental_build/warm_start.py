"""Verify a completed local managed build before launching any Sphinx child."""
from hashlib import sha256
from importlib import metadata
import json
import os
from pathlib import Path
import sys

from resources.legacy_preparation import load_manifest, save_manifest
from common.build_config import project_layout

RECEIPT = '.warm-start-v1.json'
DEPENDENCIES = '.external-dependencies-v1.json'
PACKAGES = ('Sphinx', 'docutils', 'Furo', 'Pillow', 'Babel', 'Pygments',
            'sphinx-copybutton', 'sphinx-intl')


def _stat(path):
    stat = path.stat()
    return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)


def _tree(base, *, source_links=None):
    if base.is_symlink():
        raise ValueError('Linked tree requires native freshness checks')
    for directory, dirs, files in os.walk(base, followlinks=False):
        stat = Path(directory).stat()
        yield directory, (stat.st_dev, stat.st_ino)
        dirs[:] = sorted(d for d in dirs if d not in {'__pycache__', '.git'})
        for name in sorted(files + [d for d in dirs if (Path(directory) / d).is_symlink()]):
            if name.endswith('.pyc'):
                continue
            path = Path(directory) / name
            if path.is_symlink() and path.is_dir():
                # A linked input directory can hide in-place edits to its children.
                raise ValueError('Linked directory requires native freshness checks')
            if path.is_symlink():
                if source_links is not None:
                    source_links.add(path)
                stat = path.lstat()
                yield str(path), (stat.st_dev, stat.st_ino, stat.st_mtime_ns,
                                  stat.st_ctime_ns, os.readlink(path))
            yield str(path), _stat(path)


def _fingerprint(records):
    digest = sha256()
    for row in records:
        digest.update(json.dumps(row, sort_keys=True, default=str).encode())
        digest.update(b'\n')
    return digest.hexdigest()


def record_dependencies(app, out):
    from watchfiles import Change, DefaultFilter

    source = Path(app.srcdir)
    accepted = DefaultFilter()
    external = set()
    for path in {path for paths in app.env.dependencies.values() for path in paths}:
        dependency = Path(os.path.abspath(source / path))
        if not dependency.is_relative_to(source):
            external.add(str(dependency))
            continue
        relative = dependency.relative_to(source)
        if (any(part.startswith('.') or part == '__pycache__' for part in relative.parts)
                or not accepted(Change.modified, str(dependency))):
            external.add(str(dependency))
    target = out / DEPENDENCIES
    save_manifest(target, load_manifest(target), sorted(external))


def inputs(config, codes, package_roots, *, source_links=None, source_signatures=None):
    if not config.no_intersphinx or config.translation.force_rebuild or not config.translation.no_touch_rst:
        return None
    repo = config.project_root
    try:
        records = [('build', [(code, config.sphinx_values(code), config.translation_projection(code))
                              for code in codes]),
                   ('python', sys.executable, sys.version)]
        for package in PACKAGES:
            try:
                records.append((package, metadata.version(package)))
            except metadata.PackageNotFoundError:
                records.append((package, None))
        for base in (config.source_dir, repo/'build_files', repo/'tools',
                     *(project_layout(repo).locale_root/code for code in codes), *sorted(package_roots)):
            if base.exists():
                tree = _tree(base, source_links=source_links if base == config.source_dir else None)
                if base == config.source_dir and source_signatures is not None:
                    for name, version in tree:
                        records.append((name, version))
                        if len(version) == 5:
                            source_signatures[Path(name).relative_to(base).as_posix()] = version
                else:
                    records.extend(tree)
        for code in codes:
            path = config.for_language(code).output_dir / DEPENDENCIES
            if not path.exists():
                continue
            dependencies = load_manifest(path)
            if not isinstance(dependencies, list):
                return None
            records.extend((name, _stat(Path(name))) for name in dependencies)
        return _fingerprint(records)
    except (OSError, ValueError, TypeError):
        return None


def outputs(config, codes):
    root = config.build_root
    try:
        records = []
        folders = [root/'shared', root/'.translation_cache', root/'.i18n_shards']
        for code in codes:
            record = config.for_language(code)
            if not all(p.is_file() for p in (record.output_dir/'index.html',
                                              record.output_dir/DEPENDENCIES,
                                              record.doctree_dir/'environment.pickle')):
                return None
            folders.extend((record.output_dir, record.doctree_dir))
        for directory in folders:
            records.extend(_tree(directory))
        for name in ('.images.json', '.static.json', '.stage7-search-sections.json',
                     '.stage6-image-geometry.json'):
            path = root / name
            if path.exists():
                records.append((name, _stat(path)))
        return _fingerprint(records)
    except (OSError, ValueError):
        return None


def matches(config, codes, source):
    if source is None:
        return False
    output = outputs(config, codes)
    if output is None:
        return False
    try:
        return load_manifest(config.build_root / RECEIPT) == {'inputs': source, 'outputs': output}
    except (OSError, ValueError):
        return False


def store(config, codes, source):
    if source is None:
        return
    from translations.pending_invalidations import ticket
    from translations.smart_mo_compile import ShardRunConfig

    for code in codes:
        record = config.for_language(code)
        if record.is_translated and record.po_path.is_file():
            try:
                if ticket(ShardRunConfig.from_build_config(config, code)).documents:
                    return
            except RuntimeError:
                return
    output = outputs(config, codes)
    if output is not None:
        save_manifest(config.build_root / RECEIPT, {}, {'inputs': source, 'outputs': output})
