"""Share static/image assets across language builds (one canonical copy).

Each translated build writes a full copy of ``_static`` (~10 MB) and ``_images``
(~250 MB) into ``build/<lang>/``. The image set is byte-for-byte identical across
languages (the same English screenshots), so copying it per language wastes both
disk *and* build time.

This extension centralises every shared asset under ``build/shared/`` and lets a
language reference it instead of re-copying:

English is the producer of ``build/shared`` and every other language a consumer,
so the two get different layouts. English needs none of the consumers' override
machinery: no per-file links of its own.

``_images`` (the expensive, fully-shared tree, ~3,250 files)
    English: ``build/en/_images`` is ONE relative directory link to
    ``../shared/_images``. Sphinx's image-copy step is patched to write a changed
    or missing image straight into the shared tree (atomically); nothing is
    linked. The HTML keeps its ``../_images/x.png`` paths. English falls back to
    the per-file layout below only when it has its own ``locale/en/_images``
    overrides, or when directory symlinks are not used (link mode ``copy`` /
    ``hardlink``, or a platform without them). A per-file English tree from the
    older layout is migrated at the next English build.
    Consumers: ``build/<lang>/_images`` is a real directory with a per-file link
    to each shared image holding the source's bytes, so a ``locale/<lang>``
    override or addition replaces one file without touching the shared tree.
    An image the shared tree lacks (or holds stale) is copied language-locally.

``_static`` (~45 files, a few genuinely per-language)
    English: real files, written natively by Sphinx. At ``build-finished`` every
    English file that is not language-owned and differs from (or is missing in)
    ``build/shared/_static`` is published there atomically: theme edits and
    Sphinx's own files (``doctools.js`` after an upgrade) alike.
    Consumers: immediately before Sphinx's ``copy_static_files`` (wrapped at
    ``builder-inited``) every link in ``build/<lang>/_static`` is removed, so
    Sphinx writes real files instead of writing through a link into the shared
    tree; until then the links keep serving. At ``build-finished`` a file
    identical to the shared copy becomes a link to it; any other stays real.
    This reconciliation runs after every other ``build-finished`` listener
    (``BUILD_FINISHED_PRIORITY``): the Furo theme rewrites ``_static/pygments.css``
    in place at ``build-finished``, so English must publish the theme's final bytes
    and a consumer must not link that file before the theme has written it.
    Sphinx's language-specific generated files
    (``SHARED_ASSETS_LANGUAGE_STATIC_FILES``: ``documentation_options.js``,
    ``language_data.js``, ``translations.js``) are always real per language, for
    English too, and never enter the shared tree.

Per-language overrides
    A language may override or add an asset by dropping a file under
    ``locale/<lang>/_images/`` or ``locale/<lang>/_static/`` (relative path mirrors
    the shared tree). Applied at ``build-finished``: the symlink is **unlinked
    first**, then the real bytes are copied over it (a plain copy would follow the
    symlink and corrupt the shared base for every language). A file with no shared
    counterpart is copied in as a new asset when ``shared_assets_copy_new`` is set.
    Override and added paths are language-owned: they are never seeded into the
    shared tree, whatever the build order, so they cannot reach another language.
    ``locale/en/_images`` may override a shared image for English too; English
    then uses the per-file ``_images`` layout so its override stays its own.

No ``foo.<lang>.png`` convention
    ``manual/conf.py`` pins ``figure_language_filename`` to ``"{root}{ext}"`` for
    this shared-assets model. Image localization is intentionally same-path
    ``locale/<lang>/_images`` override, not Sphinx's language-suffixed filename
    lookup.

Resolution is purely filesystem-level: the emitted HTML keeps its existing
``../_images/foo.png`` references and resolves through the symlinks, so there is no
FOUC and crawlers / no-JS / print all work.

Exclusive English ownership (owner decision 2026-12-06)
    Only the English build (``SHARED_ASSETS_OWNER_LANGUAGE``) creates, updates or
    removes anything under ``build/shared``. Any other language, including a bare
    ``sphinx-build -D language=vi``, is a read-only consumer: it links to a shared
    file holding the bytes it needs and otherwise keeps a language-local file
    (missing or stale shared files are reported, never repaired). Every shared
    write goes through ``common.shared_resources.atomic_copy`` (temporary sibling +
    ``os.replace``), so a concurrent reader never sees a missing or partial file.
    A successful English build then calls ``common.shared_resources.publish``,
    and the launcher starts other languages only after that (English first,
    whatever order was requested; see ``tools/common/shared_resources.py``).

Cross-platform: symlinks are used where the OS allows them unprivileged
(Linux/macOS, and Windows with Developer Mode); otherwise ``link_or_copy`` falls
back to a hardlink (NTFS, same volume) and finally to a plain copy, so the build
stays correct everywhere and only loses the disk/time saving in the worst case.
"""

from __future__ import annotations

import sys
from pathlib import Path

# tools/ is not on sys.path during a Sphinx build (only build_files/extensions
# is, via conf.py). Add it so extensions can reuse common tool helpers.
_REPO_ROOT = Path(__file__).resolve().parents[3]
_TOOLS = _REPO_ROOT / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

from common.constants import SHARED_ASSETS_LANGUAGE_STATIC_FILES  # type: ignore[import-not-found]  # noqa: E402
from common.shared_resources import publish, withdraw  # type: ignore[import-not-found]  # noqa: E402

from . import images, static  # noqa: E402
from .overrides import apply_overrides, language_owned_paths  # noqa: E402
from .paths import current_lang, is_active, override_root, owns_shared, shared_root  # noqa: E402
from .progress import logger, on_env_before_read_docs, on_env_check_consistency, on_env_updated  # noqa: E402
from .static import dedup_subdir, publish_subdir  # noqa: E402

_GENERATED_LANGUAGE_FILES = {"_static": frozenset(Path(name) for name in SHARED_ASSETS_LANGUAGE_STATIC_FILES)}

# Sphinx calls listeners in ascending priority (default 500). The shared-tree reconciliation
# must see the output's final bytes, after themes and extensions have written theirs
# (Furo: _static/pygments.css at build-finished, in place).
BUILD_FINISHED_PRIORITY = 900


def on_builder_inited(app) -> None:
    """An English build starts updating build/shared: withdraw the readiness stamp first, so a
    build that fails part-way leaves the tree unpublished (republished at build-finished)."""
    if is_active(app) and owns_shared(app):
        withdraw(shared_root(app))


def on_build_finished(app, exception) -> None:
    if exception is not None:
        return
    if not is_active(app):
        return

    mode = app.config.shared_assets_link_mode
    copy_new = app.config.shared_assets_copy_new
    shared_base = shared_root(app)
    out_root = Path(app.outdir)
    override_base = override_root(app) / current_lang(app)

    logger.info(
        "shared_assets: build-finished reconciliation starting for %s",
        ", ".join(app.config.shared_assets_subdirs),
    )
    owner = owns_shared(app)
    for subdir in app.config.shared_assets_subdirs:
        out_dir = out_root / subdir
        shared_dir = shared_base / subdir
        language_owned = language_owned_paths(override_base / subdir, out_dir) | _GENERATED_LANGUAGE_FILES.get(
            subdir, frozenset())
        if owner:
            # English produces the shared tree: its real output files are published there
            # (only what changed); English itself keeps real files and links nothing.
            publish_subdir(out_dir, shared_dir, language_owned=language_owned)
        else:
            # A consumer links each file identical to the shared copy; the rest stay real.
            dedup_subdir(out_dir, shared_dir, mode, language_owned=language_owned)
        apply_overrides(
            override_base / subdir,
            out_dir,
            shared_dir,
            copy_new=copy_new,
            mode=mode,
        )
    if owner:
        # Last step, after a successful English update: consumers may start now.
        publish(shared_base)


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

def setup(app):
    # Rebuild scope "" for all six: this extension only copies/links assets at
    # build-finished. HTML references to _images/_static are the same whether
    # the target is a copy or a link, so none of these values changes how a
    # source is read ("env") or how a page renders ("html"); registering them
    # as "env" made changing e.g. the link mode re-read every document.
    app.add_config_value("shared_assets_enabled", True, "")
    app.add_config_value("shared_assets_root", "", "")
    app.add_config_value("shared_assets_subdirs", ["_images", "_static"], "")
    app.add_config_value("shared_assets_override_root", "", "")
    app.add_config_value("shared_assets_link_mode", "auto", "")
    app.add_config_value("shared_assets_copy_new", True, "")

    app.connect("builder-inited", on_builder_inited)
    app.connect("builder-inited", images.on_builder_inited)
    app.connect("builder-inited", static.on_builder_inited)
    app.connect("env-before-read-docs", on_env_before_read_docs)
    app.connect("env-updated", on_env_updated)
    app.connect("env-check-consistency", on_env_check_consistency)
    app.connect("build-finished", on_build_finished, priority=BUILD_FINISHED_PRIORITY)
    return {
        "version": "1.0",
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }
