"""CLI flags, exit codes, and the console script."""

from __future__ import annotations

import json
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

import pytest

from reposcope import __version__
from reposcope.cli import main
from tests.helpers import commit, init_repo


def test_help_lists_flags_and_exit_codes(capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit) as caught:
        main(["--help"])
    assert caught.value.code == 0
    output = capsys.readouterr().out
    for flag in (
        "--json",
        "--max-depth",
        "--dirty-only",
        "--exclude",
        "--ignore",
        "--no-color",
        "--version",
    ):
        assert flag in output
    assert "exit codes" in output.lower()
    for code in ("0", "1", "2", "3", "4"):
        assert code in output
    assert "git" in output.lower()


def test_version(capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit) as caught:
        main(["--version"])
    assert caught.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_version_matches_pyproject():
    text = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    assert f'version = "{__version__}"' in text


def test_missing_git(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    monkeypatch.setattr("reposcope.cli.find_git", lambda: None)
    assert main(["."]) == 3
    assert "git" in capsys.readouterr().err.lower()


def test_bad_path_exit_code(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    missing = tmp_path / "nope"
    assert main([str(missing)]) == 4
    file_path = tmp_path / "file.txt"
    file_path.write_text("x")
    assert main([str(file_path)]) == 4
    error = capsys.readouterr().err
    assert "not a directory" in error


def test_invalid_max_depth(capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit) as caught:
        main(["--max-depth", "-1"])
    assert caught.value.code == 2
    assert capsys.readouterr().err


def test_table_and_json_for_a_clean_repo(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    repo = init_repo(tmp_path / "proj")
    commit(repo, "readme.txt", "hello\n", "describe the tree")
    assert main([str(repo)]) == 0
    table = capsys.readouterr().out
    assert "describe the tree" in table
    assert "main" in table
    assert "clean" in table
    assert "1 repository" in table

    assert main(["--json", "--no-color", str(repo)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"]["repositories"] == 1
    record = payload["repositories"][0]
    assert record["path"] == "."
    assert record["branch"] == "main"
    assert record["dirty"] is False
    assert record["dirty_count"] == 0
    assert record["last_commit_subject"] == "describe the tree"
    assert record["error"] is None


def test_dirty_only_json_max_depth_and_ignore(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    clean = init_repo(tmp_path / "clean-repo")
    commit(clean, "a.txt", "a\n", "clean commit")
    dirty = init_repo(tmp_path / "dirty-repo")
    commit(dirty, "a.txt", "a\n", "dirty commit")
    (dirty / "a.txt").write_text("changed\n")
    nested = init_repo(tmp_path / "dirty-repo" / "nested")
    commit(nested, "a.txt", "n\n", "nested commit")
    (nested / "extra.txt").write_text("x\n")
    broken = tmp_path / "broken-repo"
    broken.mkdir()
    (broken / ".git").mkdir()

    assert main(["--dirty-only", str(tmp_path)]) == 1
    table = capsys.readouterr().out
    assert "dirty-repo" in table
    assert "broken-repo" in table
    assert "clean-repo" not in table

    assert main(["--json", "--max-depth", "1", "--ignore", "broken-repo", str(tmp_path)]) == 0
    payload = json.loads(capsys.readouterr().out)
    paths = {repo["path"] for repo in payload["repositories"]}
    assert paths == {"clean-repo", "dirty-repo"}
    dirty_record = next(repo for repo in payload["repositories"] if repo["path"] == "dirty-repo")
    assert dirty_record["dirty"] is True
    assert dirty_record["dirty_count"] >= 1


def test_no_repos_message(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    assert main([str(tmp_path)]) == 0
    assert "No git repositories found" in capsys.readouterr().out


def test_module_and_console_script():
    module = subprocess.run(
        [sys.executable, "-m", "reposcope", "--help"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert module.returncode == 0
    assert "--dirty-only" in module.stdout
    try:
        dist = distribution("reposcope")
    except PackageNotFoundError:
        pytest.skip("reposcope is not installed")
    names = {entry.name for entry in dist.entry_points if entry.group == "console_scripts"}
    assert "reposcope" in names
