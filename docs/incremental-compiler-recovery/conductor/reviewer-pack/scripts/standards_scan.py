import ast, sys, pathlib, io, tokenize
for path in sys.argv[1:]:
    src = pathlib.Path(path).read_text(); tree = ast.parse(src); name = pathlib.Path(path).name
    lines = src.splitlines()
    def code_lines(node):
        n = 0
        body_start = node.body[0]
        if isinstance(body_start, ast.Expr) and isinstance(getattr(body_start,'value',None), ast.Constant) and isinstance(body_start.value.value,str):
            skip = set(range(body_start.lineno, body_start.end_lineno+1))
        else: skip=set()
        for i in range(node.lineno, node.end_lineno+1):
            s = lines[i-1].strip()
            if s and not s.startswith('#') and i not in skip: n += 1
        return n
    for node in ast.walk(tree):
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
            public = not node.name.startswith('_')
            doc = ast.get_docstring(node) is not None
            hints = node.returns is not None and all(a.annotation is not None for a in node.args.args if a.arg not in ('self','cls'))
            n = code_lines(node)
            flags=[]
            if n>40: flags.append(f'LEN{n}')
            if public and not doc: flags.append('NODOC')
            if public and not hints: flags.append('NOHINT')
            if flags: print(f'{name}:{node.lineno} {node.name} {" ".join(flags)}')
        if isinstance(node,(ast.Import,ast.ImportFrom)) and node.col_offset>0:
            print(f'{name}:{node.lineno} INLINE-IMPORT {ast.unparse(node)}')
        if isinstance(node, ast.ExceptHandler):
            t = ast.unparse(node.type) if node.type else 'bare'
            if t in ('bare','Exception','BaseException'): print(f'{name}:{node.lineno} BROAD-EXCEPT {t}')
        if isinstance(node, ast.Call) and getattr(node.func,'id',None)=='print': print(f'{name}:{node.lineno} PRINT')
        if isinstance(node, ast.Call) and ast.unparse(node.func) in ('subprocess.run','subprocess.Popen','subprocess.check_output'):
            kws={k.arg for k in node.keywords}
            print(f'{name}:{node.lineno} SUBPROCESS {ast.unparse(node.func)} timeout={"timeout" in kws} check={"check" in kws}')
        if isinstance(node, ast.Import) and any(a.name=='re' for a in node.names): print(f'{name}:{node.lineno} STDLIB-RE')
