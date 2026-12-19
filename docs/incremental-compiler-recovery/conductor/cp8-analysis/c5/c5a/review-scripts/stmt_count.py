import ast, sys
def stmts(path, names=None):
    tree = ast.parse(open(path).read())
    out = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and (names is None or node.name in names):
            n = sum(isinstance(x, ast.stmt) for x in ast.walk(node)) - 1
            # exclude docstring
            if node.body and isinstance(node.body[0], ast.Expr) and isinstance(getattr(node.body[0], 'value', None), ast.Constant) and isinstance(node.body[0].value.value, str):
                n -= 1
            out[node.name] = n
    return out
def total(path):
    tree = ast.parse(open(path).read())
    return sum(isinstance(x, ast.stmt) for x in ast.walk(tree)) - sum(1 for x in ast.walk(tree) if isinstance(x,(ast.FunctionDef,ast.ClassDef,ast.AsyncFunctionDef,ast.Module)) and x.body and isinstance(x.body[0],ast.Expr) and isinstance(x.body[0].value,ast.Constant) and isinstance(x.body[0].value.value,str))
moved = ['_touches_any','image_size','freeze','geometry_paths','geometry_key','decode_geometry','_render_size','_read_geometry','_is_geometry_record','geometry_snapshot','_is_other_owner','image_state','startup_geometry','save_geometry_changes','image_delta','affected_documents']
old = stmts(sys.argv[1], set(moved)); new = stmts(sys.argv[2])
print('old moved fns', sum(old.values()), old)
print('new image_geometry fns', sum(new.values()), new)
for a,b in zip(sys.argv[3::2], sys.argv[4::2]):
    print(a.split('tools/')[-1], total(a), '->', total(b), total(b)-total(a))
