"""Filesystem identity snapshots and watcher receipts for Manual acceptance."""
import json
import os
from pathlib import Path
import re


def snapshot(root):
    records = {}
    for path in root.rglob("*"):
        if path.is_symlink() or (path.is_file() and (
            path.suffix in {".html", ".doctree", ".mo"} or
            path.name in {"environment.pickle", "searchindex.pkl.gz", "searchindex.js"}
            or path.is_relative_to(root / "shared")
        )):
            stat = path.lstat()
            records[path.relative_to(root).as_posix()] = (
                stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns,
                os.readlink(path) if path.is_symlink() else None,
            )
    return records

def output_changes(root, before, after, log):
    paths = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
    links = [p for p in paths if any(item and item[-1] is not None for item in (
        before.get(p), after.get(p)))]
    receipts = [json.loads(line.removeprefix("COMPILER_RECEIPT ")) for line in log.splitlines()
                if line.startswith("COMPILER_RECEIPT ")]
    prepared = [json.loads(line.removeprefix("STAGE6 resources ")) for line in log.splitlines()
                if line.startswith("STAGE6 resources ")]
    heading_scans = [json.loads(line.removeprefix("STAGE7 search_sections ")) for line in log.splitlines()
                     if line.startswith("STAGE7 search_sections ")]
    invalidated = None
    if receipts:
        receipt = Path(receipts[-1]["path"])
        if receipt.is_relative_to(root):
            invalidated = json.loads(receipt.read_bytes()).get("affected_documents")
    return {
        "sphinx": len(re.findall(r"^\+ (?:.*sphinx-build|Prewarmed Sphinx) ", log, re.M)),
        "prewarmed_renders": log.count('STAGE6 prewarmed render accepted '),
        "incremental_compilers": len(re.findall(r'^STAGE6 incremental compiler \S+ \d+$', log, re.M)),
        "compiler_invocations": len(receipts),
        "invalidated_last_receipt": invalidated,
        "invalidated_count": [r.get("affected_document_count") for r in receipts],
        "source_counts_from_sphinx": [
            list(map(int, match)) for match in re.findall(r"(\d+) added, (\d+) changed, (\d+) removed", log)
        ],
        "html": [p for p in paths if p.endswith(".html")],
        "document_html": [p for p in paths if p.endswith(".html") and
                          Path(p).stem not in {"404", "genindex", "search"}],
        "doctrees": [p for p in paths if p.endswith(".doctree")],
        "mo_files": [p for p in paths if p.endswith(".mo")],
        "shared_files": [p for p in paths if p.startswith("shared/") and p not in links],
        "link_changes": {p: [before.get(p), after.get(p)] for p in links},
        "search_indexes": [p for p in paths if p.endswith(("/searchindex.pkl.gz", "/searchindex.js"))],
        "search_heading_scans": sum(counts["scanned"] for counts in heading_scans),
        "search_full_discovery": sum(counts["full_metadata_scan"] for counts in heading_scans),
        "reported_resource_operations": [r["shared"] for r in prepared],
        "outputs_created": [p for p in paths if p not in before],
        "outputs_removed": [p for p in paths if p not in after],
        "outputs_modified": [p for p in paths if p in before and p in after],
        "new_file_size_bytes": sum(after[p][1] for p in paths if p in after and after[p][-1] is None),
        "completed_batches": log.count("STAGE6 batch complete"),
    }
