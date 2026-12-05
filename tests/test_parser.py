"""Porcelain v2 parsing, including rename records and missing upstream counts."""

import pytest

from reposcope.scanner import parse_porcelain_v2


def _status(*records: bytes) -> bytes:
    return b"\0".join(records) + b"\0"


def test_clean_branch_with_upstream_counts():
    raw = _status(
        b"# branch.oid aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        b"# branch.head main",
        b"# branch.upstream origin/main",
        b"# branch.ab +2 -4",
    )
    parsed = parse_porcelain_v2(raw)
    assert parsed.branch == "main"
    assert parsed.detached is False
    assert parsed.head == "a" * 40
    assert parsed.dirty_count == 0
    assert parsed.upstream == "origin/main"
    assert parsed.ahead == 2
    assert parsed.behind == 4


def test_rename_is_one_dirty_entry_and_newline_paths_count():
    raw = _status(
        b"# branch.oid bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
        b"# branch.head main",
        b"2 R. N... 100644 100644 100644 aaa aaa R100 new.txt",
        b"old.txt",
        b"? sub/a\nb.txt",
        b"! ignored.log",
    )
    parsed = parse_porcelain_v2(raw)
    assert parsed.dirty_count == 2


def test_detached_and_unborn_and_upstream_without_counts():
    detached = parse_porcelain_v2(
        _status(
            b"# branch.oid cccccccccccccccccccccccccccccccccccccccc",
            b"# branch.head (detached)",
        )
    )
    assert detached.detached is True
    assert detached.branch is None
    assert detached.head.startswith("c")

    unborn = parse_porcelain_v2(
        _status(b"# branch.oid (initial)", b"# branch.head develop")
    )
    assert unborn.branch == "develop"
    assert unborn.head is None
    assert unborn.dirty_count == 0

    missing = parse_porcelain_v2(
        _status(
            b"# branch.oid dddddddddddddddddddddddddddddddddddddddd",
            b"# branch.head main",
            b"# branch.upstream origin/missing",
        )
    )
    assert missing.upstream == "origin/missing"
    assert missing.ahead is None
    assert missing.behind is None


def test_unexpected_status_output_raises():
    with pytest.raises(ValueError):
        parse_porcelain_v2(b"not status\x00")
