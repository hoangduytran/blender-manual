# Models soak.py's process shape: a session-detached child (LiveHTML), try/finally cleanup, no SIGTERM handler.
import os, subprocess, sys, time
marker = sys.argv[1]
open(marker + '.self', 'w').write(str(os.getpid()))   # M7 dry-run addition: own pid, for exact-pid cleanup
p = subprocess.Popen(['/bin/sleep', '371'], start_new_session=True)
open(marker, 'w').write(str(p.pid))
try:
    time.sleep(300)
finally:
    p.kill(); p.wait()
    open(marker + '.cleaned', 'w').write('yes')
