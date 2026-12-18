"""LiveHTML's side of the English RST adapter (``ENGLISH-RST.md`` §6c).

The watcher owns the renderers; this module owns what is particular to the
English one: how it is started, which batches it may take, and how its
answer maps onto the watcher's render status. A ``None`` status means
"render natively", exactly as for a refused translated render.
"""

from __future__ import annotations

from common.constants import ENV_MIHR_ENGLISH

RST_SUFFIX = '.rst'


def enabled(environ, *, mihr: bool, fast: bool) -> bool:
    """The English adapter runs only under managed MIHR with warm renderers, and is off by default."""
    return mihr and fast and environ.get(ENV_MIHR_ENGLISH) == '1'


def start(config, launcher, code: str):
    """A warm English renderer for *code*, or None after reporting why not."""
    from resources.managed_sphinx_hook import TARGETED_RESOURCES
    from translations.prewarmed_sphinx import EnglishRenderer

    try:
        environment = launcher.commands.child_environment(config, code)
        environment[TARGETED_RESOURCES] = '1'
        return EnglishRenderer(config, environment)
    except Exception as exc:
        print(f'STAGE6 English renderer unavailable: {exc}', flush=True)
        return None


def publish(renderer, sources, *, hold=None, before_ack=None):
    """Publish a one-page edit through *renderer*: 0 when published, None to render natively.

    *hold* keeps the served view until the native commit, so the page and
    Find become visible together.
    """
    if len(sources) != 1 or not sources[0].endswith(RST_SUFFIX):
        print(f'MIHR English edit not attempted: {len(sources)} source event(s)', flush=True)
        return None
    if hold is not None:
        hold()
    try:
        status = renderer.publish(sources[0][:-len(RST_SUFFIX)])
    except Exception as exc:
        print(f'STAGE6 English renderer fallback: {exc}', flush=True)
        return None
    if status:
        return None
    if before_ack is not None:
        before_ack()
    return 0
