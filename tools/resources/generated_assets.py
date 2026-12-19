#!/usr/bin/env python3
"""Native Sphinx generated-asset ownership: the generated names, language codes and markers.

Sphinx emits these files per language; they are never shared physical resources.
"""
from __future__ import annotations

import re

from common.constants import DEFAULT_LANGUAGE, FILE_ENCODING, SHARED_ASSETS_DIRNAME
from resources.resource_names import DOCUMENTATION_OPTIONS_JS, OPENSEARCH_XML, PYGMENTS_CSS, TRANSLATIONS_JS

LANG = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]*\Z')
GENERATED = frozenset({'base-stemmer.js', 'english-stemmer.js', 'basic.css',
    'copybutton.js', DOCUMENTATION_OPTIONS_JS, 'language_data.js',
    OPENSEARCH_XML, PYGMENTS_CSS, TRANSLATIONS_JS})
_LANGUAGE_OPTION = re.compile(r"\bLANGUAGE\s*:\s*(['\"])(.*?)\1")
_LANGUAGE_VALUE_GROUP = 2


def language_codes(languages):
    """Return the validated build language codes: the default language first, then *languages*.

    Duplicates are dropped, keeping the first occurrence. Raises ``ValueError`` when a code is not
    a plain name (letters, digits, ``_`` and ``-``, not starting with ``_`` or ``-``), equals the
    shared assets directory name ignoring case, or when two codes differ only by case.
    """
    codes = list(dict.fromkeys([DEFAULT_LANGUAGE, *languages]))
    if any(not LANG.fullmatch(c) or c.casefold() == SHARED_ASSETS_DIRNAME for c in codes):
        raise ValueError('Invalid language code')
    if len({c.casefold() for c in codes}) != len(codes):
        raise ValueError('Case-colliding language codes')
    return codes


def validate_language(path, code):
    """Check that the Sphinx ``documentation_options.js`` at *path* declares ``LANGUAGE`` *code*.

    Reads *path* as text and takes the first ``LANGUAGE: '<value>'`` option. Raises ``ValueError``
    when it is missing or differs from *code*, and ``OSError`` when *path* cannot be read.
    """
    text = path.read_text(encoding=FILE_ENCODING)
    found = _LANGUAGE_OPTION.search(text)
    declared = found.group(_LANGUAGE_VALUE_GROUP) if found else None
    if declared != code:
        raise ValueError(f'{path}: expected LANGUAGE {code!r}, found {declared!r}')


def is_marked_dir(root, marker):
    """A real directory holding its regular (not linked) ownership marker."""
    marker_path = root / marker
    return root.is_dir() and marker_path.is_file() and not marker_path.is_symlink()
