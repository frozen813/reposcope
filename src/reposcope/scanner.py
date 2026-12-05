"""Find Git repositories and collect status without walking up to a parent repo."""

from __future__ import annotations

import os
import re
from pathlib import Path

from reposcope.exclude import is_excluded, normalize_patterns
from reposcope.gitcmd import GitCommandError, GitNotFound, run_git
from reposcope.models import RepoStatus, ScanResult, StatusSnapshot

_AHEAD_BEHIND = re.compile(r"^\+(\d+) -(\d+)$")


class StartPathError(Exception):
    """The directory requested for scanning cannot be used."""


def scan(
    root: Path | str,
    *,
    max_depth: int | None = None,
    exclude: list[str] | tuple[str, ...] = (),
) -> ScanResult:
    """Walk ``root`` and return a status record for every Git repository.

    ``max_depth`` 0 inspects only ``root``. Directory symlinks are not followed.
    ``.git`` directories are not entered. A repository that cannot be read is
    reported with ``error`` set; the rest of the walk continues.
    """

    if max_depth is not None and max_depth < 0:
        raise ValueError("max_depth must be zero or greater")
    root_path = Path(root)
    if not root_path.exists() or not root_path.is_dir():
        raise StartPathError(f"not a directory: {root}")
    root_path = root_path.resolve()
    patterns = normalize_patterns(exclude, root_path)
    found: list[RepoStatus] = []
    warnings: list[str] = []
    _visit(root_path, "", 0, max_depth, patterns, found, warnings)
    found.sort(key=lambda repo: (repo.path != ".", repo.path))
    return ScanResult(root=str(root_path), repositories=tuple(found), warnings=tuple(warnings))


def parse_porcelain_v2(raw: bytes) -> StatusSnapshot:
    """Parse ``git status --porcelain=v2 --branch -z`` output.

    A rename or copy is one dirty entry. Porcelain v2 terminates the record
    with NUL, then the original path, then another NUL, so the original path
    is skipped instead of counted as a second file. Ignored entries (``!``)
    are not dirty.
    """

    headers: dict[str, str] = {}
    dirty_count = 0
    parts = raw.split(b"\0")
    index = 0
    while index < len(parts):
        part = parts[index]
        if not part:
            index += 1
            continue
        if part.startswith(b"# "):
            text = part[2:].decode("utf-8", "replace")
            key, separator, value = text.partition(" ")
            if separator:
                headers[key] = value
            index += 1
            continue
        kind = part[:1]
        if kind != b"!":
            dirty_count += 1
        # Kind "2" is a rename/copy: the next NUL field is the original path.
        index += 2 if kind == b"2" else 1
    if "branch.head" not in headers or "branch.oid" not in headers:
        raise ValueError("unexpected git status output")
    head_name = headers["branch.head"]
    oid = headers["branch.oid"]
    detached = head_name == "(detached)"
    upstream = headers.get("branch.upstream") or None
    ahead: int | None = None
    behind: int | None = None
    if "branch.ab" in headers:
        match = _AHEAD_BEHIND.fullmatch(headers["branch.ab"])
        if match:
            ahead = int(match.group(1))
            behind = int(match.group(2))
    return StatusSnapshot(
        branch=None if detached else head_name,
        detached=detached,
        head=None if oid == "(initial)" else oid,
        dirty_count=dirty_count,
        upstream=upstream,
        ahead=ahead,
        behind=behind,
    )


def _visit(
    current: Path,
    relative: str,
    depth: int,
    max_depth: int | None,
    patterns: tuple[str, ...],
    found: list[RepoStatus],
    warnings: list[str],
) -> None:
    if is_excluded(relative, patterns):
        return
    display = relative or "."
    try:
        has_git = _marker_exists(current / ".git")
    except OSError as exc:
        warnings.append(_warning(display, exc))
        return
    if has_git:
        found.append(inspect_worktree(current, display))
    elif _looks_like_git_dir(current):
        try:
            bare = _is_bare(current)
        except GitNotFound as exc:
            found.append(_error_status(display, str(exc)))
            return
        if bare:
            found.append(inspect_bare(current, display))
            return
    if max_depth is not None and depth >= max_depth:
        return
    children = _child_directories(current, display, warnings)
    if children is None:
        return
    for name in children:
        child_relative = name if not relative else f"{relative}/{name}"
        _visit(
            current / name,
            child_relative,
            depth + 1,
            max_depth,
            patterns,
            found,
            warnings,
        )


def inspect_worktree(path: Path, display: str) -> RepoStatus:
    """Read one worktree. Pass ``--git-dir`` so git cannot discover a parent repo."""

    git_dir = path / ".git"
    try:
        raw = run_git(
            [
                "--git-dir",
                str(git_dir),
                "--work-tree",
                str(path),
                "status",
                "--porcelain=v2",
                "--branch",
                "--untracked-files=all",
                "-z",
            ],
            cwd=path,
        )
        snapshot = parse_porcelain_v2(raw)
    except (GitNotFound, GitCommandError, ValueError, OSError) as exc:
        return _error_status(display, _public_error(exc))
    return _finish(path, git_dir, display, snapshot, bare=False)


def inspect_bare(path: Path, display: str) -> RepoStatus:
    """Read a bare repository, which has no worktree to dirty."""

    try:
        branch, detached, head = _bare_head(path)
    except (GitNotFound, GitCommandError, OSError) as exc:
        return _error_status(display, _public_error(exc), bare=True)
    upstream, ahead, behind = _upstream(path, path)
    snapshot = StatusSnapshot(
        branch=branch,
        detached=detached,
        head=head,
        dirty_count=0,
        upstream=upstream,
        ahead=ahead,
        behind=behind,
    )
    return _finish(path, path, display, snapshot, bare=True)


def _finish(
    cwd: Path,
    git_dir: Path,
    display: str,
    snapshot: StatusSnapshot,
    *,
    bare: bool,
) -> RepoStatus:
    error: str | None = None
    try:
        has_remote = _has_remote(git_dir, cwd)
    except (GitNotFound, GitCommandError, OSError) as exc:
        has_remote = False
        error = _public_error(exc)
    last_at: str | None = None
    last_subject: str | None = None
    if snapshot.head is not None:
        try:
            last_at, last_subject = _last_commit(git_dir, cwd)
        except (GitNotFound, GitCommandError, OSError) as exc:
            error = error or _public_error(exc)
    return RepoStatus(
        path=display,
        branch=snapshot.branch,
        detached=snapshot.detached,
        head=snapshot.head,
        dirty=snapshot.dirty_count > 0,
        dirty_count=snapshot.dirty_count,
        bare=bare,
        has_remote=has_remote,
        upstream=snapshot.upstream,
        ahead=snapshot.ahead,
        behind=snapshot.behind,
        last_commit_at=last_at,
        last_commit_subject=last_subject,
        error=error,
    )


def _bare_head(path: Path) -> tuple[str | None, bool, str | None]:
    branch: str | None
    try:
        branch = run_git(
            ["--git-dir", str(path), "symbolic-ref", "--quiet", "--short", "HEAD"],
            cwd=path,
        ).decode("utf-8", "replace").strip()
    except GitCommandError:
        branch = None
    try:
        head = run_git(
            ["--git-dir", str(path), "rev-parse", "HEAD"],
            cwd=path,
        ).decode("utf-8", "replace").strip()
    except GitCommandError:
        # An unborn branch has a name and no commit.
        if branch:
            return branch, False, None
        raise
    return branch, branch is None, head or None


def _upstream(git_dir: Path, cwd: Path) -> tuple[str | None, int | None, int | None]:
    try:
        name = run_git(
            ["--git-dir", str(git_dir), "rev-parse", "--abbrev-ref", "@{upstream}"],
            cwd=cwd,
        ).decode("utf-8", "replace").strip()
    except GitCommandError:
        return None, None, None
    if not name or name == "@{upstream}":
        return None, None, None
    try:
        raw = run_git(
            [
                "--git-dir",
                str(git_dir),
                "rev-list",
                "--left-right",
                "--count",
                "HEAD...@{upstream}",
            ],
            cwd=cwd,
        ).decode("utf-8", "replace").strip()
        ahead_text, behind_text = raw.split()
        return name, int(ahead_text), int(behind_text)
    except (GitCommandError, ValueError):
        return name, None, None


def _has_remote(git_dir: Path, cwd: Path) -> bool:
    raw = run_git(["--git-dir", str(git_dir), "remote"], cwd=cwd)
    return any(line.strip() for line in raw.decode("utf-8", "replace").splitlines())


def _last_commit(git_dir: Path, cwd: Path) -> tuple[str | None, str | None]:
    raw = run_git(
        ["--git-dir", str(git_dir), "log", "-1", "-z", "--format=%cI%x1f%s"],
        cwd=cwd,
    )
    payload = raw.split(b"\0", 1)[0].decode("utf-8", "replace")
    if "\x1f" not in payload:
        text = payload.strip()
        return (text or None), None
    stamp, subject = payload.split("\x1f", 1)
    subject = " ".join(subject.split())
    return stamp.strip() or None, subject or None


def _is_bare(path: Path) -> bool:
    try:
        raw = run_git(
            ["--git-dir", str(path), "rev-parse", "--is-bare-repository"],
            cwd=path,
        )
    except GitCommandError:
        return False
    return raw.strip() == b"true"


def _looks_like_git_dir(path: Path) -> bool:
    try:
        return (
            (path / "HEAD").is_file()
            and (path / "config").is_file()
            and (path / "objects").is_dir()
            and (path / "refs").is_dir()
        )
    except OSError:
        return False


def _marker_exists(path: Path) -> bool:
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _child_directories(current: Path, display: str, warnings: list[str]) -> list[str] | None:
    try:
        iterator = os.scandir(current)
    except PermissionError:
        warnings.append(f"permission denied: {display}")
        return None
    except OSError as exc:
        warnings.append(f"cannot list {display}: {exc.strerror or exc}")
        return None
    names: list[str] = []
    with iterator:
        for entry in iterator:
            if entry.name in {".", "..", ".git"}:
                continue
            child_display = entry.name if display == "." else f"{display}/{entry.name}"
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError as exc:
                warnings.append(f"cannot access {child_display}: {exc.strerror or exc}")
                continue
            if is_dir:
                names.append(entry.name)
    names.sort()
    return names


def _error_status(display: str, message: str, *, bare: bool = False) -> RepoStatus:
    return RepoStatus(path=display, bare=bare, error=message)


def _public_error(exc: Exception) -> str:
    if isinstance(exc, OSError):
        return f"cannot read repository: {exc.strerror or exc}"
    return str(exc)


def _warning(display: str, exc: OSError) -> str:
    if isinstance(exc, PermissionError):
        return f"permission denied: {display}"
    return f"cannot access {display}: {exc.strerror or exc}"
