# Shared test-tooling lock for run-suite.sh and run-locked.sh (auditor R74-1, R75-1..5, R76-1).
# Test tooling only; not a production mechanism. Source it, then call:
#   cp8_lock_acquire <owner-description>   # blocks until the lock is ours, first come first served
#   cp8_wait_load <limit>                  # waits until 1-min and 5-min load <= limit (exact float)
# Fairness (12:10): each waiter takes a ticket in CP8_QUEUE named by its arrival time; only the
# oldest ticket whose pid is alive may take the lock, so a caller that re-acquires in a loop
# cannot starve earlier waiters. Tickets of dead pids are skipped, never removed automatically.
zmodload zsh/datetime
CP8_LOCK=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/suite.lock.d
CP8_QUEUE=/private/tmp/claude-501/s/796286061145/scratchpad/cp8/suite.queue.d
CP8_TRASH=/private/tmp/claude-501/s/796286061145/scratchpad/trash
CP8_TICKET=
cp8_ticket_drop() {
  [ -n "$CP8_TICKET" ] && [ -e "$CP8_TICKET" ] && command mv "$CP8_TICKET" $CP8_TRASH/ticket.${CP8_TICKET:t}.$$ 2>/dev/null
  CP8_TICKET=
  return 0
}
cp8_lock_release() {
  local P
  unset CP8_LOCK_HELD   # R103-3: after release, children and re-acquires must not be refused
  cp8_ticket_drop
  [ -r $CP8_LOCK/owner ] || return 0; read -r P _ < $CP8_LOCK/owner || return 0
  [ "$P" = "$$" ] && command mv $CP8_LOCK $CP8_TRASH/suite.lock.$$.$(date +%s) 2>/dev/null
  return 0
}
cp8_first_live_ticket() {
  local t p
  for t in $CP8_QUEUE/*(N.on); do
    p=${${t:t}#*-}
    /bin/kill -0 "$p" 2>/dev/null && { print -r -- $t; return 0; }
  done
  return 0
}
cp8_lock_acquire() {
  local OPID OREST ST HEAD
  # R103-1 re-entry guard: a process that already holds the lock (marker exported by the holder)
  # must not queue again; that would wait forever on itself. Fail fast, never wait, never exit 0.
  # R103-4: refuse only when the marker's pid is alive and is the recorded lock owner; a stale or
  # foreign marker is reported and dropped, so it cannot block everything.
  if [ -n "${CP8_LOCK_HELD:-}" ]; then
    local MP=
    [ -r $CP8_LOCK/owner ] && read -r MP _ < $CP8_LOCK/owner
    if [ "$MP" = "$CP8_LOCK_HELD" ] && /bin/kill -0 "$CP8_LOCK_HELD" 2>/dev/null; then
      print -u2 -- "cp8 lock: re-entry refused: lock already held by pid $CP8_LOCK_HELD in this process tree (run run-suite.sh directly, not inside run-locked.sh)"
      exit 97
    fi
    print -u2 -- "cp8 lock: warning: ignoring stale lock marker CP8_LOCK_HELD=$CP8_LOCK_HELD (owner is '${MP:-none}')"
    unset CP8_LOCK_HELD
  fi
  mkdir -p $CP8_QUEUE
  CP8_TICKET=$CP8_QUEUE/$(printf '%017.6f' $EPOCHREALTIME)-$$
  print -r -- "$* $(date +%T)" > $CP8_TICKET
  while :; do
    HEAD=$(cp8_first_live_ticket)
    if [ "$HEAD" = "$CP8_TICKET" ] && mkdir $CP8_LOCK 2>/dev/null; then export CP8_LOCK_HELD=$$; break; fi
    if [ -r $CP8_LOCK/owner ]; then
      # R75-4: never remove a lock by age; show its owner and whether that pid is alive.
      read -r OPID OREST < $CP8_LOCK/owner || true
      if /bin/kill -0 "$OPID" 2>/dev/null; then ST=alive; else ST="NOT RUNNING (stale lock: a person must check and remove it)"; fi
      print -u2 -- "$(date +%T) waiting for lock: owner $OPID $OREST [$ST]"
    elif [ -d $CP8_LOCK ]; then
      # R76-1: a signal between mkdir and the owner write leaves no owner file. Never remove it automatically.
      print -u2 -- "$(date +%T) waiting for lock: lock without owner file: a person must check $CP8_LOCK"
    else
      print -u2 -- "$(date +%T) waiting in queue behind ${HEAD:t}"
    fi
    /bin/sleep 5
  done
  print -r -- "$$ $* $(date +%T)" > $CP8_LOCK/owner
  cp8_ticket_drop
}
# R75-2: traps are set here at source (top) level, because in zsh an EXIT trap set inside a
# function fires when that function returns. cp8_lock_release only moves a lock this pid owns.
trap cp8_lock_release EXIT
trap 'cp8_lock_release; exit 130' INT
trap 'cp8_lock_release; exit 143' TERM
trap 'cp8_lock_release; exit 129' HUP
cp8_wait_load() {
  # vm.loadavg prints "{ 1min 5min 15min }": $2 is 1-minute, $3 is 5-minute.
  while sysctl -n vm.loadavg | awk -v L=$1 '{exit !($2 > L || $3 > L)}'; do /bin/sleep 30; done
}
