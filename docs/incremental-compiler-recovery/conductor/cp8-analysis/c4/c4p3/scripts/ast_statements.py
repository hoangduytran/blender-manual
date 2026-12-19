"""Executable statements by AST (line splitting cannot change the count), per file, at two git revisions/trees.

A statement is any ast.stmt node, nested ones included, except docstrings (a str-constant Expr first in a
module, class or function body), imports, and def/class statements (counted separately).
Usage: ast_statements.py REPO BEFORE AFTER FILE...
"""
import ast, subprocess, sys
repo, before, after, files = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]


def source(rev, path):
    run = subprocess.run(["git", "-C", repo, "show", f"{rev}:{path}"], capture_output=True)
    return run.stdout.decode() if run.returncode == 0 else None


def count(text):
    if text is None:
        return {"statements": 0, "imports": 0, "headers": 0}
    tree = ast.parse(text); docstrings = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and body:
            first = body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docstrings.add(id(first))
    stmts = [n for n in ast.walk(tree) if isinstance(n, ast.stmt) and id(n) not in docstrings]
    imports = sum(isinstance(n, (ast.Import, ast.ImportFrom)) for n in stmts)
    headers = sum(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) for n in stmts)
    return {"statements": len(stmts) - imports - headers, "imports": imports, "headers": headers}


tot = {k: [0, 0] for k in ("statements", "imports", "headers")}
print(f"{'file':52s} {'statements':>22s} {'imports':>12s} {'def/class':>12s}")
for path in files:
    b, a = count(source(before, path)), count(source(after, path))
    for k in tot:
        tot[k][0] += b[k]; tot[k][1] += a[k]
    print(f"{path:52s} {b['statements']:>6d} -> {a['statements']:<5d}{a['statements']-b['statements']:+5d}"
          f" {b['imports']:>4d}->{a['imports']:<4d} {b['headers']:>5d}->{a['headers']:<5d}")
print(f"{'TOTAL':52s} " + "  ".join(f"{k} {v[0]} -> {v[1]} ({v[1]-v[0]:+d})" for k, v in tot.items()))
