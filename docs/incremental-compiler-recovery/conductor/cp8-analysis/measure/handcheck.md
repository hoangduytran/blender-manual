# Hand checks of code_categories.py (revision 4eed7a177)

Tallies counted by hand from the listings below, then compared with the script's totals.

## 1. tools/resources/resource_names.py (73 lines)

Hand tally: blank 7,9,11,17,24,31,37,38,42,43,47,48,52,53,56,60,61,64,65,73 = 20; comment 12,18,25 = 3; docstring 1-6,40,45,50,55,67 = 11; import 8,10 = 2; constant 13-16,19-23,26-30,32-36,62,63 = 21; type_decl (StrEnum members) 57-59 = 3; def_header 39,44,49,66 = 4; class_header 54 = 1; executable 41,46,51,68-72 = 8. Sum 73 = physical. Matches script.

```
   1 docstring    | """Names shared by the resource preparation modules and their Sphinx hooks.
   2 docstring    | 
   3 docstring    | File and directory names are plain ``str`` constants, not enum members: they
   4 docstring    | are joined into paths, and a ``Path`` built from an enum member pickles a
   5 docstring    | reference to the enum class.
   6 docstring    | """
   7 blank        | 
   8 import       | from __future__ import annotations
   9 blank        | 
  10 import       | from enum import StrEnum
  11 blank        | 
  12 comment      | # Resource kinds: the output subdirectories Sphinx copies resources into.
  13 constant     | IMAGES_DIR = '_images'
  14 constant     | STATIC_DIR = '_static'
  15 constant     | RESOURCE_KINDS = (IMAGES_DIR, STATIC_DIR)
  16 constant     | MANUAL_IMAGES_DIR = 'images'          # manual/images and the historical locale/<lang>/images
  17 blank        | 
  18 comment      | # Bookkeeping files of a prepared resource root and its language outputs.
  19 constant     | LOCK_FILENAME = '.lock'
  20 constant     | SESSION_LOCK = '.stage6-session.lock'                # one integrated build or live session per root
  21 constant     | DIRECT_COMMON_FILENAME = '.direct-common.json'       # English resources addressed in shared/
  22 constant     | PREPARED_OVERRIDES_FILENAME = '.prepared-overrides.json'
  23 constant     | MANIFEST_SUFFIX = '.json'
  24 blank        | 
  25 comment      | # Generated assets other modules look at by name.
  26 constant     | DOCUMENTATION_OPTIONS_JS = 'documentation_options.js'
  27 constant     | TRANSLATIONS_JS = 'translations.js'
  28 constant     | PYGMENTS_CSS = 'pygments.css'
  29 constant     | OPENSEARCH_XML = 'opensearch.xml'
  30 constant     | OPENSEARCH_PAGENAME = 'opensearch'
  31 blank        | 
  32 constant     | TEMPLATE_NAME_SUFFIX = '_t'            # Sphinx static templates: <name>_t renders to <name>
  33 constant     | TEMPLATE_SUFFIXES = ('.jinja', TEMPLATE_NAME_SUFFIX)   # theme template sources, never copied as assets
  34 constant     | JSON_INDENT = 2                        # human-readable receipts and reports
  35 constant     | LANGUAGE_SEPARATORS = ','              # --languages accepts commas or spaces
  36 constant     | DEFAULT_FIXTURE_LANGUAGES = 'en,vi'    # --languages default of the preview commands
  37 blank        | 
  38 blank        | 
  39 def_header   | def shared_manifest_filename(kind: str) -> str:
  40 docstring    |     """``.images.json`` / ``.static.json``: the manifest of one shared resource kind."""
  41 executable   |     return '.' + kind.removeprefix('_') + MANIFEST_SUFFIX
  42 blank        | 
  43 blank        | 
  44 def_header   | def resource_key(kind: str, name: str) -> str:
  45 docstring    |     """``<kind>/<name>``: a resource's path relative to a language output."""
  46 executable   |     return kind + '/' + name
  47 blank        | 
  48 blank        | 
  49 def_header   | def split_languages(text: str) -> list[str]:
  50 docstring    |     """``"en,vi"`` or ``"en vi"`` as a list of codes."""
  51 executable   |     return text.replace(LANGUAGE_SEPARATORS, ' ').split()
  52 blank        | 
  53 blank        | 
  54 class_header | class ExtensionMetadataKey(StrEnum):
  55 docstring    |     """Keys of the metadata a Sphinx extension's ``setup`` returns."""
  56 blank        | 
  57 type_decl    |     VERSION = 'version'
  58 type_decl    |     PARALLEL_READ_SAFE = 'parallel_read_safe'
  59 type_decl    |     PARALLEL_WRITE_SAFE = 'parallel_write_safe'
  60 blank        | 
  61 blank        | 
  62 constant     | RESOURCE_EXTENSION_VERSION = '0.1'
  63 constant     | LATE_LISTENER_PRIORITY = 9999          # run after every other listener of the event
  64 blank        | 
  65 blank        | 
  66 def_header   | def extension_metadata() -> dict[str, object]:
  67 docstring    |     """A fresh metadata dictionary for the resource extensions (plain-string keys)."""
  68 executable   |     return {
  69 executable   |         ExtensionMetadataKey.VERSION.value: RESOURCE_EXTENSION_VERSION,
  70 executable   |         ExtensionMetadataKey.PARALLEL_READ_SAFE.value: True,
  71 executable   |         ExtensionMetadataKey.PARALLEL_WRITE_SAFE.value: True,
  72 executable   |     }
  73 blank        | 

blank=20, comment=3, docstring=11, import=2, all=0, constant=21, type_decl=3, decorator=0, def_header=4, class_header=1, executable=8 | sum=73 physical=73 unpainted=0
```

## 2. build_files/extensions/repeatable_record.py (51 lines)

Hand tally: docstring 1-9 and 18-41 = 33; blank 10,12,14,15 = 4; import 11,13 = 2; decorator 16 = 1; class_header 17 = 1; type_decl (dataclass fields) 42-51 = 10. Sum 51 = physical. Matches script.

```
   1 docstring    | """Immutable data model for the repeatable-record extension.
   2 docstring    | 
   3 docstring    | A :class:`RepeatableRecord` is one occurrence of an allowlisted, translatable
   4 docstring    | node (a title, term, reference, emphasis, …) captured from a translated build.
   5 docstring    | It is a pure value object: no docutils node references, small, and safely
   6 docstring    | picklable, so it persists in Sphinx's environment, and it round-trips through
   7 docstring    | the JSON of ``repeatable_json`` and the derived PO catalogue without dragging
   8 docstring    | the doctree along.
   9 docstring    | """
  10 blank        | 
  11 import       | from __future__ import annotations
  12 blank        | 
  13 import       | from dataclasses import dataclass
  14 blank        | 
  15 blank        | 
  16 decorator    | @dataclass(frozen=True, slots=True)
  17 class_header | class RepeatableRecord:
  18 docstring    |     """One captured occurrence of a repeatable translatable node.
  19 docstring    | 
  20 docstring    |     Attributes:
  21 docstring    |         docname: Sphinx docname, e.g. ``"addons/node_wrangler"``.
  22 docstring    |         source_path: Repo-relative RST path, e.g. ``"manual/addons/node_wrangler.rst"``.
  23 docstring    |         source_line: 1-based source line, or ``-1`` when the node carries none.
  24 docstring    |         node_tagname: docutils ``node.tagname`` (a :class:`RepeatableTag` value).
  25 docstring    |         msgid: The source (English) message — ``node.rawsource`` survives the
  26 docstring    |             i18n transform, so this is the original even on a translated build.
  27 docstring    |         msgstr: The resolved translated text, or ``""`` when untranslated or
  28 docstring    |             identical to the source.
  29 docstring    |         html_page: Served URL of the page, e.g. ``"/vi/addons/node_wrangler.html"``.
  30 docstring    |         section_id: Nearest enclosing section anchor (deep-link target), or ``""``.
  31 docstring    |         ordinal: Deterministic per-document traversal index; disambiguates two
  32 docstring    |             occurrences that share a source line.
  33 docstring    |         is_glossary: True when the node is a ``.. glossary::`` term. Glossary
  34 docstring    |             terms keep the English first and the translation in brackets (the
  35 docstring    |             reverse of body content); the flag lets a glossary view filter the
  36 docstring    |             shared inventory without a separate file.
  37 docstring    | 
  38 docstring    |     Notes:
  39 docstring    |         Stable identity is ``(docname, source_line, node_tagname, ordinal)``.
  40 docstring    |         There is no pickle-level dedup: one record per occurrence.
  41 docstring    |     """
  42 type_decl    |     docname: str
  43 type_decl    |     source_path: str
  44 type_decl    |     source_line: int
  45 type_decl    |     node_tagname: str
  46 type_decl    |     msgid: str
  47 type_decl    |     msgstr: str
  48 type_decl    |     html_page: str
  49 type_decl    |     section_id: str
  50 type_decl    |     ordinal: int
  51 type_decl    |     is_glossary: bool = False

blank=4, comment=0, docstring=33, import=2, all=0, constant=0, type_decl=10, decorator=1, def_header=0, class_header=1, executable=0 | sum=51 physical=51 unpainted=0
```

## 3. Synthetic edge cases (edge_fixture.py.txt, not from the repository)

Shows: a string first in an if-block is executable, not a docstring; a comment inside a literal is a comment; multi-line decorator and signature lines; multi-line non-doc string continuation takes its statement's category; one-line def counts as def_header (first token); bare annotation and Protocol body are type_decl; lowercase literal assignment at module level is constant (configuration rule), lowercase non-literal is executable.

```
   1 docstring    | """Module doc."""
   2 import       | import os
   3 all          | __all__ = ['f']
   4 executable   | log = os.getenv('X')
   5 constant     | table = {'a': 1,
   6 comment      |          # inline comment
   7 constant     |          'b': 2}
   8 executable   | if log:
   9 executable   |     """not a docstring"""
  10 constant     |     LIMIT = 3
  11 blank        | 
  12 blank        | 
  13 decorator    | @decorate(
  14 decorator    |     arg=1)
  15 def_header   | def f(a,
  16 def_header   |       b=2):  # trailing
  17 executable   |     text = """
  18 executable   | multi
  19 executable   | 
  20 executable   | line"""
  21 def_header   |     def g(): return 1
  22 type_decl    |     x: int
  23 executable   |     return text
  24 blank        | 
  25 blank        | 
  26 class_header | class P(Protocol):
  27 type_decl    |     def m(self) -> int: ...
  28 blank        | 
  29 blank        | 
  30 decorator    | @dataclass(frozen=True)
  31 class_header | class D:
  32 docstring    |     """Doc."""
  33 type_decl    |     name: str
  34 type_decl    |     size: int = 0
  35 def_header   |     def total(self):
  36 executable   |         return self.size
unpainted 0
```
