"""Early publication of one proven plain-text paragraph in a warm HTML page."""

from dataclasses import dataclass
from gettext import GNUTranslations
from hashlib import sha256
from pathlib import Path
import os
from tempfile import NamedTemporaryFile

from docutils import nodes
from sphinx.transforms import SphinxTransform
from sphinx.util.nodes import extract_messages

from common.constants import ENV_MIHR_AUTHORITATIVE, ENV_MIHR_GROUPED
from common.durability import sync_fd
from translations.mihr_parse import parsed_once, translated_text, translating
from translations.mihr_paragraph_group import (
    MAX_CHANGES, assemble_page, capture_source, is_plain_paragraph, is_message, source_message,
    native_paragraphs, paragraph_nodes, render_paragraph,
)
from translations.mihr_reconciliation import _inputs, source_versions, _version


_BASE_VERSION = 1
_GROUP_VERSION = 2


def _sole_paragraph(doctree, msgid, source):
    occurrences = [node for node, text in extract_messages(doctree) if text == msgid]
    if len(occurrences) != 1:
        return None
    node, = occurrences
    return node if is_plain_paragraph(node, source) else None


class CaptureFragmentSource(SphinxTransform):
    """Capture the native gettext occurrences before the Locale transform."""

    default_priority = 19

    def apply(self, **kwargs):
        doc = self.env.current_document.docname
        multi = getattr(self.app, '_mihr_multi', None)
        if multi is not None:
            multi.capture(doc, self.document)
        fragment = getattr(self.app, '_mihr_fragment', None)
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
        source_owned = set(proof.sources) == {proof.doc + '.rst'}
        self.group_enabled = (source_owned and os.environ.get(ENV_MIHR_AUTHORITATIVE) == '1'
                              and os.environ.get(ENV_MIHR_GROUPED) == '1')
        if not source_owned:
            return
        changed = proof.inputs['changes']
        if (not isinstance(changed, list)
                or not 0 < len(changed) <= (MAX_CHANGES if self.group_enabled else 1)
                or not all(isinstance(entry, dict)
                           and all(is_message(entry.get(key)) for key in ('identity', 'before', 'after'))
                           and entry['before'] != entry['after'] for entry in changed)):
            return
        changes = {entry['identity']: entry for entry in changed}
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
            msgid = self.change['identity']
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
        if (not self.captured or not isinstance(body, str) or not body
                or next(doctree.findall(nodes.raw), None) is not None):
            return
        value = self.change['after']
        node = _sole_paragraph(doctree, self.change['identity'], self.source)
        # The write-phase tree carries reduced settings; Sphinx's parse needs
        # the read-phase settings the stored doctree keeps.
        if node is None or node.astext() != self._translated(self.app.env.get_doctree(self.proof.doc), node, value):
            return
        paragraph = render_paragraph(self.app.builder, node.astext())
        encoded_body = body.encode('utf-8')
        # Match the resolved paragraph in the rendered document body and verify
        # that the theme inserted that body without changing its boundaries.
        self.native_paragraph = (paragraph.startswith(b'<p>') and encoded_body.count(paragraph) == 1
                                 and page.count(encoded_body) == 1 and page.count(paragraph) == 1)

    def seed(self, outputs, *, direct=None, authoritative=False, paragraphs=None):
        group = paragraphs if authoritative else self.native_group
        if direct is not None and group:
            return {'version': _GROUP_VERSION, 'paragraphs': group, 'sources': self.proof.sources,
                    'outputs': outputs, 'direct': direct}
        if authoritative or (self.native_paragraph and (self.published is None or self.matches_native)):
            base = {'version': _BASE_VERSION, 'identity': self.change['identity'], 'value': self.change['after'],
                    'sources': self.proof.sources, 'outputs': outputs}
            if direct is not None:
                base['direct'] = direct
            return base
        return None

    def prepare(self):
        """Locate the source-owned node and assemble its full replacement page."""
        proof, entry = self.proof, self.change
        if (entry is None or not isinstance(self.base, dict)
                or {key: value for key, value in self.base.items() if key != 'direct'} != {
                    'version': _BASE_VERSION, 'identity': entry['identity'], 'value': entry['before'],
                    'sources': proof.sources, 'outputs': proof.before,
                }):
            return None
        shard = proof.cfg.shard_lc_dir / (proof.doc + '.mo')
        with shard.open('rb') as stream:
            if GNUTranslations(stream)._catalog.get(entry['identity']) != entry['after']:
                return None
        doctree = self.app.env.get_doctree(proof.doc)
        node = _sole_paragraph(doctree, entry['identity'], self.source)
        if node is None or node.get('translated') is not True:
            return None
        patch = parsed_once(self.app, proof.doc, doctree, node, self.source, entry['after'])
        if patch is None:
            return None
        builder = self.app.builder
        old = render_paragraph(builder, node.astext())
        new = render_paragraph(builder, patch.astext())
        if old == new or not old.startswith(b'<p>') or not new.startswith(b'<p>'):
            return None
        body = proof.outputs['html'].read_bytes()
        if body.count(old) != 1:
            return None
        return FragmentUpdate(doctree, body.replace(old, new, 1), ((node, patch),))

    def prepare_authoritative(self):
        """Prove every requested leaf and prepare a single complete page."""
        base = self.base
        if not self.group_enabled or not isinstance(base, dict) or base.get('version') != _GROUP_VERSION:
            return self.prepare()
        proof = self.proof
        paragraphs = base.get('paragraphs')
        if (not self.changes or base.get('sources') != proof.sources or base.get('outputs') != proof.before
                or not isinstance(paragraphs, dict) or not self.changes.keys() <= paragraphs.keys()):
            return None

        shard = proof.cfg.shard_lc_dir / (proof.doc + '.mo')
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
            before, after = entry['before'], entry['after']
            # The table row (bound to the native page at the last render) and
            # the stored doctree must agree; the new text comes from Sphinx.
            patch = parsed_once(self.app, proof.doc, doctree, node, self.source, after)
            if (patch is None or not isinstance(row, list) or row[:2] != [node.line, node.astext()]
                    or catalogue.get(identity) != after
                    or node.get('translated') is not True):
                return None
            old_html = render_paragraph(self.app.builder, node.astext())
            new_html = render_paragraph(self.app.builder, patch.astext())
            if old_html == new_html or not (old_html.startswith(b'<p>') and new_html.startswith(b'<p>')):
                return None
            html_replacements[identity] = (patch.astext(), old_html, new_html)
            replacements.append((node, patch))

        page = proof.outputs['html'].read_bytes()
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
        proof = self.proof
        target = proof.outputs['html']
        with NamedTemporaryFile(dir=target.parent, prefix='.' + target.name + '.', delete=False) as stream:
            stage = Path(stream.name)
            try:
                stream.write(body)
                stream.flush()
                stage.chmod(target.stat().st_mode & 0o777)
                sync_fd(stream.fileno())
                stream.close()
                if (proof.before != {key: _version(path) for key, path in proof.outputs.items()}
                        or proof.inputs != _inputs(proof.cfg, proof.ticket)
                        or proof.sources != source_versions(proof.cfg.srcdir, proof.sources)):
                    return False
                os.replace(stage, target)
                self.published = (_version(target), sha256(body).digest())
            finally:
                stage.unlink(missing_ok=True)
        return True

    def reuse_page(self, target):
        """Reuse early HTML only when the native writer verified the same bytes."""
        if self.published is None:
            return False
        version, digest = self.published
        self.matches_native = digest == self.proof.html_digests.get(self.proof.doc) and version == _version(target)
        return self.matches_native
