"""Names shared by the resource preparation modules and their Sphinx hooks.

File and directory names are plain ``str`` constants, not enum members: they
are joined into paths, and a ``Path`` built from an enum member pickles a
reference to the enum class.
"""

from __future__ import annotations

from enum import StrEnum

# Resource kinds: the output subdirectories Sphinx copies resources into.
IMAGES_DIR = '_images'
STATIC_DIR = '_static'
RESOURCE_KINDS = (IMAGES_DIR, STATIC_DIR)
MANUAL_IMAGES_DIR = 'images'          # manual/images and the historical locale/<lang>/images
# Image directories of one language (both accepted alias names), in lookup order.
LOCALE_IMAGE_DIRECTORIES = (IMAGES_DIR, MANUAL_IMAGES_DIR)

# Bookkeeping files of a prepared resource root and its language outputs.
LOCK_FILENAME = '.lock'
SESSION_LOCK = '.stage6-session.lock'                # one integrated build or live session per root
DIRECT_COMMON_FILENAME = '.direct-common.json'       # English resources addressed in shared/
PREPARED_OVERRIDES_FILENAME = '.prepared-overrides.json'
MANIFEST_SUFFIX = '.json'

# Generated assets other modules look at by name.
DOCUMENTATION_OPTIONS_JS = 'documentation_options.js'
TRANSLATIONS_JS = 'translations.js'
PYGMENTS_CSS = 'pygments.css'
OPENSEARCH_XML = 'opensearch.xml'
OPENSEARCH_PAGENAME = 'opensearch'

TEMPLATE_NAME_SUFFIX = '_t'            # Sphinx static templates: <name>_t renders to <name>
TEMPLATE_SUFFIXES = ('.jinja', TEMPLATE_NAME_SUFFIX)   # theme template sources, never copied as assets
JSON_INDENT = 2                        # human-readable receipts and reports
LANGUAGE_SEPARATORS = ','              # --languages accepts commas or spaces
DEFAULT_FIXTURE_LANGUAGES = 'en,vi'    # --languages default of the preview commands


def shared_manifest_filename(kind: str) -> str:
    """``.images.json`` / ``.static.json``: the manifest of one shared resource kind."""
    return '.' + kind.removeprefix('_') + MANIFEST_SUFFIX


def resource_key(kind: str, name: str) -> str:
    """``<kind>/<name>``: a resource's path relative to a language output."""
    return kind + '/' + name


def split_languages(text: str) -> list[str]:
    """``"en,vi"`` or ``"en vi"`` as a list of codes."""
    return text.replace(LANGUAGE_SEPARATORS, ' ').split()


class ExtensionMetadataKey(StrEnum):
    """Keys of the metadata a Sphinx extension's ``setup`` returns."""

    VERSION = 'version'
    PARALLEL_READ_SAFE = 'parallel_read_safe'
    PARALLEL_WRITE_SAFE = 'parallel_write_safe'


RESOURCE_EXTENSION_VERSION = '0.1'
LATE_LISTENER_PRIORITY = 9999          # run after every other listener of the event


def extension_metadata() -> dict[str, object]:
    """A fresh metadata dictionary for the resource extensions (plain-string keys)."""
    return {
        ExtensionMetadataKey.VERSION.value: RESOURCE_EXTENSION_VERSION,
        ExtensionMetadataKey.PARALLEL_READ_SAFE.value: True,
        ExtensionMetadataKey.PARALLEL_WRITE_SAFE.value: True,
    }

