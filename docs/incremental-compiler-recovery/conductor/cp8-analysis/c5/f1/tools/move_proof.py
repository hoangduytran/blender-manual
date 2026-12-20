#!/usr/bin/env python3
"""B2 pure-move proof: every top-level name of tools/livehtml/shutdown_signals.py (other than its imports and its
logger) has a byte-identical source segment and an identical AST in the pre-move watcher.py; and none of them is
still defined in the post-move watcher.py. Usage: move_proof.py PREMOVE_WATCHER MODULE POSTMOVE_WATCHER"""
import ast, sys
from pathlib import Path

def defs(path):
    text = Path(path).read_text(); tree = ast.parse(text); out = {}
    for node in tree.body:
        names = ([node.name] if isinstance(node, (ast.FunctionDef, ast.ClassDef)) else
                 [t.id for t in node.targets if isinstance(t, ast.Name)] if isinstance(node, ast.Assign) else
                 [node.target.id] if isinstance(node, ast.AnnAssign) else [])
        for name in names:
            out[name] = (ast.get_source_segment(text, node, padded=True), ast.dump(node))
    return out

pre, mod, post = (defs(p) for p in sys.argv[1:4])
ok = True
for name, (source, dump) in mod.items():
    if name in ('_logger',):
        print(f'{name}: module logger (logging.getLogger(__name__)), not moved'); continue
    same_source = pre.get(name, (None,))[0] == source
    same_ast = pre.get(name, (None, None))[1] == dump
    gone = name not in post
    ok &= same_source and same_ast and gone
    print(f'{name}: source identical={same_source} ast identical={same_ast} removed from watcher={gone}')
print('PURE MOVE' if ok else 'NOT A PURE MOVE')
sys.exit(0 if ok else 1)
