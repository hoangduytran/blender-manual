"""Early publication of one proven plain-text paragraph in a warm HTML page."""

from dataclasses import dataclass
from gettext import GNUTranslations
from hashlib import sha256
from pathlib import Path
import os
from tempfile import NamedTemporaryFile
from unicodedata import category

from docutils import nodes
from sphinx.transforms import SphinxTransform
from sphinx.util.nodes import extract_messages

from translations.compiler_receipt import read_previous, receipt_path
from translations.mihr_reconciliation import _inputs, _source_versions, _version
from translations.pending_invalidations import FIELD, FRAGMENT_BASE


_BASE_VERSION = 1


def _sentence(text):
    # Exclude RST syntax, smart punctuation, hints and whitespace ambiguity.
    return (isinstance(text, str) and 1 < len(text) <= 768 and text[0].isalpha()
            and text.endswith('.') and not text.endswith('..') and '..' not in text
            and '  ' not in text and ' ' in text
            and all(char in ' .,&' or category(char)[0] in 'LMN' for char in text))


def _sole_paragraph(doctree, msgid, source):
    occurrences = [node for node, text in extract_messages(doctree) if text == msgid]
    if len(occurrences) != 1:
        return None
    node, = occurrences
    if (type(node) is not nodes.paragraph or type(node.parent) not in (nodes.section, nodes.document)
            or len(node) != 1 or type(node[0]) is not nodes.Text or not node.source
            or Path(node.source) != source or not node.line or any(
                value for key, value in node.attributes.items() if key != 'translated'
            )):
        return None
    return node


def _paragraph_html(builder, text):
    return builder.render_partial(nodes.paragraph('', text))['fragment'].encode('utf-8')


class CaptureFragmentSource(SphinxTransform):
    """Capture the native gettext occurrences before the Locale transform."""

    default_priority = 19

    def apply(self, **kwargs):
        fragment = getattr(self.app, '_mihr_fragment', None)
        if fragment is not None and self.env.current_document.docname == fragment.proof.doc:
            fragment.capture(self.document)


@dataclass(frozen=True)
class FragmentUpdate:
    doctree: nodes.document
    node: nodes.paragraph
    body: bytes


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
        receipt, corrupt = read_previous(receipt_path(proof.cfg), proof.cfg.language)
        if corrupt or receipt is None or set(proof.sources) != {proof.doc + '.rst'}:
            return
        changed = receipt.get('changed_effective_translations')
        if receipt.get('compilation_mode') != 'incremental' or not isinstance(changed, list) or len(changed) != 1:
            return
        entry, = changed
        if not isinstance(entry, dict) or not all(
                _sentence(entry.get(key)) for key in ('identity', 'before', 'after')
        ):
            return
        self.change = entry
        previous = receipt[FIELD]['rendered_generation']
        if proof.ticket.generation == previous + 1:
            self.base = receipt.get(FRAGMENT_BASE)

    def capture(self, doctree):
        if self.change is not None:
            msgid = self.change['identity']
            node = _sole_paragraph(doctree, msgid, self.source)
            self.captured = node is not None and node.astext() == msgid

    def confirm_native_paragraph(self, doctree, body, page):
        if (not self.captured or not isinstance(body, str) or not body
                or next(doctree.findall(nodes.raw), None) is not None):
            return
        value = self.change['after']
        node = _sole_paragraph(doctree, self.change['identity'], self.source)
        if node is None or node.astext() != value:
            return
        paragraph = _paragraph_html(self.app.builder, value)
        encoded_body = body.encode('utf-8')
        # Match the resolved paragraph in the rendered document body and verify
        # that the theme inserted that body without changing its boundaries.
        self.native_paragraph = (paragraph.startswith(b'<p>') and encoded_body.count(paragraph) == 1
                                 and page.count(encoded_body) == 1 and page.count(paragraph) == 1)

    def seed(self, outputs, *, direct=None, authoritative=False):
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
        if node is None or node.get('translated') is not True or node.astext() != entry['before']:
            return None
        builder = self.app.builder
        old = _paragraph_html(builder, entry['before'])
        new = _paragraph_html(builder, entry['after'])
        if old == new or not old.startswith(b'<p>') or not new.startswith(b'<p>'):
            return None
        body = proof.outputs['html'].read_bytes()
        if body.count(old) != 1:
            return None
        return FragmentUpdate(doctree, node, body.replace(old, new, 1))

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
                os.fsync(stream.fileno())
                stream.close()
                if (proof.before != {key: _version(path) for key, path in proof.outputs.items()}
                        or proof.inputs != _inputs(proof.cfg, proof.ticket)
                        or proof.sources != _source_versions(proof.cfg.srcdir, proof.sources)):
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
