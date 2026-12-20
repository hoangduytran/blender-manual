#!/bin/zsh
# Negative controls of CP8 C5 LOG-CHK on chk4nc = e980f5a5c + L3e r5 + L3f r5 (staged) + L3/LOG-CHK/patch.patch; each
# mutation is reverted from chk4.
cd /private/tmp/claude-501/s/796286061145/scratchpad/cp8/logimpl/chk4nc
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3; WT=../chk4; OUT=../L3/LOG-CHK/negative-controls.txt
echo "Negative controls of CP8 C5 LOG-CHK, run in \$S/cp8/logimpl/chk4nc (e980f5a5c + L3e r5 + L3f r5 + L3/LOG-CHK/patch.patch). Each mutation is reverted from chk4. Full pytest output kept per control." > $OUT
f=tests/architecture/test_architecture.py; T="tests/architecture/test_architecture.py -k test_i_"
nc() {
  local name=$1 expr=$2
  sed -i '' "$expr" $f
  if cmp -s $f $WT/$f; then echo "\n== $name: MUTATION DID NOT APPLY" >> $OUT; return; fi
  echo "\n== $name" >> $OUT; diff $WT/$f $f >> $OUT; echo "run: pytest $T" >> $OUT
  $PY -m pytest -q -p no:cacheprovider ${=T} >> $OUT 2>&1
  cp $WT/$f $f
}
nc "NC1 root calls are no longer configuration" '/^        if self.is_root_call(call):$/{N;s/\n            return True/\n            pass/;}'
nc "NC2 root calls are no longer a stdlib logger on the Sphinx side" 's/^            stdlib = names.is_get_logger(node.func) or names.is_root_call(node)$/            stdlib = names.is_get_logger(node.func)/'
nc "NC3 root calls are no longer a logger in an exempt module" 's/^            if (stdlib or names.obtains_logger(node.func)) and exempt:$/            if names.obtains_logger(node.func) and exempt:/'
nc "NC4 the Sphinx-outside rule removed" 's/^            if names.is_sphinx_get_logger(node.func) and module not in sphinx_side and not exempt:$/            if False:/'
nc "NC5 the Sphinx-outside rule inverted (on the Sphinx side)" 's/^            if names.is_sphinx_get_logger(node.func) and module not in sphinx_side and not exempt:$/            if names.is_sphinx_get_logger(node.func) and module in sphinx_side and not exempt:/'
nc "NC6 R66 R5: the assignment pass reads half the nodes" '/^        for node in nodes:$/{N;s/^        for node in nodes:\n\(            targets = node.targets\)/        for node in nodes[:len(nodes) \/\/ 2]:\n\1/;}'
nc "NC7 root calls lose the imported-name form" 's/^                    elif alias.name in _LOGGING_ROOT_CALLS and node.module == .logging.:$/                    elif False:/'
nc "NC8 the Sphinx-outside rule reports exempt modules too" 's/^            if names.is_sphinx_get_logger(node.func) and module not in sphinx_side and not exempt:$/            if names.is_sphinx_get_logger(node.func) and module not in sphinx_side:/'
nc "NC9 review R4: debug, warn, exception and critical dropped" "s/^_LOGGING_ROOT_CALLS = {'debug', 'info', 'warning', 'warn', 'error', 'exception', 'critical', 'log'}\$/_LOGGING_ROOT_CALLS = {'info', 'warning', 'error', 'log'}/"
nc "NC10 review R6: the import pass reads half the nodes" '/^        for node in nodes:$/{N;s/^        for node in nodes:\n\(            if isinstance(node, ast.Import):\)/        for node in nodes[:len(nodes) \/\/ 2]:\n\1/;}'
cmp -s $f $WT/$f && echo "\nAll mutations reverted (chk4nc equals chk4)." >> $OUT || echo "NOT RESTORED $f" >> $OUT
