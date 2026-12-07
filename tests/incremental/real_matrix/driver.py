"""A3: the isolated real incremental matrix (en + vi, Find on and off).

usage: driver.py <a3 root> <worktree> <live PO> setup
       driver.py <a3 root> <worktree> <live PO> run <first step> <last step>
       driver.py <a3 root> <worktree> <live PO> repeat

Three independent copies of the Feature A branch (git archive, plain files),
each with its own copy of locale/vi (cp, no links) and its own build root:
  chainF   incremental chain, Find on  (html en, html vi, search-index)
  chainN   incremental chain, Find off (html en, html vi)
  ref      the same source/PO states, each built clean into a fresh build root
Every step applies the same mutation to all three, builds, measures and
compares chain HTML with the clean reference. Results: results.jsonl, logs/.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

ROOT, WORKTREE, LIVE_PO = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
HERE = Path(__file__).resolve().parent
PY = sys.executable
CHAINS = {"F": ROOT / "chainF", "N": ROOT / "chainN"}
REF = ROOT / "ref"
LOGS = ROOT / "logs"
STATE = ROOT / "state.json"
RESULTS = ROOT / "results.jsonl"
PO_REL = Path("locale/vi/LC_MESSAGES/blender_manual.po")
DURABLE = Path(os.environ.get("A3_DURABLE", ROOT / "durable"))
sys.path[:0] = [str(HERE), str(WORKTREE / "tools")]

from po_edit import apply_edits, normalise  # noqa: E402
from common.page_mapping import catalog_entries, changed_entries, affected_documents  # noqa: E402
from sphinx_intl.catalog import load_po  # noqa: E402


# ---------------------------------------------------------------- helpers

def sha(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()


def load_state() -> dict:
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.is_file() else {}


def save_state(state: dict) -> None:
    STATE.write_text(json.dumps(state, indent=1), encoding="utf-8")


def record(row: dict) -> None:
    with RESULTS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps({k: row[k] for k in ("step", "chain", "lang") if k in row} | {"ok": row.get("ok")}), flush=True)


def clean_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.startswith("BF_")}


def foreign_builds() -> int:
    """sphinx-build processes running outside this matrix (they compete for the CPU)."""
    r = subprocess.run(["ps", "-ax", "-o", "command="], capture_output=True, text=True)
    return sum(1 for line in r.stdout.splitlines() if "sphinx-build" in line and str(ROOT) not in line)


ENV_RE = re.compile(r"(\d+) added, (\d+) changed, (\d+) removed")
TARGETS_RE = re.compile(r"targets for (\d+) source files that are out of date")


def sphinx_counts(stdout: str) -> dict:
    """What Sphinx itself reports: documents re-read (added+changed) and HTML targets."""
    env, targets = ENV_RE.findall(stdout), TARGETS_RE.findall(stdout)
    out = {}
    if env:
        added, changed, removed = map(int, env[-1])
        out.update(sphinx_reread=added + changed, sphinx_added=added, sphinx_changed=changed, sphinx_removed=removed)
    if targets:
        out["sphinx_html_targets"] = int(targets[-1])
    out["sphinx_config_changed"] = "[config changed" in stdout
    out["navigation_rewrite_all"] = any(
        f"{reason}; rewriting all" in stdout
        for reason in ("navigation changed", "pending navigation recovery")
    )
    out["deleted_pages_removed"] = re.findall(r"incremental: removed (\S+)", stdout)
    return out


def provenance(copy: Path, build_root: str) -> dict:
    po = copy / PO_REL
    snaps = sorted((copy / build_root).glob("build_config*.json"))
    return {"po_sha256": hashlib.sha256(po.read_bytes()).hexdigest()[:16] if po.exists() else None,
            "source_rev": (copy / ".a3_source_rev").read_text().strip() if (copy / ".a3_source_rev").exists() else None,
            "snapshots": [s.name for s in snaps]}


def launcher(copy: Path, name: str, *args: str, build_root: str = "build") -> dict:
    argv = [PY, str(copy / "tools" / "launcher.py"), *args, "--build-root", build_root, "--local", "--no-open"]
    load_before, foreign_before = os.getloadavg()[0], foreign_builds()
    t = time.monotonic()
    r = subprocess.run(argv, cwd=copy, env=clean_env(), capture_output=True, text=True)
    seconds = round(time.monotonic() - t, 1)
    snap_dir = DURABLE / "snapshots"
    snap_dir.mkdir(parents=True, exist_ok=True)
    for snap in (copy / build_root).glob("build_config*.json"):
        shutil.copyfile(snap, snap_dir / f"{name}__{snap.name}")
    (LOGS / f"{name}.log").write_text(f"$ {' '.join(argv)}\nrc={r.returncode} seconds={seconds}\n{r.stdout}\n--- stderr\n{r.stderr}",
                                      encoding="utf-8")
    tier = next((line for line in r.stdout.splitlines() if line.startswith("smart_mo_compile:")), "")
    return {"rc": r.returncode, "seconds": seconds, "tier": tier, "argv": argv[1:],
            "load_before": round(load_before, 1), "load_after": round(os.getloadavg()[0], 1),
            "foreign_sphinx_builds": max(foreign_before, foreign_builds()),
            **sphinx_counts(r.stdout), **provenance(copy, build_root)}


def tree(build: Path, lang: str) -> dict:
    """mtimes and hashes of what a build of *lang* wrote."""
    out = build / lang
    doctrees = build / ".doctrees" / lang
    shards = build / ".i18n_shards" / "locale" / lang / "LC_MESSAGES"
    def files(base: Path, pattern: str, hashed: bool) -> dict:
        if not base.is_dir():
            return {}
        return {str(p.relative_to(base)): [p.stat().st_mtime_ns, sha(p) if hashed else ""]
                for p in sorted(base.rglob(pattern)) if p.is_file()}
    def links(base: Path) -> dict:
        if not base.is_dir():
            return {}
        return {str(p.relative_to(base)): [p.lstat().st_mtime_ns, os.readlink(p) if p.is_symlink() else ""]
                for p in sorted(base.rglob("*")) if p.is_file() or p.is_symlink()}
    return {"html": files(out, "*.html", True), "doctree": files(doctrees, "*.doctree", False),
            "mo": files(shards, "*.mo", False),
            "assets": {**{f"{lang}/_images/{k}": v for k, v in links(out / "_images").items()},
                       **{f"{lang}/_static/{k}": v for k, v in links(out / "_static").items()},
                       **{f"shared/{k}": v for k, v in links(build / "shared").items()}}}


def delta(before: dict, after: dict) -> dict:
    def written(kind):
        return sorted(k for k, v in after[kind].items() if before.get(kind, {}).get(k, [None])[0] != v[0])
    html_written = written("html")
    html_changed = sorted(k for k in html_written if before.get("html", {}).get(k, [0, None])[1] != after["html"][k][1])
    removed = sorted(set(before.get("html", {})) - set(after["html"]))
    doctree_written = written("doctree")
    return {"html_written": len(html_written), "html_content_changed": len(html_changed),
            "html_written_same_bytes": len(html_written) - len(html_changed),
            "html_changed_pages": html_changed[:40], "html_removed": removed,
            "doctrees": len(after["doctree"]), "doctrees_reread": len(doctree_written),
            "doctrees_reused": len(after["doctree"]) - len(doctree_written),
            "mo_written": len(written("mo")), "mo_total": len(after["mo"]),
            "assets_copied_or_relinked": len(written("assets")) if "assets" in before else None,
            "assets_removed": len(set(before.get("assets", {})) - set(after["assets"])) if "assets" in before else None,
            "assets_changed_sample": written("assets")[:10] if "assets" in before else []}


def compare(chain_build: Path, ref_build: Path, lang: str, label: str) -> dict:
    """HTML of a chain vs the clean reference (raw bytes; samples of each difference kept)."""
    a, b = chain_build / lang, ref_build / lang
    ha = {str(p.relative_to(a)): p for p in a.rglob("*.html")}
    hb = {str(p.relative_to(b)): p for p in b.rglob("*.html")}
    differ, samples = [], []
    for rel in sorted(ha.keys() & hb.keys()):
        if ha[rel].read_bytes() != hb[rel].read_bytes():
            differ.append(rel)
            if len(samples) < 8:
                diff = difflib.unified_diff(hb[rel].read_text(encoding="utf-8", errors="replace").splitlines(),
                                            ha[rel].read_text(encoding="utf-8", errors="replace").splitlines(),
                                            "ref/" + rel, "chain/" + rel, n=0, lineterm="")
                samples.append("\n".join(list(diff)[:30]))
    if samples:
        (LOGS / f"diff_{label}_{lang}.txt").write_text("\n\n".join(samples), encoding="utf-8")
    return {"html_compared": len(ha.keys() & hb.keys()), "html_differ": len(differ), "differ": differ[:40],
            "only_chain": sorted(ha.keys() - hb.keys())[:40], "only_ref": sorted(hb.keys() - ha.keys())[:40]}


def compare_assets(chain_build: Path, ref_build: Path, lang: str, names: list[str]) -> dict:
    """Bytes of named images as served from build/<lang>/_images (links followed)."""
    out = {}
    for name in names:
        a, b = chain_build / lang / "_images" / name, ref_build / lang / "_images" / name
        out[name] = {"chain": sha(a)[:10] if a.exists() else None, "ref": sha(b)[:10] if b.exists() else None}
        out[name]["equal"] = out[name]["chain"] == out[name]["ref"]
    return out


def po_entries(copy: Path):
    return catalog_entries(load_po(str(copy / PO_REL)), (copy / "manual").resolve(), (copy / PO_REL).parent)


# ---------------------------------------------------------------- setup

def make_copy(dest: Path) -> None:
    dest.mkdir(parents=True)
    archive = ROOT / "src.tar"
    if not archive.exists():
        subprocess.run(["git", "-C", str(WORKTREE), "archive", "-o", str(archive), "HEAD"], check=True)
    with tarfile.open(archive) as tar:
        tar.extractall(dest, filter="data")
    shutil.copytree(LIVE_PO.parents[2] / "vi", dest / "locale" / "vi", symlinks=False)   # plain copies
    normalise(dest / PO_REL)


def pick_targets(copy: Path) -> dict:
    catalog = load_po(str(copy / PO_REL))
    entries = catalog_entries(catalog, (copy / "manual").resolve(), (copy / PO_REL).parent)
    effective = entries.translations
    single = {k: next(iter(d)) for k, d in entries.documents.items() if len(d) == 1}
    by_page: dict[str, list[str]] = {}
    for key, page in single.items():
        if key in effective and len(key) > 30 and "\x04" not in key and "\x01" not in key:
            by_page.setdefault(page, []).append(key)
    pages = sorted(p for p, keys in by_page.items() if len(keys) >= 3 and "/" in p)
    used: set[str] = set()
    def take(n_pages: int, per_page: int) -> list[str]:
        chosen = []
        for page in pages:
            if page in used:
                continue
            used.add(page)
            chosen += sorted(by_page[page])[:per_page]
            if len(chosen) >= n_pages * per_page:
                return chosen
        raise SystemExit("not enough pages")
    one, several, across = take(1, 1), take(1, 3), take(3, 1)
    fuzzy = sorted(m_key for m_key in (
        (m.id if m.context is None else f"{m.context}\x04{m.id}") for m in catalog
        if m.id and isinstance(m.id, str) and "fuzzy" in m.flags and m.string and len(m.id) > 30)
        if m_key in single and single[m_key] not in used)[:1]
    used.add(single[fuzzy[0]])
    cleared, live13, live14 = take(1, 1), take(3, 1), take(1, 1)
    return {"one": one, "several": several, "across": across, "fuzzy": fuzzy, "cleared": cleared,
            "live13": live13, "live14": live14,
            "pages": {k: single[k] for k in one + several + across + fuzzy + cleared + live13 + live14}}


def setup() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(exist_ok=True)
    for dest in (*CHAINS.values(), REF):
        make_copy(dest)
    raw = sha(LIVE_PO)
    entries_live = catalog_entries(load_po(str(LIVE_PO)), (REF / "manual").resolve(), LIVE_PO.parent)
    assert changed_entries(entries_live, po_entries(REF)) == frozenset(), "normalising changed the PO's meaning"
    state = {"targets": pick_targets(REF), "live_po_sha1": raw, "worktree_head":
             subprocess.run(["git", "-C", str(WORKTREE), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip(),
             "trees": {}, "ref_build": {}}
    save_state(state)
    print(json.dumps(state["targets"], ensure_ascii=False, indent=1))


# ---------------------------------------------------------------- the cases

def tag(step) -> str:
    return f"s{step:02d}" if isinstance(step, int) else f"s{step}"


def suffix(step) -> str:
    return f" [A3-{tag(step)[1:]}]"


def po_edits(state: dict, step: int) -> list[dict]:
    t = state["targets"]
    effective = None
    def setting(keys):
        nonlocal effective
        if effective is None:
            effective = po_entries(REF).translations
        return [{"key": k, "op": "set", "value": effective[k] + suffix(step)} for k in keys]
    step = base(step)
    return {3: lambda: setting(t["one"]), 4: lambda: setting(t["several"]), 5: lambda: setting(t["across"]),
            6: lambda: [{"key": t["fuzzy"][0], "op": "unfuzzy"}],
            7: lambda: [{"key": t["cleared"][0], "op": "clear"}],
            13: lambda: setting(t["live13"]), 14: lambda: setting(t["live14"])}.get(step, lambda: [])()


def rst_case(copy: Path, step: int, state: dict) -> list[str]:
    """Source-side mutations; returns image names to compare."""
    t = state.setdefault("source_targets", {})
    if isinstance(step, str) and step.endswith("r"):
        t = {**t, **state["rerun_targets"]}
    if step == "R":
        return []
    if isinstance(step, str) and step[:1] == "9":
        structural_case(copy, step, state)
        return []
    step = base(step)
    manual = copy / "manual"
    if step == 8:
        page = manual / t["en_page"]
        page.write_text(page.read_text(encoding="utf-8").rstrip("\n") + "\n\nA3 matrix: an English paragraph added.\n",
                        encoding="utf-8")
    elif step == 9:
        old, new = manual / t["renamed"], manual / t["renamed_to"]
        old.rename(new)
        parent = manual / t["renamed_parent"]
        text = parent.read_text(encoding="utf-8")
        parent.write_text(text.replace(t["toc_old"], t["toc_new"], 1), encoding="utf-8")
    elif step == 10:
        shutil.copyfile(manual / t["image_donor"], manual / t["shared_image"])
        return [Path(t["shared_image"]).name]
    elif step == 11:
        override = copy / "locale" / "vi" / "_images" / Path(t["vi_image"]).name
        shutil.copyfile(manual / t["image_donor"], override)
        return [Path(t["vi_image"]).name]
    return []


def pick_source_targets(state: dict) -> None:
    """Pages and images for cases 8-11, chosen once from the reference copy."""
    if "source_targets" in state and state["source_targets"]:
        return
    manual = REF / "manual"
    pages = state["targets"]["pages"].values()
    # 8: a translated page not used by the PO cases
    en_page = next(p for p in sorted(str(x.relative_to(manual)) for x in manual.rglob("*.rst"))
                   if "/" in p and not p.endswith("index.rst") and p[:-4] not in pages and "editors/" in p)
    # 9: a leaf page listed in its folder's index toctree, not referenced by :doc: anywhere
    all_rst = sorted(manual.rglob("*.rst"))
    corpus = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in all_rst)
    renamed = None
    for index in sorted(manual.rglob("index.rst")):
        if index.parent == manual:
            continue
        for line in index.read_text(encoding="utf-8").splitlines():
            name = line.strip()
            leaf = index.parent / f"{name}.rst"
            if name and "/" not in name and not name.startswith((".", ":")) and leaf.is_file() and name != "index":
                doc = str(leaf.relative_to(manual))[:-4]
                if doc not in pages and doc != en_page[:-4] and f"{name}>" not in corpus and f"/{doc}" not in corpus and f":doc:`{name}`" not in corpus:
                    renamed = (index, leaf, line, name)
                    break
        if renamed:
            break
    index, leaf, line, name = renamed
    # 10/11: images referenced exactly once in the sources
    images = sorted(p for p in (manual / "images").rglob("*.png"))
    once = [p for p in images if corpus.count("/" + p.name) == 1]
    state["source_targets"] = {
        "en_page": en_page,
        "renamed": str(leaf.relative_to(manual)), "renamed_to": str(leaf.with_name(f"{name}_a3.rst").relative_to(manual)),
        "renamed_parent": str(index.relative_to(manual)), "toc_old": line, "toc_new": line.replace(name, f"{name}_a3"),
        "shared_image": str(once[0].relative_to(manual)), "vi_image": str(once[1].relative_to(manual)),
        "image_donor": str(once[-1].relative_to(manual)),
    }
    save_state(state)


EN_STATE_CHANGES = {1, 8, 9, 10}
CASES = {1: "full clean build", 2: "no-change rebuild", 3: "one translation changed",
         4: "several translations on one page", 5: "translations across pages", 6: "fuzzy removed",
         7: "translation cleared", 8: "English RST modified", 9: "document renamed",
         10: "shared resource changed", 11: "language-specific resource changed",
         12: "missing or invalid cache", 13: "repeated changes while a build is active",
         14: "recovery after a failure"}


def record_environment(state: dict) -> None:
    """Toolchain and environment every comparison ran with (recorded once)."""
    if "environment" in state:
        return
    probe = subprocess.run([PY, "-c", "import sphinx, babel, sphinx_intl, platform, sys; "
                            "print(sphinx.__version__, babel.__version__, sphinx_intl.__version__, "
                            "platform.python_version(), platform.platform())"], capture_output=True, text=True)
    sphinx_v, babel_v, intl_v, py_v, plat = probe.stdout.split(" ", 4)
    state["environment"] = {"sphinx": sphinx_v, "babel": babel_v, "sphinx_intl": intl_v, "python": py_v,
                            "platform": plat.strip(), "cpus": os.cpu_count(), "interpreter": PY,
                            "removed_env": sorted(k for k in os.environ if k.startswith("BF_")),
                            "options": "--local --no-open, -j auto (config default), BF_* unset"}
    save_state(state)


def run_step(step: int) -> None:
    state = load_state()
    record_environment(state)
    pick_source_targets(state)
    state = load_state()
    edits = po_edits(state, step)
    images: list[str] = []
    old_entries = po_entries(REF)
    # mutate the reference
    if edits:
        apply_edits(REF / PO_REL, edits)
    images = rst_case(REF, step, state) or images
    new_entries = po_entries(REF)
    keys = changed_entries(old_entries, new_entries)
    docs = affected_documents(keys, old_entries, new_entries)
    mapping = {"changed_entries": len(keys), "affected_documents": sorted(docs)}

    for code, copy in CHAINS.items():
        build = copy / "build"
        before = {lang: state["trees"].get(f"{code}:{lang}", {}) for lang in ("en", "vi")}
        rows = {}
        if base(step) in (13, 14):
            spec = LOGS / f"edits_{tag(step)}.json"
            spec.write_text(json.dumps(edits), encoding="utf-8")
            t = time.monotonic()
            r = subprocess.run([PY, str(HERE / "live_case.py"), str(copy), str(base(step)), str(spec)],
                               capture_output=True, text=True, env=clean_env())
            (LOGS / f"{tag(step)}_{code}_live.log").write_text(r.stdout + "\n--- stderr\n" + r.stderr, encoding="utf-8")
            live = json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else {"error": r.returncode}
            rows["vi"] = {"rc": r.returncode, "seconds": round(time.monotonic() - t, 1), "live": live}
            rows["en"] = launcher(copy, f"{tag(step)}_{code}_en", "html", "--lang", "en")
        else:
            if edits:
                apply_edits(copy / PO_REL, edits)
            rst_case(copy, step, state)
            if base(step) == 12:
                hits = [build / ".translation_cache" / "vi.pkl"]
                for path in hits:
                    path.write_bytes(b"corrupt cache")
                mapping["corrupted"] = [str(p.relative_to(build)) for p in hits]
            rows["en"] = launcher(copy, f"{tag(step)}_{code}_en", "html", "--lang", "en")
            rows["vi"] = launcher(copy, f"{tag(step)}_{code}_vi", "html", "--lang", "vi")
        if code == "F":
            rows["vi"]["search"] = launcher(copy, f"{tag(step)}_{code}_search", "search-index", "--langs", "vi")
        for lang in ("en", "vi"):
            after = tree(build, lang)
            state["trees"][f"{code}:{lang}"] = after
            row = {"step": step, "case": CASES[step] if step in CASES else CASES[base(step)] + " (rerun)", "chain": code, "lang": lang, **rows[lang],
                   **(delta(before[lang], after) if before[lang] else {}), **mapping}
            row["ok"] = rows[lang].get("rc") == 0
            state.setdefault("pending_rows", []).append(row)
        save_state(state)

    # the reference: clean builds into fresh roots
    ref_rows = {}
    for lang in ("en", "vi"):
        if lang == "en" and base(step) not in EN_STATE_CHANGES and "en" in state["ref_build"]:
            continue
        root = f"build_{tag(step)}"
        ref_rows[lang] = launcher(REF, f"{tag(step)}_ref_{lang}", "html", "--lang", lang, build_root=root)
        state["ref_build"][lang] = root
    save_state(state)
    for row in state.pop("pending_rows"):
        lang, chain = row["lang"], row["chain"]
        ref_build = REF / state["ref_build"][lang]
        row["ref_build"] = state["ref_build"][lang]
        if lang in ref_rows:
            row["full_build_seconds"] = ref_rows[lang]["seconds"]
            row["full_build_tier"] = ref_rows[lang]["tier"]
        row["equivalence"] = compare(CHAINS[chain] / "build", ref_build, lang, f"{tag(step)}_{chain}")
        if images:
            row["assets"] = compare_assets(CHAINS[chain] / "build", ref_build, lang, images)
        if step in VALIDATED:
            row["resources"] = validate(CHAINS[chain] / "build", ref_build, lang)
        record(row)
    save_state(state)
    retire_ref_builds(state)
    checkpoint(step)


def manifest(build: Path, lang: str) -> dict:
    out = build / lang
    return {str(p.relative_to(out)): sha(p) for p in sorted(out.rglob("*.html"))}


def retire_ref_builds(state: dict) -> None:
    """Delete reference build roots no language still compares against; keep their HTML hash manifests."""
    keep = set(state["ref_build"].values())
    for root in sorted(REF.glob("build_s*")):
        if root.name in keep:
            continue
        mdir = DURABLE / "ref_manifests"
        mdir.mkdir(parents=True, exist_ok=True)
        for lang in ("en", "vi"):
            if (root / lang).is_dir():
                (mdir / f"{root.name}_{lang}.json").write_text(json.dumps(manifest(root, lang)), encoding="utf-8")
        shutil.rmtree(root)
        print(f"retired {root.name}", flush=True)


def checkpoint(step) -> None:
    """Results, logs and state to the durable folder after every completed step."""
    DURABLE.mkdir(parents=True, exist_ok=True)
    for name in ("results.jsonl", "state.json"):
        if (ROOT / name).exists():
            shutil.copyfile(ROOT / name, DURABLE / name)
    shutil.copytree(LOGS, DURABLE / "logs", dirs_exist_ok=True)
    (DURABLE / "last_completed_step").write_text(str(step), encoding="utf-8")


def repeat() -> None:
    """Repeated no-change and one-edit runs on chain N, to separate real effects from file-cache warmth."""
    state = load_state()
    copy = CHAINS["N"]
    key = state["targets"]["one"][0]
    for i in range(3):
        r = launcher(copy, f"rep_nochange_{i}", "html", "--lang", "vi")
        record({"step": "repeat", "case": f"no-change #{i + 1}", "chain": "N", "lang": "vi", **r, "ok": r["rc"] == 0})
    for i in range(3):
        value = po_entries(copy).translations[key] + f" [rep{i}]"
        before = tree(copy / "build", "vi")
        apply_edits(copy / PO_REL, [{"key": key, "op": "set", "value": value}])
        r = launcher(copy, f"rep_edit_{i}", "html", "--lang", "vi")
        record({"step": "repeat", "case": f"one edit #{i + 1}", "chain": "N", "lang": "vi", **r,
                **delta(before, tree(copy / "build", "vi")), "ok": r["rc"] == 0})



# ---------------------------------------------------------------- structural cases (owner message D)

STRUCTURAL = {"9a": "document removed from its toctree (file kept)", "9b": "source document deleted",
              "9c": "document renamed, every reference updated", "9d": "new document added to a toctree",
              "9e": "document moved to another section's toctree"}
CASES.update(STRUCTURAL)
EN_STATE_CHANGES.update({"9a", "9b", "9c", "9d", "9e", "R"})
CASES["R"] = "checkpoint: step-9 residue reverted, tools synced, failed 13/14 edits applied"
VALIDATED = {"R", "9e", "10r", "11r", "14r"}
TOCTREE_RE = re.compile(r"^(\s*)\.\. toctree::")
DOC_ROLE_RE = re.compile(r":doc:`(?:[^`<]*<)?([^`<>]+)>?`")


def base(step):
    """The case a label runs: 9 for "9a", 10 for "10r", the step itself otherwise."""
    if not isinstance(step, str):
        return step
    m = re.match(r"\d+", step)
    return int(m.group()) if m else 0


def toctree_entries(path: Path) -> list[tuple[int, str]]:
    """(line index, entry) of every toctree entry in *path* (options and blank lines skipped)."""
    lines, out, indent = path.read_text(encoding="utf-8").splitlines(), [], None
    for i, line in enumerate(lines):
        m = TOCTREE_RE.match(line)
        if m:
            indent = len(m.group(1))
            continue
        if indent is None or not line.strip():
            continue
        if len(line) - len(line.lstrip()) <= indent:
            indent = None
            continue
        if not line.strip().startswith(":"):
            out.append((i, line.strip()))
    return out


def resolve(doc_of_file: str, target: str) -> str:
    target = target.strip().removesuffix(".rst")
    if target.startswith("/"):
        return target[1:]
    import posixpath
    return posixpath.normpath(posixpath.join(posixpath.dirname(doc_of_file), target))


def exact_file(manual: Path, doc: str) -> bool:
    """Case-sensitive: the directory listing holds exactly <name>.rst."""
    path = manual / (doc + ".rst")
    return path.parent.is_dir() and path.name in os.listdir(path.parent)


def reference_map(manual: Path) -> dict[str, list[tuple[str, int, str, str]]]:
    """docname -> [(referring file, line index, kind, raw target)] for toctree entries and :doc: roles."""
    refs: dict[str, list] = {}
    for f in sorted(manual.rglob("*.rst")):
        rel = str(f.relative_to(manual))
        doc = rel[:-4]
        for i, entry in toctree_entries(f):
            target = entry.split("<")[-1].rstrip(">").strip() if "<" in entry else entry
            refs.setdefault(resolve(doc, target), []).append((rel, i, "toctree", target))
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines()):
            for m in DOC_ROLE_RE.finditer(line):
                refs.setdefault(resolve(doc, m.group(1)), []).append((rel, i, "doc", m.group(1)))
    return refs


def pick_structural_targets(state: dict) -> None:
    if state.get("structural_targets"):
        return
    manual = REF / "manual"
    refs = reference_map(manual)
    avoid = {*state["targets"]["pages"].values(), state["source_targets"]["en_page"][:-4]}
    leaves = []        # (doc, index file) for leaves listed once, by exact name, in a folder index
    for doc, rs in sorted(refs.items()):
        tocs = [r for r in rs if r[2] == "toctree"]
        if len(tocs) != 1 or doc in avoid or doc.endswith("index") or not exact_file(manual, doc):
            continue
        index = tocs[0][0]
        if not index.endswith("/index.rst") or index.count("/") < 1 or (manual / doc).with_suffix("").is_dir():
            continue
        if Path(doc).parent != Path(index).parent or "/" in tocs[0][3]:
            continue
        leaves.append((doc, index, sum(1 for r in rs if r[2] == "doc" and r[0] != index)))
    used_dirs: set[str] = set()
    def take(with_doc_refs: bool) -> tuple[str, str]:
        for doc, index, n in leaves:
            top = doc.split("/")[0]
            if (n > 0) == with_doc_refs and top not in used_dirs and top != "addons":
                used_dirs.add(top)
                return doc, index
        raise SystemExit("no structural target")
    a, b, c, e = take(False), take(False), take(True), take(False)
    d_index = next(i for i in sorted(str(p.relative_to(manual)) for p in manual.rglob("index.rst"))
                   if i.count("/") == 1 and i.split("/")[0] not in used_dirs and i.split("/")[0] != "addons"
                   and toctree_entries(manual / i))
    used_dirs.add(d_index.split("/")[0])
    e_dest = next(i for i in sorted(str(p.relative_to(manual)) for p in manual.rglob("index.rst"))
                  if i.count("/") == 1 and i.split("/")[0] not in used_dirs and i.split("/")[0] != "addons"
                  and toctree_entries(manual / i))
    state["structural_targets"] = {"9a": {"doc": a[0], "index": a[1]}, "9b": {"doc": b[0], "index": b[1]},
                                   "9c": {"doc": c[0], "index": c[1], "new": c[0] + "_a3"},
                                   "9d": {"index": d_index, "new": str(Path(d_index).parent / "a3_added_page")},
                                   "9e": {"doc": e[0], "index": e[1], "dest": e_dest}}
    save_state(state)


def _drop_entry(manual: Path, index: str, doc: str) -> None:
    path = manual / index
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    hits = [i for i, entry in toctree_entries(path) if resolve(index[:-4], entry) == doc]
    assert len(hits) == 1, (index, doc, hits)
    del lines[hits[0]]
    path.write_text("".join(lines), encoding="utf-8")


def _append_entry(manual: Path, index: str, entry: str) -> None:
    """Insert *entry* after the last entry of the first toctree in *index*, at that entry's indent."""
    path = manual / index
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    start = next(i for i, line in enumerate(lines) if TOCTREE_RE.match(line))
    indent = len(TOCTREE_RE.match(lines[start]).group(1))
    last = None
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if not line.strip():
            continue
        if len(line) - len(line.lstrip()) <= indent:
            break
        if not line.strip().startswith(":"):
            last = i
    assert last is not None, index
    pad = lines[last][: len(lines[last]) - len(lines[last].lstrip())]
    lines.insert(last + 1, f"{pad}{entry}\n")
    path.write_text("".join(lines), encoding="utf-8")


def structural_case(copy: Path, step: str, state: dict) -> None:
    """Apply one structural mutation, then verify it with case-sensitive listings before any build."""
    manual, t = copy / "manual", state["structural_targets"][step]
    if step == "9a":
        _drop_entry(manual, t["index"], t["doc"])
        assert exact_file(manual, t["doc"]) and not any(r[2] == "toctree" for r in reference_map(manual).get(t["doc"], []))
    elif step == "9b":
        _drop_entry(manual, t["index"], t["doc"])
        (manual / (t["doc"] + ".rst")).unlink()
        assert not exact_file(manual, t["doc"]) and t["doc"] not in reference_map(manual)
    elif step == "9c":
        before = reference_map(manual)[t["doc"]]
        old_name, new_name = Path(t["doc"]).name, Path(t["new"]).name
        for rel, i, kind, target in before:
            path = manual / rel
            lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
            stem, ext = (target[:-4], ".rst") if target.endswith(".rst") else (target, "")
            assert stem.endswith(old_name), (rel, target)
            new_target = stem[: len(stem) - len(old_name)] + new_name + ext
            if kind == "toctree":
                lines[i] = lines[i].replace(target, new_target, 1)
            else:
                lines[i] = re.sub(r"(:doc:`(?:[^`<]*<)?)" + re.escape(target) + r"(>?`)",
                                  lambda m: m.group(1) + new_target + m.group(2), lines[i])
            path.write_text("".join(lines), encoding="utf-8")
        (manual / (t["doc"] + ".rst")).rename(manual / (t["new"] + ".rst"))
        after = reference_map(manual)
        assert not exact_file(manual, t["doc"]) and exact_file(manual, t["new"])
        assert t["doc"] not in after and len(after[t["new"]]) == len(before), (before, after.get(t["new"]))
    elif step == "9d":
        (manual / (t["new"] + ".rst")).write_text(
            "\n***************\nA3 Added Page\n***************\n\nA page added by the A3 matrix.\n", encoding="utf-8")
        _append_entry(manual, t["index"], Path(t["new"]).name)
        assert [r[2] for r in reference_map(manual)[t["new"]]] == ["toctree"] and exact_file(manual, t["new"])
    elif step == "9e":
        _drop_entry(manual, t["index"], t["doc"])
        _append_entry(manual, t["dest"], "/" + t["doc"])
        assert [r[0] for r in reference_map(manual)[t["doc"]] if r[2] == "toctree"] == [t["dest"]]


def manual_digest(copy: Path) -> str:
    h = hashlib.sha1()
    for f in sorted((copy / "manual").rglob("*.rst")):
        h.update(str(f.relative_to(copy)).encode() + b"\0" + f.read_bytes())
    return h.hexdigest()


def sync_tools(rev: str) -> list[str]:
    """Bring every copy's tools to *rev* (only files changed since the copies' revision)."""
    names = subprocess.run(["git", "-C", str(WORKTREE), "diff", "--name-only", "eeef05cb6", rev, "--",
                            "tools", "build_files", "manual/conf.py"], capture_output=True, text=True,
                           check=True).stdout.split()
    for copy in (*CHAINS.values(), REF):
        for name in names:
            data = subprocess.run(["git", "-C", str(WORKTREE), "show", f"{rev}:{name}"], capture_output=True,
                                  check=True).stdout
            (copy / name).parent.mkdir(parents=True, exist_ok=True)
            (copy / name).write_bytes(data)
        (copy / ".a3_source_rev").write_text(f"{rev} (tools synced from eeef05cb6: {' '.join(names)})\n")
    return names


def revert_step9_residue() -> None:
    """Undo the mis-selected step 9 (case-insensitive match) in all three copies, from the setup archive."""
    with tarfile.open(ROOT / "src.tar") as tar:
        original = tar.extractfile("manual/addons/rigify/index.rst").read()
    for copy in (*CHAINS.values(), REF):
        rig = copy / "manual" / "addons" / "rigify"
        if "Basics_a3.rst" in os.listdir(rig):
            (rig / "Basics_a3.rst").rename(rig / "basics.rst")
        (rig / "index.rst").write_bytes(original)
        assert "basics.rst" in os.listdir(rig) and "Basics_a3.rst" not in os.listdir(rig)


def reconcile_po(state: dict) -> None:
    """Steps 13/14 edited the reference PO but their harness crashed before editing the chains, and the
    repeat runs edited chain N's PO: each chain PO is made byte-identical to the reference (an edit)."""
    edits = [e for n in ("13", "14") for e in json.loads((LOGS / f"edits_{n}.json").read_text(encoding="utf-8"))]
    reference = po_entries(REF)
    for code, copy in CHAINS.items():
        if sha(copy / PO_REL) == sha(REF / PO_REL):
            continue
        apply_edits(copy / PO_REL, edits)
        if sha(copy / PO_REL) != sha(REF / PO_REL):
            keys = changed_entries(po_entries(copy), reference)
            state.setdefault("reconciled", {})[code] = sorted(keys)
            shutil.copyfile(REF / PO_REL, copy / PO_REL)
    shas = {sha(copy / PO_REL) for copy in (*CHAINS.values(), REF)}
    assert len(shas) == 1, shas


def validate(chain_build: Path, ref_build: Path, lang: str) -> dict:
    """Resource integrity of the chain and the reference, and reference-by-reference equality."""
    from common.resource_integrity import check_language, compare_resolution, resolution_map
    out = {}
    for name, build in (("chain", chain_build), ("ref", ref_build)):
        report = check_language(build, lang, ["en", "vi"])
        out[name] = {"pages": report.pages, "references": report.references, "resolved": report.resolved,
                     "counts": report.counts(), "sample": [f.__dict__ for f in report.findings[:20]]}
    out["compare"] = compare_resolution(resolution_map(chain_build, lang), resolution_map(ref_build, lang))
    return out


def structural(rev: str) -> None:
    state = load_state()
    state["validate"] = True
    if not state.get("synced_rev"):
        state["synced_names"] = sync_tools(rev)
        revert_step9_residue()
        reconcile_po(state)
        state["synced_rev"] = rev
        save_state(state)
    pick_structural_targets(state)
    state = load_state()
    for step in ("R", "9a", "9b", "9c", "9d", "9e"):
        if step in state.get("done", []):
            continue
        run_step(step)
        digests = {code: manual_digest(copy) for code, copy in (*CHAINS.items(), ("ref", REF))}
        assert len(set(digests.values())) == 1, digests
        state = load_state()
        state.setdefault("done", []).append(step)
        save_state(state)


def rerun(first: int, last: int) -> None:
    """Cases 10-14 again from the clean checkpoint, with new image targets."""
    state = load_state()
    if "rerun_targets" not in state:
        manual = REF / "manual"
        images = sorted(p for p in (manual / "images").rglob("*.png"))
        corpus = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in sorted(manual.rglob("*.rst")))
        once = [p for p in images if corpus.count("/" + p.name) == 1]
        state["rerun_targets"] = {"shared_image": str(once[2].relative_to(manual)),
                                  "vi_image": str(once[3].relative_to(manual)),
                                  "image_donor": str(once[-2].relative_to(manual))}
        save_state(state)
    for step in range(first, last + 1):
        label = f"{step}r"
        if label in state.get("done", []):
            continue
        run_step(label)
        state = load_state()
        state.setdefault("done", []).append(label)
        save_state(state)


# ---------------------------------------------------------------- comparable-load timing series (owner message F, 7)

LOAD_GATE = 6.0          # start a timed build only when the 1-minute load is at most this (10 CPUs)
LOAD_WAIT_MAX = 900      # ... or after waiting this long (recorded)


def settle() -> dict:
    """Wait for the machine to calm down; return what the build started under."""
    waited, start = 0.0, time.monotonic()
    while os.getloadavg()[0] > LOAD_GATE and waited < LOAD_WAIT_MAX:
        time.sleep(15)
        waited = time.monotonic() - start
    return {"waited_s": round(waited), "gate_met": os.getloadavg()[0] <= LOAD_GATE}


def fresh_fuzzy_keys(copy: Path, n: int, avoid: set[str]) -> list[str]:
    catalog = load_po(str(copy / PO_REL))
    entries = catalog_entries(catalog, (copy / "manual").resolve(), (copy / PO_REL).parent)
    single = {k for k, d in entries.documents.items() if len(d) == 1}
    keys = sorted(k for k in ((m.id if m.context is None else f"{m.context}\x04{m.id}") for m in catalog
                              if m.id and isinstance(m.id, str) and "fuzzy" in m.flags and m.string and len(m.id) > 30)
                  if k in single and k not in avoid)
    return keys[:n]


def timing_series(rounds: int) -> None:
    """Chain N, vi: every rebuild class, *rounds* times each, interleaved, under the load gate."""
    state = load_state()
    copy, t = CHAINS["N"], state["targets"]
    used = set(state.get("series_fuzzy_used", []))
    fuzzy = fresh_fuzzy_keys(copy, rounds, used | set(t["fuzzy"]))
    state["series_fuzzy_used"] = sorted(used | set(fuzzy))
    save_state(state)
    manual = copy / "manual"
    image = manual / state["rerun_targets"]["shared_image"]
    original_image = image.read_bytes()
    donor = (manual / state["rerun_targets"]["image_donor"]).read_bytes()
    added = manual / "editors" / "a3_timing_page.rst"
    index = "editors/index.rst"

    def setting(keys, tag_):
        effective = po_entries(copy).translations
        return [{"key": k, "op": "set", "value": effective[k] + f" [{tag_}]"} for k in keys]

    def po_case(keys_fn):
        def run(i):
            apply_edits(copy / PO_REL, keys_fn(i))
        return run

    def resource(i):
        image.write_bytes(donor if i % 2 == 0 else original_image)

    def structural_(i):
        if not added.exists():
            added.write_text("\n****************\nA3 Timing Page\n****************\n\nTiming.\n", encoding="utf-8")
            _append_entry(manual, index, "a3_timing_page")
        else:
            _drop_entry(manual, index, "editors/a3_timing_page")
            added.unlink()

    def corrupt(i):
        (copy / "build" / ".translation_cache" / "vi.pkl").write_bytes(b"corrupt cache")

    cases = [("no change", lambda i: None),
             ("one vi correction", po_case(lambda i: setting(t["one"], f"T{i}"))),
             ("several on one page", po_case(lambda i: setting(t["several"], f"T{i}"))),
             ("across pages", po_case(lambda i: setting(t["across"], f"T{i}"))),
             ("fuzzy removed", po_case(lambda i: [{"key": fuzzy[i], "op": "unfuzzy"}])),
             ("shared resource changed", resource),
             ("structural (page added/removed)", structural_),
             ("cache recovery", corrupt)]
    for i in range(rounds):
        for name, mutate in cases:
            mutate(i)
            before = tree(copy / "build", "vi")
            gate = settle()
            r = launcher(copy, f"series_{i}_{name.split()[0]}", "html", "--lang", "vi")
            record({"step": "series", "case": name, "round": i + 1, "chain": "N", "lang": "vi", **r, **gate,
                    **delta(before, tree(copy / "build", "vi")), "ok": r["rc"] == 0})
        gate = settle()
        root = f"build_full_{i}"
        r = launcher(copy, f"series_{i}_full", "html", "--lang", "vi", build_root=root)
        record({"step": "series", "case": "full clean build", "round": i + 1, "chain": "N", "lang": "vi", **r, **gate,
                "ok": r["rc"] == 0})
        shutil.rmtree(copy / root)

if __name__ == "__main__":
    command = sys.argv[4]
    if command == "setup":
        setup()
    elif command == "run":
        for step in range(int(sys.argv[5]), int(sys.argv[6]) + 1):
            run_step(step)
    elif command == "repeat":
        repeat()
    elif command == "structural":
        structural(sys.argv[5])
    elif command == "series":
        timing_series(int(sys.argv[5]))
    elif command == "rerun":
        rerun(int(sys.argv[5]), int(sys.argv[6]))
