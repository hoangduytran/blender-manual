import subprocess, pathlib
W = pathlib.Path("/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p2b-review/mut3")
PY = "/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3"
MC, BC, WS, WA = "tools/resources/managed_command.py", "tools/common/build_config.py", "tools/incremental_build/warm_start.py", "tools/livehtml/watcher.py"
T = ["tests/resources", "tests/build_config", "tests/incremental", "tests/livehtml"]
MUTS = [
 ("Y1 publication creates directories again", BC, "            if record.output_dir.is_dir():\n                self.write_client_document", "            if True:\n                self.write_client_document"),
 ("Y2 no publication after the managed build stages", MC, "    config.publish_client_documents()   # into the outputs this build may have just created\n", ""),
 ("Y3 no publication after the live cold startup", WA, "                    config.publish_client_documents()   # outputs a cold start has just created\n", ""),
 ("Y4 post-build publication only when geometry was published", MC,
  "        publish_geometry(root, *geometry, keep_shared=requested is not None)\n    config.publish_client_documents()",
  "        publish_geometry(root, *geometry, keep_shared=requested is not None)\n        config.publish_client_documents()"),
 ("Y5 pre-check publication removed (post-build only)", MC, "    config.publish_client_documents()\n    requested", "    requested"),
 ("X2 manual_config.json back in the output fingerprint", WS, "records.extend(row for row in _tree(directory) if row[0] not in unbuilt)", "records.extend(_tree(directory))"),
 ("X3 exclusion matches the name at any depth", WS, "if row[0] not in unbuilt)", "if Path(row[0]).name not in CONFIGURATION_OUTPUT_FILES)"),
 ("X6 publication for every builder", BC, "        if self.builder != HTML_BUILDER_NAME:\n            return\n        for record", "        for record"),
]
for name, f, old, new in MUTS:
    p = W / f; src = p.read_text()
    if src.count(old) != 1:
        print("SKIP", name, src.count(old)); continue
    p.write_text(src.replace(old, new))
    try:
        r = subprocess.run([PY, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "-n", "4", *T], cwd=W, capture_output=True, text=True, timeout=1500)
        last = [l for l in r.stdout.splitlines() if " in " in l and ("passed" in l or "failed" in l)][-1:]
        print(("KILLED  " if r.returncode else "SURVIVED"), name, last, flush=True)
    finally:
        p.write_text(src)
