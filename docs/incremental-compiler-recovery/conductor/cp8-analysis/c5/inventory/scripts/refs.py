"""Read-only: for each constant name, list referencing functions in production code."""
import ast, sys, pathlib
repo = pathlib.Path(sys.argv[1])
names = sys.argv[2:]
files = [p for d in ('tools', 'build_files') for p in (repo/d).rglob('*.py') if '__pycache__' not in p.parts]
files.append(repo/'manual'/'conf.py')
for name in names:
    hits = []
    for f in files:
        try:
            tree = ast.parse(f.read_text(encoding='utf-8'))
        except Exception:
            continue
        stack = []
        def visit(node, ctx):
            for child in ast.iter_child_nodes(node):
                c = ctx
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    c = ctx + [child.name]
                if (isinstance(child, ast.Name) and child.id == name) or (isinstance(child, ast.Attribute) and child.attr == name) or (isinstance(child, ast.alias) and (child.asname or child.name) == name):
                    hits.append(f"{f.relative_to(repo)}:{getattr(child,'lineno','?')}:{'.'.join(c) or '<module>'}")
                visit(child, c)
        visit(tree, [])
    print(f"=== {name}: {len(hits)}")
    seen = set()
    for h in hits:
        key = h.split(':')[0] + ':' + h.split(':')[2]
        if key in seen: continue
        seen.add(key); print('  ' + h)
