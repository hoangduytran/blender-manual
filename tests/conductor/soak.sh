#!/usr/bin/env bash
# Prepare a disposable Full Manual checkout and run tests/conductor/soak.py.
#
#   tests/conductor/soak.sh REVISION FIXTURE_CHECKOUT BENCH_DIR EVIDENCE_PARENT [soak.py options]
#
# FIXTURE_CHECKOUT must contain author-preview/ (en, vi, fr managed root) and
# locale/{vi,fr}. Both are APFS-cloned (cp -c) into a detached worktree at
# REVISION inside a new evidence directory; the fixture is never modified.
# A first one-shot build re-anchors the cloned root to its new path.
# cleanup() moves only the marked clone to the Trash, only after a successful
# run, and only when KEEP_CHECKOUT is not 1. Evidence stays.
set -euo pipefail

REV=$1 FIXTURE=$2 BENCH=$3 PARENT=$4
shift 4
REPO=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
# SOAK_EVIDENCE=<earlier evidence directory> reruns the soak in that directory's
# already re-anchored checkout; the earlier attempt's outputs are moved into
# attempt-<n>/ first (nothing is deleted).
if [[ -n ${SOAK_EVIDENCE:-} ]]; then
    EVIDENCE=$SOAK_EVIDENCE
    [[ -f "$EVIDENCE/checkout/.conductor-soak-owned" ]] || { echo "not a soak evidence directory: $EVIDENCE" >&2; exit 2; }
else
    EVIDENCE=$(mktemp -d "$PARENT/BLENDER-CONDUCTOR-SOAK.XXXXXX")
fi
CHECKOUT="$EVIDENCE/checkout"
MARKER=.conductor-soak-owned
PY=${PYTHON:-python3}
created=0
sampler=

cleanup() {
    local status=$?
    if [[ -n $sampler ]]; then
        touch "$EVIDENCE/sampler.stop"
        wait "$sampler" 2>/dev/null || true
    fi
    if [[ $created == 1 && -f "$CHECKOUT/$MARKER" && -f "$CHECKOUT/author-preview/$MARKER" ]]; then
        if [[ ${KEEP_CHECKOUT:-0} != 1 && $status == 0 ]]; then
            # Finder moves the clone to the volume's Trash (recoverable), then
            # the worktree registration is pruned.
            osascript -e 'on run argv' -e 'tell application "Finder" to delete (POSIX file (item 1 of argv) as alias)' \
                -e 'end run' "$CHECKOUT" > /dev/null && git -C "$REPO" worktree prune
        fi
    fi
    echo "evidence: $EVIDENCE (exit $status)"
}
trap cleanup EXIT

if [[ -n ${SOAK_EVIDENCE:-} ]]; then
    created=1
    shasum -a 256 -c "$EVIDENCE/fixture-po.sha256" > /dev/null || { echo "fixture PO changed" >&2; exit 2; }
    (cd "$CHECKOUT" && shasum -a 256 locale/{vi,fr}/LC_MESSAGES/blender_manual.po) | awk '{print $1}' \
        | diff - <(awk '{print $1}' "$EVIDENCE/fixture-po.sha256") > /dev/null \
        || { echo "the clone's catalogues differ from the fixture; restore them first" >&2; exit 2; }
    attempt=1
    while [[ -e "$EVIDENCE/attempt-$attempt" ]]; do attempt=$((attempt + 1)); done
    mkdir "$EVIDENCE/attempt-$attempt"
    for item in rounds.jsonl samples.jsonl soak.out summary.json root-size-before.txt root-size-after.txt \
                fixture-po-after.log clone-po-after.sha256 maintenance maintenance.out receipts-before-rollback \
                native-rollback.log sampler.stop watcher-1.log watcher-2.log warm-build.log; do
        [[ -e "$EVIDENCE/$item" ]] && mv "$EVIDENCE/$item" "$EVIDENCE/attempt-$attempt/"
    done
else
    [[ -f "$FIXTURE/author-preview/.resource-only-v1" && -d "$FIXTURE/locale/vi" && -d "$FIXTURE/locale/fr" ]] \
        || { echo "fixture incomplete: $FIXTURE" >&2; exit 2; }
    git -C "$REPO" rev-parse "$REV^{commit}" > "$EVIDENCE/revision.txt"
    git -C "$REPO" worktree add --detach -q "$CHECKOUT" "$REV"
    created=1
    touch "$CHECKOUT/$MARKER"
    cp -c -R -P "$FIXTURE/author-preview" "$CHECKOUT/author-preview"
    cp -c -R -P "$FIXTURE/locale" "$CHECKOUT/locale"
    touch "$CHECKOUT/author-preview/$MARKER"
    shasum -a 256 "$FIXTURE"/locale/{vi,fr}/LC_MESSAGES/blender_manual.po > "$EVIDENCE/fixture-po.sha256"
    mkdir "$EVIDENCE/private"

    ( cd "$CHECKOUT" && /usr/bin/time -p env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 "$PY" -B tools/launcher.py build \
        --build-root author-preview --langs en,vi,fr --jobs auto --local ) > "$EVIDENCE/normalize.log" 2>&1
fi
# As the benchmark harness does before every lane: a one-shot build with the
# live configuration, so the environment the renderer loads matches the
# LiveHTML configuration (otherwise every save falls back to native; see
# ledger P12). Git is disabled here, so it also clears earlier pins.
( cd "$CHECKOUT" && /usr/bin/time -p env BF_MANAGED_BUILD=1 BF_NO_TOUCH_RST=1 BF_LIVEHTML_MIHR=1 BF_LIVEHTML_FAST=1 \
    "$PY" -B tools/launcher.py build --build-root author-preview --langs en,vi,fr --jobs auto --local ) \
    > "$EVIDENCE/warm-build.log" 2>&1

# Walking the whole root every few seconds would itself load the machine: the
# root's logical size is recorded once before and once after instead.
du -sk "$CHECKOUT/author-preview" > "$EVIDENCE/root-size-before.txt"
"$PY" "$REPO/tests/conductor/soak_sampler.py" "$EVIDENCE/samples.jsonl" "$EVIDENCE/sampler.stop" "$CHECKOUT" \
    --interval 5 --measure "$EVIDENCE/private" &
sampler=$!
"$PY" "$REPO/tests/conductor/soak.py" "$CHECKOUT" "$BENCH" "$EVIDENCE" "$@" > "$EVIDENCE/soak.out" 2>&1
# Interrupted maintenance and exact-SHA recovery on clones of the soak's real stores.
"$PY" "$REPO/tests/conductor/maintenance_interrupt.py" "$EVIDENCE/private" "$EVIDENCE/receipts-before-rollback" \
    "$EVIDENCE/maintenance" > "$EVIDENCE/maintenance.out" 2>&1
du -sk "$CHECKOUT/author-preview" > "$EVIDENCE/root-size-after.txt"
shasum -a 256 -c "$EVIDENCE/fixture-po.sha256" > "$EVIDENCE/fixture-po-after.log"
(cd "$CHECKOUT" && shasum -a 256 locale/{vi,fr}/LC_MESSAGES/blender_manual.po) > "$EVIDENCE/clone-po-after.sha256"
