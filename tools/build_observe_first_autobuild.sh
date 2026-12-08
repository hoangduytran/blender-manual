#!/bin/sh
# Build the corrected dependency without changing the invoking Python environment.
set -eu

if [ "$#" -ne 1 ]; then
    printf 'Usage: %s WHEEL_OUTPUT_DIRECTORY\n' "$0" >&2
    exit 2
fi

repo=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
mkdir -p "$1"
output=$(CDPATH='' cd -- "$1" && pwd)
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

git -c advice.detachedHead=false clone --quiet --depth 1 --branch 2025.08.25 \
    https://github.com/sphinx-doc/sphinx-autobuild.git "$scratch/source"
cd "$scratch/source"
test "$(git rev-parse HEAD)" = fd726c54b3610e5f3393e7098af972a6cf163e69
git apply --check "$repo/project_files/git_branch_management/sphinx-autobuild-observe-first.patch"
git apply "$repo/project_files/git_branch_management/sphinx-autobuild-observe-first.patch"
git apply --unidiff-zero <<'PATCH'
diff --git a/sphinx_autobuild/__init__.py b/sphinx_autobuild/__init__.py
--- a/sphinx_autobuild/__init__.py
+++ b/sphinx_autobuild/__init__.py
@@ -3 +3 @@
-__version__ = "2025.08.25"
+__version__ = "2025.08.25+manual.1"
PATCH
"${PYTHON:-python3}" -m pip wheel --no-deps --wheel-dir "$output" .
