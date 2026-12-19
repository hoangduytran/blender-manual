import os, sys, pathlib
sys.path.insert(0, "tools"); os.environ["BF_MANAGED_BUILD"] = "1"; os.environ["IS_PILLING_REPEATABLE"] = "1"
import launcher
from resources.managed_command import select
import incremental_build.warm_start as warm
args = launcher._parse(["build", "--langs", "en vi", "--local"]); select(args, launcher.PROJECT_ROOT, True)
c = launcher.resolve(args); codes = c.language_codes
base = warm.outputs(c, codes)
vi = c.for_language("vi").output_dir
def check(label, change, undo):
    change(); now = warm.outputs(c, codes); undo()
    print(f"{label}: fingerprint changed={now != base}")
p = vi / "manual_config.json"; orig = p.read_bytes()
check("top-level manual_config.json rewritten", lambda: p.write_bytes(b"{}\n"), lambda: p.write_bytes(orig))
sub = vi / "_static" / "manual_config.json"
check("nested _static/manual_config.json added", lambda: sub.write_bytes(b"{}"), lambda: sub.unlink())
idx = vi / "index.html"; st = idx.stat()
check("index.html touched", lambda: os.utime(idx, ns=(st.st_atime_ns, st.st_mtime_ns + 10**6)), lambda: os.utime(idx, ns=(st.st_atime_ns, st.st_mtime_ns)))
x = vi / "manual_config.json.bak"
check("sibling manual_config.json.bak", lambda: x.write_bytes(b"x"), lambda: x.unlink())
print("restored equal:", warm.outputs(c, codes) == base)
