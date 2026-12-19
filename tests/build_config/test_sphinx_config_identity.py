"""Characterisation tests of the REAL ``manual/conf.py`` under Sphinx.

Invariant protected: **toggling a post-build or runtime switch must not change
the identity Sphinx uses to invalidate its caches**.  Two Sphinx mechanisms
decide how much of a build is redone (design section 1):

* the ``'env'``-scoped config values -- any difference is ``CONFIG_CHANGED``
  and every source is re-read (``[config changed (...)] 2295 added``);
* ``.buildinfo`` -- a hash of the ``'html'``-scoped values taken in
  ``builder.init()``; a mismatch re-writes every page.

Each test instantiates ``sphinx.application.Sphinx`` against the real
``manual/`` source tree (theme + all extensions, output under ``tmp_path``)
and compares the two identities without building anything.  Identity is
captured exactly the way Sphinx does it (design section 9):

* ``env_identity(app)`` -- ``{name: stable_str(value)}`` over
  ``app.config.filter({'env'})``, i.e. the loop in
  ``BuildEnvironment._update_config``;
* ``html_identity(app)`` -- ``app.builder.build_info.config_hash``
  (``sphinx.builders.html._build_info.BuildInfo``).

To stay offline and fast every app gets ``confoverrides={"intersphinx_mapping":
{}}`` and ``NO_INTERSPHINX=1`` unless the test toggles it; both apps of a
comparison always receive identical overrides so the comparison stays valid.
Every app creation costs ~2-5 s (furo + extensions initialise).

Expected today (before the resolver lands):

* identical env -> identical identity: GREEN (baseline sanity);
* ``BF_CHECK_REPEATABLE`` 1 -> 0 -> 1: GREEN or RED depending on the scope
  ``repeatable_builder.py`` registers ``is_check_repeatable`` with (design
  section 6.1 requires scope ``''``);
* ``IS_PILLING_REPEATABLE`` toggle: not a Sphinx value; env and HTML hashes are stable;
* ``NO_INTERSPHINX`` toggle: RED -- ``manual/conf.py:102`` still adds/removes
  ``sphinx.ext.intersphinx`` from ``extensions`` (design section 6.3);
* the four upstream keys test: GREEN -- it documents Sphinx/furo/copybutton
  behaviour the redesign cannot (and does not try to) change.

Run: python3 -m pytest tests/build_config/test_sphinx_config_identity.py -q
"""

from __future__ import annotations

import io
import json
import os
import pickle
from pathlib import Path

import pytest
from sphinx.application import Sphinx
from sphinx.config import Config
from sphinx.environment import _differing_config_keys
from sphinx.util._serialise import stable_str
from sphinx.util.tags import Tags

REPO_ROOT: Path = Path(__file__).resolve().parents[2]
MANUAL_DIR: Path = REPO_ROOT / "manual"

#: Identical for every app so comparisons stay valid; keeps intersphinx offline.
OFFLINE_OVERRIDES: dict[str, object] = {"intersphinx_mapping": {}}

#: Every variable the build reads today; cleared before each app so the only
#: differences between two apps are the ones a test sets on purpose.
BUILD_ENV_VARS: tuple[str, ...] = (
    "BF_LANG",
    "BF_LANGS",
    "BF_BUILD_CONFIG",
    "BUILDDIR",
    "NO_INTERSPHINX",
    "IS_PILLING_REPEATABLE",
    "BF_CHECK_REPEATABLE",
    "BF_SHARED_ASSETS",
    "BF_SHARED_SUBDIRS",
    "BF_SHARED_LINK_MODE",
    "BF_SHARED_COPY_NEW",
    "BF_SHARED_ROOT",
    "BF_SHARED_OVERRIDE_ROOT",
)

UPSTREAM_COSMETIC_KEYS: frozenset[str] = frozenset(
    {"html_css_files", "html_js_files", "html_static_path", "pygments_dark_style"}
)


@pytest.fixture()
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """Isolate build variables and the Sphinx catalogue writer patched by conf.py."""
    from sphinx.util.i18n import CatalogInfo

    write_mo = CatalogInfo.write_mo
    monkeypatch.setattr(CatalogInfo, "write_mo", write_mo)
    monkeypatch.setattr(CatalogInfo, "_write_mo_real", write_mo, raising=False)
    for name in BUILD_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_INTERSPHINX", "1")
    return monkeypatch


def make_app(tmp_path: Path, tag: str, monkeypatch: pytest.MonkeyPatch, **env: str) -> Sphinx:
    """Instantiate Sphinx against the real manual/ with *env* applied (no build).

    ``tag`` isolates the output/doctree directories of each app under
    ``tmp_path`` so no app ever sees another's state (or the repo's ``build/``).
    """
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    build_root = tmp_path / tag / "build"
    return Sphinx(
        srcdir=MANUAL_DIR,
        confdir=MANUAL_DIR,
        outdir=build_root / "en",
        doctreedir=build_root / ".doctrees" / "en",
        buildername="html",
        confoverrides=dict(OFFLINE_OVERRIDES),
        status=io.StringIO(),
        warning=io.StringIO(),
        freshenv=True,
    )


def env_identity(app: Sphinx) -> dict[str, str]:
    """The values ``BuildEnvironment._update_config`` compares to decide CONFIG_CHANGED."""
    return {c.name: stable_str(c.value) for c in app.config.filter(frozenset({"env"}))}


def html_identity(app: Sphinx) -> str:
    """The ``.buildinfo`` config hash: differs -> every page is re-written."""
    return app.builder.build_info.config_hash


def _env_diff(a: dict[str, str], b: dict[str, str]) -> str:
    only_a = sorted(a.keys() - b.keys())
    only_b = sorted(b.keys() - a.keys())
    changed = sorted(k for k in a.keys() & b.keys() if a[k] != b[k])
    return f"only in first={only_a}; only in second={only_b}; changed={changed}"


# ---------------------------------------------------------------------------
# Baseline: identical environment -> identical identity
# ---------------------------------------------------------------------------


def test_identical_environment_gives_identical_env_identity_and_html_hash(
    tmp_path: Path, clean_env: pytest.MonkeyPatch
) -> None:
    first = make_app(tmp_path, "first", clean_env)
    second = make_app(tmp_path, "second", clean_env)
    assert sorted(first.config.extensions) == sorted(second.config.extensions)
    first_env, second_env = env_identity(first), env_identity(second)
    assert first_env == second_env, _env_diff(first_env, second_env)
    assert html_identity(first) == html_identity(second)
    assert "language" in first_env and first.config.language == "en"


# ---------------------------------------------------------------------------
# BF_CHECK_REPEATABLE is post-build only (design sections 5 and 6.1)
# ---------------------------------------------------------------------------


def test_check_repeatable_toggle_leaves_env_identity_and_html_hash_unchanged(
    tmp_path: Path, clean_env: pytest.MonkeyPatch
) -> None:
    on = make_app(tmp_path, "on", clean_env, BF_CHECK_REPEATABLE="1")
    off = make_app(tmp_path, "off", clean_env, BF_CHECK_REPEATABLE="0")
    on_again = make_app(tmp_path, "on_again", clean_env, BF_CHECK_REPEATABLE="1")
    assert on.config.is_check_repeatable is True
    assert off.config.is_check_repeatable is False
    assert on_again.config.is_check_repeatable is True
    on_env, off_env, again_env = env_identity(on), env_identity(off), env_identity(on_again)
    assert on_env == off_env, "BF_CHECK_REPEATABLE=0 must not be a CONFIG_CHANGED: " + _env_diff(on_env, off_env)
    assert off_env == again_env, "BF_CHECK_REPEATABLE back to 1 must not be a CONFIG_CHANGED: " + _env_diff(off_env, again_env)
    assert "is_check_repeatable" not in on_env, "is_check_repeatable must not be 'env'-scoped"
    assert html_identity(on) == html_identity(off) == html_identity(on_again), (
        "BF_CHECK_REPEATABLE must not change the .buildinfo hash (no page rewrite)"
    )


# ---------------------------------------------------------------------------
# IS_PILLING_REPEATABLE is browser configuration: Sphinx never sees it (C4p)
# ---------------------------------------------------------------------------


def test_pilling_repeatable_toggle_preserves_native_identity(
    tmp_path: Path, clean_env: pytest.MonkeyPatch
) -> None:
    """The setting reaches no Sphinx config value: env and HTML identities are equal."""
    off = make_app(tmp_path, "off", clean_env, IS_PILLING_REPEATABLE="0")
    on = make_app(tmp_path, "on", clean_env, IS_PILLING_REPEATABLE="1")
    assert "is_pilling_repeatable" not in off.config and "is_pilling_repeatable" not in on.config
    off_env, on_env = env_identity(off), env_identity(on)
    assert off_env == on_env, _env_diff(off_env, on_env)
    assert html_identity(off) == html_identity(on)


def _client_configuration_writers(app: Sphinx) -> list:
    """The ``build-finished`` listeners conf.py connects to write ``manual_config.json``."""
    return [listener.handler for listener in app.events.listeners.get("build-finished", ())
            if listener.handler.__name__ == "_write_client_configuration"]


def test_static_builds_derive_manual_config_json_from_the_client_projection(
    tmp_path: Path, clean_env: pytest.MonkeyPatch
) -> None:
    """An unmanaged HTML build writes the client document, rewriting it only when it changes."""
    documents = {}
    for value in ("0", "1"):
        app = make_app(tmp_path, f"pilling-{value}", clean_env, IS_PILLING_REPEATABLE=value)
        (writer,) = _client_configuration_writers(app)
        path = Path(app.outdir) / "manual_config.json"
        writer(app, RuntimeError("failed build"))
        assert not path.exists(), "a failed build writes nothing"
        writer(app, None)
        stamp = path.stat()
        writer(app, None)
        assert (path.stat().st_ino, path.stat().st_mtime_ns) == (stamp.st_ino, stamp.st_mtime_ns)
        mask = os.umask(0)
        os.umask(mask)
        assert path.stat().st_mode & 0o777 == 0o666 & ~mask, "served output, created like open() creates files"
        documents[value] = json.loads(path.read_bytes())
    assert documents["0"]["config"]["pilling_repeatable"] is False
    assert documents["1"]["config"]["pilling_repeatable"] is True
    assert documents["0"]["fingerprint"] != documents["1"]["fingerprint"]


def test_only_html_builds_write_manual_config_json(tmp_path: Path, clean_env: pytest.MonkeyPatch) -> None:
    """Another builder (gettext, latex, …) writes no ``manual_config.json``; the HTML builder does."""
    app = make_app(tmp_path, "builders", clean_env)
    (writer,) = _client_configuration_writers(app)
    path = Path(app.outdir) / "manual_config.json"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(app.builder, "name", "gettext")
        writer(app, None)
    assert not path.exists()
    writer(app, None)
    assert path.is_file(), "negative control: the same call from the HTML builder writes it"


# ---------------------------------------------------------------------------
# NO_INTERSPHINX must not change the extension list (design section 6.3)
# ---------------------------------------------------------------------------


def test_no_intersphinx_toggle_leaves_extensions_and_env_identity_unchanged(
    tmp_path: Path, clean_env: pytest.MonkeyPatch
) -> None:
    online = make_app(tmp_path, "online", clean_env, NO_INTERSPHINX="")
    local = make_app(tmp_path, "local", clean_env, NO_INTERSPHINX="1")
    assert sorted(online.config.extensions) == sorted(local.config.extensions), (
        "extension membership must not depend on NO_INTERSPHINX (CONFIG_EXTENSIONS_CHANGED -> full re-read); "
        f"online={sorted(online.config.extensions)} local={sorted(local.config.extensions)}"
    )
    assert "sphinx.ext.intersphinx" in online.config.extensions, "intersphinx is always enabled (offline policy via cache limit)"
    online_env, local_env = env_identity(online), env_identity(local)
    assert online_env == local_env, "`make ... local` must not be a CONFIG_CHANGED: " + _env_diff(online_env, local_env)


# ---------------------------------------------------------------------------
# The four upstream keys (design section 1) -- documentation, GREEN today
# ---------------------------------------------------------------------------


def test_upstream_cosmetic_keys_are_runtime_mutations_made_after_the_config_compare(
    tmp_path: Path, clean_env: pytest.MonkeyPatch
) -> None:
    """Design section 1: four keys always show up in ``The configuration has
    changed (N options: ...)`` on a second identical run and are *not ours*:

    * ``html_css_files`` / ``html_js_files`` -- Sphinx's own ``init_css_files``
      / ``init_js_files`` do ``attrs.setdefault('priority', 800)`` on the dicts
      inside the config value during ``builder.init()``, after the compare;
    * ``html_static_path`` -- ``sphinx_copybutton`` appends an absolute
      site-packages path at ``builder-inited``;
    * ``pygments_dark_style`` -- furo registers it from the *theme* ``setup()``
      inside ``builder.init()``, so it is absent from the fresh ``conf.py``
      ``Config`` (``not_in_both``) and never enters the ``filter({'env'})`` loop.

    They are logged by ``_differing_config_keys`` but never invalidate
    anything, so the redesign leaves them alone and its diff tool explains
    them.  This test pins that explanation: the keys are missing / plain in a
    pre-init ``Config`` and mutated / registered only after ``builder.init()``.
    """
    pre_init = Config.read(MANUAL_DIR, overrides=dict(OFFLINE_OVERRIDES), tags=Tags())
    pre_init.pre_init_values()
    assert "pygments_dark_style" not in pre_init._options, "furo registers pygments_dark_style only from the theme setup()"
    # html_css_files / html_js_files / html_static_path are registered by
    # sphinx.builders.html.setup(), not core options, so before extension setup
    # only the raw conf.py values exist (the compare in _update_config happens
    # after that setup but before builder.init() mutates them).
    for name in ("html_css_files", "html_js_files", "html_static_path"):
        assert name not in pre_init._options, f"{name} is registered by the html builder, not core"
    raw_css_files = pre_init._raw_config["html_css_files"]
    assert isinstance(raw_css_files[0], str), f"conf.py declares plain strings: {raw_css_files!r}"
    assert pre_init._raw_config["html_static_path"] == ["../build_files/theme"]

    app = make_app(tmp_path, "app", clean_env)
    assert "pygments_dark_style" in app.config._options, "registered by furo during builder.init()"
    first_css = app.config.html_css_files[0]
    assert isinstance(first_css, tuple) and first_css[1].get("priority") == 800, f"init_css_files mutated: {first_css!r}"
    first_js = app.config.html_js_files[0]
    assert isinstance(first_js, tuple) and first_js[1].get("priority") == 800, f"init_js_files mutated: {first_js!r}"
    assert len(app.config.html_static_path) == 2 and os.path.isabs(app.config.html_static_path[1]), (
        f"sphinx_copybutton appends its absolute _static path: {app.config.html_static_path!r}"
    )

    # What a second run logs: the pickled (post-init) config against a fresh conf.py.
    pickled = pickle.loads(pickle.dumps(app.config))
    differing = _differing_config_keys(pickled, pre_init)
    assert UPSTREAM_COSMETIC_KEYS <= differing, f"expected the four upstream keys in {sorted(differing)}"
    # ...and none of them is an 'env'-scoped value that the fresh config also has,
    # which is why they never trigger CONFIG_CHANGED.
    env_keys_in_both = {
        c.name for c in app.config.filter(frozenset({"env"})) if c.name in pre_init._options
    }
    assert not (UPSTREAM_COSMETIC_KEYS & env_keys_in_both), sorted(UPSTREAM_COSMETIC_KEYS & env_keys_in_both)
