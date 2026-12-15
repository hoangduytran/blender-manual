"""Observe Python filesystem boundaries in the disposable Manual build."""
import atexit
import collections
import json
import os
from pathlib import Path
import resource as usage
import sys
import time

log = os.environ.get("BF_READ_AUDIT_LOG")
if log:
    if os.environ.get("BF_READ_AUDIT_FULL_GUARD") == "1":
        os.environ.pop("BF_TARGETED_RENDER_RESOURCES", None)
    metrics = collections.Counter()
    asset_reads = collections.Counter()
    asset_scans = collections.Counter()
    original_stat = os.stat
    original_lstat = os.lstat
    original_readlink = os.readlink
    original_access = os.access
    original_exit = os._exit
    started = time.monotonic()
    batch = None
    batch_audit = os.environ.get("BF_READ_AUDIT_BATCHES") == "1"
    phase_audit = os.environ.get("BF_BENCHMARK_PHASES") == "1"
    phases = {}
    callers = collections.Counter()
    assets = ("/manual/images", "/build_files/theme", "/_images", "/_static")
    detailed_phases = {
        "load_po": ("/sphinx_intl/catalog.py", "po_parse"),
        "_sha256_file": ("/tools/translations/smart_mo_compile.py", "po_raw_hash"),
        "_hash_catalog": ("/tools/translations/smart_mo_compile.py", "po_semantic_hash"),
        "_hash_shard_layout": ("/tools/translations/smart_mo_compile.py", "po_source_references"),
        "_shard_tier4_run": ("/tools/translations/smart_mo_compile.py", "po_shard_update"),
        "_publish_po_snapshot": ("/tools/translations/smart_mo_compile.py", "po_snapshot"),
        "_write_po_snapshot": ("/tools/translations/smart_mo_compile.py", "po_snapshot_serialization"),
        "durable_json": ("/tools/translations/compiler_receipt.py", "compiler_receipt_write"),
        "_init_i18n": ("/sphinx/application.py", "sphinx_initialize_i18n"),
        "_load_existing_env": ("/sphinx/application.py", "sphinx_load_environment"),
        "find_files": ("/sphinx/environment/__init__.py", "sphinx_source_inventory"),
        "get_outdated_files": ("/sphinx/environment/__init__.py", "sphinx_dependencies"),
        "read_doc": ("/sphinx/builders/__init__.py", "sphinx_parse_documents"),
        "write_doc": ("/sphinx/builders/html/__init__.py", "sphinx_write_documents"),
        "build_compiled_index": ("/tools/search/index_builder.py", "search_publish"),
        "_write_artifacts": ("/build_files/extensions/repeatable_builder.py", "reading_hint_inventory"),
    }

    def path_string(path):
        return os.fsdecode(path) if isinstance(path, (str, bytes, os.PathLike)) else ""

    def resource(path):
        value = "/" + path_string(path).lstrip("/")
        if any(part in value for part in assets):
            return True
        _, sep, locale = value.partition("/locale/")
        return bool(sep and "/images/" in locale)

    def attribute(metric):
        if not phase_audit:
            return
        frame = sys._getframe(2)
        while frame is not None:
            module = frame.f_globals.get("__name__", "")
            path = frame.f_code.co_filename
            if module.startswith(("sphinx.", "watchfiles.")) or "/tools/" in path:
                callers[f"{metric} {module}.{frame.f_code.co_qualname}"] += 1
                return
            frame = frame.f_back
        callers[f"{metric} other"] += 1

    def document_file(path):
        value = path_string(path)
        if value.endswith(('.rst', '.rst.frag')) and '/manual/' in value:
            return 'source'
        if '/.doctrees/' in value:
            return 'doctree'
        if '/.i18n_shards/' in value:
            return 'shard'
        if value.endswith('.html') and '/author-preview/' in value:
            return 'html'
        return None

    def wrap(function, counter):
        def observed(path, *args, **kwargs):
            if resource(path):
                metrics[counter] += 1
                attribute(counter)
            return function(path, *args, **kwargs)
        return observed

    def path_check(function, operation):
        def observed(path, *args, **kwargs):
            if kind := document_file(path):
                metric = f"{kind}_{operation}"
                metrics[metric] += 1
                attribute(metric)
            return function(path, *args, **kwargs)
        return observed

    os.stat = path_check(wrap(original_stat, "resource_stat"), "stat")
    os.lstat = path_check(wrap(original_lstat, "resource_lstat"), "lstat")
    os.readlink = wrap(original_readlink, "resource_readlink")
    os.access = path_check(original_access, "access")
    Path.exists = path_check(Path.exists, "existence_checks")
    Path.is_file = path_check(Path.is_file, "existence_checks")

    def watch(event, args):
        if event in {"os.scandir", "os.listdir"} and resource(args[0]):
            metrics["resource_directory_scans"] += 1
            asset_scans[path_string(args[0])] += 1
            attribute("resource_directory_scans")
        elif event in {"os.scandir", "os.listdir"} and "/.i18n_shards/locale/" in path_string(args[0]):
            metrics["shard_directory_scans"] += 1
            attribute("shard_directory_scans")
        elif event in {"os.scandir", "os.listdir"} and (
            "/manual/" in path_string(args[0]) or path_string(args[0]).endswith("/manual")
        ):
            metrics["source_directory_scans"] += 1
            attribute("source_directory_scans")
        elif event == "open":
            path, mode, flags = args
            if flags & (os.O_WRONLY | os.O_RDWR) and (kind := document_file(path)):
                metrics[f"{kind}_write_opens"] += 1
            if flags & os.O_ACCMODE == os.O_WRONLY:
                return
            value = path_string(path)
            if resource(value):
                metrics["resource_read_opens"] += 1
                asset_reads[value] += 1
            elif value.endswith((".rst", ".rst.frag")):
                metrics["rst_read_opens"] += 1
                attribute("rst_read_opens")
            elif value.endswith("/blender_manual.po"):
                metrics["catalog_read_opens"] += 1
            elif (kind := document_file(path)) in {'doctree', 'shard', 'html'}:
                metrics[f"{kind}_read_opens"] += 1
                attribute(f"{kind}_read_opens")

    def profile(frame, event, arg):
        global batch
        if event != "call" and not (event == "return" and (batch_audit or phase_audit)):
            return
        code = frame.f_code
        function = code.co_name
        filename = code.co_filename
        if phase_audit and event == "call":
            phase = None
            if code.co_qualname == "Coordinator.process" and filename.endswith("/tools/shared_stage6_watch_preview.py"):
                phase = "watcher_dispatch"
            elif function in {"prepare_actual", "refresh_shared_images", "refresh_shared_static"} and filename.endswith(
                ("/tools/shared_actual_static_preview.py", "/tools/shared_resource_only_preview.py")
            ):
                phase = "resource_preparation"
            elif function == "run" and filename.endswith("/tools/launcher.py"):
                argv = frame.f_locals["argv"]
                if os.path.basename(argv[0]) in {"sphinx-build", "sphinx-build.exe"}:
                    phase = "sphinx"
                elif any(str(arg).endswith("/smart_mo_compile.py") for arg in argv[1:3]):
                    phase = "compiler"
                elif any(str(arg).endswith("/search/index_builder.py") for arg in argv[1:3]):
                    phase = "search_index"
            if phase is None and function in detailed_phases:
                suffix, label = detailed_phases[function]
                if filename.endswith(suffix):
                    phase = label
            if phase:
                children = usage.getrusage(usage.RUSAGE_CHILDREN)
                own = usage.getrusage(usage.RUSAGE_SELF)
                phases[id(frame)] = (phase, time.monotonic(),
                                     own.ru_utime + own.ru_stime + children.ru_utime + children.ru_stime)
        elif phase_audit and event == "return" and id(frame) in phases:
            phase, begin, cpu = phases.pop(id(frame))
            children = usage.getrusage(usage.RUSAGE_CHILDREN)
            own = usage.getrusage(usage.RUSAGE_SELF)
            emit(begin, {}, {}, {}, "phase", phase=phase,
                 cpu_seconds=own.ru_utime + own.ru_stime + children.ru_utime + children.ru_stime - cpu,
                 watcher_peak_rss=own.ru_maxrss, children_peak_rss=children.ru_maxrss,
                 rss_unit="bytes" if sys.platform == "darwin" else "KiB")
        if (batch_audit and code.co_qualname == "Coordinator.process"
                and filename.endswith("/tools/shared_stage6_watch_preview.py")):
            if event == "call":
                batch = (time.monotonic(), metrics.copy(), asset_reads.copy(), asset_scans.copy(), callers.copy())
            elif event == "return" and batch is not None:
                begin, counts, reads, scans, prior_callers = batch
                batch = None
                delta = metrics - counts
                if delta:
                    emit(begin, delta, asset_reads - reads, asset_scans - scans, "watcher_batch",
                         callers=dict(callers - prior_callers))
            return
        if event != "call":
            return
        if function == "load_po" and filename.endswith("/sphinx_intl/catalog.py"):
            metrics["catalog_parses"] += 1
        elif function == "read_doc" and filename.endswith("/sphinx/builders/__init__.py"):
            metrics["sphinx_rst_parses"] += 1
        elif function == "get_doctree" and filename.endswith("/sphinx/environment/__init__.py"):
            metrics["doctree_deserializations"] += 1
        elif function == "_load_existing_env" and filename.endswith("/sphinx/application.py"):
            metrics["environment_loads"] += 1
        elif function == "apply_transforms" and filename.endswith("/sphinx/transforms/__init__.py"):
            metrics["document_transform_passes"] += 1
        elif function == "write_doc" and filename.endswith("/sphinx/builders/html/__init__.py"):
            metrics["html_document_renders"] += 1
        elif function == "_scan_rst" and filename.endswith("/search/section_map.py"):
            metrics["search_rst_scans"] += 1
        elif function in {"image_size", "get_image_size"} and filename.endswith(
            ("/tools/shared_stage6_watch_preview.py", "/sphinx/util/images.py")
        ):
            metrics["geometry_reads"] += 1
        elif function == "open" and filename.endswith("/PIL/Image.py"):
            if resource(frame.f_locals.get("fp")):
                metrics["image_decoder_opens"] += 1
        elif function == "_validate_resource" and filename.endswith("/tools/shared_stage5d_guard_preview.py"):
            metrics["prepared_resource_validations"] += 1
        elif function == "prepare_actual" and filename.endswith("/tools/shared_actual_static_preview.py"):
            metrics["resource_preparations"] += 1
        elif function in {"sha", "digest", "_sha256_file", "file_digest", "_file_checksum_inner"}:
            path = next((frame.f_locals.get(k) for k in ("path", "p", "fileobj", "file")
                         if frame.f_locals.get(k) is not None), None)
            if resource(path):
                try:
                    metrics["resource_hash_input_bytes"] += original_stat(path).st_size
                except OSError:
                    pass

    def emit(begin, counts, reads, scans, scope, **details):
        data = json.dumps({"pid": os.getpid(), "command": sys.argv[0], "started": begin,
                           "ended": time.monotonic(), "scope": scope, "counts": dict(counts),
                           "asset_reads": dict(reads), "asset_scans": dict(scans), **details}) + "\n"
        fd = os.open(log, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o600)
        try:
            os.write(fd, data.encode())
        finally:
            os.close(fd)

    def flush():
        sys.setprofile(None)
        if metrics:
            emit(started, metrics, asset_reads, asset_scans, "process", callers=dict(callers))
        metrics.clear()
        asset_reads.clear()
        asset_scans.clear()
        callers.clear()

    def after_fork():
        global started, batch
        batch = None
        metrics.clear()
        asset_reads.clear()
        asset_scans.clear()
        callers.clear()
        started = time.monotonic()
        phases.clear()

    def exit_worker(status):
        flush()
        original_exit(status)

    sys.addaudithook(watch)
    sys.setprofile(profile)
    os.register_at_fork(after_in_child=after_fork)
    atexit.register(flush)
    os._exit = exit_worker
