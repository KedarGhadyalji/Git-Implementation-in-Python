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
