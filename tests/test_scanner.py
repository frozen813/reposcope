"""Scan temporary repositories. These tests do not use this project's history."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from reposcope.scanner import scan
from tests.helpers import commit, ensure_identity, init_repo, run_git


def _by_path(root: Path, **kwargs):
    result = scan(root, **kwargs)
    return result, {repo.path: repo for repo in result.repositories}


def test_clean_repo_with_upstream_in_sync(tmp_path: Path):
    origin = init_repo(tmp_path / "origin")
    commit(origin, "file.txt", "base\n", "base commit")
    clone = tmp_path / "clone"
    run_git(tmp_path, "clone", str(origin), str(clone))
    result = scan(clone)
    assert len(result.repositories) == 1
    repo = result.repositories[0]
    assert repo.path == "."
    assert repo.branch == "main"
    assert repo.detached is False
    assert repo.dirty is False
    assert repo.dirty_count == 0
    assert repo.has_remote is True
    assert repo.upstream == "origin/main"
    assert repo.ahead == 0
    assert repo.behind == 0
    assert repo.error is None
    assert repo.last_commit_subject == "base commit"
    assert repo.last_commit_at is not None and "T" in repo.last_commit_at
    assert repo.head == run_git(clone, "rev-parse", "HEAD").stdout.strip()


def test_dirty_worktree_counts_edits_untracked_files_and_renames(tmp_path: Path):
    repo = init_repo(tmp_path / "work")
    commit(repo, "tracked.txt", "one\n", "add tracked")
    commit(repo, "old.txt", "old\n", "add old")
    tracked = repo / "tracked.txt"
    tracked.write_text("changed\n")
    (repo / "notes.txt").write_text("note\n")
    extra = repo / "extra"
    extra.mkdir()
    (extra / "a.txt").write_text("a\n")
    (extra / "b.txt").write_text("b\n")
    run_git(repo, "mv", "old.txt", "new.txt")
    found = scan(repo).repositories[0]
    assert found.dirty is True
    # modified tracked file, rename, and three untracked files
    assert found.dirty_count == 5


def test_ahead_and_behind_after_fetch(tmp_path: Path):
    origin = init_repo(tmp_path / "origin")
    commit(origin, "file.txt", "base\n", "base")
    clone = tmp_path / "clone"
    run_git(tmp_path, "clone", str(origin), str(clone))
    ensure_identity(clone)
    commit(clone, "local.txt", "local\n", "local commit")
    commit(origin, "file.txt", "moved\n", "origin commit")
    run_git(clone, "fetch", "origin")
    repo = scan(clone).repositories[0]
    assert repo.upstream == "origin/main"
    assert repo.ahead == 1
    assert repo.behind == 1
    assert repo.last_commit_subject == "local commit"
    assert repo.dirty is False


def test_no_remote_and_remote_without_upstream(tmp_path: Path):
    solo = init_repo(tmp_path / "solo")
    commit(solo, "a.txt", "a\n", "solo commit")
    solo_status = scan(solo).repositories[0]
    assert solo_status.has_remote is False
    assert solo_status.upstream is None
    assert solo_status.ahead is None
    assert solo_status.behind is None
    assert solo_status.branch == "main"
    assert solo_status.last_commit_subject == "solo commit"

    tracked = init_repo(tmp_path / "tracked")
    commit(tracked, "a.txt", "a\n", "tracked commit")
    run_git(tracked, "remote", "add", "origin", "https://example.invalid/repo.git")
    status = scan(tracked).repositories[0]
    assert status.has_remote is True
    assert status.upstream is None
    assert status.ahead is None
    assert status.behind is None


def test_detached_head(tmp_path: Path):
    repo = init_repo(tmp_path / "detached")
    commit(repo, "a.txt", "a\n", "detach me")
    run_git(repo, "checkout", "--detach")
    status = scan(repo).repositories[0]
    assert status.detached is True
    assert status.branch is None
    assert status.head == run_git(repo, "rev-parse", "HEAD").stdout.strip()
    assert status.dirty is False
    assert status.last_commit_subject == "detach me"
    assert status.upstream is None


def test_repository_with_no_commits(tmp_path: Path):
    repo = init_repo(tmp_path / "empty", branch="develop")
    (repo / "notes.txt").write_text("draft\n")
    status = scan(repo).repositories[0]
    assert status.branch == "develop"
    assert status.head is None
    assert status.detached is False
    assert status.dirty is True
    assert status.dirty_count == 1
    assert status.last_commit_at is None
    assert status.last_commit_subject is None
    assert status.upstream is None


def test_broken_repo_does_not_use_parent_and_scan_continues(tmp_path: Path):
    good = init_repo(tmp_path / "good")
    commit(good, "a.txt", "a\n", "good commit")
    nested = good / "nested"
    nested.mkdir()
    (nested / ".git").mkdir()
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / ".git").write_text("not a gitdir\n")
    result, repos = _by_path(tmp_path)
    assert set(repos) == {"bad", "good", "good/nested"}
    assert repos["good"].error is None
    assert repos["good"].last_commit_subject == "good commit"
    assert repos["good"].branch == "main"
    assert repos["good/nested"].error
    assert repos["good/nested"].branch is None
    assert repos["good/nested"].last_commit_subject is None
    assert repos["bad"].error
    assert repos["bad"].branch is None
    assert repos["bad"].last_commit_subject is None
    assert result.warnings == ()


def test_nested_repos_respect_max_depth_and_exclude(tmp_path: Path):
    for relative in ("top", "top/mid", "top/mid/low", "side", "keep", "vendor", "vendor/pkg"):
        repo = init_repo(tmp_path / relative)
        commit(repo, "a.txt", relative + "\n", relative)
    modules = init_repo(tmp_path / "app" / "node_modules" / "mod")
    commit(modules, "a.txt", "mod\n", "mod")
    skipped = init_repo(tmp_path / "skip" / "me")
    commit(skipped, "a.txt", "skip\n", "skip")

    unlimited, repos = _by_path(tmp_path)
    assert {"top", "top/mid", "top/mid/low", "side"} <= set(repos)
    assert unlimited.warnings == ()

    _, depth_zero = _by_path(tmp_path, max_depth=0)
    assert depth_zero == {}

    _, depth_one = _by_path(tmp_path, max_depth=1)
    assert set(depth_one) == {"side", "top", "keep", "vendor"}

    _, depth_two = _by_path(tmp_path, max_depth=2)
    assert "top/mid" in depth_two
    assert "top/mid/low" not in depth_two
    assert "vendor/pkg" in depth_two

    _, excluded = _by_path(
        tmp_path,
        exclude=["node_modules", "skip/me", "vendor/*"],
    )
    assert "keep" in excluded
    assert "vendor" in excluded
    assert "vendor/pkg" not in excluded
    assert "app/node_modules/mod" not in excluded
    assert "skip/me" not in excluded


def test_absolute_exclude_and_directory_symlinks_are_not_followed(tmp_path: Path):
    visible = init_repo(tmp_path / "visible")
    commit(visible, "a.txt", "v\n", "visible")
    hidden = init_repo(tmp_path / "hidden")
    commit(hidden, "a.txt", "h\n", "hidden")
    outside = init_repo(tmp_path / "outside")
    commit(outside, "a.txt", "o\n", "outside")
    parent = tmp_path / "parent"
    parent.mkdir()
    (parent / "linked").symlink_to(outside, target_is_directory=True)
    linked = scan(parent)
    assert linked.repositories == ()

    _, repos = _by_path(tmp_path, exclude=[str(hidden), str(outside)])
    assert "visible" in repos
    assert "hidden" not in repos
    # outside is a real directory under tmp_path, so the absolute exclude removes it
    assert "outside" not in repos


def test_added_worktree_and_bare_repository(tmp_path: Path):
    repo = init_repo(tmp_path / "repo")
    commit(repo, "a.txt", "a\n", "worktree base")
    run_git(repo, "worktree", "add", "--detach", str(tmp_path / "wt"))
    bare = tmp_path / "mirror.git"
    run_git(tmp_path, "init", "--bare", "-b", "main", str(bare))
    run_git(repo, "remote", "add", "origin", str(bare))
    run_git(repo, "push", "origin", "main")

    _, repos = _by_path(tmp_path)
    assert repos["repo"].branch == "main"
    assert repos["repo"].has_remote is True
    assert repos["wt"].detached is True
    assert repos["wt"].head
    assert repos["wt"].bare is False
    assert repos["mirror.git"].bare is True
    assert repos["mirror.git"].branch == "main"
    assert repos["mirror.git"].dirty is False
    assert repos["mirror.git"].dirty_count == 0
    assert repos["mirror.git"].last_commit_subject == "worktree base"
    assert repos["mirror.git"].error is None


def test_permission_denied_does_not_stop_the_scan(tmp_path: Path):
    if os.geteuid() == 0:
        pytest.skip("directory mode 000 does not block root")
    visible = init_repo(tmp_path / "visible")
    commit(visible, "a.txt", "a\n", "visible")
    locked = tmp_path / "locked"
    locked.mkdir()
    os.chmod(locked, 0)
    try:
        result = scan(tmp_path)
    finally:
        os.chmod(locked, 0o755)
    assert [repo.path for repo in result.repositories] == ["visible"]
    assert any("locked" in warning for warning in result.warnings)


def test_git_timeout_is_reported_for_that_repo_only(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    slow = tmp_path / "slow"
    slow.mkdir()
    (slow / ".git").mkdir()
    healthy = init_repo(tmp_path / "healthy")
    commit(healthy, "a.txt", "a\n", "healthy")

    real_run = subprocess.run

    def explode(command, **kwargs):
        if "--git-dir" in command and str(slow / ".git") in command:
            raise subprocess.TimeoutExpired(cmd=command, timeout=30)
        return real_run(command, **kwargs)

    monkeypatch.setattr("reposcope.gitcmd.subprocess.run", explode)
    result, repos = _by_path(tmp_path)
    assert "timed out" in repos["slow"].error
    assert repos["healthy"].error is None
    assert repos["healthy"].last_commit_subject == "healthy"
    assert result.warnings == ()


def test_start_path_must_be_a_directory(tmp_path: Path):
    missing = tmp_path / "missing"
    with pytest.raises(Exception) as caught:
        scan(missing)
    assert "not a directory" in str(caught.value)
    file_path = tmp_path / "file.txt"
    file_path.write_text("x\n")
    with pytest.raises(Exception):
        scan(file_path)
