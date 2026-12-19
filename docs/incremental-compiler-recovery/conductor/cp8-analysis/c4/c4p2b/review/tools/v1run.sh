#!/bin/bash
W=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p2b-review; R=/Volumes/NVME_9904TB/MYPART/hoangduytran/Dev/programming/blender-manual-test; REPO=/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
for pair in "rm4 dc62b87d9" "rm5 5324400b4"; do d=${pair%% *}; c=${pair##* }; D=$W/$d; mkdir -p $D
  (cd $R && for x in .reduced-manual-owned Makefile config.py fixture_manifest.json pyproject.toml requirements.txt sync_from_production.py tests; do cp -R "$x" $D/; done)
  (cd $REPO && git archive $c tools build_files manual/conf.py | tar -x -C $D); mv $D/manual/conf.py $D/tests/manual/conf.py; done
export BF_MANAGED_BUILD=1 IS_PILLING_REPEATABLE=1
st(){ echo "root=$([ -d build/tests ] && echo exists || echo absent) marker=$([ -f build/tests/.resource-only-v1 ] && echo yes || echo no) vi_cfg=$([ -f build/tests/vi/manual_config.json ] && echo yes || echo no)"; }
pv(){ grep -o 'pilling_repeatable":[a-z]*' build/tests/vi/manual_config.json; }
cd $W/rm5
$PY tools/launcher.py snapshot --langs "en vi" --local > ../h0.log 2>&1; echo "5324 f0 snapshot rc=$? $(st)"
$PY tools/launcher.py build --langs "en vi" --local --quiet > ../h1.log 2>&1; echo "5324 f1 build rc=$? $(st) $(pv)"
IS_PILLING_REPEATABLE=0 $PY tools/launcher.py build --langs "en vi" --local --quiet > ../h2.log 2>&1; echo "5324 toggle rc=$? verified=$(grep -c verified ../h2.log) sphinx=$(grep -c sphinx-build ../h2.log) $(pv)"
IS_PILLING_REPEATABLE=0 $PY tools/launcher.py build --langs "en vi" --local --quiet > ../h3.log 2>&1; echo "5324 again rc=$? verified=$(grep -c verified ../h3.log) sphinx=$(grep -c sphinx-build ../h3.log)"
IS_PILLING_REPEATABLE=1 $PY tools/launcher.py snapshot --langs "en vi" --local > ../h4.log 2>&1; echo "5324 snapshot pills=1 rc=$? $(pv)"
cd $W/rm4
$PY tools/launcher.py search-index --langs "en vi" --local > ../d0.log 2>&1; echo "dc62 search-index rc=$? $(st) $(ls -a build/tests | tr '\n' ' ')"
$PY tools/launcher.py build --langs "en vi" --local --quiet > ../d1.log 2>&1; echo "dc62 build rc=$? $(tail -1 ../d1.log)"
