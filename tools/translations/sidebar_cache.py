"""Memory-only cache for the pinned Sphinx and Furo sidebar fragment."""

from collections import OrderedDict
from dataclasses import dataclass
from enum import IntEnum
from importlib.metadata import version

from docutils import nodes
from sphinx import addnodes, version_info
from sphinx.builders.html import StandaloneHTMLBuilder
from sphinx.util.nodes import clean_astext
from sphinx.util.osutil import relative_uri

from common.constants import ToctreeKey


_COLLAPSE_OPTION = 'collapse'
_FURO_OPTIONS = {
    _COLLAPSE_OPTION: False,
    'titles_only': True,
    'maxdepth': -1,
    'includehidden': True,
}
_FURO_TREE_OPTIONS = {key: value for key, value in _FURO_OPTIONS.items() if key != _COLLAPSE_OPTION}
_EMPTY_LIST = (list, ())
# The only Sphinx and Furo releases whose sidebar inputs this cache captures.
_PINNED_SPHINX_VERSION = (9, 1, 0)
_SPHINX_RELEASE_PARTS = len(_PINNED_SPHINX_VERSION)
_FURO_THEME = 'furo'
_PINNED_FURO_VERSION = '2025.12.19'
DEFAULT_LIMIT = 16
# Module and class name of the Manual's icon node (``build_files/extensions/icons.py``).
_ICON_NODE_TYPE = ('icons', 'bl_icon')
# Builder attribute set by ``reading_hint_metadata`` (its ``_INSTALLED_ATTR``) once installed.
_READING_HINTS_INSTALLED_ATTR = '_reading_hint_metadata_installed'
# Cached property of the environment holding the root document's doctree.
_MASTER_DOCTREE_ATTR = 'master_doctree'
_IMAGES_DIRNAME = '_images'
_TOCDEPTH_METADATA = 'tocdepth'
# Toctree entry target naming the document that holds the toctree.
_SELF_TARGET = 'self'


class _SavedNode(IntEnum):
    """Positions in a captured node tuple (:func:`_node`)."""

    KIND = 0
    TEXT = 1
_NAVIGATION_NODES = frozenset((
    nodes.bullet_list, nodes.list_item, nodes.reference, nodes.title, nodes.inline,
    nodes.literal, nodes.abbreviation, nodes.title_reference, nodes.emphasis,
    nodes.strong, addnodes.compact_paragraph, addnodes.toctree, addnodes.only,
))


class _UnsupportedNavigation(ValueError):
    """Navigation input the cache cannot capture exactly; the caller falls back to native Sphinx."""

    pass


def _value(value):
    """Capture primitive attributes with their exact types.

    Returns ``(type, value)`` for ``str``, ``int``, ``bool`` and ``None``, and
    recursively captured items for lists, tuples and dicts (dicts keep their
    key order). Raises :class:`_UnsupportedNavigation` for any other type.
    """
    kind = type(value)
    if kind is str or kind is int or kind is bool or value is None:
        return kind, value
    if kind is list or kind is tuple:
        return kind, tuple(map(_value, value))
    if kind is dict:
        return kind, tuple((name, _value(item)) for name, item in value.items())
    raise _UnsupportedNavigation(kind)


def _is_empty_list(value):
    """True for an empty ``list`` (exact type)."""
    return type(value) is list and not value


def _node(node):
    """Capture a docutils node tree as nested tuples for exact comparison.

    A ``Text`` node becomes ``(Text, text)``; any other node becomes
    ``(type, rawsource, attributes, children)``, with attributes captured by
    :func:`_value` (empty lists as a shared marker) in their original order.

    :param node: a navigation node.
    :returns: the captured tuple.
    :raises _UnsupportedNavigation: for a node type outside the navigation
        node set (other than the Manual icon node), or an attribute value
        :func:`_value` cannot capture.
    """
    kind = type(node)
    if kind is nodes.Text:
        return kind, str(node)
    # The Manual icon visitor reads the captured classes and emits a fixed span.
    is_icon_node = (kind.__module__, kind.__name__) == _ICON_NODE_TYPE
    is_supported = kind in _NAVIGATION_NODES or is_icon_node
    if not is_supported:
        raise _UnsupportedNavigation(kind)
    return (kind, node.rawsource, tuple((key, _EMPTY_LIST if _is_empty_list(value) else _value(value))
                                       for key, value in node.attributes.items()),
            tuple(map(_node, node.children)))


def _value_matches(value, saved):
    """Return whether *value* equals the value captured by :func:`_value`, with exact types and key order."""
    kind, expected = saved
    if type(value) is not kind:
        return False
    if kind is list or kind is tuple:
        return len(value) == len(expected) and all(_value_matches(item, prior)
                                                    for item, prior in zip(value, expected))
    if kind is dict:
        return len(value) == len(expected) and all(
            key == old_key and _value_matches(item, prior)
            for (key, item), (old_key, prior) in zip(value.items(), expected))
    return value == expected


def _node_matches(node, saved):
    """Return whether *node* is exactly the tree captured by :func:`_node`.

    Compares type, ``rawsource``, attribute names, order and values (exact
    types), and the children recursively, without building a new capture.

    :param node: the current docutils node.
    :param saved: the tuple :func:`_node` captured earlier.
    :returns: True when nothing differs.
    """
    if type(node) is not saved[_SavedNode.KIND]:
        return False
    if type(node) is nodes.Text:
        return node == saved[_SavedNode.TEXT]
    _, source, attributes, children = saved
    has_same_shape = (node.rawsource == source and len(node.attributes) == len(attributes)
                      and len(node.children) == len(children))
    if not has_same_shape:
        return False
    for (name, value), (old_name, expected) in zip(node.attributes.items(), attributes):
        if name != old_name:
            return False
        if expected is _EMPTY_LIST:
            if not _is_empty_list(value):
                return False
        elif not _value_matches(value, expected):
            return False
    return all(_node_matches(child, prior) for child, prior in zip(node.children, children))


def _settings(builder):
    """Capture the builder and configuration inputs of the global sidebar toctree.

    The tuple holds the root document, language, theme and its options,
    section-number suffix, link suffix, tags, the builder's URI, rendering
    and translator callables, include/exclude patterns, the found documents,
    the toctree relations and, when ``reading_hint_metadata`` is installed,
    its navigation hints. Equal tuples mean the resolver sees the same inputs.

    :param builder: the HTML builder.
    :returns: a tuple comparable with ``==``.
    :raises _UnsupportedNavigation: when section, figure or toctree numbering
        is in use, or a theme option value cannot be captured.
    """
    env = builder.env
    config = builder.config
    has_numbered_navigation = bool(env.numbered_toctrees or env.toc_secnumbers or env.toc_fignumbers
                                   or config.numfig)
    if has_numbered_navigation:
        raise _UnsupportedNavigation('numbered navigation')
    hints = None
    if getattr(builder, _READING_HINTS_INSTALLED_ATTR, False):
        from reading_hint_metadata import navigation_hints
        hints = navigation_hints(builder._app)
    return (
        config.root_doc, config.language, config.html_theme, _value(config.html_theme_options),
        config.html_secnumber_suffix, builder.link_suffix, frozenset(builder.tags),
        builder.get_target_uri, builder.get_relative_uri, builder.render_partial,
        builder.get_translator_class(),
        tuple(config.include_patterns), tuple(config.exclude_patterns), frozenset(env.found_docs),
        tuple((doc, tuple(children)) for doc, children in env.toctree_includes.items()),
        hints,
    )


def _roots(env):
    """Return the toctree nodes of the root document; refuse a versioned (``uid``) root caption."""
    roots = list(env.master_doctree.findall(addnodes.toctree))
    # The resolver consumes the UID of this kind of root caption.
    if any(hasattr(root, 'uid') for root in roots):
        raise _UnsupportedNavigation('versioned root toctree')
    return roots


def _tocdepth(env, doc):
    """The document's ``tocdepth`` metadata, or 0."""
    return env.metadata.get(doc, {}).get(_TOCDEPTH_METADATA, 0)


def _has_untitled_self_entry(tree):
    """Return whether a toctree lists its own document without a title.

    Sphinx then reads that document's title, so the cache must capture it.

    :param tree: a toctree node (``ToctreeKey.ENTRIES`` holds (title, target) pairs).
    :returns: True when an entry has no title and targets ``self``.
    """
    return any(not title and target == _SELF_TARGET for title, target in tree[ToctreeKey.ENTRIES])


@dataclass(frozen=True)
class _NavigationState:
    """The captured inputs of Sphinx's global toctree resolver (see :meth:`capture`)."""

    settings: tuple
    roots: tuple
    self_titles: dict
    page_tocs: dict

    @classmethod
    def capture(cls, builder):
        """Capture the inputs read by Sphinx's global toctree resolver.

        :param builder: the HTML builder whose environment is captured.
        :returns: a new navigation state holding the builder's sidebar settings,
            the root toctrees, the titles of documents that list themselves
            untitled (keyed by ``ToctreeKey.PARENT``), and each document's
            tocdepth and table of contents.
        """
        settings = _settings(builder)
        env = builder.env
        roots = _roots(env)
        directives = [*roots, *(node for toc in env.tocs.values() for node in toc.findall(addnodes.toctree))]
        self_titles = {tree[ToctreeKey.PARENT]: clean_astext(env.titles[tree[ToctreeKey.PARENT]])
                       for tree in directives if _has_untitled_self_entry(tree)}
        return cls(settings, tuple(map(_node, roots)), self_titles,
                   {doc: (_value(_tocdepth(env, doc)), _node(toc)) for doc, toc in env.tocs.items()})

    def matches(self, builder):
        """Check the current navigation without rebuilding the retained tree.

        :param builder: the HTML builder whose current environment is checked.
        :returns: True when the settings, the set of documents, the root
            toctrees, the self-entry titles and every page's tocdepth and table
            of contents equal the captured ones.
        :raises KeyError: if a captured self-entry document has no title now
            (the caller treats it as a mismatch).
        """
        env = builder.env
        has_same_settings = _settings(builder) == self.settings
        has_same_pages = env.tocs.keys() == self.page_tocs.keys()
        if not (has_same_settings and has_same_pages):
            return False
        roots = _roots(env)
        if len(roots) != len(self.roots):
            return False
        if not all(_node_matches(root, saved) for root, saved in zip(roots, self.roots)):
            return False
        if not all(clean_astext(env.titles[doc]) == title for doc, title in self.self_titles.items()):
            return False
        return all(_value_matches(_tocdepth(env, doc), depth) and _node_matches(env.tocs[doc], toc)
                   for doc, (depth, toc) in self.page_tocs.items())


class SidebarCache:
    """Retain a bounded set of page-relative fragments in one render worker."""

    def __init__(self, app, limit=DEFAULT_LIMIT):
        """Create an empty cache of at most *limit* fragments for *app*.

        The cache is enabled only for the pinned Sphinx release, the
        standalone HTML builder and the pinned Furo theme; otherwise
        :meth:`warm` does nothing.
        """
        self.app = app
        self.limit = limit
        self.entries = OrderedDict()
        self.snapshot = None
        self.enabled = (version_info[:_SPHINX_RELEASE_PARTS] == _PINNED_SPHINX_VERSION
                        and type(app.builder) is StandaloneHTMLBuilder
                        and app.config.html_theme == _FURO_THEME
                        and version(_FURO_THEME) == _PINNED_FURO_VERSION)
        self.hits = 0

    def _matches(self):
        """Whether the saved navigation state still matches the builder; False on any capture error."""
        try:
            return self.snapshot is not None and self.snapshot.matches(self.app.builder)
        except (OSError, KeyError, _UnsupportedNavigation):
            return False

    def warm(self, docnames):
        """Prime requested pages after the parent has loaded a completed environment.

        If the navigation no longer matches the saved state, the cache is
        cleared and the state captured again; when it cannot be captured the
        cache stays empty and nothing is primed. Each requested document that
        exists and is not cached gets its Furo local toctree built through
        ``builder._get_local_toctree`` and Furo's navigation tree computed
        (to fill Furo's own cache too), then is stored in LRU order, evicting
        the oldest beyond ``limit``. A document whose toctree raises
        ``OSError``, ``KeyError`` or ``ValueError`` is skipped. Priming stops
        at the first document that emits a Sphinx warning, and that document
        is not cached.

        Side effects, all restored on exit: the environment's cached root
        doctree is dropped before and after, ``toctree_includes`` is sorted
        during the work, the builder's current document and image path are
        set per document, and the application's warning count is reset to its
        value on entry.

        :param docnames: the documents to prime.
        """
        has_pages_to_warm = self.enabled and bool(docnames)
        if not has_pages_to_warm:
            return
        builder = self.app.builder
        env = builder.env
        root = builder.config.root_doc
        env.__dict__.pop(_MASTER_DOCTREE_ATTR, None)
        env._pickled_doctree_cache.pop(root, None)
        relations = env.toctree_includes
        current, image_path = builder.current_docname, builder.imgpath
        warnings = self.app._warncount
        try:
            # Builder.write sorts relationships before it invokes the page writers.
            env.toctree_includes = dict(sorted(relations.items()))
            if not self._matches():
                self.entries.clear()
                try:
                    self.snapshot = _NavigationState.capture(builder)
                except (OSError, KeyError, _UnsupportedNavigation):
                    self.snapshot = None
                    return

            from furo.navigation import get_navigation_tree

            for doc in docnames:
                if doc not in env.found_docs:
                    continue
                if doc in self.entries:
                    self.entries.move_to_end(doc)
                    continue
                builder.current_docname = doc
                builder.imgpath = relative_uri(builder.get_target_uri(doc), _IMAGES_DIRNAME)
                try:
                    fragment = builder._get_local_toctree(doc, **_FURO_OPTIONS)
                except (OSError, KeyError, ValueError):
                    continue
                if self.app._warncount != warnings:
                    break
                # Furo's own exact-input cache is also inherited by the fork.
                get_navigation_tree(fragment)
                self.entries[doc] = fragment
                if len(self.entries) > self.limit:
                    self.entries.popitem(last=False)
        finally:
            env.toctree_includes = relations
            # Let native reading and any root replacement run before resolving its TOC.
            env.__dict__.pop(_MASTER_DOCTREE_ATTR, None)
            env._pickled_doctree_cache.pop(root, None)
            builder.current_docname, builder.imgpath = current, image_path
            self.app._warncount = warnings

    def install(self):
        """Install the lookup after forking and let Sphinx run its native read phase.

        Replaces ``builder._get_local_toctree`` with a function that returns
        the cached fragment for a cached document requested with Furo's exact
        options, provided the navigation still matches the saved state (checked
        once, on the first such request, then reused). Every other request goes
        to the native method. Does nothing when the cache is empty. Not
        thread-safe; meant for one render worker process.
        """
        if not self.entries:
            return
        builder = self.app.builder
        native = builder._get_local_toctree
        equivalent = None

        def get_toctree(docname, collapse=True, **options):
            """Cached Furo fragment for *docname* when valid, else the native toctree."""
            nonlocal equivalent
            is_cached_furo_request = (docname in self.entries and collapse is False
                                      and options == _FURO_TREE_OPTIONS)
            if is_cached_furo_request:
                if equivalent is None:
                    equivalent = self._matches()
                if equivalent:
                    self.hits += 1
                    return self.entries[docname]
            return native(docname, collapse=collapse, **options)

        builder._get_local_toctree = get_toctree
