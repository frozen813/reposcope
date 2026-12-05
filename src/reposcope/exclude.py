"""Match directories against exclude patterns."""

from __future__ import annotations

import fnmatch
from pathlib import Path


def normalize_patterns(patterns: list[str] | tuple[str, ...], root: Path) -> tuple[str, ...]:
    """Turn CLI patterns into paths relative to ``root``.

    Absolute patterns outside ``root`` are dropped. They cannot match anything
    the scan will visit. Empty patterns are dropped.
    """

    root = root.resolve()
    normalized: list[str] = []
    for raw in patterns:
        text = raw.strip()
        if not text:
            continue
        if text.startswith("./"):
            text = text[2:]
        candidate = Path(raw.strip()).expanduser()
        if candidate.is_absolute():
            try:
                relative = candidate.resolve().relative_to(root).as_posix()
            except ValueError:
                continue
            normalized.append("." if relative == "" else relative)
            continue
        cleaned = text.replace("\\", "/").strip("/")
        normalized.append(cleaned or ".")
    return tuple(normalized)


def is_excluded(relative: str, patterns: tuple[str, ...] | list[str]) -> bool:
    """Return True when ``relative`` (posix, no leading slash) matches a pattern.

    A pattern with no slash matches a directory name anywhere under the start
    path (``node_modules`` matches ``a/node_modules``). A pattern with slashes
    is matched against the relative path. ``**`` matches across directories.
    A literal pattern also matches everything under that directory.
    """

    relative = relative.replace("\\", "/").strip("/")
    parts = [part for part in relative.split("/") if part] if relative else []
    for pattern in patterns:
        pattern = pattern.replace("\\", "/").strip("/")
        if not pattern or pattern == ".":
            if relative == "":
                return True
            continue
        pattern_parts = [part for part in pattern.split("/") if part]
        if _glob_match(parts, pattern_parts):
            return True
        if "/" not in pattern and any(fnmatch.fnmatchcase(part, pattern) for part in parts):
            return True
        if not _has_magic(pattern) and (
            relative == pattern or relative.startswith(pattern + "/")
        ):
            return True
    return False


def _has_magic(pattern: str) -> bool:
    return any(char in pattern for char in "*?[")


def _glob_match(parts: list[str], pattern: list[str]) -> bool:
    def rec(index: int, pattern_index: int) -> bool:
        if pattern_index == len(pattern):
            return index == len(parts)
        token = pattern[pattern_index]
        if token == "**":
            if rec(index, pattern_index + 1):
                return True
            if index < len(parts) and rec(index + 1, pattern_index):
                return True
            return False
        if index >= len(parts):
            return False
        if fnmatch.fnmatchcase(parts[index], token):
            return rec(index + 1, pattern_index + 1)
        return False

    return rec(0, 0)
