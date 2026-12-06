"""Resource-reference integrity of a built Manual (common.resource_integrity).

A tiny build tree is written by hand: en + vi output, a shared tree reached
through per-file symlinks, a nested page, a stylesheet with url(), and a
locale override. No Sphinx build runs.

Run: python3 -m pytest tests/build_config/test_resource_integrity.py -q
"""

from __future__ import annotations

from pathlib import Path

import pytest

from common.resource_integrity import (  # noqa: E402
    _References,
    _references,
    check_language,
    check_overrides,
    compare_resolution,
    resolution_map,
)

GOOD_PAGE = """<html lang="{lang}"><head>
<link rel="stylesheet" href="{up}_static/style.css?v=1">
<script src="{up}_static/documentation_options.js"></script>
<script src="https://example.org/remote.js"></script>
</head><body>
<img src="{up}_images/shot.png" srcset="{up}_images/shot.png 1x, {up}_images/shot@2x.png 2x" alt="">
<a href="{up}other.html">a page link is not a resource</a>
<div style="background: url('{up}_images/shot.png')"></div>
</body></html>"""


@pytest.fixture
def build(tmp_path: Path) -> Path:
    root = tmp_path / "build"
    shared = root / "shared"
    (shared / "_images").mkdir(parents=True)
    for name in ("shot.png", "shot@2x.png", "bg.png"):
        (shared / "_images" / name).write_bytes(name.encode())
    (shared / "_static").mkdir()
    (shared / "_static" / "style.css").write_text("body { background: url(bg.png) } @import 'base.css';")
    (shared / "_static" / "base.css").write_text("")
    (shared / "_static" / "bg.png").write_bytes(b"bg")
    for lang in ("en", "vi"):
        out = root / lang
        for sub in ("_images", "_static"):
            (out / sub).mkdir(parents=True)
            for f in (shared / sub).iterdir():
                (out / sub / f.name).symlink_to(f)
        (out / "_static" / "documentation_options.js").write_text(f"var X = {{ LANGUAGE: '{lang}' }};")
        (out / "index.html").write_text(GOOD_PAGE.format(lang=lang, up=""))
        (out / "a" / "b").mkdir(parents=True)
        (out / "a" / "b" / "deep.html").write_text(GOOD_PAGE.format(lang=lang, up="../../"))
    return root


def kinds(build: Path, lang: str) -> dict[str, int]:
    return check_language(build, lang, ["en", "vi"]).counts()


def test_a_correct_build_resolves_every_local_reference(build: Path) -> None:
    report = check_language(build, "vi", ["en", "vi"])
    assert report.findings == []
    # per page: css, js, img src, 2 srcset, style url = 6; css: url + @import = 2 (stylesheet checked once)
    assert (report.pages, report.references, report.resolved) == (2, 14, 14)


@pytest.mark.parametrize("damage, kind", [
    (lambda b: (b / "shared" / "_images" / "shot@2x.png").unlink(), "broken_symlink"),
    (lambda b: (b / "vi" / "_images" / "shot.png").unlink(), "missing"),
    (lambda b: (b / "shared" / "_static" / "bg.png").unlink(), "missing"),            # referenced from CSS
    (lambda b: _relink(b / "vi" / "_images" / "shot.png", b.parent / "outside.png"), "escapes_permitted_roots"),
    (lambda b: _relink(b / "vi" / "_images" / "shot.png", b / "scratch" / "shot.png"), "escapes_permitted_roots"),
    (lambda b: _relink(b / "vi" / "_images" / "shot.png", b / "en" / "_static" / "documentation_options.js"),
     "cross_language"),
    (lambda b: (b / "vi" / "_static" / "documentation_options.js").write_text("LANGUAGE: 'en'"),
     "wrong_language_setting"),
    (lambda b: _edit(b / "vi" / "index.html", "_images/shot.png\"", "/Volumes/x/shot.png\""), "machine_path"),
], ids=["shared-broken-symlink", "missing", "shared-missing-from-css", "escapes", "escapes-to-build-sibling",
        "cross-language", "language-setting",
        "machine-path"])
def test_each_defect_is_reported(build: Path, damage, kind: str, request) -> None:
    damage(build)
    assert kind in kinds(build, "vi")
    shared_damage = kind in ("broken_symlink", "missing") and "shared" in request.node.callspec.id
    assert kinds(build, "en") == {} or shared_damage                 # English untouched unless a shared file broke


def _relink(link: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"x") if not target.exists() else None
    link.unlink()
    link.symlink_to(target)


def _edit(page: Path, old: str, new: str) -> None:
    page.write_text(page.read_text().replace(old, new, 1))


def test_overrides_are_served_by_their_language_only(build: Path, tmp_path: Path) -> None:
    project = tmp_path / "project"
    override = project / "locale" / "vi" / "_images" / "shot.png"
    override.parent.mkdir(parents=True)
    override.write_bytes(b"vi screenshot")
    assert [f.kind for f in check_overrides(build, project, ["en", "vi"])] == ["override_not_applied"]
    (build / "vi" / "_images" / "shot.png").unlink()
    (build / "vi" / "_images" / "shot.png").write_bytes(b"vi screenshot")
    assert check_overrides(build, project, ["en", "vi"]) == []
    (build / "shared" / "_images" / "shot.png").write_bytes(b"vi screenshot")   # written through the shared tree
    assert [(f.kind, f.language) for f in check_overrides(build, project, ["en", "vi"])] == [("override_leaked", "en")]


def test_two_builds_are_compared_reference_by_reference(build: Path, tmp_path: Path) -> None:
    before = resolution_map(build, "vi")
    assert compare_resolution(before, before)["counts"] == [0, 0, 0]
    (build / "shared" / "_images" / "shot.png").write_bytes(b"new bytes")
    diff = compare_resolution(resolution_map(build, "vi"), before)
    # one key per (page, reference): index.html and a/b/deep.html each reference the image once
    assert diff["counts"] == [0, 0, 2] and ("index.html", "_images/shot.png") in diff["different_bytes"]


EDGE_PAGE = """<html lang="vi"><body>
<img src="_images/my%20shot.png?v=3#part">
<img srcset="_images/my%20shot.png?w=1 1x, ../shared/_images/shot.png#x 2x">
<img src="icons.svg#tool">
<img src="data:image/png;base64,AAAA">
<img src="http://example.org/a.png"><script src="//cdn.example.org/x.js"></script>
<a href="missing.html">navigation</a><a href="#top">fragment</a>
<!-- <img src="commented-out.png"> -->
<script>document.write('<img src="written-by-script.png">');</script>
<span style="background: url('_images/my%20shot.png')">styled</span>
</body></html>"""


def test_encoded_names_queries_fragments_and_the_shared_root_resolve(build: Path) -> None:
    (build / "shared" / "_images" / "my shot.png").write_bytes(b"spaced")
    (build / "vi" / "_images" / "my shot.png").symlink_to(build / "shared" / "_images" / "my shot.png")
    (build / "vi" / "icons.svg").write_text("<svg/>")
    (build / "vi" / "edge.html").write_text(EDGE_PAGE)
    report = check_language(build, "vi", ["en", "vi"])
    assert report.findings == []
    # the 5 local references of edge.html; remote, data, links, comments and script bodies skipped
    assert report.references == 14 + 5


def test_each_finding_names_its_page(build: Path) -> None:
    (build / "vi" / "edge.html").write_text('<html lang="vi"><img src="a/missing.png"></html>')
    [finding] = check_language(build, "vi", ["en", "vi"]).findings
    assert (finding.kind, finding.page, finding.reference) == ("missing", "edge.html", "a/missing.png")


ORACLE_PAGES = {
    "quoted-gt": '<img alt="a > b" src="x.png"><img title=\'c>d\' srcset="y.png 1x, z.png 2x">',
    "raw-text": '<textarea><img src="no1.png"></textarea><title><img src="no2.png"></title>'
                '<iframe src="https://e.org/v"><img src="no3.png"></iframe><style>a{}</style><img src="yes.png">',
    "script-body": '<script>var s = "<img src=no.png>";</script><script src="s.js"></script><img src="after.png">',
    "comment": '<!-- <img src="no.png"> --><IMG SRC="UPPER.png"><Link rel=stylesheet href=a.css>',
    "style": '<div class="x" style="background:url(\'bg.png\')"><p data-x="style=url(no.png)">t</p></div>'
             '<span title="a>b" style="mask: url(m.svg#i)">s</span>',
    "svg": '<svg><image href="i.png"/><image xlink:href="j.png"></image></svg><object data="o.svg"></object>',
    "media": '<video src="v.mp4" poster="p.png"><source src="v.webm"><track src="t.vtt"></video><embed src="e.swf">',
}


@pytest.mark.parametrize("page", ORACLE_PAGES.values(), ids=list(ORACLE_PAGES))
def test_the_prefilter_finds_exactly_what_the_full_parser_finds(page: str) -> None:
    oracle = _References()
    oracle.feed(f'<html lang="vi"><body><nav>{"<li><a href=p.html>p</a></li>" * 50}</nav>{page}</body></html>')
    fast = _references(f'<html lang="vi"><body><nav>{"<li><a href=p.html>p</a></li>" * 50}</nav>{page}</body></html>')
    assert (fast.urls, fast.html_lang) == (oracle.urls, oracle.html_lang)
    assert oracle.urls, "the page must hold references"
