#!/bin/zsh
# M7 load history sampler (auditor: stop after ~2 h of 1-min load > 1.8). Every 30 s appends one line to
# load-history.csv: UTC time, 1/5/15-min load, top CPU process (%cpu, command), whether an M7 soak is running.
# Writes only that file; stops when the file M7_DIR/loadhist.stop exists or the driver pid ($1) is gone.
D=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/m7
F=$D/load-history.csv
[[ -e $F ]] || print "utc,load1,load5,load15,top_cpu,top_command,m7_soak_running" > $F
while [[ ! -e $D/loadhist.stop ]] && /bin/kill -0 $1 2>/dev/null; do
  read l1 l5 l15 <<< "$(sysctl -n vm.loadavg | tr -d '{}')"
  top=$(/bin/ps -Ao pcpu=,comm= -r | head -1 | sed 's/^ *//')
  soak=0   # a soak process: a command line naming an m7 soak.py whose executable is not zsh (row.zsh, run-locked)
  for p in $(pgrep -f "/cp8/m7/wt-[a-z]*/tests/conductor/soak.py"); do
    [[ $(/bin/ps -o comm= -p $p) == *zsh ]] || soak=1
  done
  print -r -- "$(date -u +%FT%T),$l1,$l5,$l15,${top%% *},\"${${top#* }:t}\",$soak" >> $F
  /bin/sleep 30
done
