import subprocess, sys, pathlib
W = pathlib.Path("/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c4p2b-review/mut2")
PY = "/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3"
RB = "build_files/extensions/repeatable_builder.py"
SV = "tools/livehtml/serving.py"
SD = "tools/serve_docs.py"
BC = "tools/common/build_config.py"
T_RB = "tests/repeatable/test_reading_hints_export.py"
T_SV = "tests/search/test_serving_generation.py"
T_BC = "tests/build_config/test_client_config.py"
MUTS = [
 ("R1 trust any file when a digest is recorded", RB,
  "if recorded is not None and _file_digest(path) == recorded:", "if recorded is not None:", [T_RB]),
 ("R2 mismatch with no derivation this build: keep the file", RB,
  "data = state.hints if state.hints is not None else _derive_reading_hints(app, store)",
  "data = state.hints\n    if data is None:\n        return", [T_RB]),
 ("R3 no root-doc re-read for a new digest", RB,
  "return None if state.has_read else [app.config.root_doc]", "return None", [T_RB]),
 ("R4 refused digest: file kept", RB,
  "    if recorded == _REFUSED_DIGEST:\n        path.unlink(missing_ok=True)\n        return",
  "    if recorded == _REFUSED_DIGEST:\n        return", [T_RB]),
 ("R5 digest set after revision only (absent digest not migrated)", RB,
  "needs_hints = needs_revision or _recorded_hints_digest(env) is None", "needs_hints = needs_revision", [T_RB]),
 ("R6 catalogue removal moved after the export", RB,
  "    if not is_catalogue_current:\n        _remove_artifacts(app)   # before the hints: a stop until the rewrite leaves no catalogue\n    _export_reading_hints(app, store)",
  "    _export_reading_hints(app, store)\n    if not is_catalogue_current:\n        _remove_artifacts(app)", [T_RB]),
 ("R7 schema not checked in recorded digest", RB,
  "is_current_schema = schema == READING_HINTS_SCHEMA_VERSION and isinstance(digest, str)",
  "is_current_schema = isinstance(digest, str)", [T_RB]),
 ("R8 _file_digest of missing file is the empty digest", RB,
  "        return None\n\n\ndef _remove_artifacts",
  "        return hashlib.sha256(b'').hexdigest()\n\n\ndef _remove_artifacts", [T_RB]),
 ("S1 live file not refused if symlink in snapshot", SV,
  "    if not _is_real_file(live):\n        raise", "    if False:\n        raise", [T_SV]),
 ("S2 snapshot stamp taken after the copy, no check", SV,
  "    if file_stamp(live.stat()) != before:\n        raise ValueError", "    if False:\n        raise ValueError", [T_SV]),
 ("S3 serve_docs OSError falls through to disk", SD,
  "        except OSError:\n            self._send_404()\n            return True", "        except OSError:\n            return False", [T_SV]),
 ("S4 fallback absent resource served from live", SV,
  "            if stamp is None:\n                raise FileNotFoundError(name)\n            return PublishedResource(open(Path(fallback.name) / name, \"rb\"), stamp)",
  "            if stamp is None:\n                stream = open(state.output / name, \"rb\")\n                return PublishedResource(stream, file_stamp(os.fstat(stream.fileno())))\n            return PublishedResource(open(Path(fallback.name) / name, \"rb\"), stamp)", [T_SV]),
 ("S5 resources snapshotted after the fallback is visible", SV,
  "            for name in GENERATION_RESOURCES:\n                snapshot.resources[name] = _snapshot_resource(state.output / name, directory / name, snapshot_page)\n            with self.lock:\n                state.fallback = snapshot\n                state.prepared = None",
  "            with self.lock:\n                state.fallback = snapshot\n                state.prepared = None\n            for name in GENERATION_RESOURCES:\n                snapshot.resources[name] = _snapshot_resource(state.output / name, directory / name, snapshot_page)", [T_SV]),
 ("C1 write_snapshots writes the client document only for the first language", BC,
  "            for record in self.languages:\n                self.write_client_document(record.output_dir)",
  "            for record in self.languages[:1]:\n                self.write_client_document(record.output_dir)", [T_BC]),
 ("C2 conf.py unmanaged writer removed", "manual/conf.py",
  "        _build_config.write_client_document(app.outdir)", "        pass", [T_BC, "tests/build_config"]),
("X1 run_managed publishes nothing", "tools/resources/managed_command.py",
  "    config.publish_client_documents()\n    requested", "    requested", ["tests/resources"]),
 ("X2 manual_config.json back in the output fingerprint", "tools/incremental_build/warm_start.py",
  "records.extend(row for row in _tree(directory) if row[0] not in unbuilt)", "records.extend(_tree(directory))", ["tests/resources", "tests/incremental"]),
 ("X3 exclusion widened to any file of that name at any depth", "tools/incremental_build/warm_start.py",
  "if row[0] not in unbuilt)", "if Path(row[0]).name not in UNBUILT_OUTPUT_FILES)", ["tests/resources", "tests/incremental"]),
 ("X4 exclusion widened to the whole output directory", "tools/incremental_build/warm_start.py",
  "if row[0] not in unbuilt)", "if not any(row[0].startswith(str(config.for_language(c).output_dir)) for c in codes))", ["tests/resources", "tests/incremental"]),
 ("X5 steady state serves a linked resource", "tools/livehtml/serving.py",
  "                if not _is_real_file(state.output / name):   # absent or linked: as the snapshot sees it\n                    raise FileNotFoundError(name)\n", "", ["tests/search/test_serving_generation.py"]),
 ("X6 publish_client_documents writes for any builder", "tools/common/build_config.py",
  "        if self.builder != HTML_BUILDER_NAME:\n            return\n        for record", "        for record", ["tests/build_config", "tests/resources"]),

]
sel = sys.argv[1:] 
for name, f, old, new, tests in MUTS:
    if sel and name.split()[0] not in sel: continue
    p = W / f; src = p.read_text()
    n = src.count(old)
    if n != 1:
        print(f"SKIP {name}: pattern count {n}"); continue
    p.write_text(src.replace(old, new))
    try:
        r = subprocess.run([PY, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *tests], cwd=W,
                           capture_output=True, text=True, timeout=900)
        last = [l for l in r.stdout.splitlines() if " in " in l and ("passed" in l or "failed" in l)][-1:]
        print(("KILLED  " if r.returncode else "SURVIVED"), name, last, flush=True)
    finally:
        p.write_text(src)
