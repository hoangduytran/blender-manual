"""Cases 13/14 through the server's PO-change path (RebuildScheduler + rebuild_html), in one copy.

usage: live_case.py <copy> <case> <edits.json>
  case 13: edit 1 is written and submitted; when its sphinx-build starts, edits
           2 and 3 are written and submitted (a rebuild is active). Waits for idle.
  case 14: edit 1 is written, the PO is made unreadable, submitted (must fail);
           the PO is made readable again and a no-content change submitted.
Prints one JSON line with the scheduler results.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

COPY, CASE, EDITS = Path(sys.argv[1]), sys.argv[2], json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
sys.path[:0] = [str(COPY / "tools")]
os.chdir(COPY)

import launcher  # noqa: E402
from common.po_changes import PoChange  # noqa: E402
from incremental.html_rebuild import RebuildScheduler, rebuild_html  # noqa: E402
from po_edit import apply_edits  # noqa: E402  (scratch helper next to this file)

config = launcher.resolve(launcher._parse(["html", "--lang", "vi", "--build-root", "build", "--local", "--no-open"]))
config.write_snapshots()
po = config.project_root / "locale" / "vi" / "LC_MESSAGES" / "blender_manual.po"


def change() -> PoChange:
    return PoChange("vi", po, frozenset(), frozenset(), config)


timeline: list[tuple[float, str]] = []
t0 = time.monotonic()
scheduler: RebuildScheduler


def run(argv, **kw):
    kind = "mo" if "smart_mo_compile" in " ".join(map(str, argv)) else "html"
    timeline.append((round(time.monotonic() - t0, 2), f"start {kind}"))
    if CASE == "13" and kind == "html" and len([t for t in timeline if t[1] == "start html"]) == 1:
        for edit in EDITS[1:]:
            apply_edits(po, [edit])
            scheduler.submit(change())
            timeline.append((round(time.monotonic() - t0, 2), f"submitted {edit['key'][:30]!r} during build"))
    r = subprocess.run(argv, capture_output=True, text=True, **kw)
    counts = [line.strip() for line in r.stdout.splitlines()
              if "updating environment" in line or "targets for" in line or line.startswith("smart_mo_compile:")]
    timeline.append((round(time.monotonic() - t0, 2), f"end {kind} rc={r.returncode} " + " | ".join(counts)))
    return r


scheduler = RebuildScheduler(lambda request: rebuild_html(request, run=run))
if CASE == "13":
    apply_edits(po, EDITS[:1])
    scheduler.submit(change())
    assert scheduler.wait_idle(3600)
else:
    apply_edits(po, EDITS)
    os.chmod(po, 0)
    scheduler.submit(change())
    assert scheduler.wait_idle(3600)
    os.chmod(po, 0o644)
    os.utime(po)                       # the next save of the PO (content unchanged)
    # what the watcher reports for that save: compared, nothing changed -> only a waiting failure makes it run
    scheduler.submit(PoChange("vi", po, frozenset(), frozenset(), config, compared=True))
    assert scheduler.wait_idle(3600)
print(json.dumps({"results": [dict(ok=r.ok, stage=r.stage, returncode=r.returncode, seconds=round(r.seconds, 1),
                                   detail=r.detail[:200]) for r in scheduler.results],
                  "timeline": timeline, "seconds": round(time.monotonic() - t0, 1)}))
