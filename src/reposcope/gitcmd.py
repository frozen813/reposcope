"""Run the git executable. Repository hooks and fsmonitor are not invoked."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

# Command-line config overrides repository config. Status refresh must not
# execute a repo-controlled fsmonitor hook or any hook script.
_SAFE_ARGS = [
    "-c",
    "core.hooksPath=/dev/null",
    "-c",
    "core.fsmonitor=",
    "--no-pager",
]

GIT_TIMEOUT_SECONDS = 30


class GitNotFound(Exception):
    """The git executable is not on PATH."""


class GitCommandError(Exception):
    """One git command failed, timed out, or could not be started."""


def find_git() -> str | None:
    """Return the path to git, or None when it is not on PATH."""

    return shutil.which("git")


def run_git(
    args: list[str],
    *,
    cwd: Path | None = None,
    timeout: float = GIT_TIMEOUT_SECONDS,
) -> bytes:
    """Run git and return stdout. Raise GitNotFound or GitCommandError on failure."""

    git = find_git()
    if git is None:
        raise GitNotFound("git executable not found on PATH")
    command = [git, *_SAFE_ARGS, *args]
    try:
        completed = subprocess.run(
            command,
            cwd=str(cwd) if cwd is not None else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
            env=_git_env(),
        )
    except subprocess.TimeoutExpired as exc:
        raise GitCommandError(f"git timed out after {int(timeout)}s") from exc
    except OSError as exc:
        detail = exc.strerror or str(exc)
        raise GitCommandError(f"could not run git: {detail}") from exc
    if completed.returncode != 0:
        message = _first_line(completed.stderr, completed.returncode)
        raise GitCommandError(message)
    return completed.stdout


def _git_env() -> dict[str, str]:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["LC_ALL"] = "C.UTF-8"
    # An inherited GIT_DIR would redirect every repository at the same place.
    env.pop("GIT_DIR", None)
    env.pop("GIT_WORK_TREE", None)
    return env


def _first_line(stderr: bytes, returncode: int) -> str:
    text = stderr.decode("utf-8", "replace")
    for line in text.splitlines():
        cleaned = line.strip()
        if cleaned:
            if len(cleaned) > 300:
                return cleaned[:299] + "..."
            return cleaned
    return f"git exited with status {returncode}"
