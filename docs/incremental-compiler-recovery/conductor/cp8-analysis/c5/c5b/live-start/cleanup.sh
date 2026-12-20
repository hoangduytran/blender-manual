#!/bin/zsh
# Conservative cleanup of the disposable Reduced Manual copy: refuses unless the path is exactly the C5b copy,
# carries the Reduced Manual marker, no process references it and nothing listens on the session port.
# Moves it (rm is not used) into the scratchpad trash.
S=/private/tmp/claude-501/s/796286061145/scratchpad
COPY=$S/cp8/c5b/rm
[[ -f $COPY/.reduced-manual-owned ]] || { echo "refused: no marker"; exit 1; }
[[ $(cd $COPY && pwd -P) == /private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5b/rm ]] || { echo "refused: path"; exit 1; }
/bin/ps -axo command | grep -F "$COPY" | grep -v grep | grep -v live_start.py && { echo "refused: process uses the copy"; exit 1; }
lsof -nP -iTCP:18533 -sTCP:LISTEN >/dev/null && { echo "refused: port 18533 still listening"; exit 1; }
DEST=$S/trash/c5b-live-start-rm-$(date +%Y%m%dT%H%M%S)
command mv "$COPY" "$DEST" && echo "moved $COPY -> $DEST"
