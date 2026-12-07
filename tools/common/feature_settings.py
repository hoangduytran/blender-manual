"""Each optional feature's own build settings, behind one small interface.

The core record (:class:`common.build_config.MultiLanguageBuildConfig`) knows
nothing about Repeat Pills, shared assets or Find. It holds one section per
entry in :data:`FEATURE_SECTIONS` and asks every section, through
:class:`FeatureSettings`, for its part of each projection:

    from_environment  the feature's own ``BF_*`` switches
    from_inputs       its keys of a stored snapshot's ``inputs`` (popped)
    inputs            its keys written to the snapshot's ``inputs``
    sphinx_html       its values that change rendered pages   ('html' scope)
    post_build        its values used after Sphinx finished    ('' scope)
    sphinx_values     the ``conf.py`` names it sets
    watch_subdirs     ``locale/<lang>/<subdir>`` dirs a live rebuild watches
    describe          its line in the launcher's summary ("" for none)

The sections are plain data. A feature's implementation (Sphinx extension,
server hook, index builder) may be absent; its settings still resolve, so a
snapshot reads the same whichever features are installed.

Keys and values are exactly those the record wrote before the sections existed,
so snapshots, fingerprints and ``conf.py`` values are unchanged.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from common.constants import (  # type: ignore[import-not-found]
    ENV_CHECK_REPEATABLE,
    ENV_PILLING_REPEATABLE,
    ENV_SHARED_ASSETS,
    ENV_SHARED_COPY_NEW,
    ENV_SHARED_LINK_MODE,
    ENV_SHARED_OVERRIDE_ROOT,
    ENV_SHARED_ROOT,
    ENV_SHARED_SUBDIRS,
    OVERRIDE_SUBDIRS,
    REPEATABLE_MISMATCH_FILENAME,
    REPEATABLE_PICKLE_FILENAME,
    REPEATABLE_PO_FILENAME,
    SEARCH_INDEX_FILENAME,
)
from common.env_values import flag, split_words, text  # type: ignore[import-not-found]


class FeatureSettings(Protocol):
    """What the core build record needs from one feature's settings."""

    @classmethod
    def from_environment(cls, environ: Mapping[str, str]) -> "FeatureSettings": ...
    @classmethod
    def from_inputs(cls, inputs: dict[str, Any]) -> "FeatureSettings": ...
    def inputs(self) -> dict[str, Any]: ...
    def sphinx_html(self) -> dict[str, Any]: ...
    def post_build(self) -> dict[str, Any]: ...
    def sphinx_values(self) -> dict[str, Any]: ...
    def watch_subdirs(self) -> tuple[str, ...]: ...
    def describe(self) -> str: ...


def _yes(value: bool) -> str:
    return "yes" if value else "no"


@dataclass(frozen=True, slots=True)
class RepeatableSettings:
    """Repeat Pills: the repeatable inventory (post-build) and the pills (html)."""

    check: bool = True       # BF_CHECK_REPEATABLE: write build/<lang>/repeatable.*
    pilling: bool = False    # IS_PILLING_REPEATABLE: render pills into pages

    @classmethod
    def from_environment(cls, environ: Mapping[str, str]) -> "RepeatableSettings":
        return cls(check=flag(environ, ENV_CHECK_REPEATABLE, True),
                   pilling=flag(environ, ENV_PILLING_REPEATABLE, False))

    @classmethod
    def from_inputs(cls, inputs: dict[str, Any]) -> "RepeatableSettings":
        return cls(check=bool(inputs.pop("check_repeatable", True)),
                   pilling=bool(inputs.pop("pilling_repeatable", False)))

    def inputs(self) -> dict[str, Any]:
        return {"check_repeatable": self.check, "pilling_repeatable": self.pilling}

    def sphinx_html(self) -> dict[str, Any]:
        return {"pilling_repeatable": self.pilling}

    def post_build(self) -> dict[str, Any]:
        return {
            "check_repeatable": self.check,
            "repeatable_pickle_filename": REPEATABLE_PICKLE_FILENAME,
            "repeatable_po_filename": REPEATABLE_PO_FILENAME,
            "repeatable_mismatch_filename": REPEATABLE_MISMATCH_FILENAME,
        }

    def sphinx_values(self) -> dict[str, Any]:
        return {
            "is_pilling_repeatable": self.pilling,
            "is_check_repeatable": self.check,
            "repeatable_pickle_filename": REPEATABLE_PICKLE_FILENAME,
            "repeatable_po_filename": REPEATABLE_PO_FILENAME,
            "repeatable_mismatch_filename": REPEATABLE_MISMATCH_FILENAME,
        }

    def watch_subdirs(self) -> tuple[str, ...]:
        return ()

    def describe(self) -> str:
        return f"check_repeatable: {_yes(self.check)}   pilling_repeatable: {_yes(self.pilling)}"


@dataclass(frozen=True, slots=True)
class SharedAssetsConfig:
    """Post-build asset sharing (build_files/extensions/shared_assets/).

    Acts at ``build-finished`` only: HTML references to ``_images``/``_static``
    are path-stable whether the target is a copy or a link, so none of this is
    doctree or page identity.
    """

    enabled: bool = True
    subdirs: tuple[str, ...] = OVERRIDE_SUBDIRS
    link_mode: str = "auto"
    copy_new: bool = True
    root: str = ""            # "" -> <build_root>/shared, derived by the extension
    override_root: str = ""   # "" -> locale/, derived by the extension

    @classmethod
    def from_environment(cls, environ: Mapping[str, str]) -> "SharedAssetsConfig":
        return cls(
            enabled=flag(environ, ENV_SHARED_ASSETS, True),
            subdirs=split_words(text(environ, ENV_SHARED_SUBDIRS, ""), OVERRIDE_SUBDIRS),
            link_mode=text(environ, ENV_SHARED_LINK_MODE, "auto"),
            copy_new=flag(environ, ENV_SHARED_COPY_NEW, True),
            root=text(environ, ENV_SHARED_ROOT, ""),
            override_root=text(environ, ENV_SHARED_OVERRIDE_ROOT, ""),
        )

    @classmethod
    def from_inputs(cls, inputs: dict[str, Any]) -> "SharedAssetsConfig":
        stored = inputs.pop("shared_assets", None)
        if stored is None:
            return cls()
        if isinstance(stored, cls):
            return stored
        values = dict(stored)
        if isinstance(values.get("subdirs"), list):
            values["subdirs"] = tuple(values["subdirs"])
        return cls(**values)

    def inputs(self) -> dict[str, Any]:
        values = dataclasses.asdict(self)
        values["subdirs"] = list(self.subdirs)
        return {"shared_assets": values}

    def sphinx_html(self) -> dict[str, Any]:
        return {}

    def post_build(self) -> dict[str, Any]:
        return {"shared_assets": {
            "enabled": self.enabled,
            "subdirs": list(self.subdirs),
            "link_mode": self.link_mode,
            "copy_new": self.copy_new,
            "root": self.root,
            "override_root": self.override_root,
        }}

    def sphinx_values(self) -> dict[str, Any]:
        return {
            "shared_assets_enabled": self.enabled,
            "shared_assets_subdirs": list(self.subdirs),
            "shared_assets_link_mode": self.link_mode,
            "shared_assets_copy_new": self.copy_new,
            "shared_assets_root": self.root,
            "shared_assets_override_root": self.override_root,
        }

    def watch_subdirs(self) -> tuple[str, ...]:
        return self.subdirs

    def describe(self) -> str:
        return ""


@dataclass(frozen=True, slots=True)
class SearchIndexSettings:
    """Find: the name of each language's PO search index (no switches)."""

    @classmethod
    def from_environment(cls, environ: Mapping[str, str]) -> "SearchIndexSettings":
        return cls()

    @classmethod
    def from_inputs(cls, inputs: dict[str, Any]) -> "SearchIndexSettings":
        return cls()

    def inputs(self) -> dict[str, Any]:
        return {}

    def sphinx_html(self) -> dict[str, Any]:
        return {}

    def post_build(self) -> dict[str, Any]:
        return {"search_index_filename": SEARCH_INDEX_FILENAME}

    def sphinx_values(self) -> dict[str, Any]:
        return {}

    def watch_subdirs(self) -> tuple[str, ...]:
        return ()

    def describe(self) -> str:
        return ""


# The explicit list of feature sections, in the order their ``conf.py`` values
# are emitted. Adding a feature = one dataclass above + one entry here.
FEATURE_SECTIONS: tuple[type, ...] = (RepeatableSettings, SharedAssetsConfig, SearchIndexSettings)


def default_sections() -> tuple[Any, ...]:
    return tuple(section() for section in FEATURE_SECTIONS)
