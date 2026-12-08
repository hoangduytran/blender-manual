from types import SimpleNamespace

from incremental import html_pending


def settings(tmp_path):
    return SimpleNamespace(
        doctreedir=tmp_path,
        builder=SimpleNamespace(format="html", get_outfilename=lambda doc: tmp_path / f"{doc}.html"),
    )


def test_interrupted_read_is_recovered_without_reread(tmp_path):
    env = SimpleNamespace(found_docs={"a", "b"})
    html_pending.record_reads(settings(tmp_path), env, ["a"])
    restarted = settings(tmp_path)
    html_pending.record_reads(restarted, env, [])
    assert html_pending.pages_to_recover(restarted, env) == ["a"]
    (tmp_path / "a.html").write_text("Recovered")
    html_pending.finish_writes(restarted, None)
    assert not (tmp_path / html_pending.PENDING_NAME).exists()


def test_successful_targeted_build_only_clears_pages_it_wrote(tmp_path):
    env = SimpleNamespace(found_docs={"a", "b"})
    app = settings(tmp_path)
    html_pending.record_reads(app, env, ["a", "b"])
    (tmp_path / "a.html").write_text("Updated")
    html_pending.finish_writes(app, None)
    restarted = settings(tmp_path)
    html_pending.record_reads(restarted, env, [])
    assert html_pending.pages_to_recover(restarted, env) == ["b"]


def test_failed_build_does_not_acknowledge_partial_output(tmp_path):
    env = SimpleNamespace(found_docs={"a"})
    app = settings(tmp_path)
    html_pending.record_reads(app, env, ["a"])
    (tmp_path / "a.html").write_text("Incomplete")
    html_pending.finish_writes(app, OSError("interrupted"))
    restarted = settings(tmp_path)
    html_pending.record_reads(restarted, env, [])
    assert html_pending.pages_to_recover(restarted, env) == ["a"]
