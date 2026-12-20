#!/bin/zsh
cd /private/tmp/claude-501/s/796286061145/scratchpad/cp8/m10/wt
git rev-parse HEAD; git status --porcelain | wc -l
/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3 -m pytest -q -p no:cacheprovider tests/architecture/test_architecture.py
