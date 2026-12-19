#!/bin/bash
# CP8 D1 fixes: negative controls. Each control copies the working tree's code into a scratch
# shadow tree, removes one fix there (perl substitution on a pristine copy of the file), runs the
# test that guards it and expects it to FAIL. The production checkout is never modified.
set -u
PY=/Volumes/1TB_BK/mini_sequoia/Dev/pyenv_3140/bin/python3
REPO=/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual
S=/private/tmp/claude-501/s/796286061145/scratchpad
SHADOW=$S/cp8/d1fix/neg/tree
mkdir -p "$SHADOW"
rsync -a --delete --exclude '__pycache__' --exclude 'po_copies' --exclude 'po_db' --exclude 'project_files' \
    "$REPO/tools" "$REPO/build_files" "$REPO/tests" "$REPO/pytest.ini" "$SHADOW/"
cp "$REPO/conf.py" "$SHADOW/" 2>/dev/null || true

FAILED_CONTROLS=0
control() {   # control NAME FILE PERL_EXPR TEST_NODE
    local name=$1 file=$2 expr=$3 node=$4
    cp "$REPO/$file" "$SHADOW/$file"
    perl -0pi -e "$expr" "$SHADOW/$file"
    if cmp -s "$REPO/$file" "$SHADOW/$file"; then
        echo "== $name: REVERSAL DID NOT APPLY (control invalid)"; FAILED_CONTROLS=$((FAILED_CONTROLS+1))
        return
    fi
    echo "== $name: fix removed in $file; running $node"
    (cd "$SHADOW" && "$PY" -B -m pytest -q -p no:cacheprovider -x "$node" 2>&1 | grep -E '^(E  |FAILED|[0-9]+ (passed|failed))' | head -8)
    if (cd "$SHADOW" && "$PY" -B -m pytest -q -p no:cacheprovider "$node" >/dev/null 2>&1); then
        echo "-- $name: test PASSED without the fix (control FAILED)"; FAILED_CONTROLS=$((FAILED_CONTROLS+1))
    else
        echo "-- $name: test fails without the fix (control OK)"
    fi
    cp "$REPO/$file" "$SHADOW/$file"
}

control "1 fixture.select documents" tools/reduced_manual/fixture.py \
  's/referenced, unresolved, pictures, included = _references/documents, unresolved, pictures, included = _references/; s/supporting \|= \{d for d in referenced if/supporting |= {d for d in documents if/' \
  tests/build_config/test_reduced_manual_fixture.py::test_selection_documents_are_the_requested_documents_not_a_supporting_pages_references

control "3 write_po_atomic mode" tools/common/po_catalog.py \
  's/os\.fchmod\(fd, stat\.S_IMODE\(os\.stat\(path\)\.st_mode\)\)/pass/' \
  tests/translations/test_po_io.py::test_write_po_atomic_keeps_the_mode_of_the_catalogue_it_replaces

control "4 sync dry-run" tools/reduced_manual/fixture.py \
  's/is_changed = \(not _has_same_bytes\(source, target \/ name\) if dry_run/is_changed = (True if dry_run/; s/is_changed = \(not _has_same_bytes\(source, target \/ relative\) if dry_run/is_changed = (False if dry_run/' \
  tests/build_config/test_reduced_manual_fixture.py::test_sync_dry_run_reports_exactly_what_a_sync_would_change

control "5a po_watcher msgctxt key" tools/search/po_watcher.py \
  's/return \{\(e\.msgctxt, e\.msgid\): /return {e.msgid: /' \
  tests/search/test_po_watcher.py::test_a_change_to_one_context_rebuilds_that_contexts_page

control "5b po_watcher HTML lock" tools/search/po_watcher.py \
  's/    if lock is not None:\n        with lock:\n            _rebuild_html\(project_root, build_dir, lang, po_path, cfg, changed_rst_paths\)\n        return\n//' \
  tests/search/test_po_watcher.py::test_html_rebuilds_of_one_language_never_overlap

control "6a shared_path linked parent" tools/livehtml/reload_response.py \
  's/path\.resolve\(\)==root\.resolve\(\)\/SHARED_DIRECTORY\/kind\/name/path.resolve()==path/' \
  tests/livehtml/test_watcher.py::Stage6Tests::test_shared_http_route_accepts_a_linked_parent_of_the_root

control "6b public 404" tools/livehtml/reload_response.py \
  's/        handler\.send_response\(HTTPStatus\.NOT_FOUND\)\n        handler\.end_headers\(\)\n        return/        handler._send_404()\n        return/' \
  tests/livehtml/test_watcher.py::Stage6Tests::test_vanished_asset_is_answered_404_through_the_public_handler_interface

control "7 serving_trace write lock" tools/livehtml/serving_trace.py \
  's/        with self\.write_lock:\n/        if True:\n/' \
  tests/livehtml/test_serving_trace.py::test_concurrent_flushes_never_interleave_and_close_stops_the_writer

control "8 warm_start link row order (guards the corrected comment)" tools/incremental_build/warm_start.py \
  's/(                stat = path\.lstat\(\)\n)(                yield str\(path\), \(stat\.st_dev, stat\.st_ino, stat\.st_mtime_ns,\n                                  stat\.st_ctime_ns, os\.readlink\(path\)\)\n)(            yield str\(path\), _stat\(path\)\n)/$1                yield str(path), _stat(path)\n$2                continue\n$3/' \
  tests/incremental/test_warm_start.py::WarmStartTests::test_a_source_file_link_records_its_targets_signature

control "11 po_parser location prefix" tools/search/po_parser.py \
  's/clean = _LOCATION_PREFIX\.sub\(EMPTY_STRING, filepath\)/clean = filepath.lstrip(".\/")/' \
  tests/search/test_po_watcher.py::test_po_locations_lose_only_whole_relative_segments

control "12a index_searcher fallback offsets" tools/search/index_searcher.py \
  's/        return re\.compile\(re\.escape\(pattern\), flags\)\.search\n/        needle = pattern.lower() if (flags & re.IGNORECASE) else pattern\n        def _fallback(text):\n            target = text.lower() if (flags & re.IGNORECASE) else text\n            index = target.find(needle)\n            return re.compile(re.escape(needle)).search(target) if index >= 0 else None\n        return _fallback\n/' \
  tests/search/test_find_unicode_parity.py::test_invalid_regex_fallback_highlights_the_matched_text_itself

control "12c shutdown_pool lock" tools/search/index_searcher.py \
  's/    with _pool_lock:\n        if _pool is not None:/    if True:\n        if _pool is not None:/' \
  tests/search/test_find_unicode_parity.py::test_concurrent_pool_shutdowns_terminate_the_pool_once

control "14 fsync_path annotation" tools/translations/private_git.py \
  's/def fsync_path\(path: Path, \*/def fsync_path(path: Path | int | typing.IO, */' \
  tests/translations/test_durability.py::test_fsync_path_is_annotated_for_the_paths_it_accepts

control "15a sync_fd single policy read" tools/common/durability.py \
  's/\{os\.getpid\(\)\} \{selected\} /{os.getpid()} {policy()} /' \
  tests/translations/test_durability.py::test_a_traced_sync_reads_the_policy_once_and_survives_a_failed_trace_write

control "15b trace write error" tools/common/durability.py \
  's/        with suppress\(OSError\):\n            os\.write\(handle, line\.encode\(\)\)/        os.write(handle, line.encode())/' \
  tests/translations/test_durability.py::test_a_traced_sync_reads_the_policy_once_and_survives_a_failed_trace_write

control "16 discover linked srcdir" tools/translations/fragment_owners.py \
  's/    srcdir = Path\(srcdir\)\.resolve\(\)\n//' \
  tests/translations/test_include_ownership_native.py::test_discover_through_a_linked_source_directory

echo "== controls that did not fail as expected: $FAILED_CONTROLS"
