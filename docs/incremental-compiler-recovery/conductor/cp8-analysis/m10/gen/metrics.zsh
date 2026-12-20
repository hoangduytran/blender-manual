#!/bin/zsh
for r in fe364f92b; do /Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3 -I /private/tmp/claude-501/s/796286061145/scratchpad/cp8/m10/wt/docs/incremental-compiler-recovery/conductor/reviewer-pack/scripts/code-metrics.py /private/tmp/claude-501/s/796286061145/scratchpad/cp8/m10/wt $r > /private/tmp/claude-501/s/796286061145/scratchpad/cp8/m10/gen/$r.json; echo "$r exit $?"; done
