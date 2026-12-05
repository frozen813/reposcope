"""Table and JSON rendering."""

import io
import json

from reposcope.models import RepoStatus, ScanResult
from reposcope.render import (
    branch_text,
    commit_text,
    dirty_text,
    format_commit_time,
    render_json,
    render_table,
    shorten,
)


def _result(*repos: RepoStatus, warnings: tuple[str, ...] = ()) -> ScanResult:
    return ScanResult(root="/work", repositories=repos, warnings=warnings)


def test_table_shows_branch_dirty_counts_and_truncates_subject():
    subject = "s" * 80
    clean = RepoStatus(
        path=".",
        branch="main",
        head="a" * 40,
        has_remote=True,
        upstream="origin/main",
        ahead=1,
        behind=0,
        last_commit_at="2026-12-05T07:29:15+00:00",
        last_commit_subject="Initial commit",
    )
    dirty = RepoStatus(
        path="app",
        detached=True,
        head="abcdef1234567890",
        dirty=True,
        dirty_count=2,
        last_commit_at="2026-11-01T09:08:00+00:00",
        last_commit_subject=subject,
    )
    unknown = RepoStatus(
        path="lib",
        branch="main",
        head="b" * 40,
        upstream="origin/missing",
        ahead=None,
        behind=None,
        last_commit_subject="imported",
        last_commit_at="2026-01-02T03:04:05+00:00",
    )
    broken = RepoStatus(path="bad", error="fatal: not a git repository")
    buffer = io.StringIO()
    render_table(_result(clean, dirty, unknown, broken), buffer)
    text = buffer.getvalue()
    assert "path" in text and "branch" in text and "ahead" in text and "behind" in text
    assert "origin/main" in text
    assert "detached@abcdef1" in text
    assert "2 files" in text
    assert "2026-12-05 07:29  Initial commit" in text
    assert "s" * 69 + "..." in text
    assert "?" in text
    assert "fatal: not a git repository" in text
    assert "4 repositories | 1 dirty | 1 unreadable" in text
    assert format_commit_time("2026-12-05T07:29:15+00:00") == "2026-12-05 07:29"
    assert shorten(subject, 72).endswith("...")
    assert len(shorten(subject, 72)) == 72


def test_branch_and_dirty_labels():
    empty = RepoStatus(path=".", branch="develop", head=None)
    assert branch_text(empty) == "develop (no commits)"
    assert dirty_text(RepoStatus(path=".", bare=True, branch="main", head="abc")) == "bare"
    assert dirty_text(RepoStatus(path=".", dirty=True, dirty_count=1, branch="main")) == "1 file"
    assert commit_text(RepoStatus(path=".", error="permission denied")) == "permission denied"
    long_error = "fatal: " + ("x" * 100)
    assert commit_text(RepoStatus(path="bad", error=long_error)).endswith("...")
    assert len(commit_text(RepoStatus(path="bad", error=long_error))) == 72


def test_json_contains_fields_and_warnings():
    repo = RepoStatus(
        path="solo",
        branch="main",
        head="abc",
        dirty=False,
        dirty_count=0,
        has_remote=False,
        last_commit_at="2026-12-05T07:29:15+00:00",
        last_commit_subject="solo",
    )
    buffer = io.StringIO()
    render_json(_result(repo, warnings=("permission denied: locked",)), buffer)
    payload = json.loads(buffer.getvalue())
    assert payload["root"] == "/work"
    assert payload["warnings"] == ["permission denied: locked"]
    assert payload["summary"] == {
        "repositories": 1,
        "dirty": 0,
        "unreadable": 0,
        "warnings": 1,
    }
    record = payload["repositories"][0]
    assert record["path"] == "solo"
    assert record["branch"] == "main"
    assert record["detached"] is False
    assert record["ahead"] is None
    assert record["behind"] is None
    assert record["upstream"] is None
    assert record["has_remote"] is False
    assert record["error"] is None


def test_empty_table_message():
    buffer = io.StringIO()
    render_table(ScanResult(root="/empty", repositories=(), warnings=()), buffer)
    assert buffer.getvalue().strip() == "No git repositories found under /empty."
