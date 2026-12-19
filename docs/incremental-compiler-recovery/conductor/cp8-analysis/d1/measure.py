"""Docstring metrics for a list of modules (CP8 D1).

Usage: measure.py ROOT LISTFILE [--detail]
Counts every FunctionDef/AsyncFunctionDef (methods and nested functions included).
"one line" = docstring without a newline after strip(). Length = end_lineno - lineno + 1
(decorators excluded). Public = name does not start with '_'.
"""
import ast, sys
from pathlib import Path

def kind(node):
    d = ast.get_docstring(node, clean=True)
    if d is None:
        return 'none'
    return 'one' if '\n' not in d.strip() else 'multi'

def main():
    root = Path(sys.argv[1]); files = Path(sys.argv[2]).read_text().split()
    detail = '--detail' in sys.argv
    t = dict(funcs=0, none=0, one=0, multi=0, public_none=0, long_weak=0,
             classes=0, public_class_none=0)
    per = {}
    for rel in files:
        tree = ast.parse((root / rel).read_text(encoding='utf-8'))
        m = dict(funcs=0, none=0, one=0, multi=0, public_none=0, long_weak=0, classes=0, public_class_none=0)
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                k = kind(n); m['funcs'] += 1; m[k] += 1
                pub = not n.name.startswith('_')
                if pub and k == 'none':
                    m['public_none'] += 1
                    if detail: print(f'PUBNONE {rel}:{n.lineno} {n.name}')
                if n.end_lineno - n.lineno + 1 >= 15 and k != 'multi':
                    m['long_weak'] += 1
                    if detail: print(f'LONGWEAK {rel}:{n.lineno} {n.name} ({n.end_lineno - n.lineno + 1} lines, {k})')
            elif isinstance(n, ast.ClassDef):
                m['classes'] += 1
                if not n.name.startswith('_') and ast.get_docstring(n) is None:
                    m['public_class_none'] += 1
                    if detail: print(f'CLASSNONE {rel}:{n.lineno} {n.name}')
        per[rel] = m
        for k in t: t[k] += m[k]
    print(f"modules={len(files)} " + ' '.join(f'{k}={v}' for k, v in t.items()))
    if '--per' in sys.argv:
        for rel, m in per.items():
            print(rel, ' '.join(f'{k}={v}' for k, v in m.items()))

main()
