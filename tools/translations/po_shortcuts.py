#! /usr/bin/env python3

"""Bulk-rewrite keyboard shortcuts (:kbd:`...`) in translated PO files.

For one language, applies a JSON-driven find/replace table to the shortcut
keys inside ``:kbd:`` roles of every ``msgstr``, across all PO files under
``locale/<lang>/``.

Catalogues are read and written only through ``common.po_catalog``
(``sphinx_intl.catalog.load_po``/``dump_po``, owner standard 2026-12-19 §C):
no PO text is parsed here. A file is rewritten only when a shortcut changed.
Each changed file's report separates the shortcut changes (semantic) from
whether serialization alone also reformats it (formatting only).

Usage::

    python3 po_shortcuts.py <LANGUAGE>     # e.g. po_shortcuts.py es
"""

import json
import os
import re
import sys
from typing import NamedTuple

CURRENT_DIR = os.path.abspath(os.path.dirname(__file__))
# tools/ holds the shared ``common`` package (PO I/O and durability).
_TOOLS_DIR = os.path.dirname(CURRENT_DIR)
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from common.constants import FILE_ENCODING, LC_MESSAGES, LOCALE_DIR  # noqa: E402
from common.po_catalog import load_po, serialized, write_po_atomic  # noqa: E402

PO_DIR = os.path.normpath(os.path.join(CURRENT_DIR, os.pardir, os.pardir, LOCALE_DIR))

# The find/replace table lives next to this script, not in the caller's CWD.
TABLE_FILE = os.path.join(CURRENT_DIR, "po_shortcuts_tables.json")

ROLE = 'kbd'  # Change to any other role if needed

# Leading character of a hidden file or directory, which is skipped.
HIDDEN_PREFIX = "."
PO_SUFFIX = ".po"
# Command line: the script name and one language code.
EXPECTED_ARGC = 2
USAGE_EXIT_STATUS = 2

# LC_MESSAGES (common.constants) is the path segment separating the locale
# subtree from the per-file report name; report paths are sliced immediately
# after it (see main()).

# Logging goes through Sphinx's logging wrapper — no ad-hoc logging, no print().
import logging  # noqa: E402
from sphinx.util.logging import getLogger as _get_logger  # noqa: E402

_logger = _get_logger(__name__)


def debug_log(message: str, *args: object, **_kw: object) -> None:
    """Log *message* % *args* at debug level through Sphinx's logger.

    Args:
        message: ``%``-style format string.
        *args: Format arguments.
        **_kw: Accepted for call compatibility and ignored.
    """
    _logger.debug(message, *args)


def po_files(path: str):
    """Yield the path of every ``.po`` file under *path* (recursively).

    Hidden directories and hidden files (leading dot) are skipped.

    Args:
        path: Directory to walk.

    Yields:
        str: Absolute path to each ``.po`` file found.
    """
    for dirpath, dirnames, filenames in os.walk(path):
        # Prune hidden directories in-place so os.walk does not descend them.
        dirnames[:] = [d for d in dirnames if not d.startswith(HIDDEN_PREFIX)]
        for filename in filenames:
            is_hidden = filename.startswith(HIDDEN_PREFIX)
            _stem, suffix = os.path.splitext(filename)
            is_po = suffix.lower() == PO_SUFFIX
            if is_po and not is_hidden:
                yield os.path.join(dirpath, filename)


def read_json(lang: str):
    """Load the shortcut find/replace table for *lang* from :data:`TABLE_FILE`.

    Args:
        lang: Language code whose sub-table to extract.

    Returns:
        list[tuple[str, str]] | None: The ``(find, replace)`` pairs for *lang*,
        or ``None`` if the file is missing/invalid or has no table for *lang*.
    """
    def parse_json(obj):
        """json ``object_pairs_hook``: at top level, return *lang*'s sub-table.

        Validates that the requested language table exists and has no duplicate
        find-keys; raises ValueError otherwise. Non-top-level objects pass
        through unchanged.
        """
        retval = obj
        _first_key, first_value = obj[0]
        is_top_level = isinstance(first_value, list)
        if is_top_level:
            retval = None  # language table not found so far
            for table_lang, table in obj:
                if table_lang == lang:  # table found?
                    retval = table
                    break
            if retval:  # table was found?
                test_set = set(find for find, _replace in retval)
                has_duplicates = len(test_set) < len(retval)
                if has_duplicates:
                    raise ValueError("table contains duplicate entries")
            else:
                raise ValueError("table not found")
        return retval

    try:
        with open(TABLE_FILE, "r", encoding=FILE_ENCODING) as json_file:
            table = json.load(json_file, object_pairs_hook=parse_json)
    except (IOError, OSError) as err:
        debug_log("%s: cannot read data file: %s", TABLE_FILE, err)
        return None
    except json.JSONDecodeError as err:
        debug_log("%s: cannot decode data file: %s", TABLE_FILE, err)
        return None
    except ValueError as err:
        debug_log("%s: %s", TABLE_FILE, err)
        return None

    debug_log("Loaded shortcut table for %s: %d entr(y/ies)", lang, len(table))
    return table


def _compile_table(table):
    """Compile the ``(find, replace)`` table into ``:kbd:``-scoped regex rules.

    Each rule matches *find* as a whole word inside a ``:kbd:`...`` role and
    rewrites it to *replace*, leaving the surrounding role markup intact.

    Args:
        table: ``(find, replace)`` pairs from :func:`read_json`.

    Returns:
        list[tuple[re.Pattern, str]]: Compiled pattern and replacement template.
    """
    compiled = []
    for key, value in table:
        pattern_str = r'(\:' + ROLE + r'\:["\s]*?`[^`]*?)\b' + key + r'\b([^`]*?`)'
        replace = r'\1' + value + r'\2'
        compiled.append((re.compile(pattern_str, re.MULTILINE), replace))
    return compiled


class Applied(NamedTuple):
    """What applying the shortcut table did to one catalogue."""

    changes: int        # shortcut substitutions in msgstr (semantic changes); 0: file untouched
    messages: int       # messages whose msgstr changed
    reformatted: bool   # serialization alone also changes the file's bytes (formatting only)


def _rewrite(text: str, table_compiled) -> tuple[str, int]:
    count = 0
    for pattern, repl in table_compiled:
        text, n = re.subn(pattern, repl, text)
        count += n
    return text, count


def _apply_to_file(filename: str, table_compiled) -> Applied:
    """Apply the compiled shortcut rules to the msgstr of every message of one catalogue.

    Reads with ``load_po`` and writes with ``dump_po`` (atomically), only
    when a substitution was made. Obsolete entries are kept as they are.

    Args:
        filename: Path to the PO file.
        table_compiled: Rules from :func:`_compile_table`.
    """
    catalog = load_po(filename)
    original = serialized(catalog)
    changes = messages = 0
    for message in catalog:
        if not message.id:
            continue  # the header
        if isinstance(message.string, tuple):
            forms = [_rewrite(form, table_compiled) for form in message.string]
            count = sum(n for _, n in forms)
            if count:
                message.string = tuple(form for form, _ in forms)
        else:
            text, count = _rewrite(message.string or "", table_compiled)
            if count:
                message.string = text
        if count:
            changes += count
            messages += 1
    if not changes:
        return Applied(0, 0, False)
    with open(filename, "rb") as stream:
        reformatted = stream.read() != original
    write_po_atomic(filename, catalog)
    return Applied(changes, messages, reformatted)


def main(lang: str) -> None:
    """Apply the shortcut table to every PO file of *lang*.

    Args:
        lang: Language code (e.g. ``"es"``); must have a ``locale/<lang>/``
            folder and an entry in :data:`TABLE_FILE`.
    """
    lang_dir = os.path.join(PO_DIR, lang)
    if not os.path.exists(lang_dir):
        debug_log("Language folder not found: %s", lang)
        return

    table = read_json(lang)
    if not table:
        return

    table_compiled = _compile_table(table)
    debug_log("Compiled %d shortcut pattern(s) for %s", len(table_compiled), lang)

    for filename in po_files(lang_dir):
        debug_log("Scanning %s", filename)
        applied = _apply_to_file(filename, table_compiled)
        if applied.changes:
            short_name = filename[filename.find(LC_MESSAGES) + len(LC_MESSAGES):]
            debug_log("%s: %d shortcut change(s) in %d message(s)%s.", short_name, applied.changes,
                      applied.messages,
                      "; serialization also reformats the file (formatting only)" if applied.reformatted else "")


if __name__ == "__main__":
    # Sphinx loggers propagate to the root logger; configure a console handler so
    # this standalone script's output is visible.
    logging.basicConfig(level=logging.DEBUG, format="%(message)s")
    if len(sys.argv) != EXPECTED_ARGC:
        debug_log(
            "Usage: %s <LANGUAGE>   (example: %s es)",
            os.path.basename(__file__), os.path.basename(__file__),
        )
        sys.exit(USAGE_EXIT_STATUS)
    main(sys.argv[1])
