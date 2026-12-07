#!/usr/bin/env python3
# Apache License, Version 2.0
"""Command line of the shard compiler (incremental.compiler).

    python3 tools/incremental/smart_mo_compile.py --build-config=<snapshot> --language=vi

Run by the launcher before each translated Sphinx build and by sphinx-autobuild
as its ``--pre-build`` hook. See the package docstring (tools/incremental).
"""

import sys
from pathlib import Path

# Import from tools/, not from this package directory, which Python put first.
_TOOLS_DIR = Path(__file__).resolve().parents[1]
if sys.path and Path(sys.path[0]).resolve() == Path(__file__).resolve().parent:
    sys.path[0] = str(_TOOLS_DIR)
elif str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from incremental.compiler import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
