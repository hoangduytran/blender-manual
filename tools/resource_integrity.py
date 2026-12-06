"""Check the resource references of a built Manual (see common.resource_integrity).

usage: python3 tools/resource_integrity.py --build-root build [--langs en vi]
           [--project-root .] [--compare OTHER_BUILD_ROOT] [--json report.json]

Exit status 1 when any finding is reported, 0 otherwise. ``--compare`` adds,
per language, the references that resolve differently in OTHER_BUILD_ROOT
(e.g. an incremental build against a clean one).
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path

from common.resource_integrity import (  # type: ignore[import-not-found]
    check_language,
    check_overrides,
    compare_resolution,
    resolution_map,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build-root", type=Path, required=True)
    ap.add_argument("--langs", nargs="*", default=None, help="default: every <build_root>/<lang>/index.html")
    ap.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--compare", type=Path, default=None)
    ap.add_argument("--json", type=Path, default=None)
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    langs = args.langs or sorted(p.parent.name for p in args.build_root.glob("*/index.html"))
    reports = [check_language(args.build_root, lang, langs) for lang in langs]
    overrides = check_overrides(args.build_root, args.project_root, langs)
    result = {"build_root": str(args.build_root), "languages": {}, "override_findings":
              [dataclasses.asdict(f) for f in overrides]}
    for report in reports:
        entry = {"pages": report.pages, "references": report.references, "resolved": report.resolved,
                 "counts": report.counts(), "findings": [dataclasses.asdict(f) for f in report.findings[:500]]}
        if args.compare is not None:
            entry["compare"] = compare_resolution(resolution_map(args.build_root, report.language),
                                                  resolution_map(args.compare, report.language))
        result["languages"][report.language] = entry
        print(f"{report.language}: {report.pages} pages, {report.references} local references, "
              f"{report.resolved} resolved, findings {report.counts() or 'none'}"
              + (f", differ from --compare {entry['compare']['counts']}" if "compare" in entry else ""))
    if overrides:
        print(f"overrides: {len(overrides)} finding(s)")
    if args.json is not None:
        args.json.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    failed = any(r.findings for r in reports) or overrides or any(
        sum(e.get("compare", {}).get("counts", [0])) for e in result["languages"].values())
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
