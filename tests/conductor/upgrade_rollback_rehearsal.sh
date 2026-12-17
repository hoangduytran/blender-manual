#!/usr/bin/env bash
# Rehearse upgrading an existing Full Manual managed cache from one revision
# to another and rolling it back, in a disposable detached checkout.
#
# The source cache and catalogs are APFS-cloned (cp -c), never modified.
# Evidence (logs and inventories) stays in the evidence directory. cleanup()
# removes only the disposable checkout and the cloned build root that this
# script created and marked; it never touches the source fixture.
#
# Usage:
#   tests/conductor/upgrade_rollback_rehearsal.sh OLD_REV NEW_REV SOURCE_CHECKOUT EVIDENCE_PARENT
# SOURCE_CHECKOUT must contain build-managed/ (en, vi) and locale/vi.
set -euo pipefail

OLD=$1 NEW=$2 SOURCE=$3 PARENT=$4
REPO=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
EVIDENCE=$(mktemp -d "$PARENT/BLENDER-CONDUCTOR-REHEARSAL.XXXXXX")
CHECKOUT="$EVIDENCE/checkout"
MARKER=".conductor-rehearsal-owned"
LANGS=${LANGS:-en,vi}
PY=${PYTHON:-python3}
INVENTORY="$REPO/tests/conductor/cache_inventory.py"
created_worktree=0

cleanup() {
    local status=$?
    if [[ $created_worktree == 1 && -f "$CHECKOUT/$MARKER" && -f "$CHECKOUT/build-managed/$MARKER" ]]; then
        if [[ ${KEEP_CHECKOUT:-0} != 1 && $status == 0 ]]; then
            rm -rf -- "$CHECKOUT/build-managed" "$CHECKOUT/locale"
            git -C "$REPO" worktree remove --force "$CHECKOUT" || true
        fi
    fi
    echo "evidence: $EVIDENCE (exit $status)"
}
trap cleanup EXIT

[[ -d "$SOURCE/build-managed/en" && -d "$SOURCE/build-managed/vi" && -f "$SOURCE/locale/vi/LC_MESSAGES/blender_manual.po" ]] \
    || { echo "source fixture incomplete: $SOURCE" >&2; exit 2; }
git -C "$REPO" rev-parse "$OLD^{commit}" "$NEW^{commit}" > "$EVIDENCE/revisions.txt"

git -C "$REPO" worktree add --detach -q "$CHECKOUT" "$OLD"
created_worktree=1
touch "$CHECKOUT/$MARKER"
cp -c -R -P "$SOURCE/build-managed" "$CHECKOUT/build-managed"
cp -c -R -P "$SOURCE/locale" "$CHECKOUT/locale"
touch "$CHECKOUT/build-managed/$MARKER"
shasum -a 256 "$CHECKOUT/locale/vi/LC_MESSAGES/blender_manual.po" > "$EVIDENCE/po-before.sha256"

build() {  # label
    local label=$1
    ( cd "$CHECKOUT" && /usr/bin/time -p env BF_MANAGED_BUILD=1 "$PY" tools/launcher.py build \
        --build-root build-managed --langs "$LANGS" --local --jobs auto ) > "$EVIDENCE/$label.log" 2>&1
    "$PY" -I "$INVENTORY" "$CHECKOUT/build-managed" > "$EVIDENCE/$label.inventory.json"
}

switch() {  # revision
    git -C "$CHECKOUT" checkout -q --detach "$1"
    touch "$CHECKOUT/$MARKER"
}

build 1-old-normalize
build 2-old-warm
switch "$NEW"
build 3-new-upgrade
build 4-new-warm
switch "$OLD"
build 5-old-rollback
build 6-old-warm

for pair in "2-old-warm 3-new-upgrade" "4-new-warm 5-old-rollback" "1-old-normalize 2-old-warm" "3-new-upgrade 4-new-warm" "5-old-rollback 6-old-warm"; do
    set -- $pair
    "$PY" -I "$INVENTORY" --compare "$EVIDENCE/$1.inventory.json" "$EVIDENCE/$2.inventory.json" \
        > "$EVIDENCE/compare-$1--$2.json"
done
shasum -a 256 "$CHECKOUT/locale/vi/LC_MESSAGES/blender_manual.po" > "$EVIDENCE/po-after.sha256"
cmp <(cut -d' ' -f1 "$EVIDENCE/po-before.sha256") <(cut -d' ' -f1 "$EVIDENCE/po-after.sha256")
grep -h "out of date\|added, .* changed, .* removed\|build stages skipped" "$EVIDENCE"/*.log > "$EVIDENCE/sphinx-summary.txt" || true
