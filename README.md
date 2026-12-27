# Git-Implementation-in-Python - A simple Git clone!

**Git-Implementation-in-Python** is a simple Git clone written in Python. It implements the core ideas behind Git such as object storage, commits, branches, trees, and a staging area, while providing an easy-to-understand command-line interface.

## Features

- Initialize a repository
- Add files or directories to the staging area
- Create commits
- View commit history
- Check repository status
- Create, list, delete, and switch branches
- Stores objects using SHA-1 hashes and zlib compression

---

## How it works

```mermaid
flowchart LR
    W[working files] -- add --> I[index]
    I -- commit --> C[commit, tree, blob objects]
    C -- checkout --> W
    B[branch] --> C
    H[HEAD] --> B
```

Every object is stored as `zlib("<type> <size>\0" + content)` under the SHA-1 of that data. A **blob** holds file contents, a **tree** lists a folder, and a **commit** points to a tree and its parent. A **branch** is a small file holding a commit hash, and **HEAD** names the current branch. See [DEVELOPER.md](DEVELOPER.md) for the architecture and [RESULTS.md](RESULTS.md) for test results.

## Example

```console
$ pygit init
Initialized empty Git repository in /tmp/ex/.pygit
$ pygit add a.txt
Added a.txt
$ pygit commit -m "Add a"
Created commit 5e9f9a9185bd1c9e932c7d02dc61490cc8d4ebd8 on branch master
$ pygit checkout -b feature
Created new branch feature
Switched to branch feature
$ pygit add b.txt
Added b.txt
$ pygit status
On branch feature

Changes to be committed:
   new file: b.txt
```

A checkout that would lose work is refused:

```console
$ pygit checkout feature
Error: Checkout would lose uncommitted or untracked work in:
  b.txt
Commit or move these first. Nothing was changed.
```

## How this differs from Git

| Area                               | Git                   | This project       |
| ---------------------------------- | --------------------- | ------------------ |
| Data folder                        | `.git`                | `.pygit`           |
| Index                              | binary                | JSON               |
| Objects                            | loose and packed      | loose only         |
| Ignore rules                       | `.gitignore`          | not read           |
| Merge, diff, remotes, tags, reflog | yes                   | no                 |
| `branch -d`                        | refuses unmerged work | does not check     |
| File modes                         | executable bit, links | regular files only |

## Known limitations

- **`pygit add .` stages everything**, including `.venv` and any secret files. Add files or folders by name.
- There is no locking, so do not run two commands on one repository at once.
- A checkout that is killed partway (or loses power) is not rolled back.

## Clone the Project

```bash
git clone <repository-url>
cd Git-Implementation-in-Python
```

---

## Requirements

- Python 3.9 or newer (no other runtime dependencies)

No external libraries are required—everything uses Python's standard library.

---

## Installation

From the project folder, preferably inside a virtual environment:

```
python -m pip install .
```

This adds the `pygit` command. `python main.py <command>` also works without installing.

## Development

```
python -m pip install -e ".[dev]"
ruff check .
python -m pytest
```

GitHub Actions runs the linter, the tests on Linux and Windows with Python 3.9 to 3.14, and an install check.

## Usage

Instead of using `git`, use:

```bash
pygit <command>
```

### Initialize a repository

```bash
pygit init
```

### Add files

```bash
pygit add file.txt
```

### Add multiple files

```bash
pygit add file1.txt file2.txt
```

### Add an entire directory

```bash
pygit add src
```

### Create a commit

```bash
pygit commit -m "Initial commit"
```

Specify a custom author:

```bash
pygit commit -m "Added feature" --author "Your Name <you@example.com>"
```

### Check repository status

```bash
pygit status
```

### View commit history

```bash
pygit log
```

Show only the latest 5 commits:

```bash
pygit log -n 5
```

### List branches

```bash
pygit branch
```

### Create a branch

```bash
pygit branch feature
```

### Switch to an existing branch

```bash
pygit checkout feature
```

### Create and switch to a new branch

```bash
pygit checkout feature -b
```

### Delete a branch

```bash
pygit branch feature -d
```

---

## Where data is stored, and checkout safety

The repository data lives in `.pygit`, so a real Git repository's `.git` folder is never written to.

`checkout` follows Git's rule: changes to files that are the same on both branches are carried over; anything that would be overwritten or deleted is refused before a single file changes. If writing fails midway, the files are put back. This does not protect against the process being killed or the power failing during a checkout.

Known limitation: on a case-insensitive file system, switching between branches that differ only in the letter case of a file name is refused.

## Errors and integrity

Failed commands print `Error: ...` to stderr and exit with status 1. Commands work from any folder inside the repository. Every object is checked against its hash when read, and objects, the index, branches and HEAD are written atomically. There is no locking, so do not run two commands on one repository at once.

## License

This project is available under the MIT License; see [LICENSE](LICENSE).
