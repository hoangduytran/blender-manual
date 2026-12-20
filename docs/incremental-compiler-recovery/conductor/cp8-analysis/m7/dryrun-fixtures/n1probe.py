import importlib.util, signal, sys
s=importlib.util.spec_from_file_location('d', sys.argv[1]); d=importlib.util.module_from_spec(s); s.loader.exec_module(d)
d.D=d.D/'nonexistent-n1'  # LEFTOVER check only; run_phase stubbed
d.restore_pristine=lambda: None; d.leftover_processes=lambda: []; d.log=lambda m: None
d.run_phase=lambda p: print('SIGHUP handler installed' if signal.getsignal(signal.SIGHUP) is d.cleanup else 'SIGHUP left as inherited:', signal.getsignal(signal.SIGHUP))
sys.argv=['driver.py','stub']; d.main()
