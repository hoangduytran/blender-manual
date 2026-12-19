"""Image geometry of the managed resource tree, and the documents an image change affects.

The geometry of an image is the metadata that changes its rendered dimensions (SVG root
attributes; raster size, DPI and EXIF orientation). It is persisted per prepared root in
:data:`GEOMETRY`, keyed ``"<owner>/<name>"`` (empty owner for shared images), so a warm start
reuses it by file signature without reading image headers. The documents an image change
affects are read from each language's :data:`REFS`.

Owner of the record and its format: :func:`publish_geometry` is its only writer (through the durable
``prepared_tree.save_manifest``). It is called here by :func:`image_state` and
:func:`save_geometry_changes`, and by the watcher (``livehtml.watcher``) and the one-shot build
(``resources.managed_command``) for the record :func:`startup_geometry` returns. The
Sphinx extension ``livehtml.sphinx_documents`` reads the record and writes :data:`REFS`. The
persisted bytes are unchanged from the watcher's former implementation (CP8 C5a;
``tests/resources/test_image_geometry.py``).

No Sphinx build and no RST or HTML processing. Measuring a non-raster image calls Sphinx's
``get_image_size`` as a library function.
"""
from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from enum import StrEnum
import json
from math import isfinite
from pathlib import Path
from typing import Any

from common.constants import SHARED_ASSETS_DIRNAME
from common.utils import touches_any
from resources.images import inventory, signature
from resources.prepared_tree import load_manifest, override_inventory, save_manifest
from resources.resource_names import IMAGES_DIR, LOCALE_IMAGE_DIRECTORIES, shared_manifest_filename

# Image references of one language output (written by livehtml.sphinx_documents.finish).
REFS = '.stage6-image-references.json'
# Image geometry record beside the language outputs.
GEOMETRY = '.stage6-image-geometry.json'
IMAGE_SUFFIXES = frozenset({'.png', '.jpg', '.jpeg', '.gif', '.svg', '.svgz', '.webp', '.avif', '.bmp',
                            '.tif', '.tiff', '.ico'})
# A geometry key is "<owner>/<name>"; a shared image has an empty owner, so its key starts with this.
OWNER_SEPARATOR = '/'
# The geometry of a removed image (no file behind the name).
MISSING_IMAGE = ('missing',)
# SVG root attributes that affect rendered dimensions.
SVG_GEOMETRY_ATTRIBUTES = ('width', 'height', 'viewBox', 'preserveAspectRatio')
SVGZ_SUFFIX = '.svgz'
SVG_SUFFIXES = frozenset({'.svg', SVGZ_SUFFIX})
EXIF_ORIENTATION_TAG = 274
# Positions in a raster geometry (kind, (width, height), ...).
GEOMETRY_KIND = 0
GEOMETRY_SIZE = 1
MIN_RASTER_GEOMETRY = 2

# Owner of a geometry: a language code, or None for the shared images.
Owner = str | None
# A decoded geometry: the tuple image_size returns, MISSING_IMAGE, or None (unreadable).
Geometry = tuple[Any, ...] | None
ImageKey = tuple[Owner, str]
# One persisted record (GeometryField keys) per "<owner>/<name>" key.
Record = dict[str, dict[str, Any]]
# A rendered size: (width, height), a list when read from JSON.
Size = Sequence[int]


class GeometryField(StrEnum):
    """Keys of one image geometry record (JSON)."""

    SIGNATURE = 'signature'
    GEOMETRY = 'geometry'
    RENDER_SIZE = 'render_size'


class GeometryKind(StrEnum):
    """First item of a geometry; stored as ``.value`` (plain string)."""

    RASTER = 'raster'
    SVG = 'svg'


def image_size(path: Path) -> Geometry:
    """Return the dimension-affecting metadata of image *path*.

    :param path: the image file.
    :returns: ``('svg', width, height, viewBox, preserveAspectRatio)`` from an SVG root element;
        ``('raster', (width, height), dpi, EXIF orientation)`` for a raster image;
        :data:`MISSING_IMAGE` when there is no file; ``None`` for an unreadable header, an unknown
        format or a non-finite DPI, which callers never treat as unchanged.
    """
    if not path.is_file():
        return MISSING_IMAGE
    try:
        if path.suffix.lower() in SVG_SUFFIXES:
            # Loaded only when an SVG header is read: the Sphinx extension imports this module in
            # every Sphinx process (start-up cost, CP8 C5a review F7).
            import gzip
            import xml.etree.ElementTree as ET
            opened = gzip.open(path, 'rb') if path.suffix.lower() == SVGZ_SUFFIX else path.open('rb')
            with opened as f:
                root = next(ET.iterparse(f, events=('start',)))[1]
            return (GeometryKind.SVG.value, *(root.attrib.get(key) for key in SVG_GEOMETRY_ATTRIBUTES))
        from PIL import Image  # Pillow is loaded only when a raster header is read (start-up cost).
        with Image.open(path) as image:
            dpi = image.info.get('dpi')
            if dpi is not None:
                dpi = tuple(map(float, dpi))
                if not all(map(isfinite, dpi)):
                    return None
            return (GeometryKind.RASTER.value, image.size, dpi, image.getexif().get(EXIF_ORIENTATION_TAG))
    # SyntaxError includes xml.etree.ElementTree.ParseError.
    except (OSError, ValueError, TypeError, ZeroDivisionError, SyntaxError, StopIteration, ImportError):
        return None


def raster_size(geometry: object) -> Size | None:
    """Return the (width, height) a raster *geometry* carries, else ``None``.

    :param geometry: a geometry as :func:`image_size` returns it, or as a list read from JSON.
    :returns: the size of a raster geometry; ``None`` for an SVG, missing or unreadable geometry.
    """
    if not isinstance(geometry, (list, tuple)):
        return None
    is_raster = len(geometry) >= MIN_RASTER_GEOMETRY and geometry[GEOMETRY_KIND] == GeometryKind.RASTER
    return geometry[GEOMETRY_SIZE] if is_raster else None


def _render_size(path: Path, geometry: object) -> Size | None:
    """Return the size Sphinx renders *path* at: the raster size of *geometry*, else Sphinx's measurement."""
    size = raster_size(geometry)
    if size is not None:
        return size
    from sphinx.util.images import get_image_size  # Sphinx is loaded only for a non-raster image (start-up cost).
    return get_image_size(path)


def _freeze(value: Any) -> Any:
    """Convert JSON lists back into the tuples :func:`image_size` returns, recursively."""
    return tuple(_freeze(item) for item in value) if isinstance(value, list) else value


def _shared_images(root: Path) -> Path:
    """Return the shared image directory of prepared root *root*."""
    return root / SHARED_ASSETS_DIRNAME / IMAGES_DIR


def _geometry_paths(repo: Path, root: Path, codes: Iterable[str]) -> dict[ImageKey, Path]:
    """Map ``(owner, name)`` to its image: the shared images, then each language's overrides."""
    shared = _shared_images(root)
    names = load_manifest(root / shared_manifest_filename(IMAGES_DIR))
    result: dict[ImageKey, Path] = {(None, name): shared / name for name in names}
    for code in codes:
        result.update({(code, name): path for name, path in override_inventory(repo, code, IMAGES_DIR).items()})
    return result


def _geometry_key(owner: Owner, name: str) -> str:
    """Return the persisted key of ``(owner, name)``: ``"<owner>/<name>"``, empty owner for shared images."""
    return (owner or '') + OWNER_SEPARATOR + name


def decode_geometry(record: Mapping[str, Mapping[str, Any]]) -> dict[ImageKey, Geometry]:
    """Decode a persisted geometry record into the form :func:`image_size` returns.

    :param record: the persisted record, keyed ``"<owner>/<name>"``.
    :returns: ``{(owner or None, name): geometry}``, JSON lists converted back into tuples.
    """
    return {(owner or None, name): _freeze(value[GeometryField.GEOMETRY])
            for key, value in record.items() for owner, name in [key.split(OWNER_SEPARATOR, 1)]}


def read_geometry(root: Path) -> Record:
    """Return the geometry record :data:`GEOMETRY` of prepared root *root*.

    :param root: the prepared root.
    :returns: the record, or ``{}`` when it is absent, not JSON, or not a valid record.
    :raises ValueError: when the record is a link or another non-regular entry.
    """
    try:
        records = load_manifest(root / GEOMETRY)
    except (json.JSONDecodeError, UnicodeError):
        return {}
    is_valid_manifest = isinstance(records, dict) and all(
        _is_geometry_record(key, value) for key, value in records.items())
    if not is_valid_manifest:
        return {}
    return records


def _is_geometry_record(key: str, value: Any) -> bool:
    """Return whether *key* is owner-qualified and *value* a record whose geometry is None or a list."""
    if OWNER_SEPARATOR not in key or not isinstance(value, dict) or GeometryField.GEOMETRY not in value:
        return False
    geometry = value[GeometryField.GEOMETRY]
    return geometry is None or isinstance(geometry, list)


def geometry_snapshot(repo: Path, root: Path,
                      codes: Collection[str]) -> tuple[Record, Record]:
    """Return the saved and the current geometry records of languages *codes*.

    A record whose file signature is unchanged and that already carries a render size is reused
    without reading the image, so a warm start reads no image header. Records of languages outside
    *codes* are kept as saved.

    :param repo: the checkout (locale overrides are found through its project layout).
    :param root: the prepared root.
    :param codes: the languages whose overrides are recorded.
    :returns: ``(old, new)`` persisted records.
    """
    old = read_geometry(root)
    new: Record = {key: value for key, value in old.items() if _is_other_owner(key, codes)}
    for (owner, name), path in _geometry_paths(repo, root, codes).items():
        key = _geometry_key(owner, name)
        current_signature = signature(path)
        previous = old.get(key, {})
        if previous.get(GeometryField.SIGNATURE) == current_signature:
            geometry = previous[GeometryField.GEOMETRY]
            if GeometryField.RENDER_SIZE in previous:
                new[key] = previous
                continue
        else:
            geometry = image_size(path)
        new[key] = {GeometryField.SIGNATURE: current_signature, GeometryField.GEOMETRY: geometry,
                    GeometryField.RENDER_SIZE: _render_size(path, geometry)}
    return old, new


def _is_other_owner(key: str, codes: Collection[str]) -> bool:
    """Return whether *key* is a language override record of a language outside *codes*."""
    owner = key.split(OWNER_SEPARATOR, 1)[0]
    return bool(owner) and owner not in codes


def image_state(repo: Path, root: Path, codes: Collection[str], *,
                persist: bool = False) -> dict[ImageKey, Geometry]:
    """Return the decoded current geometry of languages *codes*; with *persist*, also save the record.

    Saved headers are reused by signature (:func:`geometry_snapshot`): no byte reads on a warm start.

    :param repo: the checkout (locale overrides are found through its project layout).
    :param root: the prepared root.
    :param codes: the languages whose overrides are recorded.
    :param persist: save the current record to :data:`GEOMETRY` (only when it changed).
    :returns: the decoded current geometry ``{(owner, name): geometry}``.
    """
    old, new = geometry_snapshot(repo, root, codes)
    if persist:
        publish_geometry(root, old, new)
    return decode_geometry(new)


def startup_geometry(repo: Path, root: Path, codes: Collection[str]) -> tuple[
        dict[ImageKey, Geometry], dict[str, set[str]], tuple[Record, Record]]:
    """Return the geometry a startup or one-shot build renders with, and what it must re-render.

    :param repo: the checkout.
    :param root: the prepared root.
    :param codes: the languages being built.
    :returns: ``(current, documents, (old, new))``: the decoded current geometry; for each language,
        the documents whose images changed since the saved record; and the records the caller
        passes to :func:`publish_geometry` once those documents are rendered.
    """
    old, new = geometry_snapshot(repo, root, codes)
    previous, current = decode_geometry(old), decode_geometry(new)
    changes = {key: current.get(key, MISSING_IMAGE) for key in previous.keys() | current.keys()
               if previous.get(key, MISSING_IMAGE) != current.get(key, MISSING_IMAGE)}
    documents = affected_documents(root, codes, changes, previous)
    return current, documents, (old, new)


def publish_geometry(root: Path, old: Record, new: Record, *, keep_shared: bool = False) -> None:
    """Write geometry record *new* to :data:`GEOMETRY` of *root*: the record's only writer.

    *new* is first normalised through JSON (tuples become lists), so it compares equal to *old*,
    which was read from JSON, whenever nothing changed: an unchanged record is never rewritten
    (``prepared_tree.save_manifest``, a durable atomic replacement) and its signature stays valid.

    A single-language build cannot acknowledge shared changes for the other languages, whose HTML
    may still use the previous geometry: with *keep_shared*, the saved shared records (empty owner,
    keys starting with :data:`OWNER_SEPARATOR`) are kept and only the language records advance.

    :param root: the prepared root.
    :param old: the record as saved (``{}`` when there was none).
    :param new: the record to save.
    :param keep_shared: keep the saved shared records (a build of one language only).
    """
    if keep_shared:
        new = {key: value for key, value in new.items() if not key.startswith(OWNER_SEPARATOR)}
        new.update({key: value for key, value in old.items() if key.startswith(OWNER_SEPARATOR)})
    save_manifest(root / GEOMETRY, old, json.loads(json.dumps(new)))


def save_geometry_changes(root: Path, image_roots: Mapping[Path, Owner], locale: Path,
                          paths: Iterable[Path], images: Mapping[ImageKey, Geometry]) -> None:
    """Save the geometry records of the images that events *paths* name.

    Image events only, not CSS, PO, RST or idle time. Only the affected names are statted. For a
    directory event the resource preparation has already reconciled the layout, and every known
    image of that root's owner is recorded again. A name without a file loses its record.

    :param root: the prepared root.
    :param image_roots: ``{image directory: owner}``, owner ``None`` for the shared images.
    :param locale: the locale root holding each language's override directories.
    :param paths: the event paths.
    :param images: the decoded current geometry ``{(owner, name): geometry}``.
    """
    old = read_geometry(root)
    new = dict(old)
    wanted = set()
    for path in paths:
        for source, code in image_roots.items():
            if not touches_any(path, (source,)):
                continue
            is_image_file = not path.is_dir() and path.suffix.lower() in IMAGE_SUFFIXES
            if is_image_file:
                wanted.add((code, path.name))
            else:
                wanted.update((owner, name) for owner, name in images if owner == code)
    if not wanted:
        return
    for owner, name in wanted:
        key = _geometry_key(owner, name)
        if owner is None:
            image = _shared_images(root) / name
        else:
            image = next((locale / owner / directory / name for directory in LOCALE_IMAGE_DIRECTORIES
                          if (locale / owner / directory / name).is_file()), None)
        if image is None or not image.is_file():
            new.pop(key, None)
        else:
            geometry = images.get((owner, name))
            # Unknown metadata is not treated as equivalent.
            new[key] = {GeometryField.SIGNATURE: signature(image), GeometryField.GEOMETRY: geometry,
                        GeometryField.RENDER_SIZE: _render_size(image, geometry)}
    publish_geometry(root, old, new)


def image_delta(image_roots: Mapping[Path, Owner], locale: Path, paths: Collection[Path],
                previous: Mapping[ImageKey, Geometry], *,
                published_images: Path | None = None) -> dict[ImageKey, Geometry]:
    """Return the geometry changes that image events *paths* cause, reading changed headers only.

    Directory events and non-image names are expanded conservatively to the root's inventory.
    An unreadable header (``None``) is always a change; a removed image changes to
    :data:`MISSING_IMAGE`.

    :param image_roots: ``{image directory: owner}``, owner ``None`` for the shared images.
    :param locale: the locale root holding each language's override directories.
    :param paths: the event paths.
    :param previous: the decoded geometry ``{(owner, name): geometry}`` before the events.
    :param published_images: when given, the shared directory whose published bytes are compared in
        place of the shared sources.
    :returns: the new geometry of each changed image.
    """
    changes: dict[ImageKey, Geometry] = {}
    for source, code in image_roots.items():
        relevant = [path for path in paths if touches_any(path, (source,))]
        if not relevant:
            continue
        needs_inventory = any(path.is_dir() or path.suffix.lower() not in IMAGE_SUFFIXES for path in relevant)
        if needs_inventory:
            current = inventory(source, flatten=code is None)
            names = set(current) | {name for owner, name in previous if owner == code}
        else:
            current = {path.name: path for path in relevant if path.is_file()}
            names = {path.name for path in relevant}
        for name in names:
            if code is not None:
                # Respect both accepted alias directories on removal or rename.
                candidates = [locale / code / directory / name for directory in LOCALE_IMAGE_DIRECTORIES]
                image = next((candidate for candidate in candidates if candidate.is_file()), None)
            elif published_images is not None:
                image = published_images / name
            else:
                image = current.get(name)
            before = previous.get((code, name), MISSING_IMAGE)
            after = image_size(image) if image is not None else MISSING_IMAGE
            is_changed = before != after or after is None
            if is_changed:
                changes[(code, name)] = after
    return changes


def affected_documents(root: Path, codes: Iterable[str], changes: Mapping[ImageKey, Geometry],
                       previous: Mapping[ImageKey, Geometry] | None = None) -> dict[str, set[str]]:
    """Return, for each language, the documents whose rendered images change with *changes*.

    A language override shadows the shared image of the same name. A removed image (changed to
    :data:`MISSING_IMAGE`) is reported as unresolved and affects no document; an unreadable header
    (``None``) always affects them.

    :param root: the prepared root; each language's :data:`REFS` names the documents per image.
    :param codes: the languages to examine.
    :param changes: the new geometry of each changed image.
    :param previous: the decoded geometry before the changes.
    :returns: ``{code: documents}``.
    """
    previous = previous or {}
    current = {**previous, **changes}

    def effective(state: Mapping[ImageKey, Geometry], code: str, name: str) -> Geometry:
        own = state.get((code, name), MISSING_IMAGE)
        return state.get((None, name), MISSING_IMAGE) if own == MISSING_IMAGE else own

    result: dict[str, set[str]] = {code: set() for code in codes}
    for code in codes:
        refs = load_manifest(root / code / REFS)
        for name in {name for _, name in changes}:
            old, new = effective(previous, code, name), effective(current, code, name)
            if new == MISSING_IMAGE:
                if refs.get(name):
                    print(f'STAGE6 unresolved image {code}/{name}: {refs[name]}', flush=True)
                continue
            is_changed = old != new or new is None
            if is_changed:
                result[code].update(refs.get(name, ()))
    return result
