"""Stage 7B-04: compile and render real documents in isolated subprocesses."""
import json
import os
import subprocess
import sys
import time
import unittest

import test_gettext_identity_native as base
from common import build_commands
from translations import compiler_receipt, pending_invalidations
from translations.compiler_keys import ReceiptField
from translations.render_acknowledgement import PRIORITIZE_TRANSLATED_PAGE, run_sphinx


class NativeRenderTests(unittest.TestCase):
    setUp = base.NativeIdentityTests.setUp
    make_catalog = base.NativeIdentityTests.make_catalog
    write = base.NativeIdentityTests.write
    compile = base.NativeIdentityTests.compile
    mo = base.NativeIdentityTests.mo
    mo_state = base.NativeIdentityTests.mo_state

    def test_failed_renderer_stops_workers_before_proof_cleanup(self):
        from launcher import run
        from translations.render_acknowledgement import RENDER_PROOF_ENV

        proof = self.root / "late-proof"
        worker = (
            "import os, pathlib, sys, time\n"
            "if os.fork() == 0:\n"
            "    time.sleep(0.6)\n"
            "    pathlib.Path(sys.argv[1]).touch()\n"
            "    os._exit(0)\n"
            "os._exit(17)\n"
        )
        env = {**os.environ, RENDER_PROOF_ENV: str(self.root)}
        self.assertEqual(run([sys.executable, "-c", worker, str(proof)], env, check=False), 17)
        time.sleep(0.7)
        self.assertFalse(proof.exists())

    def render(self, mode="normal", after_child=None, during_child=None, source_events=(),
               prioritize=False, require_complete=False, runner=None):
        self.config.write_snapshots()
        settings = (
            "import os, sys\n"
            f"sys.path[:0] = {[str(base.REPO / 'tools'), str(base.REPO / 'build_files/extensions')]!r}\n"
            "extensions = ['i18n_shards', 'native_index_entries']\n"
            "master_doc = 'x'\n"
            "gettext_compact = False\n"
            f"locale_dirs = {[str(self.cfg.shard_root)]!r}\n"
            "def interrupt(app, page, template, context, tree):\n"
            "    if page != 'x': return\n"
            "    mode = os.getenv('FIXTURE_RENDER_MODE')\n"
            "    if mode == 'fail': raise RuntimeError('injected render failure')\n"
            "    if mode == 'die': os._exit(79)\n"
            "    if mode == 'hold':\n"
            "        import time\n"
            "        from pathlib import Path\n"
            "        gate = Path(os.environ['FIXTURE_READ_LOG']).parent\n"
            "        (gate / 'render-ready').touch()\n"
            "        deadline = time.monotonic() + 10\n"
            "        while not (gate / 'render-release').exists():\n"
            "            if time.monotonic() > deadline: raise TimeoutError('render gate')\n"
            "            time.sleep(0.01)\n"
            "    if mode == 'partial':\n"
            "        from pathlib import Path\n"
            "        old_write = Path.write_text\n"
            "        def write(path, *args, **kwargs):\n"
            "            if path == app.builder.get_output_path('x'): raise OSError('injected write failure')\n"
            "            return old_write(path, *args, **kwargs)\n"
            "        Path.write_text = write\n"
            "def record_read(app, docname, source):\n"
            "    with open(os.environ['FIXTURE_READ_LOG'], 'a') as stream:\n"
            "        stream.write(docname + '\\n')\n"
            "def record_write(app, page, template, context, tree):\n"
            "    if tree is not None:\n"
            "        with open(os.environ['FIXTURE_WRITE_LOG'], 'a') as stream:\n"
            "            stream.write(page + '\\n')\n"
            "def setup(app):\n"
            "    app.connect('html-page-context', interrupt)\n"
            "    app.connect('html-page-context', record_write)\n"
            "    app.connect('source-read', record_read)\n"
        )
        conf = self.src / "conf.py"
        if not conf.exists():
            conf.write_text(settings, encoding="utf-8")
        env = build_commands.child_environment(self.config, "vi", source_events=source_events)
        env["FIXTURE_RENDER_MODE"] = mode
        if prioritize:
            env[PRIORITIZE_TRANSLATED_PAGE] = '1'
        read_log = self.root / "source-reads.log"
        read_log.unlink(missing_ok=True)
        env["FIXTURE_READ_LOG"] = str(read_log)
        write_log = self.root / "page-writes.log"
        write_log.unlink(missing_ok=True)
        env["FIXTURE_WRITE_LOG"] = str(write_log)
        argv = build_commands.sphinx_build_argv(self.config, "vi", jobs='1' if prioritize else None)
        argv[:1] = [sys.executable, "-m", "sphinx"]
        paths = self.config.for_language("vi")

        def metadata(folder, suffix):
            return {path.relative_to(folder).as_posix(): path.stat().st_mtime_ns
                    for path in folder.rglob(f"*{suffix}")}

        def run(argv, env, *, check=False):
            before_html = metadata(paths.output_dir, ".html")
            before_doctrees = metadata(paths.doctree_dir, ".doctree")
            started = time.monotonic()
            if during_child is None:
                proc = subprocess.run(argv, env=env, capture_output=True, text=True)
            else:
                with subprocess.Popen(argv, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                      text=True) as child:
                    try:
                        during_child()
                        stdout, stderr = child.communicate(timeout=15)
                    finally:
                        if child.poll() is None:
                            child.kill()
                    proc = subprocess.CompletedProcess(argv, child.returncode, stdout, stderr)
            elapsed = time.monotonic() - started
            self.last_reads = read_log.read_text().splitlines() if read_log.exists() else []
            self.page_order = write_log.read_text().splitlines() if write_log.exists() else []
            self.last_html = sorted(name for name, stamp in metadata(paths.output_dir, ".html").items()
                                    if before_html.get(name) != stamp)
            self.last_doctrees = sorted(name for name, stamp in metadata(paths.doctree_dir, ".doctree").items()
                                        if before_doctrees.get(name) != stamp)
            print(f"RENDER mode={mode} status={proc.returncode} seconds={elapsed:.3f} "
                  f"source_reads={self.last_reads} html_writes={self.last_html} doctree_writes={self.last_doctrees}")
            if mode in {"normal", "partial", "hold"}:
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            if after_child:
                after_child()
            return proc.returncode

        return run_sphinx(self.config, "vi", argv, env, runner or run, require_complete=require_complete)

    def html(self, page="x"):
        return self.config.for_language("vi").output_dir / f"{page}.html"

    def state(self):
        return json.loads(compiler_receipt.receipt_path(self.cfg).read_text())[ReceiptField.INVALIDATION_STATE]

    def test_edited_translation_renders_before_its_toctree_parent(self):
        with (self.src / 'x.rst').open('a', encoding='utf-8') as stream:
            stream.write('\n.. toctree::\n\n   y\n')
        self.source_before = {path.name: base.fingerprint(path) for path in self.src.glob('*.rst')}
        self.catalog.add('Y', 'Tiêu đề cũ', locations=[('manual/y.rst', 1)])
        self.write()
        self.compile()
        self.render()
        self.catalog.get('Y').string = 'Tiêu đề mới'
        self.write()
        self.compile()
        self.assertEqual(pending_invalidations.ticket(self.cfg).documents, ('y',))
        self.render(prioritize=True)
        self.assertEqual(self.page_order, ['y', 'x'])
        self.assertEqual(self.last_reads, ['y'])
        self.assertIn('Tiêu đề mới', self.html('y').read_text())
        self.assertIn('Tiêu đề mới', self.html('x').read_text())
        self.assertFalse(self.state()['pending'])

    def test_failed_and_interrupted_render_recover_unchanged_po(self):
        self.compile()
        self.assertEqual(self.render(), 0)
        self.assertIn("Nội dung thử.", self.html().read_text())
        a = self.state()["rendered_generation"]
        self.assertFalse(self.state()["pending"])

        self.catalog.get("Plain text.").string = "Nội dung mới B."
        self.write()
        self.compile()
        b = pending_invalidations.ticket(self.cfg)
        self.assertGreater(b.generation, a)
        self.assertEqual(b.documents, ("x",))
        self.assertNotEqual(self.render("fail"), 0)
        self.assertEqual(self.render("die"), 79)
        self.assertEqual(pending_invalidations.ticket(self.cfg), b)
        self.assertEqual(self.state()["rendered_generation"], a)
        mo = self.mo_state()
        self.assertIn("tier 1", self.compile())
        self.assertEqual(self.mo_state(), mo)
        self.assertEqual(self.render(), 0)
        self.assertIn("Nội dung mới B.", self.html().read_text())
        self.assertFalse(self.state()["pending"])
        self.assertEqual(self.state()["rendered_generation"], b.generation)

    def test_missing_shard_recovery_and_warm_html(self):
        self.compile()
        self.assertEqual(self.render(), 0)
        before = base.fingerprint(self.html())
        self.assertEqual(self.render(), 0)
        self.assertEqual(base.fingerprint(self.html()), before)
        self.assertEqual(self.last_reads, [])
        self.assertEqual(self.last_doctrees, [])
        # Sphinx refreshes its generated special pages on an explicit warm run.
        self.assertLessEqual(set(self.last_html), {"genindex.html", "search.html"})
        self.mo("x").unlink()
        self.compile()
        self.assertEqual(pending_invalidations.ticket(self.cfg).documents, ("x",))
        self.assertEqual(self.render(), 0)
        self.assertIn("Nội dung thử.", self.html().read_text())
        self.assertFalse(self.state()["pending"])

    def test_partial_html_write_leaves_only_failed_document_pending(self):
        self.catalog.get("Plain text.").locations.append(("manual/y.rst", 4))
        self.write()
        self.compile()
        self.assertEqual(self.render(), 0)
        a = self.state()["rendered_generation"]
        self.catalog.get("Plain text.").string = "Nội dung mới B."
        self.write()
        self.compile()
        self.assertEqual(pending_invalidations.ticket(self.cfg).documents, ("x", "y"))
        self.assertEqual(self.render("partial"), 0)
        self.assertIn("Nội dung thử.", self.html().read_text())
        self.assertIn("Nội dung mới B.", self.html("y").read_text())
        self.assertEqual(self.state()["rendered_generation"], a)
        self.assertEqual(pending_invalidations.ticket(self.cfg).documents, ("x",))
        with self.assertRaisesRegex(RuntimeError, "left requested documents pending"):
            self.render("partial", require_complete=True)
        self.assertEqual(pending_invalidations.ticket(self.cfg).documents, ("x",))
        self.assertEqual(self.render(), 0)
        self.assertIn("Nội dung mới B.", self.html().read_text())
        self.assertFalse(self.state()["pending"])

    def test_new_compilation_between_html_and_ack_is_preserved(self):
        self.compile()
        self.assertEqual(self.render(), 0)
        self.catalog.get("Plain text.").string = "Nội dung mới B."
        self.write()
        self.compile()
        b = pending_invalidations.ticket(self.cfg)

        def compile_c():
            self.catalog.get("Plain text.").string = "Nội dung mới C."
            self.write()
            self.compile()

        self.assertEqual(self.render(after_child=compile_c), 0)
        self.assertIn("Nội dung mới B.", self.html().read_text())
        c = pending_invalidations.ticket(self.cfg)
        self.assertGreater(c.generation, b.generation)
        self.assertEqual(c.documents, ("x",))
        self.assertEqual(self.render(), 0)
        self.assertIn("Nội dung mới C.", self.html().read_text())
        self.assertFalse(self.state()["pending"])

    def test_corrupt_receipt_requires_reconciliation_before_render(self):
        self.compile()
        self.assertEqual(self.render(), 0)
        path = compiler_receipt.receipt_path(self.cfg)
        receipt = json.loads(path.read_text())
        receipt[ReceiptField.INVALIDATION_STATE]["pending"] = {"x": -1}
        path.write_text(json.dumps(receipt))
        self.assertNotEqual(self.render("corrupt"), 0)
        self.assertEqual(json.loads(path.read_text()), receipt)
        self.compile()
        self.assertEqual(set(pending_invalidations.ticket(self.cfg).documents), {"x", "y", "z"})
        self.assertEqual(self.render(), 0)
        self.assertFalse(self.state()["pending"])

    def test_interrupted_ack_and_idempotent_retry(self):
        self.compile()
        initial = pending_invalidations.ticket(self.cfg)

        def interrupt():
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.render(after_child=interrupt)
        self.assertTrue(self.html().is_file())
        self.assertEqual(pending_invalidations.ticket(self.cfg), initial)
        self.assertEqual(self.render(), 0)
        state = self.state()
        self.assertFalse(state["pending"])
        self.assertTrue(pending_invalidations.acknowledge(
            self.cfg, initial, initial.documents, success=True,
        ))
        self.assertEqual(self.state(), state)

    def test_a_render_stopped_by_the_session_stop_request_is_never_acknowledged(self):
        """F1: LiveHTML's stop request stops a render child that is writing a page; nothing is acknowledged.

        The real child runner (``launcher.run`` with the session's ``stop``, a render in its own session)
        stops the held render; the ticket and the receipt's pending state are exactly as before, and the next
        render (a restarted session) acknowledges the generation.
        """
        import threading
        from functools import partial
        from launcher import run

        self.compile()
        initial = pending_invalidations.ticket(self.cfg)
        before = self.state()
        self.assertTrue(before["pending"])
        gate = self.root / "render-ready"
        stop = threading.Event()
        held = {}

        def stop_once_held():
            deadline = time.monotonic() + 30
            while not gate.exists() and time.monotonic() < deadline:
                time.sleep(0.01)
            held["at"] = time.monotonic()
            stop.set()

        threading.Thread(target=stop_once_held, daemon=True).start()
        status = self.render("hold", runner=partial(run, stop=stop))
        stopped_after = time.monotonic() - held["at"]
        self.assertTrue(gate.exists())
        self.assertNotEqual(status, 0)
        # Well before the fixture's own 10 s gate timeout: the stop request ended it.
        self.assertLess(stopped_after, 4)
        self.assertEqual(pending_invalidations.ticket(self.cfg), initial)
        self.assertEqual(self.state(), before)
        gate.unlink()
        self.assertEqual(self.render(), 0)
        self.assertFalse(self.state()["pending"])

    def test_compiler_waits_while_sphinx_holds_generation(self):
        self.compile()
        self.assertEqual(self.render(), 0)
        self.catalog.get("Plain text.").string = "Nội dung mới B."
        self.write()
        self.compile()
        b = pending_invalidations.ticket(self.cfg)
        compiler_children = []
        marker = self.root / "compiler-attempt"
        script = (
            "import pathlib,sys; sys.path.insert(0,sys.argv[1]); "
            "from common.build_config import MultiLanguageBuildConfig; "
            "from translations.smart_mo_compile import ShardRunConfig,_main_shard; "
            "cfg=ShardRunConfig.from_build_config(MultiLanguageBuildConfig.from_json(sys.argv[2]),'vi'); "
            "pathlib.Path(sys.argv[3]).touch(); sys.exit(_main_shard(cfg))"
        )

        def reached(path):
            until = time.monotonic() + 5
            while not path.exists() and time.monotonic() < until:
                time.sleep(0.01)
            self.assertTrue(path.exists(), path)

        def during():
            reached(self.root / "render-ready")
            self.catalog.get("Plain text.").string = "Nội dung mới C."
            self.write()
            proc = subprocess.Popen([sys.executable, "-c", script, str(base.REPO / "tools"),
                                     str(self.config.invocation_snapshot_path), str(marker)],
                                    stdout=subprocess.DEVNULL)
            compiler_children.append(proc)
            reached(marker)
            with self.assertRaises(subprocess.TimeoutExpired):
                proc.wait(timeout=0.15)
            self.assertEqual(self.state()["compiled_generation"], b.generation)
            (self.root / "render-release").touch()

        try:
            self.assertEqual(self.render("hold", after_child=lambda: compiler_children[0].wait(timeout=5),
                                         during_child=during), 0)
            self.assertEqual(compiler_children[0].returncode, 0)
            self.assertIn("Nội dung mới B.", self.html().read_text())
            self.assertEqual(pending_invalidations.ticket(self.cfg).documents, ("x",))
            self.assertEqual(self.render(), 0)
            self.assertIn("Nội dung mới C.", self.html().read_text())
        finally:
            for proc in compiler_children:
                if proc.poll() is None:
                    proc.kill()
                proc.wait(timeout=5)

    def test_exact_watcher_paths_rebuild_includes_with_preserved_timestamps(self):
        source = self.src / "x.rst"
        include = self.src / "details.inc"
        with source.open("a", encoding="utf-8") as stream:
            stream.write("\n.. include:: details.inc\n")
        include.write_text("Original include text.\n", encoding="utf-8")
        self.source_before = {p.name: base.fingerprint(p) for p in self.src.glob("*.rst")}
        self.compile()
        self.assertEqual(self.render(), 0)
        untouched = base.fingerprint(self.html("y"))
        mo = self.mo_state()
        original = include.stat()
        include.write_text("Revised include text.\n", encoding="utf-8")
        os.utime(include, ns=(original.st_atime_ns, original.st_mtime_ns))
        self.assertEqual(self.render(source_events=("details.inc",)), 0)
        self.assertEqual(self.last_reads, ["x"])
        self.assertEqual(self.last_doctrees, ["x.doctree"])
        self.assertIn("Revised include text.", self.html().read_text())
        self.assertEqual(base.fingerprint(self.html("y")), untouched)
        self.assertEqual(self.mo_state(), mo)

        original = source.stat()
        source.write_text(source.read_text().replace("Plain text.", "Edited root text."), encoding="utf-8")
        os.utime(source, ns=(original.st_atime_ns, original.st_mtime_ns))
        self.assertEqual(self.render(source_events=("x.rst",)), 0)
        self.assertEqual(self.last_reads, ["x"])
        self.assertIn("Edited root text.", self.html().read_text())
        self.assertEqual(base.fingerprint(self.html("y")), untouched)

    def test_restart_recovers_missing_html_and_same_stat_po(self):
        self.compile()
        self.assertEqual(self.render(), 0)
        old_y = base.fingerprint(self.html("y"))
        self.html("x").unlink()
        self.assertEqual(self.render(), 0)
        self.assertIn("Nội dung thử.", self.html().read_text())
        self.assertEqual(base.fingerprint(self.html("y")), old_y)

        state = self.po.stat()
        self.catalog.get("Plain text.").string = "Nội dung mới."
        self.write()
        self.assertEqual(self.po.stat().st_size, state.st_size)
        os.utime(self.po, ns=(state.st_atime_ns, state.st_mtime_ns))
        self.compile()
        self.assertEqual(pending_invalidations.ticket(self.cfg).documents, ("x",))
        self.assertEqual(self.render(), 0)
        self.assertIn("Nội dung mới.", self.html().read_text())
        self.assertEqual(base.fingerprint(self.html("y")), old_y)

    def test_included_fragment_updates_only_owning_documents(self):
        fragment = self.src / "shared.rst.frag"
        fragment.write_text("Shared fragment text.\n", encoding="utf-8")
        for doc in ("x", "y"):
            path = self.src / (doc + ".rst")
            with path.open("a", encoding="utf-8") as stream:
                stream.write("\n.. include:: shared.rst.frag\n")
        self.source_before = {path.name: base.fingerprint(path) for path in self.src.glob("*.rst")}
        self.catalog.add("Shared fragment text.", "Văn bản dùng chung.",
                         locations=[("manual/shared.rst.frag", 1)])
        self.write()
        self.compile()
        self.assertFalse(self.mo("shared.rst").exists())
        self.assertEqual(self.render(), 0)
        self.assertIn("Văn bản dùng chung.", self.html("x").read_text())
        self.assertIn("Văn bản dùng chung.", self.html("y").read_text())
        self.assertNotIn("Văn bản dùng chung.", self.html("z").read_text())

        self.catalog.get("Shared fragment text.").string = "Văn bản dùng chung mới."
        self.write()
        self.compile()
        self.assertEqual(pending_invalidations.ticket(self.cfg).documents, ("x", "y"))
        self.assertEqual(self.render(), 0)
        self.assertFalse(self.state()["pending"])
        # Parallel reads may log documents in either order.
        self.assertEqual(sorted(self.last_reads), ["x", "y"])
        self.assertIn("Văn bản dùng chung mới.", self.html("x").read_text())
