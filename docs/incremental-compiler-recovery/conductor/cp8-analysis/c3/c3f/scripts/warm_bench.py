#!/usr/bin/env python3
"""C3f measurement: the two element locators side by side, in one warm Sphinx process (Reduced Manual).

Loads the language's built environment from a disposable Reduced Manual build
root the way the prewarmed renderer does (the launcher's build-config
snapshot, the render tags, shared assets off) and never builds or writes.
Per translated document, with the production functions under test:

* bind: the table each locator binds from the published page
  (``native_occurrences`` with markers 0, ``marker_occurrences`` with
  markers 1), from the same captured occurrences, and the time each takes
  (this is the work ``MultiDocumentProof.confirm`` adds to every native
  render of a ticket document);
* cold: ``bind_published`` (markers only; what a page outside the pool costs);
* prepare: the locator-specific part of preparing a one-message save of a
  message both locators bind: two ``render_paragraph`` calls (paragraph
  table) against one ``marked_elements`` whole-document render (markers).

With --warm-only it times ``mihr_marker_render.warm`` (the prewarm the
markers add to the renderer's startup) once in a fresh process and exits.

Usage: locator_bench.py WORKTREE CHECKOUT LANG OUT.json [--repeat 7] [--prepare-repeat 25] [--warm-only]
"""

import argparse
import json
import os
from pathlib import Path
import statistics
import sys
import time


def pct(values, q):
    import math
    values = sorted(values)
    return values[max(0, math.ceil(q * len(values)) - 1)] if values else None


def stats(values):
    return dict(n=len(values), p50=round(pct(values, .5), 3), p95=round(pct(values, .95), 3),
                max=round(max(values), 3)) if values else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('worktree', type=Path)
    parser.add_argument('checkout', type=Path)
    parser.add_argument('lang')
    parser.add_argument('out', type=Path)
    parser.add_argument('--repeat', type=int, default=7)
    parser.add_argument('--prepare-repeat', type=int, default=25)
    parser.add_argument('--warm-only', action='store_true')
    opts = parser.parse_args()
    checkout = opts.checkout.resolve()
    if not (checkout / '.reduced-manual-owned').is_file():
        raise SystemExit('not a disposable Reduced Manual')
    sys.path[:0] = [str(opts.worktree / 'tools'), str(opts.worktree / 'build_files' / 'extensions')]
    os.environ['BF_BUILD_CONFIG'] = str(checkout / 'build' / 'tests' / '.build_config.json')
    from common.build_config import MultiLanguageBuildConfig
    from common.constants import ENV_LANGUAGE
    os.environ[ENV_LANGUAGE] = opts.lang
    from sphinx.application import Sphinx
    from sphinx.util.docutils import docutils_namespace, patch_docutils
    from translations.sphinx_ui import RENDER_TAGS

    config = MultiLanguageBuildConfig.from_json(os.environ['BF_BUILD_CONFIG'])
    record = config.for_language(opts.lang)
    started = time.perf_counter()
    with patch_docutils(config.source_dir), docutils_namespace():
        app = Sphinx(config.source_dir, config.source_dir, record.output_dir, record.doctree_dir, 'html',
                     parallel=1, confoverrides={'language': opts.lang, 'shared_assets_enabled': '0'},
                     tags=RENDER_TAGS, status=None, warning=open(os.devnull, 'w'))
        load_s = time.perf_counter() - started
        if opts.warm_only:
            from translations.mihr_marker_render import warm
            started = time.perf_counter()
            warm(app)
            first = time.perf_counter() - started
            started = time.perf_counter()
            warm(app)
            second = time.perf_counter() - started
            opts.out.write_text(json.dumps(dict(lang=opts.lang, app_load_s=round(load_s, 3),
                                                warm_ms=round(first * 1000, 2), warm_again_ms=round(second * 1000, 2))))
            return
        report = dict(lang=opts.lang, app_load_s=round(load_s, 3), fresh_env=app.fresh_env_used,
                      config_status=app.env.config_status, documents={})
        raise SystemExit("phase 2: --warm-only only")
    opts.out.write_text(json.dumps(report, indent=1, ensure_ascii=False))




if __name__ == "__main__":
    main()
