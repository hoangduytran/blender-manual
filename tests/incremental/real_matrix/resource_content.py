"""Do a build's resources hold the intended bytes, not only exist? (A3, owner message E section 4)

usage: resource_content.py <build_root> <project_root> [--langs en vi] [--json out.json]

Per language, every entry of build/<lang>/_images and build/<lang>/_static:
  link_absolute      a symlink with an absolute target (machine path)
  link_outside       a symlink resolving outside build/<lang> and build/shared
  link_temporary     a symlink resolving into a scratch/temp/worktree path
  image_bytes        an _images file whose bytes differ from what it should serve:
                     locale/<lang>/_images/<name> if that override exists, else the
                     one manual/**/<name> source image (ambiguous names are counted,
                     not judged)
  static_override    a locale/<lang>/_static/<path> override not served by <lang>
  language_setting   _static/documentation_options.js LANGUAGE is not <lang>
  foreign_language   _static/translations.js present in en, or a non-en
                     translations.js whose locale is not <lang>
Read-only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

TEMP_MARKERS = ("/tmp/", "/private/tmp/", "/var/folders/", "-wt-", "/worktrees/")
LANG_RE = re.compile(r"""LANGUAGE:\s*['"]([^'"]*)['"]""")
LOCALE_RE = re.compile(r'"locale":\s*"([^"]*)"')


def sha(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()


def source_images(project: Path) -> dict[str, list[Path]]:
    by_name: dict[str, list[Path]] = defaultdict(list)
    for p in (project / "manual").rglob("*"):
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".mp4", ".webm"}:
            by_name[p.name].append(p)
    return by_name


def check(build_root: Path, project: Path, lang: str, images: dict[str, list[Path]]) -> dict:
    build_root = build_root.resolve()
    out_dir, shared = build_root / lang, build_root / "shared"
    findings: list[dict] = []
    counts = Counter()
    for sub in ("_images", "_static"):
        base = out_dir / sub
        if not base.is_dir():
            continue
        for entry in sorted(base.rglob("*")):
            if entry.is_dir() and not entry.is_symlink():
                continue
            rel = str(entry.relative_to(out_dir))
            counts[sub] += 1
            if entry.is_symlink():
                counts["symlinks"] += 1
                target = os.readlink(entry)
                real = str(entry.resolve())
                if os.path.isabs(target):
                    findings.append({"kind": "link_absolute", "path": rel, "target": target})
                if not (Path(real).is_relative_to(out_dir.resolve()) or Path(real).is_relative_to(shared.resolve())):
                    findings.append({"kind": "link_outside", "path": rel, "target": real})
                if any(m in real.replace(str(build_root), "") for m in TEMP_MARKERS):
                    findings.append({"kind": "link_temporary", "path": rel, "target": real})
            if not entry.exists():
                continue                                    # broken links: resource_integrity reports them
            if sub == "_images":
                name = entry.name
                override = project / "locale" / lang / "_images" / name
                if override.is_file():
                    expected, why = [override], "override"
                else:
                    expected, why = images.get(name, []), "source"
                if len(expected) != 1:
                    counts["images_unjudged"] += 1
                    continue
                counts[f"images_checked_{why}"] += 1
                if sha(entry) != sha(expected[0]):
                    findings.append({"kind": "image_bytes", "path": rel, "expected": str(expected[0].relative_to(project))})
    static_root = project / "locale" / lang / "_static"
    if static_root.is_dir():
        for override in sorted(p for p in static_root.rglob("*") if p.is_file()):
            served = out_dir / "_static" / override.relative_to(static_root)
            counts["static_overrides"] += 1
            if not served.is_file() or sha(served) != sha(override):
                findings.append({"kind": "static_override", "path": str(served.relative_to(out_dir))})
    options = out_dir / "_static" / "documentation_options.js"
    if options.is_file():
        m = LANG_RE.search(options.read_text(encoding="utf-8", errors="replace"))
        if m and m.group(1) != lang:
            findings.append({"kind": "language_setting", "path": "_static/documentation_options.js",
                             "value": m.group(1), "link": os.readlink(options) if options.is_symlink() else ""})
    translations = out_dir / "_static" / "translations.js"
    if translations.is_file():
        m = LOCALE_RE.search(translations.read_text(encoding="utf-8", errors="replace"))
        if lang == "en" or (m and m.group(1) != lang):
            findings.append({"kind": "foreign_language", "path": "_static/translations.js",
                             "value": m.group(1) if m else None})
    return {"counts": dict(counts), "findings": findings, "by_kind": dict(Counter(f["kind"] for f in findings))}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("build_root", type=Path)
    ap.add_argument("project_root", type=Path)
    ap.add_argument("--langs", nargs="*", default=["en", "vi"])
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    images = source_images(args.project_root)
    result = {lang: check(args.build_root, args.project_root, lang, images) for lang in args.langs
              if (args.build_root / lang).is_dir()}
    for lang, r in result.items():
        print(f"{args.build_root.name} {lang}: {r['counts']} findings {r['by_kind'] or 'none'}")
    if args.json:
        args.json.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return 1 if any(r["findings"] for r in result.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
