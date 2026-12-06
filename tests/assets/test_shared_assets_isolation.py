"""Language isolation of shared assets, checked on real en + vi Sphinx builds.

Each build is a separate ``sphinx-build`` process over the two-language fixture
project in ``sphinx_fixture``. The checks read what a static file server (or a
browser opening the files directly) would get: resolved paths and real bytes.

Run: python3 -m pytest tests/assets/test_shared_assets_isolation.py -q
"""

from __future__ import annotations

import hashlib
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import sphinx_fixture as fx  # noqa: E402

_TOOLS = Path(__file__).resolve().parents[2] / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

from common.constants import SHARED_ASSETS_LANGUAGE_STATIC_FILES  # type: ignore[import-not-found]  # noqa: E402

ORDERS = {
    "en_vi": ("en", "vi"),
    "vi_en": ("vi", "en"),
    "vi_vi_en": ("vi", "vi", "en"),
    "en_vi_en": ("en", "vi", "en"),
    "vi_en_vi": ("vi", "en", "vi"),
}
LANGUAGE_OWNED = {fx.VI_OVERRIDDEN_PNG, fx.VI_ONLY_PNG, fx.VI_THEME_JS, fx.VI_ONLY_JS}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture(scope="module", params=list(ORDERS))
def built(request, tmp_path_factory) -> Path:
    root = fx.make_project(tmp_path_factory.mktemp(request.param))
    for lang in ORDERS[request.param]:
        fx.build(root, lang)
    return root


def _shared(root: Path) -> Path:
    return (root / "build" / "shared").resolve()


def _in_shared(root: Path, rel: str) -> bool:
    return (root / "build" / rel).resolve().is_relative_to(_shared(root))


@pytest.mark.parametrize("name", sorted(SHARED_ASSETS_LANGUAGE_STATIC_FILES))
def test_generated_language_files_stay_per_language(built: Path, name: str) -> None:
    for lang in fx.LANGS:
        path = built / "build" / lang / "_static" / name
        if not path.exists():
            continue  # e.g. translations.js only for a translated language
        assert not path.is_symlink() and not _in_shared(built, f"{lang}/_static/{name}")
    assert not (_shared(built) / "_static" / name).exists()


def test_documentation_options_carry_their_own_language(built: Path) -> None:
    for lang in fx.LANGS:
        text = fx.read(built, f"{lang}/_static/documentation_options.js").decode()
        assert f"LANGUAGE: '{lang}'" in text


def test_shared_tree_holds_no_language_owned_bytes(built: Path) -> None:
    owned = {_sha(data) for data in LANGUAGE_OWNED}
    leaked = [p for p in _shared(built).rglob("*") if p.is_file() and _sha(p.read_bytes()) in owned]
    assert leaked == []


def _linked_languages(root: Path) -> tuple[str, ...]:
    """Languages expected to link into build/shared: English, and a language last built after English.

    Only English writes build/shared (owner decision 2026-12-06). A language built
    before English finds no shared copy and keeps its own files until its next build.
    """
    order = ORDERS[root.name.rstrip("0123456789")]
    return tuple(lang for lang in fx.LANGS
                 if lang == "en" or max(i for i, x in enumerate(order) if x == lang) > order.index("en"))


def test_images_shared_overridden_added_and_missing(built: Path) -> None:
    for lang in fx.LANGS:
        assert fx.read(built, f"{lang}/_images/shared.png") == fx.SHARED_PNG
        assert _in_shared(built, f"{lang}/_images/shared.png") is (lang in _linked_languages(built))
    assert fx.read(built, "en/_images/overridden.png") == fx.EN_OVERRIDDEN_PNG
    assert _in_shared(built, "en/_images/overridden.png")
    assert fx.read(built, "vi/_images/overridden.png") == fx.VI_OVERRIDDEN_PNG
    assert not _in_shared(built, "vi/_images/overridden.png")
    assert fx.read(built, "vi/_images/vi_only.png") == fx.VI_ONLY_PNG
    assert not (built / "build" / "en" / "_images" / "vi_only.png").exists()


def test_static_shared_overridden_added_and_fallback(built: Path) -> None:
    # English produces build/shared: its own _static stays real, and shared holds its bytes.
    assert fx.read(built, "en/_static/theme.js") == fx.THEME_JS
    assert not _in_shared(built, "en/_static/theme.js")
    assert fx.read(built, "shared/_static/theme.js") == fx.THEME_JS
    assert fx.read(built, "vi/_static/theme.js") == fx.VI_THEME_JS
    assert not _in_shared(built, "vi/_static/theme.js")
    assert fx.read(built, "vi/_static/vi_only.js") == fx.VI_ONLY_JS
    assert not (built / "build" / "en" / "_static" / "vi_only.js").exists()
    for lang in fx.LANGS:  # language-independent Sphinx files: shared copy, else the language's own
        assert fx.read(built, f"{lang}/_static/doctools.js")
        assert _in_shared(built, f"{lang}/_static/doctools.js") is (
            lang != "en" and lang in _linked_languages(built))


class _Refs(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.urls: list[str] = []

    def handle_starttag(self, tag, attrs) -> None:
        for key, value in attrs:
            if key in ("src", "href") and value and value.startswith(("_images/", "_static/")):
                self.urls.append(value.split("?")[0])


def test_html_references_are_relative_and_resolve_without_a_server(built: Path) -> None:
    for lang in fx.LANGS:
        parser = _Refs()
        parser.feed((built / "build" / lang / "index.html").read_text(encoding="utf-8"))
        assert any(url.startswith("_images/") for url in parser.urls)
        missing = {url for url in parser.urls if not (built / "build" / lang / url).is_file()}
        assert missing == ({"_static/vi_only.js"} if lang == "en" else set())


def test_vi_change_leaves_en_untouched(tmp_path: Path) -> None:
    root = fx.make_project(tmp_path)
    fx.build(root, "en")
    fx.build(root, "vi")
    before = {k: v for k, v in fx.resolved(root).items() if k.startswith("en/")}
    (root / "locale/vi/_images/overridden.png").write_bytes(fx.PNG + b"overridden-vi-2")
    (root / "locale/vi/_static/theme.js").write_bytes(b"/* theme vi 2 */\n")
    fx.build(root, "vi")
    assert {k: v for k, v in fx.resolved(root).items() if k.startswith("en/")} == before
    assert fx.read(root, "vi/_images/overridden.png") == fx.PNG + b"overridden-vi-2"
    assert fx.read(root, "vi/_static/theme.js") == b"/* theme vi 2 */\n"
