"""One language's view of the canonical build configuration for a shard run."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from common.build_config import LanguageBuildConfig, MultiLanguageBuildConfig  # type: ignore[import-not-found]


@dataclass(frozen=True)
class ShardRunConfig:
    """One language's view of the canonical build configuration for a shard run.

    Not a configuration *source*. It is derived from
    :class:`~common.build_config.MultiLanguageBuildConfig` by
    :meth:`from_build_config` and exposes the per-language paths and the
    translation options under the names the pipeline below uses. Its
    predecessor (``ShardRunConfig``) parsed its own path arguments and scraped
    ``manual/conf.py`` -- a second interpretation of the build's inputs that
    could disagree with the Makefile and with Sphinx. Now the launcher resolves
    every input once and hands this script the snapshot (``--build-config``).
    """

    build: MultiLanguageBuildConfig
    record: LanguageBuildConfig

    @classmethod
    def from_build_config(
        cls, build: MultiLanguageBuildConfig, language: str
    ) -> "ShardRunConfig":
        return cls(build=build, record=build.for_language(language))

    # --- identity -----------------------------------------------------------
    @property
    def language(self) -> str:
        return self.record.language

    @property
    def is_translated(self) -> bool:
        return self.record.is_translated

    @property
    def domain(self) -> str:
        return self.record.domain

    # --- invocation-wide paths --------------------------------------------
    @property
    def srcdir(self) -> Path:
        return self.build.source_dir

    @property
    def locale_dir(self) -> Path:
        return self.build.locale_root

    # --- per-language paths -----------------------------------------------
    @property
    def doctree_dir(self) -> Path:
        return self.record.doctree_dir

    @property
    def cache_dir(self) -> Path:
        return self.record.translation_cache_dir

    @property
    def shard_root(self) -> Path:
        return self.record.translation_shard_root

    @property
    def po_dir(self) -> Path:
        return self.record.po_dir

    @property
    def po_path(self) -> Path:
        assert self.record.po_path is not None
        return self.record.po_path

    @property
    def legacy_mo_path(self) -> Path:
        return self.record.legacy_mo_path

    @property
    def cache_path(self) -> Path:
        return self.record.cache_path

    @property
    def lock_path(self) -> Path:
        return self.record.lock_path

    @property
    def snapshot_path(self) -> Path:
        return self.record.snapshot_path

    @property
    def shard_lc_dir(self) -> Path:
        return self.record.shard_lc_dir

    # --- translation options ----------------------------------------------
    @property
    def force_rebuild(self) -> bool:
        return self.build.translation.force_rebuild

    @property
    def no_touch_rst(self) -> bool:
        return self.build.translation.no_touch_rst

    @property
    def verbose(self) -> bool:
        return self.build.translation.verbose

    @property
    def quiet(self) -> bool:
        return self.build.translation.quiet

