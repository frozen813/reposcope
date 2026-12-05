"""Create temporary Git repositories for tests."""

from __future__ import annotations

import subprocess
from pathlib import Path


def run_git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise AssertionError(
            f"git {' '.join(args)} failed in {cwd} ({completed.returncode}):\n"
            f"{completed.stdout}\n{completed.stderr}"
        )
    return completed


def ensure_identity(path: Path) -> None:
    run_git(path, "config", "user.email", "test@example.com")
    run_git(path, "config", "user.name", "Test User")
    run_git(path, "config", "commit.gpgsign", "false")


def init_repo(path: Path, branch: str = "main") -> Path:
    path.mkdir(parents=True, exist_ok=True)
    run_git(path, "init", "-b", branch)
    ensure_identity(path)
    return path


def commit(path: Path, name: str, content: str, message: str) -> None:
    destination = path / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(content)
    run_git(path, "add", "--", name)
    run_git(path, "commit", "-m", message)
