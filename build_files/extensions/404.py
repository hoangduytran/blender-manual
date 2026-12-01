# -*- encoding: utf-8 -*-
#
# Versioning for the 404 page.
# When you want to build an archive version update the versions.json file beforehand.
#

import os

from sphinx.util import logging


def build_finished(app, exception):
    """Write Manual deployment redirects independently of the theme's 404 page."""

    if exception is None and app.builder.format == "html" and app.builder.name != "epub":
        gen_htaccess(app, app.config.language, app.config.version)


def gen_htaccess(app, lang, version):
    text = read_htaccess()
    if text:
        text = text.format(lang=lang, version=version)
        try:
            build_dir = app.outdir
        except AttributeError as err:
            logger = logging.getLogger(__name__)
            logger.warning("404.py: Sphinx API change: {0}".format(err))
        else:
            write_htaccess(build_dir, text)


def read_htaccess():
    current_dir = os.path.abspath(os.path.dirname(__file__))
    ht_fn = os.path.normpath(os.path.join(current_dir, "..", ".htaccess"))

    try:
        with open(ht_fn, "r", encoding="utf-8") as f:
            text = f.read()

    except (IOError, OSError) as err:
        logger = logging.getLogger(__name__)
        logger.warning("{0}: cannot read: {1}".format(ht_fn, err))
        return None
    else:
        return text


def write_htaccess(build_dir, text):
    ht_fn = os.path.join(build_dir, ".htaccess")

    try:
        with open(ht_fn, "w", encoding="utf-8") as f:
            f.write(text)

    except (IOError, OSError) as err:
        logger = logging.getLogger(__name__)
        logger.warning("{0}: cannot write: {1}".format(ht_fn, err))
        return None


def setup(app):
    app.connect('build-finished', build_finished)
    return {
        'parallel_read_safe': True,
        'parallel_write_safe': True,
    }
