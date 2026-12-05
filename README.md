# reposcope

`reposcope` scans a directory tree for Git repositories and prints a status overview of each one.

For every repository it reports:

- the path relative to the directory where the scan started
- the current branch, or a detached `HEAD`
- whether the worktree is dirty, and how many files are changed
- how many commits the branch is ahead of and behind its upstream, when an upstream is configured
- the committer time and subject of the last commit

A repository with no remote, no upstream, or no commits is still listed. If a repository is broken or a directory cannot be read, that problem is reported and the scan continues with the rest of the tree.

`reposcope` runs the `git` command. Git must be installed and `git` must be on `PATH`.

Repository: https://github.com/frozen813/reposcope

## Install

Python 3.10 or newer is required.

```bash
git clone https://github.com/frozen813/reposcope.git
cd reposcope
python3 -m pip install -e ".[dev]"
```

`pip install -e ".[dev]"` is the same step when `pip` runs Python 3.10 or newer. On systems where `python3` is the Python 3 command, use `python3 -m pip` as shown above.

The install creates a `reposcope` command. Check it with:

```bash
reposcope --help
```

If that command is not found, the install location is not on `PATH`. `python3 -m reposcope` runs the same program.

The package is not published on PyPI. Install it from this repository.

## Usage

Scan the current directory:

```bash
reposcope
```

Scan another directory, only two levels down, and skip dependency folders:

```bash
reposcope ~/src --max-depth 2 --exclude node_modules --exclude 'vendor/*'
```

Show only worktrees that have uncommitted changes:

```bash
reposcope --dirty-only
```

`--ignore` is the same option as `--exclude`. Both can be repeated.

Print JSON instead of a table:

```bash
reposcope --json .
```

### Options

| Flag | Meaning |
| --- | --- |
| `path` | Directory to scan. Defaults to the current directory. |
| `--json` | Print one JSON object instead of a table. |
| `--max-depth N` | Enter at most `N` levels below the start directory. `0` inspects only the start directory. The default is unlimited. |
| `--dirty-only` | List repositories with uncommitted changes. Repositories that could not be read are still listed. |
| `--exclude PATTERN`, `--ignore PATTERN` | Skip matching directories. Repeat for more than one pattern. |
| `--no-color` | Do not colorize the table. |
| `--version` | Print the version. |

A pattern with no `/` matches a directory name anywhere under the start path, so `node_modules` skips every directory of that name. A pattern that contains `/` matches the path relative to the start directory. `vendor/*` skips the children of `vendor`. `skip/me` skips that directory and everything under it. `**` matches across directories, as in `**/build`. Absolute patterns refer to that path on disk. An absolute pattern outside the start directory matches nothing.

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Every discovered repository was readable, and no directory was skipped because it could not be listed. |
| 1 | The scan finished, but at least one repository was unreadable or at least one directory was skipped. |
| 2 | The command line was invalid. |
| 3 | The `git` executable was not found on `PATH`. |
| 4 | The start path does not exist or is not a directory. |

### Table

The default output is a table. `clean` means the worktree matches `HEAD`. A dirty count includes modified, added, deleted, renamed, unmerged, and untracked files. A rename is one file. `bare` means the repository has no worktree. `-` in the ahead or behind column means there is no upstream. `?` means an upstream name is configured but the counts could not be read. Commit subjects and unreadable-repository messages longer than 72 characters are shortened in the table.

Color is used when stdout is a terminal. Set `NO_COLOR`, or pass `--no-color`, to turn it off.

### JSON

`--json` writes a single object to stdout. Directory warnings are included in that object and are also printed to stderr. Repository read errors are the `error` field of each record.

```json
{
  "root": "/home/dev/src",
  "repositories": [
    {
      "path": ".",
      "branch": "main",
      "detached": false,
      "head": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "dirty": false,
      "dirty_count": 0,
      "bare": false,
      "has_remote": true,
      "upstream": "origin/main",
      "ahead": 1,
      "behind": 0,
      "last_commit_at": "2026-12-05T07:29:15+00:00",
      "last_commit_subject": "Fix the status parser",
      "error": null
    }
  ],
  "warnings": [],
  "summary": {
    "repositories": 1,
    "dirty": 0,
    "unreadable": 0,
    "warnings": 0
  }
}
```

`head` is the full commit id. It is `null` when the repository has no commits yet. `branch` is `null` when `HEAD` is detached. `last_commit_at` is the committer time in ISO 8601, and `last_commit_subject` is the full subject.

## How a repository is recognized

A directory is a worktree when it contains a `.git` file or directory. `reposcope` passes that path to `git` with `--git-dir` and `--work-tree`, so a broken `.git` entry is not reported as the parent repository.

A directory that contains `HEAD`, `config`, `objects`, and `refs`, and that Git reports as bare, is listed as a bare repository. Its dirty state is `bare` because there is no worktree.

Status comes from `git status --porcelain=v2 --branch --untracked-files=all`. Ahead and behind counts come from the `branch.ab` line of that output, which compares `HEAD` with the local upstream ref. Remotes come from `git remote`. The last commit comes from `git log -1`.

Each Git command is limited to 30 seconds. A timeout is recorded on that repository and the scan continues.

The commands reposcope itself runs set `core.hooksPath` to `/dev/null` and clear `core.fsmonitor`, so a repository hook or fsmonitor program is not executed by the scan. They also set `GIT_TERMINAL_PROMPT=0` and do not fetch, push, or change commits.

## Limitations

- Git has to be on `PATH`. There is no bundled copy of Git and no pure-Python Git implementation.
- Ahead and behind counts can be stale. `reposcope` does not contact remotes. Run `git fetch` yourself when you want those counts updated.
- Directory symlinks are not followed. A linked checkout is omitted unless you scan its real path.
- The scan does not enter a repository's `.git` directory. Point it at a worktree (or at a bare repository), not at a `.git` directory.
- Git's `safe.directory` rules still apply. A repository Git refuses to open is reported as unreadable.
- Dirty counts follow `git status` entries. Individual untracked files are counted. Ignored files are not.
- The table shortens commit subjects and unreadable-repository messages to 72 characters. JSON keeps the full text.
- Large trees are walked one directory at a time. Exclude directories you do not want to enter, such as `node_modules`.
- Paths that cannot be listed are skipped. The warning names the directory, and the process exits with status 1.

## Development

```bash
python3 -m pip install -e ".[dev]"
pytest
```

The tests create temporary repositories. They do not read the history of this checkout.

GitHub Actions runs the same tests on Python 3.10, 3.11, and 3.12 for pushes and pull requests to `main`. The runner image provides `git`.

## License

MIT. See [LICENSE](LICENSE).
