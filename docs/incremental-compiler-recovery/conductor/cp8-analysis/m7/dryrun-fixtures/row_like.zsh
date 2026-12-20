# models row.zsh soak: foreground python via the same execv wrapper (SIGINT reset to default)
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
$PY -c 'import os, signal, sys; signal.signal(signal.SIGINT, signal.SIG_DFL); os.execv(sys.argv[1], sys.argv[1:])' $PY "$@"
exit $?
