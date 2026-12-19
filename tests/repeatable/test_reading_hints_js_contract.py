"""The browser scripts mirror Python owners' values; each mirror is checked here (CP8 C4p-2, auditor R5-5/R5-6).

``build_files/theme/js/reading_hints.js`` and ``manual_config.js`` cannot
import Python, so they repeat a few values: the two schema versions, the
occurrence-id length, the ``HintSide`` values, the ``RepeatableTag`` names, the
``reading_hints.json`` keys, the client document keys and ``ClientField``
names, the file names, the whitespace set of ``str.split()`` that
``repeatable_extract.normalized`` uses, and the two markers of a page opened
from a LiveHTML Find hit (the fragment directive delimiter and ``find-query``). The checks read the JavaScript source
and compare every mirrored value with its owner; the negative control plants
one drift of each kind and shows it is reported.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
for _path in (_REPO_ROOT / "build_files" / "extensions", _REPO_ROOT / "tools"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from common.build_config import ClientDocumentKey, ClientField  # type: ignore[import-not-found]  # noqa: E402
from common.constants import (  # type: ignore[import-not-found]  # noqa: E402
    CLIENT_CONFIG_FILENAME,
    CLIENT_CONFIG_SCHEMA_VERSION,
    READING_HINTS_FILENAME,
    READING_HINTS_SCHEMA_VERSION,
    HintSide,
    RepeatableTag,
)
from repeatable_extract import normalized  # type: ignore[import-not-found]  # noqa: E402
from repeatable_json import OCCURRENCE_ID_HEX_LENGTH, HintsKey  # type: ignore[import-not-found]  # noqa: E402
from search.index_searcher import TEXT_FRAGMENT_DIRECTIVE  # type: ignore[import-not-found]  # noqa: E402
from serve_docs import QueryParam  # type: ignore[import-not-found]  # noqa: E402

JS = _REPO_ROOT / "build_files" / "theme" / "js"
# Keys of the JS configuration object that are not ClientField values.
CONFIG_EXTRAS = {"fingerprint", "source"}
MAX_CODE_POINT = 0x10FFFF
# The fragment directive delimiter (":~:") ends at the second colon of TEXT_FRAGMENT_DIRECTIVE (":~:text=").
DIRECTIVE_DELIMITER_END = TEXT_FRAGMENT_DIRECTIVE.index(":", 1) + 1


def _block(source: str, name: str) -> str:
    """The body of ``const <name> = Object.freeze({...})``."""
    match = re.search(rf"const {name} = Object\.freeze\(\{{(.*?)\}}\);", source, re.S)
    assert match, f"{name} not found"
    return match.group(1)


def _keys(block: str) -> set[str]:
    return set(re.findall(r"^\s*(\w+):", block, re.M))


def _whitespace(source: str) -> set[int]:
    """The code points of reading_hints.js's ``WHITESPACE`` character class."""
    match = re.search(r"const WHITESPACE = /\[(.*?)\]/;", source)
    assert match, "WHITESPACE not found"
    tokens = re.findall(r"\\x[0-9a-fA-F]{2}|\\u[0-9a-fA-F]{4}|\\[tnvfr]|-|[^\\]", match.group(1))
    escapes = {"\\t": 9, "\\n": 10, "\\v": 11, "\\f": 12, "\\r": 13}

    def point(token: str) -> int:
        if token in escapes:
            return escapes[token]
        return int(token[2:], 16) if token.startswith(("\\x", "\\u")) else ord(token)

    found: set[int] = set()
    index = 0
    while index < len(tokens):
        if index + 2 < len(tokens) and tokens[index + 1] == "-":
            found.update(range(point(tokens[index]), point(tokens[index + 2]) + 1))
            index += 3
        else:
            found.add(point(tokens[index]))
            index += 1
    return found


def _mirror_problems(hints_js: str, config_js: str) -> list[str]:
    """Every mirrored value that differs from its Python owner."""
    problems = []

    def same(label, mirrored, owner):
        if mirrored != owner:
            problems.append(f"{label}: JS {mirrored!r} != Python {owner!r}")

    schema = re.search(r"const SCHEMA = (\d+);", hints_js)
    same("reading_hints schema", schema and int(schema.group(1)), READING_HINTS_SCHEMA_VERSION)
    resource = re.search(r'const RESOURCE = "([^"]+)";', hints_js)
    same("reading_hints file name", resource and resource.group(1), READING_HINTS_FILENAME)
    ident = re.search(r"const OCCURRENCE_ID = /\^\[0-9a-f\]\{(\d+)\}\$/;", hints_js)
    same("occurrence id length", ident and int(ident.group(1)), OCCURRENCE_ID_HEX_LENGTH)
    same("HintSide values", _keys(_block(hints_js, "PILL_CLASS")), {side.value for side in HintSide})
    # Body tags locate through HOSTS; toctree occurrences are listed under "toc".
    same("RepeatableTag values", _keys(_block(hints_js, "HOSTS")) | {RepeatableTag.TOCTREE.value},
         {tag.value for tag in RepeatableTag})
    title = re.search(r'const TITLE = "(\w+)";', hints_js)
    same("title tag", title and title.group(1), RepeatableTag.TITLE.value)
    read = set(re.findall(r"\bbody\.(\w+)", hints_js)) | set(re.findall(r"\bvalue\?\.(\w+)", hints_js))
    same("reading_hints.json keys", read, {key.value for key in HintsKey})
    same("whitespace set", _whitespace(hints_js),
         {point for point in range(MAX_CODE_POINT + 1) if chr(point).isspace()})
    directive = re.search(r'const FRAGMENT_DIRECTIVE = "([^"]+)";', hints_js)
    same("fragment directive delimiter", directive and directive.group(1),
         TEXT_FRAGMENT_DIRECTIVE[:DIRECTIVE_DELIMITER_END])
    find_query = re.search(r'const FIND_QUERY = "([^"]+)";', hints_js)
    same("find-query marker", find_query and find_query.group(1), QueryParam.FIND_QUERY.value)

    schema = re.search(r"const SCHEMA = (\d+);", config_js)
    same("client document schema", schema and int(schema.group(1)), CLIENT_CONFIG_SCHEMA_VERSION)
    static = re.search(r'const STATIC_DOCUMENT = "([^"]+)";', config_js)
    same("manual_config file name", static and static.group(1), CLIENT_CONFIG_FILENAME)
    same("ClientField names", _keys(_block(config_js, "DEFAULTS")) - CONFIG_EXTRAS, {field.value for field in ClientField})
    read = set(re.findall(r"\bvalues\.(\w+)", config_js))
    same("ClientField names read", read, {field.value for field in ClientField})
    destructured = re.search(r"const \{(.*?)\} = body;", config_js)
    document_keys = {part.split(":")[0].strip() for part in destructured.group(1).split(",")} if destructured else set()
    same("client document keys", document_keys | set(re.findall(r"\bbody\.(\w+)", config_js)),
         {key.value for key in ClientDocumentKey})
    return problems


def _sources() -> tuple[str, str]:
    return ((JS / "reading_hints.js").read_text(encoding="utf-8"), (JS / "manual_config.js").read_text(encoding="utf-8"))


def test_every_mirrored_value_matches_its_python_owner() -> None:
    assert _mirror_problems(*_sources()) == []


@pytest.mark.parametrize(("script", "old", "new"), [
    ("hints", "const SCHEMA = 1;", "const SCHEMA = 2;"),
    ("hints", "{16}", "{15}"),
    ("hints", "        english_lead:", "        native:"),
    ("hints", '        rubric: "p.rubric",\n', ""),
    ("hints", '    const TITLE = "title";', '    const TITLE = "heading";'),
    ("hints", "value?.toc", "value?.tocs"),
    ("hints", "\\u3000]", "\\u3000\\ufeff]"),
    ("hints", "\\x1c-\\x20", "\\x20"),
    ("hints", 'const RESOURCE = "reading_hints.json";', 'const RESOURCE = "hints.json";'),
    ("hints", 'const FRAGMENT_DIRECTIVE = ":~:";', 'const FRAGMENT_DIRECTIVE = ":~";'),
    ("hints", 'const FRAGMENT_DIRECTIVE = ":~:";', 'const FRAGMENT_DIRECTIVE = ":~:text=";'),
    ("hints", 'const FIND_QUERY = "find-query";', 'const FIND_QUERY = "find_query";'),
    ("config", "const SCHEMA = 1;", "const SCHEMA = 2;"),
    ("config", "        available_languages: Object.freeze([]),\n", ""),
    ("config", "values.pilling_repeatable", "values.pilling"),
    ("config", "{config: values, fingerprint}", "{config: values, digest: fingerprint}"),
    ("config", 'const STATIC_DOCUMENT = "manual_config.json";', 'const STATIC_DOCUMENT = "config.json";'),
])
def test_negative_control_a_drifted_mirror_is_reported(script: str, old: str, new: str) -> None:
    hints_js, config_js = _sources()
    if script == "hints":
        assert old in hints_js
        hints_js = hints_js.replace(old, new, 1)
    else:
        assert old in config_js
        config_js = config_js.replace(old, new, 1)
    assert _mirror_problems(hints_js, config_js)


# (shown text, normalized) pairs: both halves of the contract run these (the browser half is
# test_reading_hints_browser.test_js_normalized_agrees_with_python_on_the_shared_fixtures).
NORMALIZATION_FIXTURES = (
    ("Máy\u00a0Ảnh [Camera]", "Máy Ảnh [Camera]"),          # NBSP is whitespace on both sides
    ("Máy\u2028Ảnh  [Camera]", "Máy Ảnh [Camera]"),         # LINE SEPARATOR too
    ("Máy\u0085Ảnh\u001c[Camera]", "Máy Ảnh [Camera]"),     # Python-only in \\s terms: the JS set includes them
    ("Máy\ufeffẢnh [Camera]", "Máy\ufeffẢnh [Camera]"),     # U+FEFF is JS \\s but not Python: kept
    ("  \tlead and trail\u3000 ", "lead and trail"),
)


@pytest.mark.parametrize(("shown", "expected"), NORMALIZATION_FIXTURES)
def test_the_normalization_contract_on_the_python_side(shown: str, expected: str) -> None:
    """The Python half of the contract; the browser half is in test_reading_hints_browser."""
    assert normalized(shown) == expected
