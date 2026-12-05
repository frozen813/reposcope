"""Command-line interface for reposcope."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from reposcope import __version__
from reposcope.gitcmd import find_git
from reposcope.models import ScanResult
from reposcope.render import render_json, render_table
from reposcope.scanner import StartPathError, scan

EXIT_OK = 0
EXIT_SCAN_PROBLEM = 1
EXIT_USAGE = 2
EXIT_NO_GIT = 3
EXIT_BAD_PATH = 4

_EPILOG = """\
examples:
  reposcope
  reposcope ~/src --max-depth 3
  reposcope --dirty-only --exclude node_modules --exclude 'vendor/*'
  reposcope --json .

The table shows, for each repository, the path relative to the start
directory, the current branch or detached HEAD, whether the worktree is
dirty and how many files are changed, ahead and behind counts versus the
upstream branch when one is configured, and the last commit time and subject.

Ahead/behind counts use the upstream ref already stored on disk. reposcope
does not fetch from remotes.

exit codes:
  0  every discovered repository was readable and no directory was skipped
  1  the scan finished, but a repository was unreadable or a directory was skipped
  2  the command line was invalid
  3  the git executable was not found on PATH
  4  the start path does not exist or is not a directory
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reposcope",
        description=(
            "Scan a directory tree for Git repositories and print a status "
            "overview of each one. git must be installed and available on PATH."
        ),
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Directory to scan (default: the current directory).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print a JSON object instead of a table.",
    )
    parser.add_argument(
        "--max-depth",
        type=_non_negative_int,
        default=None,
        metavar="N",
        help=(
            "How many directory levels below the start path to enter. "
            "0 inspects only the start path. The default is unlimited."
        ),
    )
    parser.add_argument(
        "--dirty-only",
        action="store_true",
        help=(
            "Show repositories with uncommitted changes. Repositories that "
            "could not be read are still shown."
        ),
    )
    parser.add_argument(
        "--exclude",
        "--ignore",
        action="append",
        default=None,
        metavar="PATTERN",
        help=(
            "Skip a directory whose path matches PATTERN. Repeat the flag to "
            "add patterns. A pattern with no slash matches a directory name "
            "anywhere (node_modules). A pattern with slashes matches the path "
            "relative to the start directory (vendor/* or **/build). ** crosses "
            "directories. Absolute paths are matched against that location."
        ),
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help=(
            "Do not colorize the table. Color is also off when stdout is not a "
            "terminal, when NO_COLOR is set, and for --json."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"reposcope {__version__}",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""

    parser = build_parser()
    args = parser.parse_args(argv)
    if find_git() is None:
        print("reposcope: git executable not found on PATH.", file=sys.stderr)
        print("Install Git and make sure the git command is available.", file=sys.stderr)
        return EXIT_NO_GIT
    start = Path(args.path)
    if not start.exists() or not start.is_dir():
        print(f"reposcope: not a directory: {args.path}", file=sys.stderr)
        return EXIT_BAD_PATH
    try:
        result = scan(start, max_depth=args.max_depth, exclude=args.exclude or ())
    except StartPathError as exc:
        print(f"reposcope: {exc}", file=sys.stderr)
        return EXIT_BAD_PATH
    except ValueError as exc:
        print(f"reposcope: {exc}", file=sys.stderr)
        return EXIT_USAGE

    shown = result
    empty_message = None
    if args.dirty_only:
        dirty = tuple(repo for repo in result.repositories if repo.dirty or repo.error)
        shown = ScanResult(root=result.root, repositories=dirty, warnings=result.warnings)
        empty_message = f"No dirty git repositories under {result.root}."

    if args.json:
        render_json(shown, sys.stdout)
    else:
        render_table(
            shown,
            sys.stdout,
            color=_want_color(args.no_color, args.json),
            empty_message=empty_message,
        )
    for warning in shown.warnings:
        print(f"reposcope: {warning}", file=sys.stderr)
    if shown.warnings or any(repo.error for repo in shown.repositories):
        return EXIT_SCAN_PROBLEM
    return EXIT_OK


def _want_color(no_color: bool, json_output: bool) -> bool:
    if no_color or json_output:
        return False
    if "NO_COLOR" in os.environ:
        return False
    return sys.stdout.isatty()


def _non_negative_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return parsed
