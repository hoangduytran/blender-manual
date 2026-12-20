#!/bin/zsh
# check_prints with the R78-2 header. Usage: check_prints_record.zsh <worktree> <out> [paths...]
# Without paths, the checker's own defaults are used (they resolve against the checker's repository, not cwd).
set -u
W=$1; O=$2; shift 2
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
CP=/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual/.cursor/skills/translation-workflow/check_prints.py
cd $W || exit 2
{
  print "root scanned (cwd; explicit paths resolve against it): $W"
  print "paths: ${*:-<checker defaults: tools, build_files, manual/conf.py under the checker's own repository>}"
  print "git rev-parse HEAD: $(git rev-parse HEAD)"
  print "uncommitted paths: $(git status --porcelain | wc -l | tr -d ' ')"
  print "check_prints.py: $CP"
  print "check_prints.py sha256: $(shasum -a 256 $CP | cut -c1-64)"
  print "\$ $PY $CP --all $*"
  print
  $PY $CP --all "$@" 2>&1
} > $O
tail -1 $O
