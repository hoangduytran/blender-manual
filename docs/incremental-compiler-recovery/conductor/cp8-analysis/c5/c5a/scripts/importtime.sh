#!/bin/zsh
# usage: importtime.sh <tools dir> <label>  -> three runs, sphinx_documents cumulative and image_geometry/gzip/ElementTree self (us)
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
for i in 1 2 3; do
  out=$(cd /tmp && PYTHONPATH=$1:$1/../build_files/extensions $PY -X importtime -c "import sphinx.application; import livehtml.sphinx_documents" 2>&1)
  echo "$2 run$i: $(echo "$out" | grep -E '\| +livehtml.sphinx_documents$' | awk -F'|' '{gsub(/ /,"",$2); print "sphinx_documents cumulative_us="$2}') $(echo "$out" | grep -E '\| +(resources.image_geometry|gzip|xml.etree.ElementTree)$' | awk -F'|' '{gsub(/ /,"",$1);gsub(/ /,"",$3); printf "%s self_us=%s ", $3, $1}' | sed 's/import time://g')"
done
