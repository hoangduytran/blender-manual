#!/bin/zsh
# Negative control of CP8 C5 F2 on f2nc = 0639a9e6f + L3/F2/patch.patch; the mutation is reverted from f2.
cd /private/tmp/claude-501/s/796286061145/scratchpad/cp8/logimpl/f2nc
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3; WT=../f2; OUT=../L3/F2/negative-controls.txt; f=tools/serve_docs.py
T=tests/search/test_serve_docs_bind_failure.py
echo "Negative control of CP8 C5 F2 in \$S/cp8/logimpl/f2nc (0639a9e6f + L3/F2/patch.patch). Full pytest output kept." > $OUT
$PY - <<'P'
import pathlib
p = pathlib.Path('tools/serve_docs.py'); s = p.read_text()
new = '''        # Own state first: a failed bind makes socketserver call server_close() from super().__init__ (CP8 C5 F2).
        self.serving_owner = serving_owner
        self._pool = ThreadPoolExecutor(max_workers=max_workers)
        self.dom_streams = None
        super().__init__(server_address, RequestHandlerClass)
'''
old = '''        super().__init__(server_address, RequestHandlerClass)
        self.serving_owner = serving_owner
        self._pool = ThreadPoolExecutor(max_workers=max_workers)
        self.dom_streams = None
'''
assert s.count(new) == 1
p.write_text(s.replace(new, old))
P
echo "\n== NC1 the old order restored (_pool and dom_streams after super().__init__)" >> $OUT
diff $WT/$f $f >> $OUT; echo "run: pytest $T" >> $OUT
$PY -m pytest -q -p no:cacheprovider $T >> $OUT 2>&1
cp $WT/$f $f
cmp -s $f $WT/$f && echo "\nMutation reverted (f2nc equals f2)." >> $OUT || echo "NOT RESTORED $f" >> $OUT
