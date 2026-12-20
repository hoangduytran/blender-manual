#!/bin/zsh
# C5k qualification v2 (after review-c5k N1/S1) on the disposable Reduced Manual clone $R,
# synced with sync_from_production.py from the C5k worktree (review-c5k N4). No production root.
K=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5l/C5k
R=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5l/L3b/rm
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
E=$K/evidence2
BASE=/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual
for v in ${(k)parameters[(I)BF_*]}; do unset $v; done
export BF_MANAGED_BUILD=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 BF_NO_TOUCH_RST=0 BF_PATH_FOR_PRIVATE_GIT_LIVEHTML=$E/private
cd $R
step() { echo "## $1 ($(date -u +%T))"; shift; "$@" > $E/$LOG.log 2>&1; echo "rc=$?"; }
listroot() { if [ -d build/$1 ]; then echo "root build/$1: $(ls -A build/$1 | tr '\n' ' ')"; else echo "root build/$1: absent"; fi; }
sync() { $PY sync_from_production.py --production $K/wt | tr -d '\n '; echo; }
echo "# sync from the C5k worktree"; sync
echo "# Q1-before: the three C5k files at 06bb78140"
for f in tools/resources/managed_command.py tools/launcher.py tools/common/build_config.py; do
  git -C $BASE show 06bb78140:$f > $R/$f; done
LOG=q1b-search; step "search-index on fresh build/c5kb2" $PY -B tools/launcher.py search-index --build-root build/c5kb2
listroot c5kb2
LOG=q1b-build; step "build --langs en,vi on build/c5kb2" $PY -B tools/launcher.py build --langs en,vi --build-root build/c5kb2
grep -h 'Refusing unmarked' $E/q1b-build.log
echo "# Q1-after: C5k"; sync
for f in tools; do diff -rq --exclude __pycache__ $K/wt/$f $R/$f && echo "tools equal to the C5k worktree"; done
LOG=q1a-search; step "search-index on fresh build/c5ka2" $PY -B tools/launcher.py search-index --build-root build/c5ka2
listroot c5ka2
LOG=q1a-build; step "build --langs en,vi on build/c5ka2" $PY -B tools/launcher.py build --langs en,vi --build-root build/c5ka2
ls -A build/c5ka2 | tr '\n' ' '; echo
echo "# Q2: search-index on the built root"
stat -f '%m %N' build/c5ka2/.build_config.json build/c5ka2/vi/searchindex.pkl.gz
/bin/sleep 2
LOG=q2-search; step "search-index on built build/c5ka2" $PY -B tools/launcher.py search-index --build-root build/c5ka2
stat -f '%m %N' build/c5ka2/.build_config.json build/c5ka2/vi/searchindex.pkl.gz
grep -h 'search index' $E/q2-search.log
echo "# Q3: snapshot on fresh build/c5ks2"
LOG=q3-snapshot; step "snapshot on fresh build/c5ks2" $PY -B tools/launcher.py snapshot --build-root build/c5ks2
listroot c5ks2
