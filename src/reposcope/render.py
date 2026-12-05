"""Render scan results as a text table or as JSON."""

from __future__ import annotations

import json
from typing import TextIO

from reposcope.models import RepoStatus, ScanResult

SUBJECT_LIMIT = 72

_COLORS = {
    "clean": "32",
    "dirty": "33",
    "error": "31",
    "bare": "34",
    "detached": "36",
    "bold": "1",
}


def render_json(result: ScanResult, file: TextIO) -> None:
    """Write one JSON object describing the scan."""

    payload = {
        "root": result.root,
        "repositories": [_repo_dict(repo) for repo in result.repositories],
        "warnings": list(result.warnings),
        "summary": summarize(result),
    }
    json.dump(payload, file, indent=2, ensure_ascii=False)
    file.write("\n")


def render_table(
    result: ScanResult,
    file: TextIO,
    *,
    color: bool = False,
    empty_message: str | None = None,
) -> None:
    """Write an aligned status table. Warnings are not included; the CLI prints those."""

    if not result.repositories:
        message = empty_message or f"No git repositories found under {result.root}."
        print(message, file=file)
        return
    headers = ["path", "branch", "dirty", "ahead", "behind", "upstream", "last commit"]
    rows = [_row(repo) for repo in result.repositories]
    kinds = [_kinds(repo) for repo in result.repositories]
    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row[:-1]):
            widths[index] = max(widths[index], len(cell))
    _write_cells(file, headers, widths, [None] * len(headers), color=color, header=True)
    _write_cells(
        file,
        ["-" * width for width in widths[:-1]] + ["-" * len(headers[-1])],
        widths,
        [None] * len(headers),
        color=False,
        header=False,
    )
    for row, row_kinds in zip(rows, kinds):
        _write_cells(file, row, widths, row_kinds, color=color, header=False)
    print(format_summary(result.repositories), file=file)


def summarize(result: ScanResult) -> dict[str, int]:
    return {
        "repositories": len(result.repositories),
        "dirty": sum(1 for repo in result.repositories if repo.dirty),
        "unreadable": sum(1 for repo in result.repositories if repo.error),
        "warnings": len(result.warnings),
    }


def format_summary(repositories: tuple[RepoStatus, ...] | list[RepoStatus]) -> str:
    count = len(repositories)
    noun = "repository" if count == 1 else "repositories"
    parts = [f"{count} {noun}"]
    dirty = sum(1 for repo in repositories if repo.dirty)
    unreadable = sum(1 for repo in repositories if repo.error)
    if dirty:
        parts.append(f"{dirty} dirty")
    if unreadable:
        parts.append(f"{unreadable} unreadable")
    return " | ".join(parts)


def branch_text(repo: RepoStatus) -> str:
    if repo.detached:
        if repo.head:
            return f"detached@{repo.head[:7]}"
        return "detached"
    if repo.branch and repo.head is None and not repo.error:
        return f"{repo.branch} (no commits)"
    if repo.branch:
        return repo.branch
    return "-"


def dirty_text(repo: RepoStatus) -> str:
    if repo.bare and not repo.error:
        return "bare"
    if repo.error and repo.head is None and repo.branch is None and not repo.detached:
        return "error"
    if repo.dirty:
        noun = "file" if repo.dirty_count == 1 else "files"
        return f"{repo.dirty_count} {noun}"
    return "clean"


def commit_text(repo: RepoStatus) -> str:
    pieces: list[str] = []
    if repo.last_commit_at:
        pieces.append(format_commit_time(repo.last_commit_at))
    if repo.last_commit_subject:
        pieces.append(shorten(repo.last_commit_subject, SUBJECT_LIMIT))
    text = "  ".join(pieces)
    if repo.error and not text:
        return shorten(repo.error, SUBJECT_LIMIT)
    if repo.error and text:
        return f"{text}  [{shorten(repo.error, SUBJECT_LIMIT)}]"
    return text or "-"


def format_commit_time(value: str) -> str:
    """Show ``YYYY-MM-DD HH:MM`` when ``value`` is an ISO-8601 timestamp."""

    if "T" not in value:
        return value
    date, rest = value.split("T", 1)
    clock = rest[:5]
    if len(date) == 10 and len(clock) == 5 and clock[2] == ":":
        return f"{date} {clock}"
    return value


def shorten(text: str, limit: int) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    if limit <= 3:
        return collapsed[:limit]
    return collapsed[: limit - 3] + "..."


def _row(repo: RepoStatus) -> list[str]:
    return [
        repo.path,
        branch_text(repo),
        dirty_text(repo),
        _count(repo.ahead, repo.upstream),
        _count(repo.behind, repo.upstream),
        repo.upstream or "-",
        commit_text(repo),
    ]


def _kinds(repo: RepoStatus) -> list[str | None]:
    branch_kind = "detached" if repo.detached else None
    label = dirty_text(repo)
    if label == "clean":
        dirty_kind = "clean"
    elif label == "bare":
        dirty_kind = "bare"
    elif label == "error":
        dirty_kind = "error"
    else:
        dirty_kind = "dirty"
    return [None, branch_kind, dirty_kind, None, None, None, None]


def _count(value: int | None, upstream: str | None) -> str:
    if value is None:
        return "?" if upstream else "-"
    return str(value)


def _write_cells(
    file: TextIO,
    cells: list[str],
    widths: list[int],
    kinds: list[str | None],
    *,
    color: bool,
    header: bool,
) -> None:
    pieces: list[str] = []
    for index, cell in enumerate(cells):
        if index in {3, 4}:
            text = cell.rjust(widths[index])
        elif index < len(cells) - 1:
            text = cell.ljust(widths[index])
        else:
            text = cell
        kind = "bold" if header else kinds[index]
        if color and kind:
            text = _paint(text, kind)
        pieces.append(text)
    print("  ".join(pieces), file=file)


def _paint(text: str, kind: str) -> str:
    code = _COLORS.get(kind)
    if code is None:
        return text
    return f"\033[{code}m{text}\033[0m"


def _repo_dict(repo: RepoStatus) -> dict[str, object]:
    return {
        "path": repo.path,
        "branch": repo.branch,
        "detached": repo.detached,
        "head": repo.head,
        "dirty": repo.dirty,
        "dirty_count": repo.dirty_count,
        "bare": repo.bare,
        "has_remote": repo.has_remote,
        "upstream": repo.upstream,
        "ahead": repo.ahead,
        "behind": repo.behind,
        "last_commit_at": repo.last_commit_at,
        "last_commit_subject": repo.last_commit_subject,
        "error": repo.error,
    }
