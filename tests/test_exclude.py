"""Exclude pattern matching."""

from pathlib import Path

from reposcope.exclude import is_excluded, normalize_patterns


def test_name_pattern_matches_anywhere():
    assert is_excluded("node_modules", ["node_modules"])
    assert is_excluded("app/node_modules", ["node_modules"])
    assert is_excluded("app/node_modules/pkg", ["node_modules"])
    assert not is_excluded("app/modules", ["node_modules"])


def test_slash_glob_matches_one_level_and_literal_prefix_hides_children():
    assert is_excluded("vendor/pkg", ["vendor/*"])
    assert not is_excluded("vendor", ["vendor/*"])
    assert is_excluded("skip/me", ["skip/me"])
    assert is_excluded("skip/me/deeper", ["skip/me"])


def test_double_star_matches_nested_names():
    assert is_excluded("a/b/build", ["**/build"])
    assert is_excluded("build", ["**/build"])
    assert not is_excluded("a/building", ["**/build"])


def test_star_does_not_exclude_the_start_directory():
    assert not is_excluded("", ["*"])
    assert is_excluded("anything", ["*"])


def test_absolute_pattern_is_made_relative(tmp_path: Path):
    root = tmp_path / "src"
    root.mkdir()
    hidden = root / "hidden"
    hidden.mkdir()
    patterns = normalize_patterns([str(hidden), str(tmp_path / "elsewhere")], root)
    assert patterns == ("hidden",)
    assert is_excluded("hidden", patterns)
    assert is_excluded("hidden/child", patterns)
    assert not is_excluded("visible", patterns)
