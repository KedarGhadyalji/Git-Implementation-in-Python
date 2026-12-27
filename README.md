# Git-Implementation-in-Python - A simple Git clone!

**Git-Implementation-in-Python** is a simple Git clone written in Python. It implements the core ideas behind Git such as object storage, commits, branches, trees, and a staging area, while providing an easy-to-understand command-line interface.

## Features

* Initialize a repository
* Add files or directories to the staging area
* Create commits
* View commit history
* Check repository status
* Create, list, delete, and switch branches
* Stores objects using SHA-1 hashes and zlib compression

---

## Clone the Project

```bash
git clone <repository-url>
cd Git-Implementation-in-Python
```

---

## Requirements

* Python 3.10+ (or newer)

No external libraries are required—everything uses Python's standard library.

---

## Usage

Instead of using `git`, use:

```bash
python main.py <command>
```

### Initialize a repository

```bash
python main.py init
```

### Add files

```bash
python main.py add file.txt
```

### Add multiple files

```bash
python main.py add file1.txt file2.txt
```

### Add an entire directory

```bash
python main.py add src
```

### Create a commit

```bash
python main.py commit -m "Initial commit"
```

Specify a custom author:

```bash
python main.py commit -m "Added feature" --author "Your Name <you@example.com>"
```

### Check repository status

```bash
python main.py status
```

### View commit history

```bash
python main.py log
```

Show only the latest 5 commits:

```bash
python main.py log -n 5
```

### List branches

```bash
python main.py branch
```

### Create a branch

```bash
python main.py branch feature
```

### Switch to an existing branch

```bash
python main.py checkout feature
```

### Create and switch to a new branch

```bash
python main.py checkout feature -b
```

### Delete a branch

```bash
python main.py branch feature -d
```

---

## Where data is stored, and checkout safety

The repository data lives in `.pygit`, so a real Git repository's `.git` folder is never written to.

`checkout` follows Git's rule: changes to files that are the same on both branches are carried over; anything that would be overwritten or deleted is refused before a single file changes. If writing fails midway, the files are put back. This does not protect against the process being killed or the power failing during a checkout.

Known limitation: on a case-insensitive file system, switching between branches that differ only in the letter case of a file name is refused.

## Errors and integrity

Failed commands print `Error: ...` to stderr and exit with status 1. Commands work from any folder inside the repository. Every object is checked against its hash when read, and objects, the index, branches and HEAD are written atomically. There is no locking, so do not run two commands on one repository at once.

## License

This project is available under the MIT License.
