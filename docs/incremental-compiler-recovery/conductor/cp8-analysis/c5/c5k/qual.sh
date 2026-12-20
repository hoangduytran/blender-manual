#!/bin/zsh
# C5k Reduced Manual qualification on the disposable clone $R (no production root).
K=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5l/C5k
R=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5l/L3b/rm
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
E=$K/evidence
BASE=/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual
for v in ${(k)parameters[(I)BF_*]}; do unset $v; done
export BF_MANAGED_BUILD=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 BF_NO_TOUCH_RST=0 BF_PATH_FOR_PRIVATE_GIT_LIVEHTML=$E/private
cd $R
step() { echo "## $1 ($(date -u +%T))"; shift; "$@" > $E/$LOG.log 2>&1; echo "rc=$?"; }
listroot() { if [ -d build/$1 ]; then echo "root build/$1: $(ls -A build/$1 | tr '\n' ' ')"; else echo "root build/$1: absent"; fi; }
echo "# Q1-before: tools of dd3d91a77"
rsync -a --delete --exclude __pycache__ $K/wt/tools/ $R/tools/
git -C $BASE show dd3d91a77:tools/resources/managed_command.py > $R/tools/resources/managed_command.py
LOG=q1b-search; step "search-index on fresh build/c5kb" $PY -B tools/launcher.py search-index --build-root build/c5kb
listroot c5kb
LOG=q1b-build; step "build --langs en,vi on build/c5kb" $PY -B tools/launcher.py build --langs en,vi --build-root build/c5kb
grep -h 'Refusing unmarked' $E/q1b-build.log
echo "# Q1-after: tools of C5k"
rsync -a --delete --exclude __pycache__ $K/wt/tools/ $R/tools/
diff -rq --exclude __pycache__ $K/wt/tools $R/tools && echo "tools synced to C5k"
LOG=q1a-search; step "search-index on fresh build/c5ka" $PY -B tools/launcher.py search-index --build-root build/c5ka
listroot c5ka
LOG=q1a-build; step "build --langs en,vi on build/c5ka" $PY -B tools/launcher.py build --langs en,vi --build-root build/c5ka
ls -la build/c5ka/.build_config.json; ls build/c5ka | head -20; ls -A build/c5ka | grep -c '^\.'
echo "# Q2: search-index on the built root"
stat -f '%m %N' build/c5ka/.build_config.json build/c5ka/vi/searchindex.pkl.gz 2>&1
/bin/sleep 2
LOG=q2-search; step "search-index on built build/c5ka" $PY -B tools/launcher.py search-index --build-root build/c5ka
stat -f '%m %N' build/c5ka/.build_config.json build/c5ka/vi/searchindex.pkl.gz 2>&1
grep -h 'search-index' $E/q2-search.log
