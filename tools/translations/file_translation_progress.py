#!/usr/bin/env python3
# Apache License, Version 2.0
# Copyright 2015 Anton Felix Lorenzen <anfelor@web.de>

'''
Module of Translation Tracker: report the number of complete strings in a file.
'''

from sphinx_intl.catalog import load_po


def _is_untranslated(message):
    """Whether no form of *message* (a plural has a tuple of forms) is translated."""
    forms = message.string if isinstance(message.string, tuple) else (message.string,)
    return not any(forms)


def parse_file(po_filepath):
    """Return (messages, untranslated, fuzzy) for the catalogue's active messages.

    Read with ``sphinx_intl.catalog.load_po`` (the project's single PO reader);
    the header and obsolete entries are not messages. A plural message is
    untranslated when none of its forms is.
    """
    catalog = load_po(str(po_filepath))
    active = [message for message in catalog if message.id]
    untranslated = sum(1 for message in active if _is_untranslated(message))
    return len(active), untranslated, sum(message.fuzzy for message in active)
