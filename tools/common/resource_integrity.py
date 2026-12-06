"""Do the local resources a built Manual references exist, and belong to the right language?

Feature-neutral and read-only: it inspects ``<build_root>/<lang>/`` after any
build (full or incremental, with or without shared assets) and never writes.

References inspected, per HTML page
    ``img``/``source`` ``src`` and ``srcset``, ``script src``, ``link href``,
    ``video``/``audio`` ``src``/``poster``, ``object data``, ``embed src``,
    SVG ``image href``/``xlink:href``, and ``url()`` in ``style`` attributes;
    then ``url()`` and ``@import`` inside every referenced local stylesheet.
    Links between pages (``a href``) are not resources and are not inspected.

What each reference must satisfy (a :class:`Finding` otherwise)
    missing             the target does not exist (a broken symlink counts as
                        ``broken_symlink`` instead)
    broken_symlink      the path is a symlink whose destination is gone
    unreadable          it exists but cannot be read
    escapes_permitted_roots
                        it resolves (through symlinks) outside both
                        ``<build_root>/<lang>`` and the shared root
                        ``<build_root>/shared``: a scratch tree, a worktree,
                        the live checkout, another build folder ...
    machine_path        the reference itself is an absolute filesystem path
                        or ``file:`` URL
    cross_language      it resolves into another language's output directory

Not resources, never reported: remote URLs (``http:``, ``https:``, ``//``),
``data:``/``mailto:``/``javascript:`` URLs, fragment-only references and page
links. A query string or fragment is ignored and a percent-encoded path is
decoded before the file is looked up.

Language checks, per language
    ``wrong_language_setting``: ``<html lang>`` or the ``LANGUAGE`` of the
    ``documentation_options.js`` a page loads is not this language.
    ``override_not_applied`` / ``override_leaked``: a file under
    ``locale/<lang>/_images`` or ``_static`` must be what that language serves
    at the same path, and no other language may serve those bytes instead of
    its shared or own copy.

:func:`resolution_map` gives ``{(page, reference): sha1 of the bytes served}``
so a clean and an incremental build can be compared reference by reference.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

RESOURCE_ATTRS: dict[str, tuple[str, ...]] = {
    "img": ("src", "srcset"), "source": ("src", "srcset"), "script": ("src",), "link": ("href",),
    "video": ("src", "poster"), "audio": ("src",), "object": ("data",), "embed": ("src",),
    "image": ("href", "xlink:href"), "input": ("src",), "track": ("src",),
}
CSS_URL = re.compile(r"""url\(\s*(['"]?)([^'")]+)\1\s*\)""")
CSS_IMPORT = re.compile(r"""@import\s+(['"])([^'"]+)\1""")
DOC_OPTIONS_LANGUAGE = re.compile(r"""LANGUAGE:\s*['"]([^'"]*)['"]""")
# Only tags that can carry a resource reach the HTML parser: a page's navigation
# tree alone holds thousands of tags. The parser's own reading is kept: comments
# and the bodies of its raw-text elements (script, style, iframe, textarea, title
# ...) are dropped first, and a quoted attribute value may contain ">".
_ATTRS = r"""(?:[^>"']|"[^"]*"|'[^']*')*?"""
_RAW_TEXT = (*HTMLParser.CDATA_CONTENT_ELEMENTS, *getattr(HTMLParser, "RCDATA_CONTENT_ELEMENTS", ()))
_NOT_MARKUP = re.compile(r"<!--.*?-->|(<(%s)\b%s>).*?</\2\s*>" % ("|".join(_RAW_TEXT), _ATTRS), re.S | re.I)
_RESOURCE_TAG = re.compile(r"<(%s)\b%s>|<([a-zA-Z][\w:-]*)\s(?=%s\bstyle\s*=)%s>" % (
    "|".join(("html", *RESOURCE_ATTRS)), _ATTRS, _ATTRS, _ATTRS), re.I)
MACHINE_PREFIXES = ("/Users/", "/Volumes/", "/private/", "/tmp/", "/var/", "/home/", "/opt/")
OVERRIDE_SUBDIRS = ("_images", "_static")
SHARED_ROOT = "shared"      # <build_root>/shared: the one permitted root besides the language's own


@dataclass(frozen=True)
class Finding:
    kind: str
    language: str
    page: str          # relative to <build_root>/<lang>/ (or the stylesheet that holds the reference)
    reference: str
    detail: str = ""


@dataclass
class Report:
    language: str
    references: int = 0
    resolved: int = 0
    pages: int = 0
    findings: list[Finding] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        return dict(Counter(f.kind for f in self.findings))


def _references(html: str) -> _References:
    parser = _References()
    stripped = _NOT_MARKUP.sub(lambda m: f"{m.group(1)}</{m.group(2)}>" if m.group(1) else "", html)
    # Each tag closed again: the parser reads what follows an open raw-text element
    # as text. A stray end tag is ignored.
    parser.feed("".join(f"{m.group(0)}</{m.group(1) or m.group(2)}>" for m in _RESOURCE_TAG.finditer(stripped)))
    return parser


class _References(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.urls: list[tuple[str, str]] = []      # (where, url)
        self.html_lang: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value for name, value in attrs if value is not None}
        if tag == "html":
            self.html_lang = values.get("lang")
        for name in RESOURCE_ATTRS.get(tag, ()):
            value = values.get(name)
            if value is None:
                continue
            if name == "srcset":
                self.urls += [(f"{tag}[srcset]", part.strip().split()[0]) for part in value.split(",") if part.strip()]
            else:
                self.urls.append((f"{tag}[{name}]", value))
        style = values.get("style")
        if style:
            self.urls += [(f"{tag}[style]", m.group(2)) for m in CSS_URL.finditer(style)]


def local_path(reference: str) -> str | None:
    """The filesystem part of a local reference, or None for remote/fragment/data/inline URLs."""
    ref = reference.strip()
    if not ref or ref.startswith(("#", "data:", "mailto:", "javascript:", "//", "about:")):
        return None
    parts = urlsplit(ref)
    if parts.scheme and parts.scheme != "file":
        return None
    return unquote(parts.path) or None


def _check(target_ref: str, base: Path, build_root: Path, lang_dirs: dict[str, Path], lang: str,
           page: str, report: Report) -> Path | None:
    """Resolve one reference from *base*; record a finding or return the resolved file."""
    report.references += 1
    path = local_path(target_ref)
    if target_ref.startswith("file:") or (path and path.startswith(MACHINE_PREFIXES)):
        report.findings.append(Finding("machine_path", lang, page, target_ref))
        return None
    if path is None:
        report.references -= 1           # remote or inline: not a local resource
        return None
    candidate = (lang_dirs[lang] / path.lstrip("/")) if path.startswith("/") else (base / path)
    if candidate.is_symlink() and not candidate.exists():
        report.findings.append(Finding("broken_symlink", lang, page, target_ref, os.readlink(candidate)))
        return None
    if not candidate.exists():
        report.findings.append(Finding("missing", lang, page, target_ref))
        return None
    real = candidate.resolve()
    for other, other_dir in lang_dirs.items():
        if other != lang and real.is_relative_to(other_dir):
            report.findings.append(Finding("cross_language", lang, page, target_ref, str(real.relative_to(build_root))))
            return None
    if not any(real.is_relative_to(root) for root in (lang_dirs[lang], build_root / SHARED_ROOT)):
        report.findings.append(Finding("escapes_permitted_roots", lang, page, target_ref, str(real)))
        return None
    if not os.access(real, os.R_OK):
        report.findings.append(Finding("unreadable", lang, page, target_ref))
        return None
    report.resolved += 1
    return real


def check_language(build_root: Path, lang: str, languages: Sequence[str]) -> Report:
    """Every local resource reference of ``<build_root>/<lang>/**/*.html`` and its stylesheets."""
    build_root = build_root.resolve()
    lang_dirs = {code: (build_root / code).resolve() for code in {*languages, lang} if (build_root / code).is_dir()}
    out_dir = build_root / lang
    report = Report(lang)
    stylesheets: dict[Path, str] = {}
    doc_options: dict[Path, str | None] = {}
    for page_path in sorted(out_dir.rglob("*.html")):
        page = str(page_path.relative_to(out_dir))
        parser = _references(page_path.read_text(encoding="utf-8", errors="replace"))
        report.pages += 1
        if parser.html_lang is not None and parser.html_lang != lang:
            report.findings.append(Finding("wrong_language_setting", lang, page, "<html lang>", parser.html_lang))
        for _where, url in parser.urls:
            real = _check(url, page_path.parent, build_root, lang_dirs, lang, page, report)
            if real is None:
                continue
            if real.suffix == ".css":
                stylesheets.setdefault(real, page)
            if real.name == "documentation_options.js":
                if real not in doc_options:
                    m = DOC_OPTIONS_LANGUAGE.search(real.read_text(encoding="utf-8", errors="replace"))
                    doc_options[real] = m.group(1) if m else None
                if doc_options[real] not in (None, lang):
                    report.findings.append(Finding("wrong_language_setting", lang, page, url,
                                                   f"documentation_options.js LANGUAGE={doc_options[real]!r}"))
    for css, page in stylesheets.items():
        text = css.read_text(encoding="utf-8", errors="replace")
        for m in (*CSS_URL.finditer(text), *CSS_IMPORT.finditer(text)):
            _check(m.group(2), css.parent, build_root, lang_dirs, lang, f"{css.name} (via {page})", report)
    return report


def check_overrides(build_root: Path, project_root: Path, languages: Sequence[str]) -> list[Finding]:
    """``locale/<lang>/_images|_static`` overrides are served by their language and by no other."""
    findings: list[Finding] = []
    for lang in languages:
        for sub in OVERRIDE_SUBDIRS:
            root = project_root / "locale" / lang / sub
            if not root.is_dir():
                continue
            for override in sorted(p for p in root.rglob("*") if p.is_file() and not p.name.startswith(".")):
                rel = override.relative_to(root)
                wanted = override.read_bytes()
                served = build_root / lang / sub / rel
                if served.is_file() and served.read_bytes() != wanted:
                    findings.append(Finding("override_not_applied", lang, f"{sub}/{rel}", str(rel)))
                for other in languages:
                    theirs = build_root / other / sub / rel
                    if other != lang and theirs.is_file() and theirs.read_bytes() == wanted \
                            and not (project_root / "locale" / other / sub / rel).is_file():
                        findings.append(Finding("override_leaked", other, f"{sub}/{rel}", str(rel),
                                                f"serves {lang}'s override"))
    return findings


def resolution_map(build_root: Path, lang: str) -> dict[tuple[str, str], str]:
    """``{(page, reference): sha1 of what it serves}`` for references that resolve."""
    out_dir = build_root / lang
    result: dict[tuple[str, str], str] = {}
    digests: dict[Path, str] = {}
    for page_path in sorted(out_dir.rglob("*.html")):
        parser = _references(page_path.read_text(encoding="utf-8", errors="replace"))
        for _where, url in parser.urls:
            path = local_path(url)
            if path is None or path.startswith(MACHINE_PREFIXES):
                continue
            target = (out_dir / path.lstrip("/")) if path.startswith("/") else page_path.parent / path
            if target.is_file():
                real = target.resolve()
                if real not in digests:
                    digests[real] = hashlib.sha1(real.read_bytes()).hexdigest()
                result[(str(page_path.relative_to(out_dir)), url)] = digests[real]
    return result


def compare_resolution(a: dict[tuple[str, str], str], b: dict[tuple[str, str], str]) -> dict[str, list]:
    """References present in one build only, and references serving different bytes."""
    return {"only_first": sorted(a.keys() - b.keys())[:50], "only_second": sorted(b.keys() - a.keys())[:50],
            "different_bytes": sorted(k for k in a.keys() & b.keys() if a[k] != b[k])[:50],
            "counts": [len(a.keys() - b.keys()), len(b.keys() - a.keys()),
                       sum(1 for k in a.keys() & b.keys() if a[k] != b[k])]}


def iter_findings(reports: Iterable[Report]) -> Iterator[Finding]:
    for report in reports:
        yield from report.findings
