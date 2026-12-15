"""Run measured live acceptance scenarios in a disposable Manual checkout.

Use the same Python and Sphinx environment as the build. The positional
arguments are the isolated checkout and the scenario set (idle, po, reads,
resources, recovery or full).
The checkout must have the prepared English and Vietnamese build trees and
the .manual-acceptance-fixture marker. Capture standard output as JSON Lines.
"""
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import urlopen
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time

repo = Path(sys.argv[1]).resolve()
suite = sys.argv[2]
if suite not in {"idle", "po", "reads", "resources", "recovery", "full"} or not (repo / ".manual-acceptance-fixture").is_file():
    raise SystemExit("Use a marked disposable checkout and one of: idle, po, reads, resources, recovery, full")
root = repo / "build-resource-preview-independent"
assert (root / ".resource-only-v1").is_file()
logfile = repo.parent / f"matrix-{suite}.log"
po = repo / "locale/vi/LC_MESSAGES/blender_manual.po"
env = {**os.environ, "BF_SHARED_STAGE6": "1"}
launcher = [sys.executable, "tools/launcher.py"]
originals = {}
failures = []

def snapshot():
    records = {}
    for path in root.rglob("*"):
        if path.is_symlink() or (path.is_file() and (
            path.suffix in {".html", ".doctree", ".mo"} or
            path.name in {"environment.pickle", "searchindex.pkl.gz"}
            or path.is_relative_to(root / "shared")
        )):
            stat = path.lstat()
            records[path.relative_to(root).as_posix()] = (
                stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns,
                os.readlink(path) if path.is_symlink() else None,
            )
    return records

def read_log(offset):
    with logfile.open("rb") as stream:
        stream.seek(offset)
        return stream.read().decode(errors="replace")

def wait_until(check, timeout=180):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"Coordinator stopped with {proc.returncode}")
        try:
            result = check()
            if result:
                return result
        except OSError:
            pass
        time.sleep(.2)
    raise TimeoutError("Timed out waiting for the current acceptance case")

def report(name, expected, before, offset, elapsed):
    ended = time.monotonic()
    after = snapshot()
    log = read_log(offset)
    paths = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
    links = [p for p in paths if any(item and item[-1] is not None for item in (
        before.get(p), after.get(p)))]
    receipts = [json.loads(line.removeprefix("COMPILER_RECEIPT ")) for line in log.splitlines()
                if line.startswith("COMPILER_RECEIPT ")]
    prepared = [json.loads(line.removeprefix("STAGE6 resources ")) for line in log.splitlines()
                if line.startswith("STAGE6 resources ")]
    invalidated = None
    if receipts:
        receipt = Path(receipts[-1]["path"])
        if receipt.is_relative_to(root):
            invalidated = json.loads(receipt.read_bytes()).get("affected_documents")
    item = {
        "case": name, "expected": expected, "seconds": round(elapsed, 3),
        "started_monotonic": ended - elapsed, "ended_monotonic": ended,
        "sphinx": len(re.findall(r"^\+ .*sphinx-build ", log, re.M)),
        "compiler_invocations": len(receipts),
        "invalidated_last_receipt": invalidated,
        "invalidated_count": [r.get("affected_document_count") for r in receipts],
        "source_counts_from_sphinx": [
            list(map(int, match)) for match in re.findall(r"(\d+) added, (\d+) changed, (\d+) removed", log)
        ],
        "html": [p for p in paths if p.endswith(".html")],
        "document_html": [p for p in paths if p.endswith(".html") and
                          Path(p).stem not in {"404", "genindex", "search"}],
        "doctrees": [p for p in paths if p.endswith(".doctree")],
        "mo_files": [p for p in paths if p.endswith(".mo")],
        "shared_files": [p for p in paths if p.startswith("shared/") and p not in links],
        "link_changes": {p: [before.get(p), after.get(p)] for p in links},
        "search_indexes": [p for p in paths if p.endswith("/searchindex.pkl.gz")],
        "reported_resource_operations": [r["shared"] for r in prepared],
        "completed_batches": log.count("STAGE6 batch complete"),
    }
    print(json.dumps(item), flush=True)
    return item

def wait_for_quiet():
    size = logfile.stat().st_size
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        time.sleep(.7)
        current = logfile.stat().st_size
        if current == size:
            return
        size = current
    raise TimeoutError("Watcher output did not settle between acceptance cases")


def measure(name, expected, edit=None, *, resource=False, verify=None):
    wait_for_quiet()
    before = snapshot()
    offset = logfile.stat().st_size
    begin = time.monotonic()
    if edit is None:
        time.sleep(4)
    else:
        edit()
        def completed():
            log = read_log(offset)
            if resource:
                event = log.rfind("STAGE6 resources ")
                if event < 0:
                    return False
                log = log[event:]
            return "STAGE6 batch complete" in log and (verify is None or verify())
        wait_until(completed)
    return report(name, expected, before, offset, time.monotonic() - begin)

def write(path, data, same_timestamp=False):
    if path not in originals:
        originals[path] = path.read_bytes() if path.exists() else None
    stat = path.stat() if same_timestamp else None
    path.write_bytes(data)
    if stat:
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))

def edit_po(name, replacements, expected, same_timestamp=False):
    original = po.read_bytes()
    edited = original
    for left, right in replacements:
        marker = left.encode()
        assert edited.count(marker) == 1, left
        edited = edited.replace(marker, right.encode(), 1)
    result = measure(name, expected, lambda: write(po, edited, same_timestamp))
    measure(f"restore {name}", expected, lambda: write(po, original))
    return result


def require(condition, message):
    if not condition:
        failures.append(message)


def check_translation(result, documents):
    require(set(result["mo_files"]) == {
        f".i18n_shards/locale/vi/LC_MESSAGES/{name}.mo" for name in documents
    }, result["case"] + " updated unexpected MO shards")
    require(set(result["doctrees"]) == {
        f".doctrees/vi/{name}.doctree" for name in documents
    }, result["case"] + " read unexpected documents")
    require(not result["shared_files"] and not result["link_changes"],
            result["case"] + " changed shared resources")
    require(not any(p.startswith("en/") for p in result["html"]),
            result["case"] + " rendered English HTML")

with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
with logfile.open("w") as stream:
    before = snapshot()
    start = time.monotonic()
    proc = subprocess.Popen([*launcher, "liveall", "--langs", "en,vi", "--local",
                             "--jobs", "4", "--no-open", "--port", str(port)],
                            cwd=repo, env=env, stdout=stream, stderr=subprocess.STDOUT)
    try:
        def ready():
            with urlopen(f"http://127.0.0.1:{port}/vi/addons/node_wrangler.html", timeout=2) as response:
                return response.status == 200
        wait_until(ready)
        report("warm startup", [], before, 0, time.monotonic() - start)
        for cycle in range(3):
            result = measure(f"unchanged watcher cycle {cycle+1}", [])
            assert not any(result[k] for k in ("sphinx", "compiler_invocations", "html", "doctrees", "mo_files",
                                                "shared_files", "link_changes", "search_indexes"))
        node = "addons/node_wrangler"
        add = ("Cộng [Add] :kbd:`Ctrl-=`", "Cộng thử nghiệm [Add] :kbd:`Ctrl-=`")
        contact = ('msgstr "Liên Hệ với Chúng Tôi [Contact us]"',
                   'msgstr "Liên Hệ Kiểm Thử với Chúng Tôi [Contact us]"')
        if suite == "reads":
            check_translation(edit_po("single independent PO edit", [contact], ["copyright"]), ["copyright"])
            check_translation(edit_po("PO edit on a page with images", [add], [node]), [node])
            payload = po.read_bytes()
            changed = measure("PO formatting only", [], lambda: write(po, payload+b"\n"))
            require(not any(changed[key] for key in (
                "sphinx", "mo_files", "html", "doctrees", "shared_files", "link_changes",
                "search_indexes", "reported_resource_operations",
            )), "PO formatting triggered rendering, resource, shard or index work")
            measure("restore formatting", [], lambda: write(po, payload))
        if suite in {"po", "full"}:
            msg = ('msgstr "Các Chế Độ [Modes]"', 'msgstr "Các Chế Độ Kiểm Thử [Modes]"')
            mask = ('msgstr "Đầu Vào Màn Chắn Lọc [Mask Input]"', 'msgstr "Đầu Vào Kiểm Thử [Mask Input]"')
            independent = edit_po("single independent PO document, preserved timestamp",
                                  [contact], ["copyright"], same_timestamp=True)
            check_translation(independent, ["copyright"])
            require(independent["document_html"] == ["vi/copyright.html"],
                    "The independent copyright edit rendered other documents")
            ordinary = edit_po("single PO with navigation dependencies", [add], [node], same_timestamp=True)
            check_translation(ordinary, [node])
            second = ('msgstr "Nhân [Multiply] :kbd:`Ctrl-8`',
                      'msgstr "Nhân kiểm thử [Multiply] :kbd:`Ctrl-8`')
            check_translation(edit_po("two PO entries in one document", [add, second], [node]), [node])
            several = [
                "addons/node_wrangler", "editors/dope_sheet/modes/index",
                "editors/geometry_node", "modeling/introduction", "sculpt_paint/index",
            ]
            check_translation(edit_po("one PO entry in several documents", [msg], several), several)
            owner_data = json.loads((root / ".doctrees/en/.included-source-owners.json").read_bytes())
            fragment_name = "video_editing/edit/montage/modifiers/_common/masking.rst.frag"
            owners = owner_data[fragment_name]
            require(len(owners) == 16, "The masking fragment must resolve to 16 owners")
            check_translation(edit_po("fragment PO", [mask], owners), owners)
            payload = po.read_bytes()
            formatting = measure("PO layout only", [], lambda: write(po, payload+b"\n"))
            require(not any(formatting[key] for key in ("sphinx", "mo_files", "html", "doctrees",
                                                        "shared_files", "link_changes", "search_indexes")),
                    "PO formatting triggered output work")
            measure("restore PO layout", [], lambda: write(po, payload))
        if suite == "full":
            options = [root / lang / "_static/documentation_options.js" for lang in ("en", "vi")]
            indexes = [root / lang / "searchindex.pkl.gz" for lang in ("en", "vi")]
            translated_js = root / "vi/_static/translations.js"
            require(all(p.is_file() and not p.is_symlink() for p in (*options, *indexes, translated_js))
                    and options[0].read_bytes() != options[1].read_bytes()
                    and not indexes[0].samefile(indexes[1])
                    and not (root / "shared/_static/translations.js").exists(),
                    "Language-generated resources must remain local")
            base = f"http://127.0.0.1:{port}"
            image_name = "addons_node_node-wrangler_menu.png"
            font_path = "fonts/bl-icons.css"
            for lang in ("en", "vi"):
                url = f"{base}/{lang}/addons/node_wrangler.html"
                with urlopen(url) as response:
                    html = response.read().decode()
                for asset_name in (image_name, font_path):
                    path = next(link for link in re.findall(r'(?:src|href)="([^"]+)"', html)
                                if asset_name in link)
                    asset_url = urljoin(url, path)
                    assert ("/shared/" in asset_url) == (lang == "en")
                    with urlopen(asset_url) as response:
                        assert response.status == 200
                        content = response.read()
                    if asset_name == font_path:
                        for link in re.findall(r'url\(["\']?([^"\')]+)', content.decode()):
                            if link.startswith("data:"):
                                continue
                            with urlopen(urljoin(asset_url, link)) as response:
                                assert response.status == 200
            print(json.dumps({"case": "English and Vietnamese resource URLs", "result": "PASS"}), flush=True)
            source = repo / "manual/addons/node_wrangler.rst"
            fragment = repo / "manual/video_editing/edit/montage/modifiers/_common/masking.rst.frag"
            for name, path, expected in (("ordinary RST", source, ["addons/node_wrangler"]),
                                         ("included source", fragment, owners)):
                payload = path.read_bytes()
                result = measure(name, expected,
                                 lambda: write(path, payload + b"\n\nAcceptance test paragraph.\n", True))
                require(set(result["doctrees"]) == {f".doctrees/{lang}/{name}.doctree"
                                                    for name in expected for lang in ("en", "vi")},
                        name + " read unexpected documents")
                measure(f"restore {name}", expected, lambda: write(path, payload))
        if suite in {"resources", "full"}:
            image = repo / "manual/images/addons_node_node-wrangler_menu.png"
            override = repo / "locale/vi/_images" / image.name
            link = root / "vi/_images" / image.name
            canonical = root / "shared/_images" / image.name
            assert not override.exists()
            override.parent.mkdir(exist_ok=True)
            payload = image.read_bytes()
            added = measure("add Vietnamese image override", [], lambda: write(override, payload+b"a"),
                            resource=True, verify=lambda: link.resolve() == override)
            edited = measure("edit Vietnamese image override", [], lambda: write(override, payload+b"b", True),
                             resource=True, verify=lambda: link.read_bytes() == payload+b"b")
            removed = measure("remove Vietnamese image override", [], override.unlink,
                              resource=True, verify=lambda: link.resolve() == canonical)
            shared_image = measure("shared image same dimensions", [], lambda: write(image, payload+b"a", True),
                                   resource=True, verify=lambda: canonical.read_bytes() == payload+b"a")
            measure("restore shared image", [], lambda: write(image, payload, True), resource=True,
                    verify=lambda: canonical.read_bytes() == payload)
            css = repo / "build_files/theme/css/theme_overrides.css"
            payload = css.read_bytes()
            shared_css = measure("shared CSS", [], lambda: write(css, payload + b"\n/* Acceptance fixture */\n", True),
                                 resource=True)
            measure("restore shared CSS", [], lambda: write(css, payload), resource=True)
            for result, links, shared in (
                (added, [f"vi/_images/{image.name}"], []),
                (edited, [], []), (removed, [f"vi/_images/{image.name}"], []),
                (shared_image, [], [f"shared/_images/{image.name}"]),
                (shared_css, [], ["shared/_static/css/theme_overrides.css"]),
            ):
                require(sorted(result["link_changes"]) == links and result["shared_files"] == shared,
                        result["case"] + " changed unexpected assets or links")
                require(not result["sphinx"] and not result["html"] and not result["doctrees"],
                        result["case"] + " triggered document work")
        if suite in {"recovery", "full"}:
            wait_for_quiet()
            original = po.read_bytes()
            before = snapshot()
            offset = logfile.stat().st_size
            start = time.monotonic()
            write(po, original.replace(add[0].encode(), add[1].encode(), 1))
            def compiler_pending():
                return "addons/node_wrangler" in json.loads(
                    (root / ".translation_cache/vi.compile-receipt.json").read_text()
                )["invalidation_state"]["pending"]
            def find_renderer():
                processes = subprocess.check_output(["ps", "-axo", "pid=,ppid=,command="], text=True).splitlines()
                for row in processes:
                    pid, parent, argv = row.strip().split(None, 2)
                    if (int(parent) != proc.pid or str(root / "vi") not in argv
                            or not re.search(r"(?:^|[ /])sphinx-build(?: |$)", argv)):
                        continue
                    pid = int(pid)
                    try:
                        if os.getpgid(pid) == pid:
                            return pid
                    except ProcessLookupError:
                        continue
                return None
            group = wait_until(lambda: compiler_pending() and find_renderer())
            assert group != os.getpgid(proc.pid), "The render must have an isolated process group"
            os.killpg(group, signal.SIGSTOP)
            try:
                subprocess.run([*launcher, "stop"], cwd=repo, env=env,
                               stdout=stream, stderr=stream, check=True)
                time.sleep(0.6)
                os.killpg(group, signal.SIGTERM)
            finally:
                try:
                    os.killpg(group, signal.SIGCONT)
                except (ProcessLookupError, PermissionError):
                    pass
            proc.wait(timeout=60)
            assert "failed batch" in read_log(offset)
            assert compiler_pending()
            report("interrupted rendering", [node], before, offset, time.monotonic() - start)
            before = snapshot()
            offset = logfile.stat().st_size
            start = time.monotonic()
            proc = subprocess.Popen([*launcher, "liveall", "--langs", "en,vi", "--local",
                                     "--jobs", "4", "--no-open", "--port", str(port)],
                                    cwd=repo, env=env, stdout=stream, stderr=subprocess.STDOUT)
            wait_until(ready)
            assert not compiler_pending()
            recovered = report("recover rendering pending from interruption", [node],
                               before, offset, time.monotonic() - start)
            require(recovered["doctrees"] == [f".doctrees/vi/{node}.doctree"] and not recovered["mo_files"],
                    "The restart reread unaffected documents or unnecessarily recompiled the shard")
            measure("restore interruption translation", [node], lambda: write(po, original))
    finally:
        subprocess.run([*launcher, "stop"], cwd=repo, env=env, stdout=stream, stderr=stream, check=False)
        proc.wait(timeout=900)
        for path, original in originals.items():
            if original is None:
                path.unlink(missing_ok=True)
            elif path.read_bytes() != original:
                path.write_bytes(original)

for failure in failures:
    print(json.dumps({"failure": failure}), flush=True)
print(json.dumps({"result": "PASS" if not failures else "FAIL", "suite": suite}), flush=True)
raise SystemExit(bool(failures))
