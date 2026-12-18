"""Record every open of a translator catalogue (blender_manual.po) with its caller (measurement only)."""
import json
import os
import sys
import time
import traceback

# Chain to the interpreter's own sitecustomize, which this module shadows on PYTHONPATH.
_ORIGINAL = os.path.join(os.path.dirname(os.__file__), 'sitecustomize.py')
if os.path.isfile(_ORIGINAL):
    with open(_ORIGINAL, encoding='utf-8') as _stream:
        exec(compile(_stream.read(), _ORIGINAL, 'exec'))

_LOG = os.environ.get('BF_PO_READ_PROBE_LOG')
if _LOG:
    def _audit(event, args):
        if event != 'open' or not args or not isinstance(args[0], (str, bytes, os.PathLike)):
            return
        path = os.fsdecode(args[0])
        if not path.endswith('/LC_MESSAGES/blender_manual.po'):
            return
        mode = args[1] if len(args) > 1 and isinstance(args[1], str) else ''
        frames = [f'{os.path.basename(f.filename)}:{f.name}' for f in traceback.extract_stack()[:-1]
                  if '/tools/' in f.filename or '/sphinx_intl/' in f.filename or '/tests/conductor/' in f.filename]
        try:
            size = os.stat(path).st_size
        except OSError:
            size = None
        record = dict(t=time.time(), pid=os.getpid(), argv0=os.path.basename(sys.argv[0]) if sys.argv else '',
                      path=path.rsplit('/locale/', 1)[-1], mode=mode, size=size, callers=frames[-4:])
        with open(_LOG, 'a', encoding='utf-8') as stream:
            stream.write(json.dumps(record) + '\n')
    sys.addaudithook(_audit)
