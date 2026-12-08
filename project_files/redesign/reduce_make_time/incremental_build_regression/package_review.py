"""Create a self-contained reviewer ZIP from committed snapshots and evidence."""
import argparse
import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--baseline", default="384545e59")
    parser.add_argument("--previous", default="64234f63c")
    parser.add_argument("--candidate", default="HEAD")
    parser.add_argument("--evidence", type=Path, required=True,
                        help="Curated benchmarks/, tests/, environment/ (no private data)")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    repo, output = args.repo.resolve(), args.output.resolve()
    if output.exists() or output.suffix != ".zip":
        parser.error("output must be a new .zip file")

    def git(*options, cwd=repo):
        return subprocess.check_output(["git", *options], cwd=cwd)

    baseline, previous, candidate = [git("rev-parse", "--verify", f"{r}^{{commit}}").decode().strip()
                                      for r in (args.baseline, args.previous, args.candidate)]
    for older, newer in ((baseline, previous), (previous, candidate)):
        git("merge-base", "--is-ancestor", older, newer)
    diffopts = ("--binary", "--full-index")
    docs = "project_files/redesign/reduce_make_time/incremental_build_regression"

    with tempfile.TemporaryDirectory(prefix="manual-review-") as temporary:
        parent = Path(temporary)
        bundle = parent / "incremental-build-regression-review"
        records = bundle / "git"
        records.mkdir(parents=True)
        patch = records / "cumulative_changes.patch"
        patch.write_bytes(git("diff", *diffopts, baseline, candidate))
        (records / "previous_reviewed_changes.patch").write_bytes(git("diff", *diffopts, baseline, previous))
        (records / "incremental_changes.patch").write_bytes(git("diff", *diffopts, previous, candidate))
        git("format-patch", *diffopts, "-o", str(records / "commit_patches"), f"{baseline}..{candidate}")
        (records / "git_history.txt").write_bytes(git("log", "--reverse", "--format=fuller", f"{baseline}..{candidate}"))
        for filename, option in (
            ("diff_stat.txt", "--stat"), ("changed_files.txt", "--name-status"),
            ("line_changes.txt", "--numstat"), ("diff_check.txt", "--check"),
        ):
            (records / filename).write_bytes(git("diff", option, baseline, candidate))

        worktree = parent / "verify-baseline"
        git("worktree", "add", "--detach", str(worktree), baseline)
        try:
            git("apply", "--check", "--index", str(patch), cwd=worktree)
            git("apply", "--index", str(patch), cwd=worktree)
            applied = git("write-tree", cwd=worktree)
            expected = git("rev-parse", f"{candidate}^{{tree}}")
            if applied != expected:
                raise RuntimeError("applied patch does not produce the candidate tree")
            (records / "patch_verification.txt").write_text(
                f"Both ancestry checks and git apply --check --index passed.\n"
                f"Applied index tree equals candidate: {expected.decode()}", encoding="utf-8")
        finally:
            # This is the disposable verification worktree, not a user's checkout.
            git("worktree", "remove", "--force", str(worktree))

        changed = git("diff", "--no-renames", "--name-only", "-z", baseline, candidate).decode().split("\0")
        context = ("tools/incremental/outdated.py", "tools/common/build_commands.py", "Makefile",
                   "manual/conf.py", "requirements.txt", "pyproject.toml",
                   "build_files/extensions/shared_assets/static.py", "build_files/extensions/shared_assets/images.py")
        for name, revision in (("source_before", baseline), ("source_after", candidate)):
            available = set(git("ls-tree", "-r", "--name-only", "-z", revision).decode().split("\0"))
            for path in (set(changed) | set(context)) & (available - {""}):
                dest = bundle / name / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(git("show", f"{revision}:{path}"))

        for file in git("ls-tree", "--name-only", f"{candidate}:{docs}").decode().splitlines():
            if file.endswith(".md"):
                dest = bundle / "reports" / file
                dest.parent.mkdir(exist_ok=True)
                dest.write_bytes(git("show", f"{candidate}:{docs}/{file}"))
        for name in ("benchmarks", "tests", "environment"):
            shutil.copytree(args.evidence / name, bundle / name)
        (bundle / "README.md").write_text(
            "# Incremental Manual review\n\nStart with MANIFEST.md and reports/README.md. "
            "See tests/commands.txt for regression reproduction.\n", encoding="utf-8")
        (bundle / "MANIFEST.md").write_text(
            f"# Review manifest\n\n- Baseline: `{baseline}`\n- Previously reviewed: `{previous}`\n"
            f"- Candidate: `{candidate}`\n\n"
            "The Git patches and complete changed files represent committed code only. "
            "Benchmark harnesses and logs are separately labeled evidence. "
            "Git commit metadata retains authorship. No PO catalogs or build caches included.\n\n"
            "In a clean checkout of the baseline, apply git/cumulative_changes.patch with "
            "`git apply --index` and follow tests/commands.txt. The evidence status and "
            "reproduction limits are in reports/BENCHMARKS.md. Replay scripts require "
            "a separately provisioned scratch Manual and GUI source; adjust local paths before use.\n\n"
            "SHA256SUMS covers all files except itself. See git/patch_verification.txt for the tree check.\n",
            encoding="utf-8")
        checksums = [f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.relative_to(bundle)}"
                     for f in sorted(bundle.rglob("*")) if f.is_file()]
        (bundle / "SHA256SUMS").write_text("\n".join(checksums) + "\n", encoding="utf-8")
        shutil.make_archive(str(output.with_suffix("")), "zip", parent, bundle.name)
    print(output)


if __name__ == "__main__":
    main()
