"""Fault injection for the restart-gate control (measurement only).

Every Vietnamese Sphinx run completes and hands back its render ticket, but
writes no page: the documents a killed session left pending are never
rendered, so they stay pending, and no renderer reports a failure. (A
renderer that crashes, or returns without a ticket, already stops LiveHTML
before the gate: run 1 and run 2 of this control.)
"""
import builtins
import os
import sys

_ORIGINAL = os.path.join(os.path.dirname(os.__file__), 'sitecustomize.py')
if os.path.isfile(_ORIGINAL):
    with open(_ORIGINAL, encoding='utf-8') as _stream:
        exec(compile(_stream.read(), _ORIGINAL, 'exec'))

_import = builtins.__import__


def _patch():
    html = sys.modules.get('sphinx.builders.html')
    builder = getattr(html, 'StandaloneHTMLBuilder', None) if html is not None else None
    if builder is None or getattr(builder, '_fault_injected', False):
        return
    original = builder.handle_page

    def skip(self, pagename, *args, **kwargs):
        if str(self.outdir).rstrip('/').endswith('/vi') and not pagename.startswith(('genindex', 'search')):
            print(f'fault injection: Vietnamese page not written: {pagename}', flush=True)
            return None
        return original(self, pagename, *args, **kwargs)

    builder.handle_page = skip
    builder._fault_injected = True


def _hooked(name, *args, **kwargs):
    module = _import(name, *args, **kwargs)
    if name.startswith('sphinx'):
        _patch()
    return module


builtins.__import__ = _hooked
