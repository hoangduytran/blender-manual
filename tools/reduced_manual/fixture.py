#!/usr/bin/env python3
"""Prepare, refresh and verify a Reduced Manual test project.

The Reduced Manual is a separate project directory that runs the production
implementation (Makefile, tools/, build_files/, conf.py) on one real RST
subtree with complete, independent copies of the translation catalogues::

    <target>/
      config.py                 TEST_MODE = True and the TEST_* layout
      Makefile, tools/, build_files/, pyproject.toml, requirements.txt
      tests/manual/             selected RST + direct supporting documents,
                                their images, conf.py, a generated index.rst
      tests/locale/<code>/      complete copies of locale/<code>/
      build/tests/              build root (en, vi, fr, shared, caches)
      fixture_manifest.json     what was selected and copied, with checksums
      sync_from_production.py   brings changed implementation files over

Commands::

    fixture.py prepare --production DIR --target DIR [--catalogue fr=DIR ...]
    fixture.py sync    --target DIR [--production DIR]   implementation + RST only
    fixture.py verify  --target DIR                       checksums, completeness
    fixture.py status  --target DIR
    fixture.py restore-catalogues --target DIR            put the copied catalogues back

Rules: production files are only read. ``sync`` copies a file only when its
bytes differ (keeping the production mtime) so unchanged files keep warm
caches valid; it never touches ``tests/locale``. Files that disappeared from
production are moved to ``.sync-removed/<time>/``, never deleted. Nothing here
deletes anything.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

MANIFEST = "fixture_manifest.json"
MARKER = ".reduced-manual-owned"
IMPLEMENTATION_FILES = ("Makefile", "pyproject.toml", "requirements.txt")
IMPLEMENTATION_TREES = ("tools", "build_files")
SKIP_NAMES = {"__pycache__", ".DS_Store", ".pytest_cache"}
ROOT_DOCUMENTS = ("copyright", "versions", "glossary/index")
SOURCE_DIRS = ("addons",)
BUILD_DIR = "build/tests"
SETTINGS = f'''"""Reduced Manual project settings (read by tools/common/build_config.py with ast)."""

TEST_MODE = True
TEST_DATA_DIR = "tests/manual"
TEST_SOURCE_DIRS = {SOURCE_DIRS!r}
TEST_BUILD_DIR = "{BUILD_DIR}"
TEST_LOCALE_DIR = "tests/locale"
'''
SYNC_WRAPPER = '''#!/usr/bin/env python3
"""Bring changed implementation files over from the production checkout.

Usage: python3 sync_from_production.py [--production DIR] [--dry-run]
Never touches tests/locale (the test catalogues). See tools/reduced_manual/fixture.py.
"""
import os
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
os.execv(sys.executable, [sys.executable, "-B", str(here / "tools" / "reduced_manual" / "fixture.py"),
                          "sync", "--target", str(here), *sys.argv[1:]])
'''


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def files_under(root: Path):
    for folder, names, files in os.walk(root):
        names[:] = sorted(n for n in names if n not in SKIP_NAMES)
        for name in sorted(files):
            if name not in SKIP_NAMES:
                yield Path(folder) / name


def copy_if_changed(source: Path, target: Path) -> bool:
    if target.is_file() and not target.is_symlink() and target.stat().st_size == source.stat().st_size \
            and sha256(target) == sha256(source):
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".sync-tmp")
    shutil.copy2(source, temporary)
    os.replace(temporary, target)
    return True


# --- selection --------------------------------------------------------------

def _labels(manual: Path) -> dict[str, str]:
    labels = {}
    for path in manual.rglob("*.rst"):
        for match in re.finditer(r"^\.\. _([^:]+):\s*$", path.read_text(encoding="utf-8", errors="replace"), re.M):
            labels[match.group(1).strip().lower()] = path.relative_to(manual).with_suffix("").as_posix()
    return labels


def _target(text: str) -> str:
    match = re.search(r"<([^>]+)>\s*$", text)
    return (match.group(1) if match else text).strip()


def _references(manual: Path, doc: str, labels: dict[str, str]):
    text = (manual / f"{doc}.rst").read_text(encoding="utf-8", errors="replace")
    base = Path(doc).parent
    documents, missing, images, includes = set(), set(), set(), set()

    def resolve(name: str, relative_to: Path) -> str:
        return name[1:] if name.startswith("/") else os.path.normpath((relative_to / name).as_posix())

    for match in re.finditer(r":doc:`([^`]+)`", text):
        documents.add(resolve(_target(match.group(1)), base))
    for match in re.finditer(r":ref:`([^`]+)`", text):
        label = _target(match.group(1)).lower()
        (documents.add(labels[label]) if label in labels else missing.add(label))
    for match in re.finditer(r"^\s*\.\. (?:include|literalinclude)::\s*(\S+)", text, re.M):
        includes.add(resolve(match.group(1), base))
    for match in re.finditer(r"\.\. (?:figure|image)::\s*(\S+)|\|[^|]+\| image::\s*(\S+)", text):
        images.add(resolve(match.group(1) or match.group(2), base))
    return documents, missing, images, includes


def select(manual: Path, source_dirs=SOURCE_DIRS, documents=()) -> dict:
    """The selected subtrees plus their direct semantic dependencies.

    *documents* adds individual Manual documents to the selection (with the
    same dependency closure), e.g. the smallest set of real pages that share
    a message, for cases the selected subtrees do not contain.
    Direct ``:doc:`` and ``:ref:`` targets of the selected documents are kept
    as supporting documents; their own references are deliberately out of
    scope (Sphinx reports them as unresolved in those supporting pages only).
    """
    labels = _labels(manual)
    missing_documents = [doc for doc in documents if not (manual / f"{doc}.rst").is_file()]
    if missing_documents:
        raise SystemExit(f"documents not in the Manual: {missing_documents}")
    selected = sorted({p.relative_to(manual).with_suffix("").as_posix()
                       for d in source_dirs for p in (manual / d).rglob("*.rst")} | set(documents))
    supporting, missing, images, includes = set(), set(), set(), set()
    for doc in selected:
        documents, unresolved, pictures, included = _references(manual, doc, labels)
        supporting |= {d for d in documents if d not in selected}
        missing |= unresolved
        images |= pictures
        includes |= included
    supporting |= set(ROOT_DOCUMENTS)
    out_of_scope = set()
    for doc in sorted(supporting):
        if not (manual / f"{doc}.rst").is_file():
            missing.add(f"doc:{doc}")
            continue
        documents, _, pictures, included = _references(manual, doc, labels)
        images |= pictures
        includes |= included
        out_of_scope |= {d for d in documents if d not in selected and d not in supporting}
    supporting = {d for d in supporting if (manual / f"{d}.rst").is_file()}
    return dict(selected=selected, documents=sorted(documents), supporting=sorted(supporting),
                includes=sorted(includes),
                images=sorted(i for i in images if (manual / i).is_file()),
                missing_images=sorted(i for i in images if not (manual / i).is_file()),
                unresolved_in_selection=sorted(missing), out_of_scope_references=sorted(out_of_scope))


TOCTREE = re.compile(r"^(?P<indent>[ \t]*)\.\. toctree::.*$")


def prune_toctrees(text: str, doc: str, scope: set[str]) -> tuple[str, list[str]]:
    """Drop toctree entries of a *supporting* document that name documents
    outside the Reduced Manual.

    Sphinx marks a document whose toctree names a missing document as
    "reread always" (``env.note_reread()``), which makes every later build
    re-read it and disables LiveHTML's tracked-document path for the whole
    project. Selected documents are never changed; the removed entries are
    recorded in the manifest.
    """
    lines, out, removed = text.split("\n"), [], []
    base = Path(doc).parent
    index = 0
    while index < len(lines):
        line = lines[index]
        out.append(line)
        match = TOCTREE.match(line)
        index += 1
        if not match:
            continue
        indent = len(match["indent"].expandtabs())
        glob = False
        while index < len(lines):
            entry = lines[index]
            stripped = entry.strip()
            if stripped and len(entry) - len(entry.lstrip()) <= indent:
                break
            index += 1
            if stripped.startswith(":"):
                glob = glob or stripped.startswith(":glob:")
                out.append(entry)
                continue
            if not stripped:
                out.append(entry)
                continue
            target = re.sub(r".*<([^>]+)>\s*$", r"\1", stripped).removesuffix(".rst")
            name = target[1:] if target.startswith("/") else os.path.normpath((base / target).as_posix())
            if target.startswith(("http://", "https://")) or name == "self":
                out.append(entry)
            elif glob and any(ch in name for ch in "*?["):
                out.append(entry)
            elif name in scope:
                out.append(entry)
            else:
                removed.append(name)
    return "\n".join(out), removed


def root_index(selection: dict) -> str:
    title = "Blender |BLENDER_VERSION_LABEL| Reference Manual"
    bar = "%" * (len(title) + 4)
    roots = sorted({d for d in selection["selected"] if d.count("/") == 1 and d.endswith("/index")})
    lines = [bar, f"  {title}", bar, "",
             "Reduced Manual for development testing (generated by tools/reduced_manual/fixture.py).", "",
             ".. toctree::", "   :maxdepth: 1", ""]
    lines += [f"   {doc}.rst" for doc in roots]
    lines += ["", ".. toctree::", "   :hidden:", ""]
    lines += [f"   {doc}.rst" for doc in sorted(set(selection["supporting"]) | set(selection.get("documents", ())))]
    return "\n".join(lines) + "\n"


# --- catalogues ---------------------------------------------------------------

def catalogue_facts(po: Path) -> dict:
    entries = fuzzy = obsolete = plural = context = 0
    with po.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            if line.startswith("msgid "):
                entries += 1
            elif line.startswith("#~ msgid "):
                obsolete += 1
            elif line.startswith("#,") and "fuzzy" in line:
                fuzzy += 1
            elif line.startswith("msgid_plural "):
                plural += 1
            elif line.startswith("msgctxt "):
                context += 1
    return dict(bytes=po.stat().st_size, sha256=sha256(po), entries=entries - 1, fuzzy=fuzzy,
                obsolete=obsolete, plural=plural, context=context)


# --- commands -----------------------------------------------------------------

def _commit(production: Path) -> str | None:
    result = subprocess.run(["git", "-C", str(production), "rev-parse", "HEAD"], capture_output=True, text=True)
    return result.stdout.strip() or None


def _sync_implementation(production: Path, target: Path, dry_run=False) -> dict:
    changed, removed = [], []
    expected = set()
    for name in IMPLEMENTATION_FILES:
        if (production / name).is_file():
            expected.add(Path(name))
            if dry_run or copy_if_changed(production / name, target / name):
                changed.append(name)
    for tree in IMPLEMENTATION_TREES:
        for source in files_under(production / tree):
            relative = source.relative_to(production)
            expected.add(relative)
            if not dry_run and copy_if_changed(source, target / relative):
                changed.append(relative.as_posix())
        for existing in files_under(target / tree):
            relative = existing.relative_to(target)
            if relative not in expected:
                removed.append(relative.as_posix())
    if removed and not dry_run:
        holding = target / ".sync-removed" / time.strftime("%Y%m%dT%H%M%S")
        for relative in removed:
            (holding / relative).parent.mkdir(parents=True, exist_ok=True)
            os.replace(target / relative, holding / relative)
    return dict(changed=changed, moved_aside=removed)


INVENTORY = "tests/full_source_inventory.json"  # TEST_SOURCE_INVENTORY default
INVENTORY_SUFFIXES = (".rst", ".inc", ".txt", ".frag")


def write_source_inventory(manual: Path, path: Path) -> bool:
    """Record every source file of the full Manual (relative to ``manual/``).

    Lets the compiler tell a reference the reduced scope left out from one that
    exists nowhere. Rewritten only when the file list changes.
    """
    files = sorted(source.relative_to(manual).as_posix() for source in manual.rglob("*")
                   if source.suffix in INVENTORY_SUFFIXES and source.is_file())
    text = json.dumps(dict(schema=1, source="manual", files=files), indent=1) + "\n"
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)
    return True


def _sync_sources(production: Path, target: Path, selection: dict) -> list[str]:
    manual, test_manual = production / "manual", target / "tests" / "manual"
    changed = []
    names = ([f"{d}.rst" for d in selection["selected"] + selection["supporting"]]
             + selection["includes"] + selection["images"] + ["conf.py"])
    scope = set(selection["selected"]) | set(selection["supporting"])
    pruned = {}
    for name in names:
        if name.removesuffix(".rst") in selection["supporting"]:
            text, removed = prune_toctrees((manual / name).read_text(encoding="utf-8"),
                                           name.removesuffix(".rst"), scope)
            if removed:
                pruned[name] = removed
                target_file = test_manual / name
                if not target_file.is_file() or target_file.read_text(encoding="utf-8") != text:
                    target_file.parent.mkdir(parents=True, exist_ok=True)
                    temporary = target_file.with_name(target_file.name + ".sync-tmp")
                    temporary.write_text(text, encoding="utf-8")
                    shutil.copystat(manual / name, temporary)
                    os.replace(temporary, target_file)
                    changed.append(name)
                continue
        if copy_if_changed(manual / name, test_manual / name):
            changed.append(name)
    selection["pruned_toctree_entries"] = pruned
    if write_source_inventory(manual, target / INVENTORY):
        changed.append(INVENTORY)
    index = test_manual / "index.rst"
    text = root_index(selection)
    if not index.is_file() or index.read_text(encoding="utf-8") != text:
        index.write_text(text, encoding="utf-8")
        changed.append("index.rst")
    return changed


def prepare(args) -> dict:
    production, target = args.production.resolve(), args.target.resolve()
    if target == production or target.is_relative_to(production) or production.is_relative_to(target):
        raise SystemExit("the Reduced Manual must be physically separate from the production checkout")
    if target.exists() and any(target.iterdir()) and not (target / MARKER).is_file():
        raise SystemExit(f"refusing to write into a non-empty directory not prepared by this tool: {target}")
    target.mkdir(parents=True, exist_ok=True)
    (target / MARKER).write_text("Reduced Manual test project prepared by tools/reduced_manual/fixture.py\n")
    started = time.monotonic()
    implementation = _sync_implementation(production, target)
    selection = select(production / "manual", documents=tuple(args.add_document))
    sources = _sync_sources(production, target, selection)
    (target / "config.py").write_text(SETTINGS, encoding="utf-8")
    (target / "sync_from_production.py").write_text(SYNC_WRAPPER, encoding="utf-8")
    catalogues = {}
    origins = dict(item.split("=", 1) for item in args.catalogue)
    for code in args.languages:
        origin = Path(origins.get(code, production / "locale" / code)).resolve()
        destination = target / "tests" / "locale" / code
        if destination.exists():
            raise SystemExit(f"test catalogues already exist for {code}; use restore-catalogues")
        shutil.copytree(origin, destination, copy_function=shutil.copy2,
                        ignore=shutil.ignore_patterns(*SKIP_NAMES))
        po = destination / "LC_MESSAGES" / "blender_manual.po"
        source_facts = catalogue_facts(origin / "LC_MESSAGES" / "blender_manual.po")
        copy_facts = catalogue_facts(po)
        if source_facts != copy_facts:
            raise SystemExit(f"{code}: catalogue copy differs from its source")
        catalogues[code] = dict(origin=str(origin), **copy_facts)
    manifest = dict(
        schema=1, prepared=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        production=str(production), production_commit=_commit(production), target=str(target),
        settings=SETTINGS, source_dirs=list(SOURCE_DIRS), documents=list(args.add_document), build_root=BUILD_DIR,
        counts=dict(selected=len(selection["selected"]), supporting=len(selection["supporting"]),
                    total_rst=len(selection["selected"]) + len(selection["supporting"]) + 1,
                    images=len(selection["images"]), includes=len(selection["includes"])),
        selection=selection, catalogues=catalogues,
        generated=["config.py", "sync_from_production.py", "tests/manual/index.rst", INVENTORY, MANIFEST, MARKER],
        implementation_files=len(implementation["changed"]),
        seconds=round(time.monotonic() - started, 2),
    )
    _write_manifest(target, manifest)
    return dict(counts=manifest["counts"], catalogues=catalogues, seconds=manifest["seconds"],
                source_files=len(sources))


def _write_manifest(target: Path, manifest: dict):
    temporary = target / (MANIFEST + ".tmp")
    temporary.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, target / MANIFEST)


def _load(target: Path) -> dict:
    if not (target / MARKER).is_file():
        raise SystemExit(f"not a Reduced Manual prepared by this tool: {target}")
    return json.loads((target / MANIFEST).read_text(encoding="utf-8"))


def sync(args) -> dict:
    target = args.target.resolve()
    manifest = _load(target)
    production = (args.production or Path(manifest["production"])).resolve()
    implementation = _sync_implementation(production, target, dry_run=args.dry_run)
    if args.dry_run:
        return dict(dry_run=True, **implementation)
    documents = tuple(sorted(set(manifest.get("documents", [])) | set(args.add_document)))
    selection = select(production / "manual", tuple(manifest["source_dirs"]), documents)
    sources = _sync_sources(production, target, selection)
    manifest.update(selection=selection, documents=list(documents), production_commit=_commit(production),
                    synced=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    manifest["counts"].update(selected=len(selection["selected"]), supporting=len(selection["supporting"]),
                              total_rst=len(selection["selected"]) + len(selection["supporting"]) + 1,
                              images=len(selection["images"]))
    _write_manifest(target, manifest)
    return dict(implementation_changed=implementation["changed"], moved_aside=implementation["moved_aside"],
                sources_changed=sources, catalogues="untouched")


def verify(args) -> dict:
    target = args.target.resolve()
    manifest = _load(target)
    problems, catalogues = [], {}
    for code, recorded in manifest["catalogues"].items():
        po = target / "tests" / "locale" / code / "LC_MESSAGES" / "blender_manual.po"
        facts = catalogue_facts(po)
        catalogues[code] = dict(complete=facts["entries"] == recorded["entries"],
                                identical=facts["sha256"] == recorded["sha256"], **facts)
        if facts["entries"] != recorded["entries"]:
            problems.append(f"{code}: {facts['entries']} messages, expected {recorded['entries']}")
    manual = target / "tests" / "manual"
    selection = manifest["selection"]
    for name in [f"{d}.rst" for d in selection["selected"] + selection["supporting"]] + selection["images"]:
        if not (manual / name).is_file():
            problems.append(f"missing {name}")
    for name in ("config.py", "Makefile", "tools/common/build_config.py", "tests/manual/conf.py"):
        if not (target / name).is_file():
            problems.append(f"missing {name}")
    return dict(ok=not problems, problems=problems, catalogues=catalogues, counts=manifest["counts"])


def restore_catalogues(args) -> dict:
    target = args.target.resolve()
    manifest = _load(target)
    restored = {}
    for code, recorded in manifest["catalogues"].items():
        origin = Path(recorded["origin"]) / "LC_MESSAGES" / "blender_manual.po"
        po = target / "tests" / "locale" / code / "LC_MESSAGES" / "blender_manual.po"
        if sha256(po) == recorded["sha256"]:
            restored[code] = "unchanged"
        elif sha256(origin) == recorded["sha256"]:
            copy_if_changed(origin, po)
            restored[code] = "restored from origin"
        else:
            raise SystemExit(f"{code}: the origin catalogue changed since prepare; not restoring")
    return restored


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "sync", "verify", "status", "restore-catalogues"):
        command = commands.add_parser(name)
        command.add_argument("--target", type=Path, required=True)
        if name in ("prepare", "sync"):
            command.add_argument("--production", type=Path, required=name == "prepare")
        if name == "prepare":
            command.add_argument("--languages", nargs="+", default=["vi", "fr"])
            command.add_argument("--catalogue", action="append", default=[], metavar="CODE=LOCALE_DIR")
        if name == "sync":
            command.add_argument("--dry-run", action="store_true")
        if name in ("prepare", "sync"):
            command.add_argument("--add-document", action="append", default=[], metavar="DOC",
                                 help="add one Manual document (and its direct dependencies) to the selection")
    args = parser.parse_args(argv)
    if args.command == "status":
        manifest = _load(args.target.resolve())
        result = {key: manifest.get(key) for key in ("prepared", "synced", "production", "production_commit", "counts")}
    else:
        result = dict(prepare=prepare, sync=sync, verify=verify, **{"restore-catalogues": restore_catalogues})[
            args.command](args)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if not isinstance(result, dict) or result.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
