"""Status records produced by a repository scan."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RepoStatus:
    """Status of one discovered Git repository.

    ``ahead`` and ``behind`` are ``None`` when no upstream is configured, or
    when an upstream name is known but the counts cannot be read. ``head`` is
    the full commit id, or ``None`` when the repository has no commits yet.
    ``error`` is set when this repository could not be inspected completely.
    """

    path: str
    branch: str | None = None
    detached: bool = False
    head: str | None = None
    dirty: bool = False
    dirty_count: int = 0
    bare: bool = False
    has_remote: bool = False
    upstream: str | None = None
    ahead: int | None = None
    behind: int | None = None
    last_commit_at: str | None = None
    last_commit_subject: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class StatusSnapshot:
    """Branch and worktree facts parsed from ``git status --porcelain=v2``."""

    branch: str | None
    detached: bool
    head: str | None
    dirty_count: int
    upstream: str | None
    ahead: int | None
    behind: int | None


@dataclass(frozen=True)
class ScanResult:
    """Repositories and directory warnings found under ``root``."""

    root: str
    repositories: tuple[RepoStatus, ...]
    warnings: tuple[str, ...]
