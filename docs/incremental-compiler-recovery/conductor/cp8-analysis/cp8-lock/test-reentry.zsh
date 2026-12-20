#!/bin/zsh
# Test for the R103-1 re-entry guard in lock.zsh. Uses a private copy pointed at temp dirs: never touches the real lock.
set -u
S=/private/tmp/claude-501/s/796286061145/scratchpad; T=$S/cp8/reentry-test; W=$T/work.$$
mkdir -p $W/trash
sed -e "s#^CP8_LOCK=.*#CP8_LOCK=$W/lock.d#" -e "s#^CP8_QUEUE=.*#CP8_QUEUE=$W/queue.d#" -e "s#^CP8_TRASH=.*#CP8_TRASH=$W/trash#" $S/cp8/lock.zsh > $W/lock.zsh
fail=0
# 1. nested acquire: outer takes the lock, inner (child) must fail fast with 97, without waiting or queueing.
out=$(zsh -c "source $W/lock.zsh; cp8_lock_acquire outer >/dev/null 2>&1; print held=\$CP8_LOCK_HELD; s=\$EPOCHREALTIME; zsh -c 'source $W/lock.zsh; cp8_lock_acquire inner; print REACHED' 2>&1; rc=\$?; print rc=\$rc secs=\$(( EPOCHREALTIME - s )); cp8_lock_release")
print -r -- "$out"
[[ $out == *"rc=97"* && $out != *REACHED* && $out == *"re-entry refused"* ]] || { print FAIL nested; fail=1; }
# 2. no marker: acquire succeeds and exports the marker.
out=$(zsh -c "source $W/lock.zsh; cp8_lock_acquire solo; print held=\${CP8_LOCK_HELD:-none} self=\$\$; cp8_lock_release")
print -r -- "$out"
[[ $out =~ 'held=([0-9]+) self=([0-9]+)' && $match[1] == $match[2] ]] || { print FAIL marker; fail=1; }
# 3. R103-4: a foreign marker (pid 1, alive but not the owner) is reported and dropped; the acquire proceeds.
out=$(CP8_LOCK_HELD=1 zsh -c "source $W/lock.zsh; cp8_lock_acquire x; print REACHED; cp8_lock_release" 2>&1); rc=$?
print -r -- "foreign marker rc=$rc: $out"
[[ $rc == 0 && $out == *REACHED* && $out == *"ignoring stale lock marker"* ]] || { print FAIL foreign; fail=1; }
# 4. R103-4: a dead pid as marker is also dropped.
out=$(CP8_LOCK_HELD=999999 zsh -c "source $W/lock.zsh; cp8_lock_acquire x; print REACHED; cp8_lock_release" 2>&1); rc=$?
print -r -- "dead marker rc=$rc"
[[ $rc == 0 && $out == *REACHED* ]] || { print FAIL dead; fail=1; }
# 5. R103-3: after release, the same shell re-acquires, and a child acquires, without refusal.
out=$(zsh -c "source $W/lock.zsh; cp8_lock_acquire a >/dev/null 2>&1; cp8_lock_release; print after=\${CP8_LOCK_HELD:-unset}; cp8_lock_acquire b && print REACQ; cp8_lock_release; zsh -c 'source $W/lock.zsh; cp8_lock_acquire c && print CHILD; cp8_lock_release'" 2>&1); rc=$?
print -r -- "release case rc=$rc: $out"
[[ $rc == 0 && $out == *"after=unset"* && $out == *REACQ* && $out == *CHILD* && $out != *refused* ]] || { print FAIL release; fail=1; }
n=$(ls $W/queue.d 2>/dev/null | wc -l | tr -d ' ')
[[ $n == 0 ]] || { print "FAIL tickets left: $n"; fail=1; }
command mv $W $S/trash/reentry-test-work.$$
[[ $fail == 0 ]] && print PASS || print FAILED
exit $fail
