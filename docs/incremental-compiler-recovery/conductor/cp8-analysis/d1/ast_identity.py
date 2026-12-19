"""AST identity check for CP8 D1: docstrings stripped, HEAD vs working tree must be identical.

Usage: ast_identity.py REPO [paths...]   (default: every changed .py file in `git diff --name-only HEAD`)
"""
import ast, subprocess, sys
from pathlib import Path

def strip(tree):
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            b = n.body
            if b and isinstance(b[0], ast.Expr) and isinstance(b[0].value, ast.Constant) and isinstance(b[0].value.value, str):
                n.body = b[1:]
    return ast.dump(tree, include_attributes=False)

repo = Path(sys.argv[1])
paths = sys.argv[2:] or [p for p in subprocess.run(['git', '-C', str(repo), 'diff', '--name-only', 'HEAD'],
                                                   capture_output=True, text=True, check=True).stdout.split() if p.endswith('.py')]
bad = 0
for p in paths:
    old = subprocess.run(['git', '-C', str(repo), 'show', f'HEAD:{p}'], capture_output=True, text=True, check=True).stdout
    new = (repo / p).read_text(encoding='utf-8')
    same = strip(ast.parse(old)) == strip(ast.parse(new))
    bad += not same
    print(('IDENTICAL ' if same else 'DIFFERENT ') + p)
print(f'{len(paths)} files checked, {bad} different')
sys.exit(1 if bad else 0)
