import sys
from pathlib import Path
w = Path(sys.argv[1])
def sub(rel, old, new):
    p = w / rel; t = p.read_text()
    assert t.count(old) == 1, (rel, old[:60]); p.write_text(t.replace(old, new))
sub('tools/common/build_config.py', '''    def write_snapshots(self) -> tuple[Path, Path]:
        """Write the per-invocation snapshot (for children), the 'latest'
        snapshot (for diffing) and the client documents. Returns both paths."""
        self.publish_client_documents()
        return self.to_json(self.invocation_snapshot_path), self.to_json(self.snapshot_path)
''', '''    def write_snapshots(self, *, create_root: bool = True) -> tuple[Path, Path] | None:
        """Write the per-invocation snapshot (for children), the 'latest'
        snapshot (for diffing) and the client documents. Returns both paths.

        With *create_root* false the build root is never created: when it does
        not exist (a managed root before its first build, or one removed while
        the snapshots are written) nothing is written there and ``None`` is
        returned. A managed root is created only by ``prepared_tree``, with its
        marker; one created here would be refused by every later managed command (C5k).
        """
        self.publish_client_documents()
        try:
            return (self.to_json(self.invocation_snapshot_path, create_parents=create_root),
                    self.to_json(self.snapshot_path, create_parents=create_root))
        except FileNotFoundError:
            if create_root or self.build_root.is_dir():
                raise
            return None
''')
sub('tools/common/build_config.py', '''    def to_json(self, path: str | os.PathLike[str] | None = None) -> Path:
        target = Path(path) if path is not None else self.snapshot_path
        target.parent.mkdir(parents=True, exist_ok=True)
''', '''    def to_json(self, path: str | os.PathLike[str] | None = None, *, create_parents: bool = True) -> Path:
        """Write the snapshot to *path* (default :attr:`snapshot_path`) and return it.

        :raises FileNotFoundError: *create_parents* is false and the directory
            of *path* does not exist (``replace_file`` creates no directory).
        """
        target = Path(path) if path is not None else self.snapshot_path
        if create_parents:
            target.parent.mkdir(parents=True, exist_ok=True)
''')
sub('tools/launcher.py', '''def announce(config: MultiLanguageBuildConfig, *, write: bool, verbose: bool = True) -> None:
    """Write the snapshots and, when *verbose*, print the resolved
    configuration and what changed since the previous invocation."""
''', '''def announce(config: MultiLanguageBuildConfig, *, write: bool, verbose: bool = True,
             create_root: bool = True) -> None:
    """Write the snapshots and, when *verbose*, print the resolved
    configuration and what changed since the previous invocation.
    *create_root*: passed to :meth:`MultiLanguageBuildConfig.write_snapshots`."""
''')
sub('tools/launcher.py', '''    if write:
        config.write_snapshots()
''', '''    if write:
        config.write_snapshots(create_root=create_root)
''')
sub('tools/resources/managed_command.py', '''    # Snapshots go only into an existing root, which managed_root has proven marked: a
    # command that builds nothing (search-index before any build) creates no root, since
    # an unmarked one would be refused by every later managed command (C5k, as V1 above).
    # Every root is created by prepared_tree (session, marked_root); the commands that
    # create one have already done so under session().
    launcher.announce(config, write=args.command != LauncherCommand.SNAPSHOT and root.is_dir())
''', '''    # Snapshots go only into an existing root, which managed_root has proven marked: a
    # command that builds nothing (search-index before any build) creates no root, since
    # an unmarked one would be refused by every later managed command (C5k, as V1 above).
    # Every root is created by prepared_tree (session, marked_root); the commands that
    # create one have already done so under session(). The write itself creates no
    # directory, so a root removed meanwhile is not recreated either (review-c5k N1).
    launcher.announce(config, write=args.command != LauncherCommand.SNAPSHOT, create_root=False)
''')
sub('tests/resources/test_client_configuration_publication.py',
    'launcher_ns.announce.assert_called_once_with(toggled, write=False)',
    'launcher_ns.announce.assert_called_once_with(toggled, write=False, create_root=False)')
sub('tests/resources/test_client_configuration_publication.py',
    '''    from resources.prepared_tree import MARKER as ROOT_MARKER, session
''', '''    from resources.prepared_tree import session
''')
sub('tests/resources/test_client_configuration_publication.py',
    "        assert (root / ROOT_MARKER).is_file()\n", "        assert (root / MARKER).is_file()\n")
sub('tests/resources/test_client_configuration_publication.py',
    '''def _old_announce(config, *, write, verbose=True):
    """The announcement before C5k: ``search-index`` wrote its snapshots into any root, a fresh one included."""
    launcher.announce(config, write=True, verbose=verbose)
''', '''def _old_announce(config, *, write, verbose=True, create_root=True):
    """The announcement before C5k: ``search-index`` wrote its snapshots into any root, a fresh one included."""
    launcher.announce(config, write=True, verbose=verbose)
''')
