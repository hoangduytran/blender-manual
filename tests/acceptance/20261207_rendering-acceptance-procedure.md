# 2026-12-07 — Rendering acceptance procedure (static output vs Manual server)

Owner rule (2026-12-07, permanent): a rendering test states which tier it covers. Server-injected
features must never be judged from a static serve, and a static serve must never be taken as proof
of Manual-server functionality.

| Tier | What serves the pages | What it proves | What it cannot show |
|---|---|---|---|
| **1. Static output** | a plain static server (`python3 -m http.server --directory build`) or `file://` | the generated HTML works on its own: images, stylesheets, scripts, relative paths, symlinked shared resources, `LANGUAGE`, dark-mode CSS, image viewer | anything `serve_docs.py` adds per request |
| **2. Manual server** | `tools/launcher.py serve` → `tools/serve_docs.py` | tier 1 through the real server, plus its request-time features | — |

Features that exist **only in tier 2** (added per request by `tools/serve_docs.py`, never written into
the HTML files):
- **REPEAT pills**: `make_repeatable_pills()` (`tools/serve_repeatable.py`) injects the pill payload
  (`#repeatable-pills-data`, built from `build/<lang>/repeatable.po`) and `serve_repeatable.js`
  before `</body>`, for every language except English. The script renders `.i18n-en-hint` pills.
- the local language and version switcher (the upstream `version_switch.js` request returns 204);
- the Find overlay (when Find is on) and live reload.

Automated coverage of the tier-2 contract (no browser): `tests/repeatable/test_serve_docs_pills.py`
(a vi page gets pills at request time, an en page never does, the file on disk never contains them).

## Pages (both languages, same path)

| Page | Covers |
|---|---|
| `modeling/meshes/uv/editing.html` | **REPEAT pills together with two localized image overrides** (`addons_import-export_mesh-uv-layout_*.png`) |
| `interface/window_system/introduction.html` | localized WebP override, pills |
| `video_editing/edit/montage/strips/introduction.html` | SVG images |
| `interface/controls/nodes/types/utilities/closure/evaluate_closure.html` | deep page (8 levels), WebP |
| `advanced/scripting/addon_tutorial.html` | syntax-highlighted code (dark mode) |
| `modeling/meshes/uv/tools/grab.html` | common screenshots, image viewer |

## Running it

Run `tests/acceptance/rendering_probe.js` in each page (built-in browser `javascript_tool`, a
console, or an automation tool's evaluate). Fetch the image bytes separately and compare them with
their sources: a vi override must equal `locale/vi/_images/<name>`, every other image (and every en
image) its source under `manual/`.

## Pass criteria

Both tiers, both languages:
- `imagesNotDecoded` and `imagesWithoutBox` empty; image bytes as above;
- `unreadableSheets` 0; `non200` empty except for the expected `version_switch.js 204`
  in tier 2;
- `language` equals the page's language;
- on the code page `darkHighlight.differs` is true;
- `imageViewerTriggers` > 0 on pages with figures;
- no console errors on the page load itself.

REPEAT pills:
- **tier 2, vi:** `pillPayload` true, `visiblePills` > 0, `pillStyle.display` `inline-block`,
  `pillStyle.borderRadius` a pill radius (currently `999px`), `pillStyle.fontSizePx` smaller than
  `parentFontSizePx`; on `modeling/meshes/uv/editing.html` this must hold together with both image
  overrides served; plus a screenshot that shows pills and a localized image on screen;
- **tier 2, en:** `pillPayload` false and `pills` 0;
- **tier 1, both languages:** `pills` 0. Correct and expected; it is not a failure.

Record the tier in every result table and screenshot caption.
