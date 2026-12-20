#!/bin/zsh
cd /private/tmp/claude-501/s/796286061145/scratchpad/cp8/m10/wt
print "== test_architecture.report() =="
/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3 -I tests/architecture/test_architecture.py /private/tmp/claude-501/s/796286061145/scratchpad/cp8/m10/wt
print "== reviewer-pack dependency-graph.py =="
/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3 -I docs/incremental-compiler-recovery/conductor/reviewer-pack/scripts/dependency-graph.py /private/tmp/claude-501/s/796286061145/scratchpad/cp8/m10/wt
