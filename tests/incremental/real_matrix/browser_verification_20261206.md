# A3 browser verification — chain F (Find on) after case 14r, 2026-12-06

Build: `chainF/build` (tools 06182a0ee; the same source and PO state as the clean reference of 14r, HTML byte-identical to it).
Browser: the Claude desktop built-in browser. Measurements come from the page itself (`naturalWidth`/`naturalHeight`, `document.styleSheets[].cssRules`, Resource Timing `responseStatus`, SHA-1 of each fetched image via `crypto.subtle`).

## Through the custom server (`tools/serve_docs.py --port 8093 --no-incremental --no-search-html-rebuild`)

The preview launcher (`preview_start`) hung in Python start-up (`getpath_readlines`, 0 % CPU, never listened), probably on file access to the external volume. It was stopped, and the same command was started from the shell instead.

| Page | Images (broken) | Stylesheets (rules) | Failed requests | Notes |
|---|---|---|---|---|
| vi `modeling/meshes/uv/editing.html` | 6 (0) | 7 + 2 inline, all with rules | `version_switch.js` 404 only | prev/next present; sidebar 2,441 links; translations.js locale `vi`; **DOCUMENTATION_OPTIONS.LANGUAGE = 'en'** (B1) |
| en `modeling/meshes/uv/editing.html` | 6 (0) | 7, all with rules | `version_switch.js` 404 only | LANGUAGE `en` |
| vi `compositing/types/utilities/rotation/align_rotation_to_vector.html` (4 levels deep) | 2 (0): logo SVG 208x60, `.webp` 185x257 | 7 | `version_switch.js` 404 only | `../../../../` paths resolve; prev/next `axes_to_rotation.html` / `index.html`; theme toggle and ClipboardJS present; LANGUAGE `en` (B1) |
| en, same deep page | 2 (0) | 7 | `version_switch.js` 404 only | LANGUAGE `en` |
| vi `editors/video_sequencer/introduction.html` | 3 (0): SVG 2159x1316 and 4458x1961 drawn at 368 px | | `version_switch.js` 404 only | SVG responses 200 |
| vi `interface/window_system/introduction.html` | 3 (0) | | | localized `.webp` 1879x1056, `image/webp` |

The `version_switch.js` 404 is by design: `serve_docs.py` blocks it, so that the remote `versions.json` is not fetched, and injects a local switcher. The file exists on disk and resolves; under plain static serving it loads with 200.

Image bytes served (SHA-1 of the browser fetch vs the files on disk):

| Image | vi served | en served | Expected |
|---|---|---|---|
| `addons_import-export_mesh-uv-layout_uv-editor.png` | b66cd6278ab5 | 3536590c701a | vi = `locale/vi/_images` override (b66cd6278ab5), en = source (3536590c701a) |
| `addons_import-export_mesh-uv-layout_export-panel.png` | 6ceb91c4ae1f | 5de8ca2c2512 | vi = override (6ceb91c4ae1f), en = source (5de8ca2c2512) |
| `addons_import-export_mesh-uv-layout_export.png` (shared, changed in 10r) | b66cd6278ab5 | b66cd6278ab5 | shared source after 10r (same bytes for both languages) |
| `interface_window-system_introduction_default-startup.webp` | c5ca8acd8921 | 8da48fe42e9c (on disk) | vi = override (c5ca8acd8921), en = source (8da48fe42e9c) |

Screenshots confirmed the images drawn on screen: the UV images and the vi export-panel override in the "Tính Chất" section.

## Static, without the custom server (`python3 -m http.server 8094 --directory chainF/build`)

The built-in browser refuses `file://` URLs in this session, so a plain static file server (no injection, no blocking) stands in for "static HTML"; the filesystem view of `file://` is covered by the resource validator, which resolves every reference through the filesystem and its symlinks.

| Page | Images (broken) | Failed requests | Notes |
|---|---|---|---|
| vi deep page (above) | 2 (0) | none | `version_switch.js` 200; 7 stylesheets with rules; theme toggle and ClipboardJS present; prev/next present; LANGUAGE `en` (B1) |
| en `modeling/meshes/uv/editing.html` | 6 (0), dimensions as through the custom server | none | |
| vi `editors/video_sequencer/introduction.html` | 3 (0), both SVGs drawn | none | |

No console errors.

Both preview servers (8093, 8094) were stopped afterwards; port 8000 (pid 98444) was never touched.
