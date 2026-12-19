"""Names shared by the Find index builder and the LiveHTML serving checks.

Kept free of heavy imports: the serving process and the watcher read these
without loading Sphinx or the compiler.
"""

from enum import StrEnum


class SearchAckField(StrEnum):
    """Keys of the compiler receipt's search-index acknowledgement (JSON)."""

    FINGERPRINT = "fingerprint"
    SECTION_FINGERPRINT = "section_fingerprint"
    SOURCE_OWNERSHIP_VERSION = "source_ownership_version"
    OUTPUT_SIGNATURE = "output_signature"


# Source-ownership check of the acknowledged index: none (standalone build)
# or records restricted to sources in the managed section map.
UNCHECKED_OWNERSHIP_VERSION = 0
CHECKED_OWNERSHIP_VERSION = 1


class DeltaField(StrEnum):
    """Keys of one compiler delta row applied to the resident Find view (JSON)."""

    IDENTITY = "identity"
    BEFORE = "before"
    AFTER = "after"
    DOCUMENTS = "documents"
    LOCATIONS = "locations"
