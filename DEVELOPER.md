# Developer Handbook: Git Implementation in Python

For the maintainer returning after a long gap. It describes the code at version 1.0.0 (December 2026).
Labels: **Verified** (read in the code or run), **Inferred**, **Unverified**. Unlabelled statements about code are Verified by reading it.

**Contents:** [1 Overview](#1-project-overview) · [2 Structure](#2-repository-structure) · [3 Architecture](#3-architecture-overview) · [4 Execution](#4-execution-flow) · [5 Request lifecycle](#5-request-lifecycle) · [6 Frontend](#6-frontend-architecture-and-flow) · [7 Auth](#7-authentication-and-authorization) · [8 Storage model](#8-database-architecture) · [9 Data lifecycle](#9-data-lifecycle) · [10 API](#10-api-documentation) · [11 Business logic](#11-business-logic) · [12 State](#12-state-management) · [13 Integrations](#13-external-services-and-integrations) · [14 Configuration](#14-environment-variables-and-configuration) · [15 Errors](#15-error-handling-and-failure-management) · [16 Security](#16-security-architecture) · [17 Performance](#17-performance-and-scalability) · [18 Dependencies](#18-dependency-graph) · [19 Decisions](#19-important-design-decisions) · [20 Patterns](#20-coding-patterns-and-conventions) · [21 Extending](#21-project-conventions-for-future-development) · [22 Files](#22-files-worth-knowing) · [23 Gotchas](#23-common-pitfalls-and-gotchas) · [24 Debt](#24-technical-debt-and-known-limitations) · [25 Glossary](#25-glossary) · [26 Setup](#26-local-development-setup) · [27 Release](#27-build-and-deployment-architecture) · [28 Infrastructure](#28-infrastructure-and-production-environment) · [29 Testing](#29-testing-architecture-and-quality-assurance) · [30 Commands](#30-development-commands-and-workflows) · [31 Background](#31-background-processing-and-event-architecture) · [32 Observability](#32-observability-and-monitoring) · [33 Troubleshooting](#33-debugging-and-troubleshooting) · [34 Open questions](#34-known-limitations-and-unresolved-questions) · [35 Extension points](#35-future-architecture-and-extension-points) · [36 Upkeep](#36-documentation-maintenance)

---

## 1. Project Overview

A learning-oriented re-implementation of Git's core, run as the `pygit` command: `init`, `add`, `commit`, `log`, `status`, `branch`, `checkout`. It exists to show how Git works inside, so it never calls Git or a Git library (real Git appears only in tests, as a referee).

It is a single-process, synchronous CLI in pure Python (3.9+, standard library only). All state is files under `.pygit/`. There is no network, server or database. The one user is a developer at a terminal.

Design priorities, in the order the code applies them (**Inferred** from the guards): never lose the user's work; match Git's object format and behaviour where implemented; stay small enough to read.

Origin: a single `main.py` called "Spawn", since split into a package. The `KNOWN ISSUE`, "audit A–H" and "Stage N" wording in comments and tests refers to the improvement work that followed: A lost files between commits, B unsafe checkout, C branches, D wrong status, E path escape, F writing into real `.git`, G integrity, H validation and exit codes.

## 2. Repository Structure

| Path                    | Owns                                                                        | Keep out                                  |
| ----------------------- | --------------------------------------------------------------------------- | ----------------------------------------- |
| `src/git_from_scratch/` | All product code                                                            | Test helpers, third-party Git code        |
| `tests/`                | pytest suite; `tests/golden/` holds recorded CLI transcripts                | Anything that touches the checkout itself |
| `.github/workflows/`    | CI                                                                          | Publishing (there is none)                |
| `main.py`               | Shim that adds `src/` to the path and runs the CLI                          | Logic                                     |
| root                    | `pyproject.toml` (build, pytest, ruff), README, this file, RESULTS, LICENSE |                                           |

## 3. Architecture Overview

```mermaid
flowchart TD
    CLI["cli.py: parse and print"] --> REPO["repository.py: operations"]
    REPO --> IDX["index.py: staging area and trees"]
    REPO --> WT["worktree.py: paths and safe checkout"]
    REPO --> REF["refnames.py: branch name rules"]
    REPO --> STORE["storage.py: object store"]
    IDX --> STORE
    IDX --> WT
    STORE --> OBJ["objects.py: Blob, Tree, Commit"]
    STORE --> IO["fileio.py: atomic write"]
    WT --> IO
    WT --> OBJ
```

`errors.py` is used by most modules and imports nothing from the package.

The layering is real and one-way: **only `cli.py` prints**; `Repository` returns data or raises. `objects.py` knows nothing about files. There is no dependency injection or plugin system: `Repository.__init__` builds its own `ObjectStore` and `Index`.

## 4. Execution Flow

Entry points, all ending in `cli.main()`: the `pygit` script (`pyproject.toml` → `[project.scripts]`), `python -m git_from_scratch` (`__main__.py`), and `python main.py`.

```mermaid
flowchart TD
    A[parse arguments] --> B{command given?}
    B -- no --> H[print help, exit 0]
    B -- yes --> C[make stdout and stderr tolerate unprintable names]
    C --> D{init?}
    D -- yes --> E[create .pygit in the current folder]
    D -- no --> F[Repository.discover walks upwards for .pygit]
    F --> G[run the command, return the exit status]
```

There is no configuration loading, worker, scheduler or service startup. Shutdown is process exit. Ctrl-C returns 130; a closed pipe (`pygit log | head`) redirects stdout to the null device and returns 1. During a checkout, Ctrl-C also triggers the rollback, because `apply_switch` catches `BaseException`.

## 5. Request Lifecycle

There is no server, so a "request" is one command. Checkout is the longest path.

```mermaid
sequenceDiagram
    participant U as User
    participant C as cli
    participant R as Repository
    participant W as worktree
    participant S as ObjectStore
    U->>C: pygit checkout dev
    C->>R: checkout("dev", False)
    R->>R: validate the branch name
    R->>S: read current and target trees
    R->>W: plan_switch(current, target, index)
    W-->>R: remove, write, new index (or CheckoutConflictError)
    R->>S: load every blob to be written
    R->>W: apply_switch(...)
    W->>W: back up, delete, write
    W->>R: finish(): save index, branch, HEAD
    R-->>C: CheckoutOutcome
    C-->>U: message and exit status
```

Everything that can be refused or fail on reading happens before the first change.

## 6. Frontend Architecture and Flow

Not applicable: there is no UI beyond terminal text, produced only in `cli.py`.

## 7. Authentication and Authorization

Not applicable. Access is whatever the operating system grants on the files. A commit's author is free text in `Name <email>` form and proves nothing.

## 8. Database Architecture

There is no database. The persistent model is the `.pygit/` directory:

```
.pygit/
  HEAD                 "ref: refs/heads/master\n"
  index                JSON {"dir/file": "<blob sha1>"}
  objects/ab/cdef...   zlib("<type> <size>\0" + content), named by SHA-1
  refs/heads/<name>    "<commit sha1>\n" (name may contain "/")
```

```mermaid
erDiagram
    BRANCH }o--|| COMMIT : "points at"
    COMMIT }o--o| COMMIT : "parent"
    COMMIT }o--|| TREE : "root"
    TREE ||--o{ TREE : "folder entry"
    TREE ||--o{ BLOB : "file entry"
    INDEX ||--o{ BLOB : "staged path"
```

- **Blob:** raw file bytes. No name, so identical files are stored once.
- **Tree:** entries `<mode> <name>\0<20 raw bytes>`. Modes written: `100644` (file) and `40000` (folder). Sorted as Git sorts: a folder compares as `name/`.
- **Commit:** `tree`, `parent` lines, `author`, `committer`, blank line, message, newline. Timezone is always written as `+0000`.
- **Referential integrity** is by convention only; a missing object is detected when read.
- **No** garbage collection, packfiles, tags, reflog or migrations. A missing index is rebuilt from HEAD.

## 9. Data Lifecycle

| Entity       | Created                                 | Changed                             | Removed                      |
| ------------ | --------------------------------------- | ----------------------------------- | ---------------------------- |
| Object       | `add`, `commit` via `ObjectStore.store` | never (a damaged copy is rewritten) | never, even when unreachable |
| Index        | `init`                                  | `add`, `checkout`                   | never; kept after commit     |
| Branch       | first commit, `branch`, `checkout -b`   | `commit`                            | `branch -d`                  |
| HEAD         | `init`                                  | `checkout`                          | never                        |
| Working file | the user                                | `checkout`                          | `checkout`                   |

**The central invariant:** the index is the complete snapshot of the next commit, not a list of changes. Commit builds its tree from the index alone. Clearing or partially rebuilding the index would silently drop files from history (the original bug A).

## 10. API Documentation

No HTTP API. The two public surfaces are the CLI and the Python package.

| Command                                     | Behaviour                                                                                                                                          | Exit 1 when                                                                    |
| ------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ |
| `init`                                      | Creates `.pygit` here; "already exists" is exit 0                                                                                                  | the folder cannot be written                                                   |
| `add PATH...`                               | Paths relative to the current folder. Stages files, folders and deletions. Processed one by one, so earlier paths stay staged if a later one fails | path missing and untracked, outside the repository, or protected               |
| `commit -m MSG [--author "N <e>"]`          | Commits the index                                                                                                                                  | nothing to commit, empty message, bad author                                   |
| `log [-n N]`                                | First-parent history, default 10. "No commits yet!" is exit 0                                                                                      | a damaged object                                                               |
| `status`                                    | Staged, unstaged, untracked, deleted; paths shown from the repository root                                                                         | damaged data                                                                   |
| `branch` / `branch NAME` / `branch -d NAME` | List, create, delete                                                                                                                               | invalid or existing name, no commits, deleting the current or a missing branch |
| `checkout NAME [-b]`                        | Switch, optionally creating                                                                                                                        | not found, conflict, no commits with `-b`                                      |

Argument errors exit 2 (argparse).

Library: `Repository(path)`, `Repository.discover()`, and the methods `init`, `add_path`, `commit` (returns `None` if nothing changed), `history`, `status`, `create_branch`, `delete_branch`, `list_branches`, `checkout` (returns a `CheckoutOutcome`; "not found" and "no commits" are return values, not exceptions). `__init__.py` defines what is exported. Stability of this library surface is not promised anywhere.

## 11. Business Logic

**Add** (`Repository.add_path`). A missing path that is tracked becomes a staged deletion. A folder stages every file below it and drops index entries whose files are gone. `drop_clashes` removes entries that would make one path both a file and a folder.

**Commit** (`Repository.commit`). Validate author and message, build trees from the index (`index.write_tree`), and do nothing if the root hash equals the parent's. A first commit with an empty index does nothing; a later commit that deletes everything records the empty tree.

**Status** (`Repository.status`). Three snapshots: HEAD tree, index, disk. HEAD against index gives "staged"; index against disk gives "modified", "untracked" and "deleted". It hashes every working file on every run.

**Checkout** (`worktree.plan_switch`). For each path, with _old_ (HEAD), _new_ (target) and _staged_ (index):

| Condition                                                                     | Action                                                |
| ----------------------------------------------------------------------------- | ----------------------------------------------------- |
| old = new, or staged = new                                                    | Leave index and disk alone; local changes are carried |
| staged ≠ old                                                                  | Conflict                                              |
| disk file differs from staged (includes untracked files, even identical ones) | Conflict                                              |
| otherwise, new is absent                                                      | Delete the file and the index entry                   |
| otherwise                                                                     | Write the new blob                                    |

A missing disk file is not a conflict. It then rejects file/folder collisions: with untracked files, with links in a parent folder, and between carried staged entries and incoming paths. All conflicts are reported together. This is meant to mirror Git's two-way merge; `test_git_checkout_differential.py` compares 11 cases with real Git.

**Apply** (`worktree.apply_switch`): back up every file to be touched (content and permissions, or link target) in memory, delete and prune empty folders, write, then run `finish`. On any exception, remove what was added and restore the backups. Not crash-safe: a killed process leaves a partial checkout.

**Branch names** (`refnames.py`): Git's rules plus stricter Windows-motivated ones; the module docstring lists them. `set_branch_commit` validates again because it is the only writer of branch files.

## 12. State Management

No in-memory state survives a command, and there are no caches. `Repository.load_index` reads from disk on every call; `commit` reads it twice. Consistency between processes is not managed: **there is no lock**, so concurrent commands can overwrite each other's index or branch updates.

## 13. External Services and Integrations

None at run time. Build and development only: setuptools, pytest, ruff, GitHub Actions, and optionally a local `git` for comparison tests (skipped when absent). Publishing to PyPI is not configured.

## 14. Environment Variables and Configuration

The product reads **no environment variables** and no config file. `TZ` indirectly affects how `log` prints dates (`time.ctime`). Tests set `COLUMNS` and `GIT_*` to make output repeatable and to isolate real Git.

| Setting                    | Where             | Effect                                         |
| -------------------------- | ----------------- | ---------------------------------------------- |
| `METADATA_DIR = ".pygit"`  | `worktree.py`     | Data folder name                               |
| `DEFAULT_AUTHOR`           | `repository.py`   | Used without `--author`; a placeholder address |
| initial branch `master`    | `Repository.init` |                                                |
| `__version__`              | `__init__.py`     | Package version                                |
| pytest, ruff, dependencies | `pyproject.toml`  | See sections 26 and 29                         |

## 15. Error Handling and Failure Management

```
GitError
 ├─ CorruptIndexError
 ├─ CorruptRepositoryError ─ ObjectNotFoundError (also FileNotFoundError)
 ├─ BranchError ─ InvalidBranchName / BranchExists / BranchNotFound / BranchConflict / CurrentBranch
 ├─ UnsafePathError
 ├─ CheckoutConflictError
 ├─ NotARepositoryError
 └─ InvalidCommitError
```

(Branch classes carry the `Error` suffix.) `cli.main` turns `GitError`, `OSError` and `ValueError` into `Error: ...` on stderr, exit 1. Any other exception shows a traceback and should be treated as a bug. "Nothing to commit" prints to stdout with exit 1. There are no retries, timeouts or logging.

Writes to objects, index, refs and HEAD go through `fileio.write_atomic` (temporary file, `fsync`, `os.replace`). The folder itself is not synced. Working-tree files are written directly. `init` is not atomic: if it is interrupted, remove the partial `.pygit`.

## 16. Security Architecture

The threat model is accidental damage and a damaged or hand-edited `.pygit`, not a hostile local user.

| Control                                                                       | State                                                                                                |
| ----------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| Typed paths cannot leave the repository or enter `.git`/`.pygit` (`repo_key`) | Implemented                                                                                          |
| Tree entry names checked when read (`check_entry_name`)                       | Implemented                                                                                          |
| Branch names cannot escape `refs/heads`                                       | Implemented                                                                                          |
| Header injection through author                                               | Implemented                                                                                          |
| Object hash verified on every load                                            | Implemented (SHA-1, no collision detection)                                                          |
| Paths stored in a hand-edited index                                           | **Partial:** not validated on load; the resulting tree is refused when read back                     |
| Symlinks                                                                      | **Partial:** links leading outside are refused or skipped; checks and writes are not one atomic step |
| Locking, signing, resource limits (huge or bomb objects)                      | Missing                                                                                              |
| Windows and macOS path edge cases (short names, Unicode normalisation)        | **Unverified** beyond the tests                                                                      |

No secrets are stored or needed. Note that `add .` will store any secret files in the folder (section 23).

## 17. Performance and Scalability

No benchmarks exist, so these are risks read from the code, not measured problems:

- `status` and folder `add` read and hash every file; there is no stat cache.
- Whole files are held in memory, and checkout also holds all backups and new contents.
- `ObjectStore.store` decompresses and verifies an existing object before skipping it.
- One loose zlib file per object; no packing or delta compression.
- `commit` rewrites every tree (unchanged ones are detected and not rewritten).

## 18. Dependency Graph

See the diagram in section 3; it has no cycles. `worktree.py` is depended on by `index.py` and `repository.py`. Runtime package dependencies: none. Development pins are in the `dev` extra: pytest (two versions, split at Python 3.10) and ruff.

## 19. Important Design Decisions

| Decision                                    | Reason                                                                                |
| ------------------------------------------- | ------------------------------------------------------------------------------------- |
| `.pygit`, not `.git`                        | **Verified** (code comment): never write into a real repository                       |
| JSON index instead of Git's binary one      | **Verified** (project decision): readable and simple; the one large format difference |
| Git-compatible object format and tree order | Lets real Git verify the output (`test_git_interop.py`)                               |
| Plan, then apply with rollback for checkout | A refusal must change nothing                                                         |
| Repository never prints                     | Keeps exit codes and output in one place and the logic testable                       |
| Stricter branch names than Git              | **Verified** (docstring): a branch is a file and may live on Windows                  |

## 20. Coding Patterns and Conventions

- Index and tree paths are relative and use `/` on every system (`index_key`, `as_posix`).
- Repository text files are UTF-8 with `\n` (`write_text_lf`); compare bytes, never translated text.
- Raise a `GitError` subclass with a message a user can act on.
- Validate before the first write.
- `from __future__ import annotations` for 3.9; 120-column lines.

## 21. Project Conventions for Future Development

- **New command:** add a method on `Repository` that returns data; add a subparser in `build_parser` and formatting in `_run`; add tests and a golden scenario; update the README and section 10.
- **New failure:** add a class in `errors.py`.
- **Anything that changes working files:** plan it with `plan_switch` and run it with `apply_switch`.
- **New metadata file:** write with `write_atomic`; if checkout changes it, include it in `metadata`.
- **New object type** (tags): subclass `GitObject` in `objects.py`. `GitObject.deserialize` returns a plain `GitObject`, so callers parse with `from_content`.
- **New configuration:** there is no config system; do not add one for a single value.

## 22. Files Worth Knowing

- Behaviour: `repository.py`; checkout safety: `worktree.py`; formats: `objects.py`.
- User-visible text: `cli.py`.
- Test safety net: `tests/conftest.py` (forces each test into a temporary folder).
- Behaviour record: `tests/golden/scenarios.py` (history of deliberate output changes) and `cli_transcripts.json`.
- Referees: `tests/test_git_*differential.py`, `tests/test_git_interop.py`.

## 23. Common Pitfalls and Gotchas

- **`pygit add .` stages everything**, including `.venv`, caches and secrets (**Verified** by running it). `.gitignore` is not read. Add files or folders by name.
- `init` does not look upwards, so running it in a sub-folder creates a nested repository.
- A hand-edited HEAD that is not `ref: refs/heads/...` is treated as detached; `commit` then fails with "'HEAD' is not a valid branch name".
- `branch -d` does not check for unmerged work, and there is no reflog. Note the commit hash first if you may want it back.
- `add` follows links that stay inside the repository and stores the target's content; the executable bit is not recorded.
- Golden tests fail on any output change. Re-record with `python tests/golden/record.py --entry main.py` and read the diff before committing.
- `Commit(timestamp=0)` is replaced by the current time (`timestamp or ...`).
- Reading a commit made by real Git drops its timezone and extra headers, so rebuilding it gives another hash.
- On Windows, write test files as bytes; text mode changes line endings and hashes.

## 24. Technical Debt and Known Limitations

| Issue                                                                                                   | Where                    | Impact and improvement                                 |
| ------------------------------------------------------------------------------------------------------- | ------------------------ | ------------------------------------------------------ |
| No ignore rules                                                                                         | `worktree.working_files` | Unwanted files staged and listed; support `.gitignore` |
| Stale "KNOWN ISSUE (audit G)" comment; the write is now atomic                                          | `Index.save`             | Misleading; delete the comment                         |
| `log` indents only the first line of a message                                                          | `cli._run`               | Indent each line                                       |
| `log` with no commits uses a bare `return`                                                              | `cli._run`               | Return 0 explicitly                                    |
| `add_file` and `add_directory` each load and save the index; `add_path` resolves the path several times | `repository.py`          | Duplication; load once per command                     |
| No locking                                                                                              | whole program            | Lost updates; add a lock file                          |
| CLI lines run in subprocesses are not counted by coverage                                               | tests                    | Coverage for `cli.py` reads 0%                         |

Missing features: merge, diff, remotes, tags, `rm`, unstage/reset, detached checkout, file modes.

## 25. Glossary

**Blob / tree / commit:** file content / folder listing / snapshot with history. **Index (staging area):** the next commit's full file list. **HEAD:** which branch is current. **Ref:** a named pointer to a commit. **Worktree:** the user's files. **Unborn branch:** named by HEAD but with no commit. **Golden transcript:** recorded CLI output compared by tests. **Differential test:** same steps in `pygit` and `git`, results compared.

## 26. Local Development Setup

Needs Python 3.9 or newer, and optionally Git. No database, services or environment file.

```
python -m venv .venv
.venv\Scripts\activate          (Windows cmd)
source .venv/Scripts/activate   (Git Bash)
source .venv/bin/activate       (Linux, macOS)
python -m pip install -e ".[dev]"
python -m pytest
```

The activation lines are **Unverified** here (standard venv usage).

## 27. Build and Deployment Architecture

`setuptools` builds from `src/`; the version comes from `__version__`. `python -m pip install .` installs the `pygit` command (**Verified** on Linux). There is no deployment, container, release automation or rollback procedure. To release: bump `__version__`, run lint and tests, check CI, tag. Publishing to PyPI would be a manual, deliberate step; the name `git-from-scratch` was unregistered when checked in December 2026 but is not reserved.

## 28. Infrastructure and Production Environment

Not applicable apart from CI (`.github/workflows/ci.yml`): a lint job, a test matrix (Ubuntu and Windows × Python 3.9-3.14) and an install check on both systems. Triggered by pushes to `main` and pull requests, with read-only permission.

## 29. Testing Architecture and Quality Assurance

412 tests (see `RESULTS.md`). `pytest` with `xfail_strict`; `ruff` for errors, imports and bug patterns. No type checker or formatter is configured.

| Layer                                      | Files                                                                                                           |
| ------------------------------------------ | --------------------------------------------------------------------------------------------------------------- |
| Objects, storage, atomic writes, integrity | `test_objects`, `test_storage`, `test_fileio`, `test_integrity`                                                 |
| Operations                                 | `test_workflow`, `test_staging_and_commits`, `test_branches`, `test_checkout`, `test_paths`, `test_refnames`    |
| Command line                               | `test_cli`, `test_cli_errors`, `test_cli_golden`, `test_portability`                                            |
| Against real Git                           | `test_git_differential`, `test_git_branches_differential`, `test_git_checkout_differential`, `test_git_interop` |
| Audit regressions                          | `test_known_bugs`                                                                                               |

Fixtures `repo` and `nested_repo` give throwaway repositories. Failures are simulated with `monkeypatch`. Add a test next to the behaviour it covers; for Git-like behaviour, prefer a differential case. **Gaps:** concurrency, a killed process, large files, non-UTF-8 names, macOS.

## 30. Development Commands and Workflows

| Command                                         | Purpose               | Verified                         |
| ----------------------------------------------- | --------------------- | -------------------------------- |
| `python -m pip install -e ".[dev]"`             | Set up                | Linux                            |
| `python -m pytest`                              | All tests             | Linux; Windows at earlier stages |
| `python -m pytest tests/test_checkout.py -q`    | One file              | Linux                            |
| `ruff check .` (`--fix`)                        | Lint                  | Linux                            |
| `python tests/golden/record.py --entry main.py` | Re-record transcripts | Linux                            |
| `python -m pip install .`                       | Normal install        | Linux                            |

There are no format, type-check, migration, seed or deploy commands.

## 31. Background Processing and Event Architecture

Not applicable: no workers, queues, schedules or events.

## 32. Observability and Monitoring

No logging or metrics. To investigate, read `.pygit/HEAD`, `.pygit/index` and the files in `refs/heads`, which are plain text. To decode an object:

```
python -c "import zlib,sys;print(zlib.decompress(open(sys.argv[1],'rb').read()))" .pygit/objects/ab/cdef...
```

## 33. Debugging and Troubleshooting

| Symptom                                     | Cause and action                                                                                                                |
| ------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------- |
| `Not a git repository`                      | No `.pygit` here or above. A demo made by an older version has its data in `.git`; rename that folder only if this tool made it |
| `Index file ... is corrupt`                 | Delete `.pygit/index`; it is rebuilt from HEAD. Staged changes are lost                                                         |
| `Object ... is corrupt`                     | Re-`add` the same content to rewrite that object, or restore from a copy                                                        |
| `Branch ... does not contain a commit hash` | Repair the ref file with a known hash                                                                                           |
| Checkout refuses                            | Commit or move the listed files                                                                                                 |
| `ImportError` in tests                      | Reinstall with `pip install -e ".[dev]"`; check files match the repository                                                      |
| Golden test differs                         | An output change, or a Python version wording difference (see `scenarios.normalise`)                                            |
| Stray `.tmp-...` files                      | A process was killed mid-write; safe to delete                                                                                  |

## 34. Known Limitations and Unresolved Questions

- **Unverified:** the GitHub Actions results (not observed while writing), macOS, network file systems, and how Windows reports a closed pipe.
- **Open:** whether the Python classes are a supported API; whether `master` should stay the default; whether `.gitignore` support is wanted.
- **Not done on purpose:** the features listed under section 24.

## 35. Future Architecture and Extension Points

Safe places to grow: ignore rules in `working_files`; `diff` on top of the three snapshots `status` already builds; `reset`/unstage by editing the index; merge using `plan_switch` for the worktree step (needs a common-ancestor search, and `history` follows first parents only).

Hard to change later: the data folder name, the index format and branch-name rules, because existing repositories depend on them. Keep `objects.py` free of file access, since hash compatibility rests on it.

## 36. Documentation Maintenance

Update this file in the same commit as the change.

| Change                           | Sections            |
| -------------------------------- | ------------------- |
| Command or output                | 10, 11, README      |
| `.pygit` layout or object format | 8, 9, 19            |
| New module or import direction   | 2, 3, 18            |
| Errors                           | 15, 33              |
| Tests, CI or tooling             | 28-30, `RESULTS.md` |

Keep diagrams to what the imports and calls actually do.
