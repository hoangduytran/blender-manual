"""Restrict the opt-in HTTP shared route to manager-owned resource files."""
from pathlib import Path, PurePosixPath
from urllib.parse import unquote
from shared_resource_only_preview import ROOT,MARKER
from shared_unified_preview import load_manifest


def shared_path(build_dir, url):
    root=Path(build_dir).absolute()
    if root.name!=ROOT or root.is_symlink() or not (root/MARKER).is_file() or (root/MARKER).is_symlink(): return None
    decoded=unquote(url)
    if '\\' in decoded or '\x00' in decoded or not decoded.startswith('/shared/'):return None
    parts=decoded.split('/')[2:]
    if len(parts)<2 or parts[0] not in {'_images','_static'} or any(not x or x in {'.','..'} or x.startswith('.') for x in parts): return None
    kind,*tail=parts; name='/'.join(tail)
    # Only expose paths within the marked shared asset directory, not metadata
    # or arbitrary files reachable via symlinks. Avoid a manifest read per HTTP
    # request: Stage 5C validates ownership of every canonical shared file.
    path=root/'shared'/kind/name
    if path.is_file() and path.resolve()==path and not path.is_symlink(): return path
    return None


def resource_token(build_dir):
    p=Path(build_dir)/'.stage6-resource-reload'
    try: return p.stat().st_mtime if not p.is_symlink() else 0
    except OSError: return 0
