#!/bin/zsh
# RC-6 (review round 2): the matrix on the disposable Reduced Manual clone, then its negative controls.
# Each control records the assertion that failed. Run only under run-locked.sh build.
set -u
D=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/deferred/RC6r
CLONE=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5l/RC6/rm
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
F=$D/wt/tests/build_config/test_incremental_matrix.py
PROBE=tests/manual/addons/scene_gltf2.rst
OTHER=tests/manual/addons/index.rst
cp $F $D/controls/original.py
sums() { print "  $PROBE $(shasum -a 256 $CLONE/$PROBE | cut -d' ' -f1)"; print "  $OTHER $(shasum -a 256 $CLONE/$OTHER | cut -d' ' -f1)"; }
matrix() {
  BLENDER_MANUAL_BUILD_TESTS=1 BLENDER_MANUAL_MATRIX_ROOT=$CLONE BLENDER_MANUAL_MATRIX_PROBE=$PROBE \
    $PY -m pytest -p no:cacheprovider --basetemp=$D/controls/pt -s -rs \
    $F -k test_incremental_matrix 2>&1 | grep -E "^\[run|^E +(AssertionError|assert )|test_incremental_matrix.py:[0-9]+: |passed|failed|skipped" | head -12
}
units() { $PY -m pytest -q -p no:cacheprovider $F 2>&1 | grep -E "^FAILED|passed|failed" ; }
print "clone $CLONE production_commit $(jq -r .production_commit $CLONE/fixture_manifest.json)"
print "worktree $(git -C $D/wt rev-parse HEAD) + RC-6 patch"
print "sha256 before:"; sums
print "\n## P positive: the matrix on the clone"; matrix
for c in R1 R2 R3; do
  $PY $D/controls/mutate.py $D/controls/original.py $F $c
  print "\n## $c"; matrix
done
for c in G1 G2; do
  $PY $D/controls/mutate.py $D/controls/original.py $F $c
  print "\n## $c (unit guards, no build)"; units
done
cp $D/controls/original.py $F
print "\nrestored: $(cmp -s $D/controls/original.py $F && echo yes)"
print "sha256 after:"; sums
