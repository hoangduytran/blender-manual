import re, subprocess, sys
PY = sys.executable
IMPORT = re.compile(r'^(import |from \S+ import )')
for path in sys.argv[1:]:
    original = open(path).read().split('\n')
    lines = [re.sub(r'\s*# noqa: E402$', '', l) for l in original]
    # collapse runs of 2+ blank lines whose neighbours are both import lines (or an import's closing paren)
    out = []
    i = 0
    while i < len(lines):
        if lines[i] == '' and out:
            j = i
            while j < len(lines) and lines[j] == '':
                j += 1
            prev = out[-1]; nxt = lines[j] if j < len(lines) else ''
            prev_is_import = bool(IMPORT.match(prev)) or prev == ')'
            if j - i >= 2 and prev_is_import and IMPORT.match(nxt):
                out.append('')
            else:
                out.extend(lines[i:j])
            i = j
            continue
        out.append(lines[i]); i += 1
    open(path, 'w').write('\n'.join(out))
    flagged = subprocess.run([PY, '-m', 'pycodestyle', '--select=E402', path], capture_output=True, text=True).stdout
    for row in flagged.splitlines():
        n = int(row.split(':')[1]) - 1
        out[n] = out[n] + '  # noqa: E402'
    open(path, 'w').write('\n'.join(out))
    left = subprocess.run([PY, '-m', 'pycodestyle', '--select=E402', path], capture_output=True, text=True).stdout
    print(path, 'restored noqa:', len(flagged.splitlines()), 'E402 left:', len(left.splitlines()))
