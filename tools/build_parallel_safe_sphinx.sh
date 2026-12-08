#!/bin/sh
# Build a versioned wheel; never edit an installed copy of Sphinx.
set -eu
if [ "$#" -ne 1 ]; then
    printf 'Usage: %s WHEEL_OUTPUT_DIRECTORY\n' "$0" >&2
    exit 2
fi
mkdir -p "$1"
output=$(CDPATH='' cd -- "$1" && pwd)
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
cd "$scratch"
curl -fsSL 'https://files.pythonhosted.org/packages/cd/bd/f08eb0f4eed5c83f1ba2a3bd18f7745a2b1525fad70660a1c00224ec468a/sphinx-9.1.0.tar.gz' \
    -o sphinx-9.1.0.tar.gz
printf '%s  %s\n' '7741722357dd75f8190766926071fed3bdc211c74dd2d7d4df5404da95930ddb' sphinx-9.1.0.tar.gz |
    shasum -a 256 -c -
tar -xf sphinx-9.1.0.tar.gz
cd sphinx-9.1.0
git apply --unidiff-zero <<'PATCH'
--- a/sphinx/__init__.py
+++ b/sphinx/__init__.py
@@ -14 +14 @@
-__version__: Final = '9.1.0'
+__version__: Final = '9.1.0+manual.1'
PATCH
git apply --unidiff-zero <<'PATCH'
--- a/sphinx/util/parallel.py
+++ b/sphinx/util/parallel.py
@@ -112 +112,2 @@
             self.terminate()
+            raise
PATCH
printf '%s\n' 'flit-core==4.2.0' > build-constraints.txt
SOURCE_DATE_EPOCH=1780000000 "${PYTHON:-python3}" -m pip wheel \
    --build-constraint build-constraints.txt --no-deps --wheel-dir "$output" .
