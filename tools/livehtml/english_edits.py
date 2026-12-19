"""LiveHTML's side of the English RST adapter (``ENGLISH-RST.md`` §6c).

The watcher owns the renderers; this module owns what is particular to the
English one: how it is started, which batches it may take, and how its
answer maps onto the watcher's render status. A ``None`` status means
"render natively", exactly as for a refused translated render.
"""

from __future__ import annotations

from common.constants import ENV_FLAG_ON, ENV_MIHR_ENGLISH, RST_SUFFIX

# Status of a render or publication that succeeded.
SUCCESS_STATUS = 0
# A receipt pin's kind field (translations.environment_authority).
PIN_KIND_FIELD = 'kind'
# After an English edit the language's environment Git baseline is older
# than its environment: safe (the edited pages are read again after a
# restart) but slower. It is refreshed this long after the last edit, when
# no batch is waiting, and at shutdown (``ENGLISH-RST.md`` §6h).
BASELINE_DELAY_SECONDS = 5.0


def due_baselines(due: dict, now: float, *, idle: bool) -> list[str]:
    """The languages whose baseline is refreshed now; they leave *due*.

    Only when *idle*: no source, PO or Find work waiting and no background
    environment save running (the conditions under which renderers start,
    plus the save, whose repository work a refresh would compete with).
    """
    if not idle:
        return []
    ready = sorted(code for code, when in due.items() if now >= when)
    for code in ready:
        del due[code]
    return ready


def shutdown_baselines(due: dict, *, clean: bool) -> list[str]:
    """The languages whose baseline is refreshed at shutdown: all still due, after a clean exit only.

    After a failed or interrupted batch the environment may be half
    rendered; the older baseline stays (safe: those pages are read again).
    """
    ready = sorted(due) if clean else []
    due.clear()
    return ready


def enabled(environ, *, mihr: bool, fast: bool) -> bool:
    """The English adapter runs only under managed MIHR with warm renderers, and is off by default."""
    is_switched_on = environ.get(ENV_MIHR_ENGLISH) == ENV_FLAG_ON
    return mihr and fast and is_switched_on


def start(config, launcher, code: str):
    """A warm renderer of English edits for *code*, or None after reporting why not.

    For a translated language it publishes into the pickled environment
    (increment T1 of ``ENGLISH-RST.md`` §6h) or, under authoritative
    environment Git, commits the edit and records an edit pin (T2).
    """
    from common.constants import ENV_MIHR_FRAGMENT, ENV_SERVING_SOCKET
    from resources.managed_sphinx_hook import TARGETED_RESOURCES
    from translations.prewarmed_sphinx import EnglishRenderer
    from translations.render_acknowledgement import MIHR_DURABLE_RENDER

    try:
        environment = launcher.commands.child_environment(config, code)
        environment[TARGETED_RESOURCES] = ENV_FLAG_ON
        # The edit's render ticket is written without a document proof or a
        # serving connection: the watcher holds and commits the served view.
        for name in (MIHR_DURABLE_RENDER, ENV_MIHR_FRAGMENT, ENV_SERVING_SOCKET):
            environment.pop(name, None)
        return EnglishRenderer(config, environment, code)
    except Exception as exc:
        print(f'STAGE6 English renderer unavailable for {code}: {exc}', flush=True)
        return None


def publish(renderer, sources, *, hold=None, before_ack=None):
    """Publish a one-page edit through *renderer*: 0 when published, None to render natively.

    *hold* keeps the served view until the native commit, so the page and
    Find become visible together.
    """
    if not _is_single_rst_edit(sources):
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
    return SUCCESS_STATUS


def _is_single_rst_edit(sources) -> bool:
    """The English adapter takes exactly one edited RST source per batch."""
    return len(sources) == 1 and sources[0].endswith(RST_SUFFIX)


def needs_preparation(shard_config) -> bool:
    """Whether the language's environment must be prepared natively before an English edit.

    Under authoritative environment Git the environment is the receipt pin's
    (the renderer recovers it and verifies the pin again under the render
    lock); only a guarded native pickle without a usable complete or edit
    pin must be prepared.
    """
    from translations import environment_authority as authority

    if not authority.needs_native_preparation(shard_config):
        return False
    if not shard_config.build.environment_git_authoritative:
        return True
    try:
        pin = authority.read_pin(shard_config)
    except (KeyError, ValueError):
        return True
    return pin is None or pin.get(PIN_KIND_FIELD) == authority.PIN_PARTIAL


def publish_translation(renderer, sources, render, shard_config, *, hold=None):
    """Publish a one-page English edit to a translated language: 0 when published, None to render natively.

    *render* is the watcher's translated render (``render_acknowledgement.run_sphinx``
    bound to the language and its command), so the edit goes through the
    render ticket and its receipt: it refuses when a catalogue generation is
    pending. *hold* keeps the served view until the native commit that
    follows the language's Find update (``publish_search``), so the page and
    Find become visible together.
    """
    if not _is_single_rst_edit(sources):
        print(f'MIHR English edit not attempted: {len(sources)} source event(s)', flush=True)
        return None
    if needs_preparation(shard_config):
        print(f'MIHR English edit not attempted: {renderer.code} needs native preparation', flush=True)
        return None
    if hold is not None:
        hold()
    doc = sources[0][:-len(RST_SUFFIX)]
    try:
        status = render(lambda argv, env, check=False: renderer.run(doc, argv, env, check=check))
    except Exception as exc:
        print(f'STAGE6 English renderer fallback for {renderer.code}: {exc}', flush=True)
        return None
    return SUCCESS_STATUS if status == SUCCESS_STATUS else None
