#!/bin/zsh
# Run the R66 measurements once the 5-minute load average is <= 10 (Conductor's rule); give up after 50 minutes.
Z=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5l/R66
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
for i in {1..100}; do
  five=$(sysctl -n vm.loadavg | awk '{print $3}')
  if (( five <= 10 )); then
    { date -u; uptime; } > $Z/quiet-load.txt
    cd $Z
    $PY r66_profile.py wt timing 7 > timing-quiet.txt 2>&1
    $PY r66_trim_prototype.py wt 7 > prototype-quiet.txt 2>&1
    $PY r66_profile.py wt counts 1 > counts-quiet.txt 2>&1
    uptime >> $Z/quiet-load.txt
    echo done; exit 0
  fi
  /bin/sleep 30
done
echo "never quiet"; uptime > $Z/quiet-load.txt; exit 1
