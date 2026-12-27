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

## License

This project is available under the MIT License.
