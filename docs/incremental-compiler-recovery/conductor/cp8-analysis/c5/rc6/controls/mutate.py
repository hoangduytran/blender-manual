"""Write a control mutant of the matrix test: mutate.py <original> <target> <control>."""
import sys
source, target, control = sys.argv[1:]
s = open(source).read()
def rep(a, b):
    global s
    assert s.count(a) == 1, (control, a)
    s = s.replace(a, b)
if control == "R1":    # no edit before run 3
    rep("        probe.write_bytes(original + PROBE_COMMENT)\n", "        pass\n")
elif control == "R2":  # an expected page that does not exist
    rep("assert _probe_page(probe) in rewritten", 'assert "addons/index.html" + "x" in rewritten')
elif control == "R3":  # a different real page is edited; the derived assertion is kept (review F-2)
    rep("    original = probe.read_bytes()\n",
        "    original = probe.read_bytes()\n"
        "    other = root / 'tests/manual/addons/index.rst'\n"
        "    other_original = other.read_bytes()\n")
    rep("        probe.write_bytes(original + PROBE_COMMENT)\n", "        other.write_bytes(other_original + PROBE_COMMENT)\n")
    rep("    finally:\n        probe.write_bytes(original)", "    finally:\n        probe.write_bytes(original)\n        other.write_bytes(other_original)")
elif control == "G1":  # no root requirement
    rep("    if probe_text and not root_text:\n", "    if False:\n")
elif control == "G2":  # no containment check
    rep("    if probe == root or not probe.is_relative_to(root):\n", "    if False:\n")
else:
    raise SystemExit(f"unknown control {control}")
open(target, "w").write(s)
