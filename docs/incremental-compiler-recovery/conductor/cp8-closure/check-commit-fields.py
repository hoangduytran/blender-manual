#!/usr/bin/env python3
"""Conductor pre-commit/pre-push gate (auditor R92-1): every code commit's message carries the seven
pre-commit-review section 3a fields under their exact labels (an optional "N. " prefix is allowed).
A commit that changes only docs/ is exempt. Usage: check-commit-fields.py <repo> <rev-range | --message FILE>"""
import re, subprocess, sys
LABELS = ("Introduced:", "Superseded:", "Removed:", "Remains, and why:",
          "Temporary or experimental code remaining:", "Permanent behavioural coverage preserved:",
          "Unnecessary complexity or duplication:")
def missing(msg):
    lines = [re.sub(r"^\s*\d+\.\s+", "", l) for l in msg.splitlines()]
    return [lab for lab in LABELS if not any(l.startswith(lab) for l in lines)]
def git(repo, *a):
    return subprocess.run(["git", "-C", repo, *a], check=True, capture_output=True, text=True).stdout
def main():
    repo, what = sys.argv[1], sys.argv[2]
    if what == "--message":
        m = missing(open(sys.argv[3]).read()); print("missing:", m) if m else print("ok"); return 1 if m else 0
    bad = 0
    for sha in git(repo, "rev-list", "--reverse", what).split():
        files = git(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", sha).split()
        if all(f.startswith("docs/") for f in files):
            print(f"{sha[:9]} docs-only"); continue
        m = missing(git(repo, "log", "-1", "--format=%B", sha))
        print(f"{sha[:9]} {'MISSING ' + ', '.join(m) if m else 'ok'}"); bad |= bool(m)
    return 1 if bad else 0
sys.exit(main())
