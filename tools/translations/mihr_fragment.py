"""Early publication of one proven plain-text paragraph in a warm HTML page."""

from dataclasses import dataclass
from gettext import GNUTranslations
from hashlib import sha256
from pathlib import Path
import os

from docutils import nodes
from sphinx.transforms import SphinxTransform
from sphinx.util.nodes import extract_messages

from common.constants import ENV_FLAG_ON, ENV_MIHR_AUTHORITATIVE, ENV_MIHR_GROUPED, MO_SUFFIX, RenderAppAttr
from common.durability import replace_file
from translations.mihr_parse import parsed_once, translated_text, translating
from translations.mihr_paragraph_group import (
    MAX_CHANGES, assemble_page, capture_source, is_plain_paragraph, is_message, source_message,
    native_paragraphs, paragraph_nodes, render_paragraph,
)
from translations.compiler_keys import ChangeKey
from translations.mihr_keys import PERMISSION_BITS, TRANSLATED_ATTRIBUTE, BaseKey, InputKey, OutputKey
from common.durability import file_version
from translations.mihr_reconciliation import _inputs, source_versions


_BASE_VERSION = 1
_GROUP_VERSION = 2
# Priority of the capture transform: just before Sphinx's Locale transform (20).
_CAPTURE_PRIORITY = 19
_PARAGRAPH_START = b'<p>'
_RST_SUFFIX = '.rst'
_MESSAGE_FIELDS = (ChangeKey.IDENTITY, ChangeKey.BEFORE, ChangeKey.AFTER)


def _is_paragraph_html(*rendered: bytes) -> bool:
    """Whether every rendered fragment is one HTML paragraph."""
    return all(html.startswith(_PARAGRAPH_START) for html in rendered)


def _is_changed_message(entry) -> bool:
    """Whether a compiler delta row names a message whose translation changed."""
    if not isinstance(entry, dict):
        return False
    has_message_fields = all(is_message(entry.get(key)) for key in _MESSAGE_FIELDS)
    return has_message_fields and entry[ChangeKey.BEFORE] != entry[ChangeKey.AFTER]


def _sole_paragraph(doctree, msgid, source):
    occurrences = [node for node, text in extract_messages(doctree) if text == msgid]
    if len(occurrences) != 1:
        return None
    node, = occurrences
    return node if is_plain_paragraph(node, source) else None


# A table row starts with the paragraph's line and text at the last native render.
_ROW_IDENTITY_FIELDS = 2


def _row_binds(row, node) -> bool:
    """Whether an occurrence-table row was bound to *node* as the stored doctree holds it."""
    return isinstance(row, list) and row[:_ROW_IDENTITY_FIELDS] == [node.line, node.astext()]


def _proof_unchanged(proof) -> bool:
    """Whether outputs, inputs and sources are still the versions the proof recorded.

    Checked in turn: a later check may raise when an earlier one already failed.
    """
    if proof.before != {key: file_version(path) for key, path in proof.outputs.items()}:
        return False
    if proof.inputs != _inputs(proof.cfg, proof.ticket):
        return False
    return proof.sources == source_versions(proof.cfg.srcdir, proof.sources)


class CaptureFragmentSource(SphinxTransform):
    """Capture the native gettext occurrences before the Locale transform."""

    default_priority = _CAPTURE_PRIORITY

    def apply(self, **kwargs):
        doc = self.env.current_document.docname
        multi = getattr(self.app, RenderAppAttr.MIHR_MULTI.value, None)
        if multi is not None:
            multi.capture(doc, self.document)
        fragment = getattr(self.app, RenderAppAttr.MIHR_FRAGMENT.value, None)
        if fragment is not None and doc == fragment.proof.doc:
            fragment.capture(self.document)


@dataclass(frozen=True)
class FragmentUpdate:
    doctree: nodes.document
    body: bytes
    replacements: tuple[tuple[nodes.paragraph, str], ...]
    paragraphs: dict | None = None
    browser: dict | None = None


class FragmentRender:
    """Use a durable native baseline and keep pending work until native reconciliation."""

    def __init__(self, app, proof):
        self.app, self.proof = app, proof
        self.source = Path(app.env.doc2path(proof.doc))
        self.captured = False
        self.native_paragraph = False
        self.published = None
        self.matches_native = False
        self.base = None
        self.change = None
        self.changes = {}
        self.group_source = None
        self.native_group = None
        source_owned = set(proof.sources) == {proof.doc + _RST_SUFFIX}
        is_authoritative = os.environ.get(ENV_MIHR_AUTHORITATIVE) == ENV_FLAG_ON
        is_grouped = os.environ.get(ENV_MIHR_GROUPED) == ENV_FLAG_ON
        self.group_enabled = source_owned and is_authoritative and is_grouped
        if not source_owned:
            return
        changed = proof.inputs[InputKey.CHANGES]
        if not isinstance(changed, list):
            return
        change_limit = MAX_CHANGES if self.group_enabled else 1
        is_within_limit = 0 < len(changed) <= change_limit
        if not is_within_limit or not all(_is_changed_message(entry) for entry in changed):
            return
        changes = {entry[ChangeKey.IDENTITY]: entry for entry in changed}
        if len(changes) != len(changed):
            return
        self.changes = changes
        if len(changed) == 1:
            self.change = changed[0]
        if proof.ticket.generation == proof.previous_generation + 1:
            self.base = proof.fragment_base

    def capture(self, doctree):
        if self.group_enabled:
            self.group_source = capture_source(doctree, self.source)
        if self.change is not None:
            msgid = self.change[ChangeKey.IDENTITY]
            node = _sole_paragraph(doctree, msgid, self.source)
            self.captured = node is not None and source_message(node) == msgid

    def _translated(self, doctree, node, msgstr):
        """The text native Sphinx gives *node* for *msgstr* (its own parse and transforms)."""
        with translating(self.app, self.proof.doc):
            return translated_text(self.app, doctree, node, self.source, msgstr)

    def confirm_native_paragraph(self, doctree, body, page):
        if self.group_enabled:
            self.native_group = native_paragraphs(
                self.app.builder, doctree, self.source, self.group_source, body, page,
            )
        has_body = isinstance(body, str) and bool(body)
        has_raw_node = next(doctree.findall(nodes.raw), None) is not None
        if not self.captured or not has_body or has_raw_node:
            return
        value = self.change[ChangeKey.AFTER]
        node = _sole_paragraph(doctree, self.change[ChangeKey.IDENTITY], self.source)
        # The write-phase tree carries reduced settings; Sphinx's parse needs
        # the read-phase settings the stored doctree keeps.
        if node is None:
            return
        if node.astext() != self._translated(self.app.env.get_doctree(self.proof.doc), node, value):
            return
        paragraph = render_paragraph(self.app.builder, node.astext())
        encoded_body = body.encode('utf-8')
        # Match the resolved paragraph in the rendered document body and verify
        # that the theme inserted that body without changing its boundaries.
        self.native_paragraph = (_is_paragraph_html(paragraph) and encoded_body.count(paragraph) == 1
                                 and page.count(encoded_body) == 1 and page.count(paragraph) == 1)

    def seed(self, outputs, *, direct=None, authoritative=False, paragraphs=None):
        group = paragraphs if authoritative else self.native_group
        if direct is not None and group:
            return {BaseKey.VERSION: _GROUP_VERSION, BaseKey.PARAGRAPHS: group, BaseKey.SOURCES: self.proof.sources,
                    BaseKey.OUTPUTS: outputs, BaseKey.DIRECT: direct}
        published_matches = self.published is None or self.matches_native
        seeds_paragraph = self.native_paragraph and published_matches
        if not (authoritative or seeds_paragraph):
            return None
        base = {BaseKey.VERSION: _BASE_VERSION, BaseKey.IDENTITY: self.change[ChangeKey.IDENTITY],
                BaseKey.VALUE: self.change[ChangeKey.AFTER], BaseKey.SOURCES: self.proof.sources,
                BaseKey.OUTPUTS: outputs}
        if direct is not None:
            base[BaseKey.DIRECT] = direct
        return base

    def prepare(self):
        """Locate the source-owned node and assemble its full replacement page."""
        proof, entry = self.proof, self.change
        if entry is None or not isinstance(self.base, dict):
            return None
        stored = {key: value for key, value in self.base.items() if key != BaseKey.DIRECT}
        expected = {BaseKey.VERSION: _BASE_VERSION, BaseKey.IDENTITY: entry[ChangeKey.IDENTITY],
                    BaseKey.VALUE: entry[ChangeKey.BEFORE], BaseKey.SOURCES: proof.sources,
                    BaseKey.OUTPUTS: proof.before}
        if stored != expected:
            return None
        identity, after = entry[ChangeKey.IDENTITY], entry[ChangeKey.AFTER]
        shard = proof.cfg.shard_lc_dir / (proof.doc + MO_SUFFIX)
        with shard.open('rb') as stream:
            if GNUTranslations(stream)._catalog.get(identity) != after:
                return None
        doctree = self.app.env.get_doctree(proof.doc)
        node = _sole_paragraph(doctree, identity, self.source)
        if node is None or node.get(TRANSLATED_ATTRIBUTE) is not True:
            return None
        patch = parsed_once(self.app, proof.doc, doctree, node, self.source, after)
        if patch is None:
            return None
        builder = self.app.builder
        old = render_paragraph(builder, node.astext())
        new = render_paragraph(builder, patch.astext())
        if old == new or not _is_paragraph_html(old, new):
            return None
        body = proof.outputs[OutputKey.HTML].read_bytes()
        if body.count(old) != 1:
            return None
        return FragmentUpdate(doctree, body.replace(old, new, 1), ((node, patch),))

    def prepare_authoritative(self):
        """Prove every requested leaf and prepare a single complete page."""
        base = self.base
        is_group_base = isinstance(base, dict) and base.get(BaseKey.VERSION) == _GROUP_VERSION
        if not self.group_enabled or not is_group_base:
            return self.prepare()
        proof = self.proof
        paragraphs = base.get(BaseKey.PARAGRAPHS)
        is_current_base = base.get(BaseKey.SOURCES) == proof.sources and base.get(BaseKey.OUTPUTS) == proof.before
        binds_changes = isinstance(paragraphs, dict) and self.changes.keys() <= paragraphs.keys()
        if not self.changes or not is_current_base or not binds_changes:
            return None

        shard = proof.cfg.shard_lc_dir / (proof.doc + MO_SUFFIX)
        with shard.open('rb') as stream:
            catalogue = GNUTranslations(stream)._catalog
        doctree = self.app.env.get_doctree(proof.doc)
        found = paragraph_nodes(doctree, self.source, self.changes)
        if self.changes.keys() != found.keys():
            return None

        replacements, html_replacements = [], {}
        for identity, entry in self.changes.items():
            node = found[identity]
            row = paragraphs[identity]
            after = entry[ChangeKey.AFTER]
            # The table row (bound to the native page at the last render) and
            # the stored doctree must agree; the new text comes from Sphinx.
            patch = parsed_once(self.app, proof.doc, doctree, node, self.source, after)
            if patch is None or not _row_binds(row, node):
                return None
            is_native_translation = catalogue.get(identity) == after and node.get(TRANSLATED_ATTRIBUTE) is True
            if not is_native_translation:
                return None
            old_html = render_paragraph(self.app.builder, node.astext())
            new_html = render_paragraph(self.app.builder, patch.astext())
            if old_html == new_html or not _is_paragraph_html(old_html, new_html):
                return None
            html_replacements[identity] = (patch.astext(), old_html, new_html)
            replacements.append((node, patch))

        page = proof.outputs[OutputKey.HTML].read_bytes()
        assembled = assemble_page(page, paragraphs, html_replacements)
        if assembled is None:
            return None
        body, updated = assembled
        return FragmentUpdate(doctree, body, tuple(replacements), updated)

    def publish(self):
        """Attempt one atomic HTML replacement inside the renderer's language lock."""
        update = self.prepare()
        return update is not None and self.publish_page(update.body)

    def publish_page(self, body):
        """Replace the proof's HTML page by *body*, unless the proof's files changed meanwhile.

        Parameters:
            body: the assembled page bytes.

        Returns:
            ``True`` when the page was replaced; ``False`` when an output, input
            or source no longer has the version the proof recorded (``_proof_unchanged``,
            checked after the new bytes are synced and before the rename).

        Raises:
            OSError: the page does not exist, or writing, syncing or renaming failed
                (the temporary is removed; the page keeps its old bytes).

        Side effects:
            On success, records ``published`` (the new file version and SHA-256).
            The page keeps its permission bits; its directory is not synced here
            (``publish_authoritative`` syncs it before the receipt).
        """
        proof = self.proof
        target = proof.outputs[OutputKey.HTML]
        is_replaced = replace_file(target, body, sync_parent=False,
                                   permissions=target.stat().st_mode & PERMISSION_BITS,
                                   prefix='.' + target.name + '.', before_replace=lambda: _proof_unchanged(proof))
        if is_replaced:
            self.published = (file_version(target), sha256(body).digest())
        return is_replaced

    def reuse_page(self, target):
        """Reuse early HTML only when the native writer verified the same bytes."""
        if self.published is None:
            return False
        version, digest = self.published
        self.matches_native = digest == self.proof.html_digests.get(self.proof.doc) and version == file_version(target)
        return self.matches_native
