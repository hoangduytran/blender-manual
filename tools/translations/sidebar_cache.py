"""Memory-only cache for the pinned Sphinx and Furo sidebar fragment."""

from collections import OrderedDict
from dataclasses import dataclass
from importlib.metadata import version

from docutils import nodes
from sphinx import addnodes, version_info
from sphinx.builders.html import StandaloneHTMLBuilder
from sphinx.util.nodes import clean_astext
from sphinx.util.osutil import relative_uri


_FURO_OPTIONS = {
    'collapse': False,
    'titles_only': True,
    'maxdepth': -1,
    'includehidden': True,
}
_FURO_TREE_OPTIONS = {key: value for key, value in _FURO_OPTIONS.items() if key != 'collapse'}
_EMPTY_LIST = (list, ())
_NAVIGATION_NODES = frozenset((
    nodes.bullet_list, nodes.list_item, nodes.reference, nodes.title, nodes.inline,
    nodes.literal, nodes.abbreviation, nodes.title_reference, nodes.emphasis,
    nodes.strong, addnodes.compact_paragraph, addnodes.toctree, addnodes.only,
))


class _UnsupportedNavigation(ValueError):
    pass


def _value(value):
    """Capture primitive attributes with their exact types."""
    kind = type(value)
    if kind is str or kind is int or kind is bool or value is None:
        return kind, value
    if kind is list or kind is tuple:
        return kind, tuple(map(_value, value))
    if kind is dict:
        return kind, tuple((name, _value(item)) for name, item in value.items())
    raise _UnsupportedNavigation(kind)


def _node(node):
    kind = type(node)
    if kind is nodes.Text:
        return kind, str(node)
    # The Manual icon visitor reads the captured classes and emits a fixed span.
    if kind not in _NAVIGATION_NODES and (kind.__module__, kind.__name__) != ('icons', 'bl_icon'):
        raise _UnsupportedNavigation(kind)
    return (kind, node.rawsource, tuple((key, _EMPTY_LIST if type(value) is list and not value else _value(value))
                                       for key, value in node.attributes.items()),
            tuple(map(_node, node.children)))


def _value_matches(value, saved):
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
    if type(node) is not saved[0]:
        return False
    if type(node) is nodes.Text:
        return node == saved[1]
    _, source, attributes, children = saved
    if (node.rawsource != source or len(node.attributes) != len(attributes)
            or len(node.children) != len(children)):
        return False
    for (name, value), (old_name, expected) in zip(node.attributes.items(), attributes):
        if name != old_name:
            return False
        if expected is _EMPTY_LIST:
            if type(value) is not list or value:
                return False
        elif not _value_matches(value, expected):
            return False
    return all(_node_matches(child, prior) for child, prior in zip(node.children, children))


def _settings(builder):
    env = builder.env
    config = builder.config
    if env.numbered_toctrees or env.toc_secnumbers or env.toc_fignumbers or config.numfig:
        raise _UnsupportedNavigation('numbered navigation')
    hints = None
    if getattr(builder, '_reading_hint_metadata_installed', False):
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
    roots = list(env.master_doctree.findall(addnodes.toctree))
    # The resolver consumes the UID of this kind of root caption.
    if any(hasattr(root, 'uid') for root in roots):
        raise _UnsupportedNavigation('versioned root toctree')
    return roots


def _tocdepth(env, doc):
    return env.metadata.get(doc, {}).get('tocdepth', 0)


@dataclass(frozen=True)
class _NavigationState:
    settings: tuple
    roots: tuple
    self_titles: dict
    page_tocs: dict

    @classmethod
    def capture(cls, builder):
        """Capture the inputs read by Sphinx's global toctree resolver."""
        settings = _settings(builder)
        env = builder.env
        roots = _roots(env)
        directives = [*roots, *(node for toc in env.tocs.values() for node in toc.findall(addnodes.toctree))]
        self_titles = {tree['parent']: clean_astext(env.titles[tree['parent']])
                       for tree in directives if any(not title and target == 'self'
                                                     for title, target in tree['entries'])}
        return cls(settings, tuple(map(_node, roots)), self_titles,
                   {doc: (_value(_tocdepth(env, doc)), _node(toc)) for doc, toc in env.tocs.items()})

    def matches(self, builder):
        """Check the current navigation without rebuilding the retained tree."""
        env = builder.env
        if _settings(builder) != self.settings or env.tocs.keys() != self.page_tocs.keys():
            return False
        roots = _roots(env)
        return (len(roots) == len(self.roots)
                and all(_node_matches(root, saved) for root, saved in zip(roots, self.roots))
                and all(clean_astext(env.titles[doc]) == title for doc, title in self.self_titles.items())
                and all(_value_matches(_tocdepth(env, doc), depth) and _node_matches(env.tocs[doc], toc)
                        for doc, (depth, toc) in self.page_tocs.items()))


class SidebarCache:
    """Retain a bounded set of page-relative fragments in one render worker."""

    def __init__(self, app, limit=16):
        self.app = app
        self.limit = limit
        self.entries = OrderedDict()
        self.snapshot = None
        self.enabled = (version_info[:3] == (9, 1, 0)
                        and type(app.builder) is StandaloneHTMLBuilder
                        and app.config.html_theme == 'furo'
                        and version('furo') == '2025.12.19')
        self.hits = 0

    def _matches(self):
        try:
            return self.snapshot is not None and self.snapshot.matches(self.app.builder)
        except (OSError, KeyError, _UnsupportedNavigation):
            return False

    def warm(self, docnames):
        """Prime requested pages after the parent has loaded a completed environment."""
        if not self.enabled or not docnames:
            return
        builder = self.app.builder
        env = builder.env
        root = builder.config.root_doc
        env.__dict__.pop('master_doctree', None)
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
                builder.imgpath = relative_uri(builder.get_target_uri(doc), '_images')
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
            env.__dict__.pop('master_doctree', None)
            env._pickled_doctree_cache.pop(root, None)
            builder.current_docname, builder.imgpath = current, image_path
            self.app._warncount = warnings

    def install(self):
        """Install the lookup after forking and let Sphinx run its native read phase."""
        if not self.entries:
            return
        builder = self.app.builder
        native = builder._get_local_toctree
        equivalent = None

        def get_toctree(docname, collapse=True, **options):
            nonlocal equivalent
            if (docname in self.entries and collapse is False
                    and options == _FURO_TREE_OPTIONS):
                if equivalent is None:
                    equivalent = self._matches()
                if equivalent:
                    self.hits += 1
                    return self.entries[docname]
            return native(docname, collapse=collapse, **options)

        builder._get_local_toctree = get_toctree
