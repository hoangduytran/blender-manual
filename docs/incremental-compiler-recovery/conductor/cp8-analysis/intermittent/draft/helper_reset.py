"""DRAFT (not applied): simulates the proposed change to tests/repeatable/test_repeatable_sphinx_build.py::_app,
which resets Sphinx's process-wide translators before each in-process build."""
import test_repeatable_sphinx_build as m

_original = m._app


def _app(root, out_name, language, fresh=True, **overrides):
    from sphinx import locale
    locale.translators.clear()   # proposed first line of _app()
    return _original(root, out_name, language, fresh, **overrides)


m._app = _app
