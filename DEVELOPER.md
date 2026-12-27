# DEVELOPER.md — Git-Implementation-in-Python (Git Clone) Technical Handbook

> **Status note:** this handbook describes the original single-file version. Since then the code was split into `src/git_from_scratch/`, the data folder became `.pygit`, and the data-loss bugs in commit, branch and checkout were fixed. A full rewrite comes with the documentation stage.
>
> Written for the returning maintainer. Read this before touching the code. It explains the *why*, not just the *what*.
>
> This is a small, single-file project (`main.py`, ~500 lines), so this handbook is proportionately shorter than the author's other projects — sections that don't apply to a single-file CLI tool (frontend flow, database, external services, environment variables, etc.) are marked as not applicable rather than padded out.

---

## ⚠️ Read this first — the tool loses committed files across multiple commits

**The single most important thing to understand about this codebase: `Repository.commit()` builds each new commit's tree *entirely* from the current staging index, with no reference to the parent commit's tree, and then wipes the index to `{}` immediately after committing.** Concretely:

```
python main.py add file1.txt
python main.py commit -m "first"       # tree = {file1.txt}
python main.py add file2.txt
python main.py commit -m "second"      # tree = {file2.txt}  ← file1.txt is GONE, even though it was never deleted
```

Real Git's index persists across commits and always represents "the full next snapshot," carrying forward everything from the previous commit plus whatever's changed. Here, because `save_index({})` runs at the end of every successful `commit()` (and again after every `checkout()`), **the only way to use this tool without silently losing files from history is to re-`add` the entire working directory before every single commit** (e.g., always `python main.py add .`-equivalent, never just the one or two files you actually changed). This isn't a cosmetic bug — it breaks the core "commits are cumulative snapshots" guarantee that defines what a version control system is for. See [§10](#10-business-logic) and [§23 Common Pitfalls](#23-common-pitfalls) for the full mechanics and the fix.

---

## 1. Project Overview

**Git-Implementation-in-Python** is a from-scratch, educational reimplementation of Git's core internals in a single Python file. It is not a wrapper around the real `git` binary — it implements its own content-addressable object store, its own tree/commit object model, its own branch refs, and its own working-directory checkout logic, all using the same conceptual building blocks as real Git (SHA-1 content hashing, zlib-compressed loose objects, a `.git`-shaped directory layout) but with its own simplified index format (JSON instead of Git's binary index) and its own (buggy — see above) commit-snapshot semantics.

**Primary purpose:** almost certainly a learning/teaching project — the kind of exercise commonly used to understand "how does Git actually work under the hood" by rebuilding its object model (blobs, trees, commits, content-addressing via hashing, branches-as-pointer-files) from first principles, rather than a tool meant to replace `git` for real work.

**Major capabilities:**
- `init` — create a `.git`-shaped repository structure.
- `add <path>...` — stage one or more files or directories (recursively) into a JSON-based staging index.
- `commit -m <message> [--author ...]` — snapshot the current index into a tree object, wrap it in a commit object, and advance the current branch's ref to point at it.
- `checkout <branch> [-b]` — switch branches (optionally creating one), rewriting the working directory to match the target branch's last commit.
- `branch [<name>] [-d]` — list, create, or delete branches.
- `log [-n <count>]` — walk first-parent history from the current branch's tip.
- `status` — show staged/unstaged/untracked/deleted files relative to the last commit and the working directory.

**Overall architecture:** a single Python module with no external dependencies beyond the standard library (`hashlib`, `zlib`, `json`, `pathlib`, `argparse`, `time`). Four small classes model Git's object types (`GitObject` base, `Blob`, `Tree`, `Commit`), and one `Repository` class holds essentially all the operational logic (staging, committing, checkout, branch management, status, logging) plus direct filesystem I/O against a `.git/`-shaped directory. A thin `argparse`-based `main()` function is the only entry point.

**Technologies used:** pure Python 3 standard library — no third-party packages, no build step, no package manager config (`main.py` is meant to be run directly, e.g. `python3 main.py <command>`).

**High-level design philosophy:** favor directly mirroring Git's real on-disk object model (SHA-1 hashing of a `"<type> <size>\0<content>"` header, zlib-compressed loose objects, `refs/heads/<branch>` files, a `HEAD` file pointing at a ref) over building a more abstracted or database-backed version-control tool — the goal is clearly to demonstrate understanding of Git's internals, not to optimize for developer ergonomics or production-grade correctness. The staging-index and commit-snapshot logic is the one area where the implementation diverges from Git's real semantics in a way that matters (see the alert above) rather than just being a simplified analog of it.

---

## 2. Repository Structure

```
Git-Implementation-in-Python/
├── README.md      # One line: "Git-Implementation-in-Python - A simple Git clone!"
└── main.py         # The entire application: object model + Repository + CLI
```

There is no further internal structure to document — this is intentionally a single-file project. If this project grows, the natural next step (see [§21](#21-project-conventions-for-future-development)) would be splitting `main.py` into `objects.py` (the `GitObject`/`Blob`/`Tree`/`Commit` classes), `repository.py` (the `Repository` class), and `cli.py` (the `argparse` wiring) — but as it stands, everything lives in one place and that's an appropriate scale decision for a project this size.

**At runtime**, running `python main.py init` inside a directory creates:
```
.git/
├── HEAD                  # "ref: refs/heads/master\n"
├── index                 # JSON: {"path/to/file": "<blob-sha1>", ...} — the staging area
├── objects/
│   └── <first 2 hex chars>/<remaining 38 hex chars>   # zlib-compressed loose objects, Git-style sharded storage
└── refs/
    └── heads/
        └── <branch-name>   # a file containing a single commit hash — the branch pointer
```
This mirrors real Git's on-disk layout closely (same two-character sharding for object directories, same `refs/heads/<name>` branch-pointer-as-a-file convention, same `HEAD` "symbolic ref" text format) — a deliberate and effective teaching choice, since it means the internal state is genuinely inspectable with plain shell tools (`cat .git/HEAD`, `ls .git/objects`, etc.) exactly as it would be with real Git.

**Not Git-file-format compatible**, though, despite the visual similarity: real `git cat-file`/`git log`/etc. would **not** be able to read objects created by this tool. The two concrete incompatibilities: (1) Tree entries here are sorted by `(mode, name, hash)` as Python tuples — since `"100644"` sorts before `"40000"` as strings, **every file entry sorts before every directory entry in a tree, regardless of name**, which is different from real Git's name-based tree ordering; and (2) the staging index is a simple JSON dictionary, not Git's actual binary index format. Both are internally consistent (this tool can always read what it itself wrote) but neither is interchangeable with a real Git installation.

---

## 3. Architecture Overview

```mermaid
graph TB
    CLI["main() — argparse CLI"]
    Repo["Repository — all operational logic + filesystem I/O"]
    Objects["GitObject / Blob / Tree / Commit — data model + (de)serialization"]
    FS[(".git/ on disk<br/>objects, refs/heads, HEAD, index")]

    CLI -->|dispatches one subcommand| Repo
    Repo -->|creates/reads| Objects
    Objects -->|hash() / serialize() / deserialize()| Repo
    Repo -->|reads/writes files directly| FS
```

**Major layers:** two, cleanly separated — the **object model** (`GitObject` and its three subclasses), which knows nothing about the filesystem and is purely responsible for turning structured data into Git's hash-and-serialize format and back; and the **`Repository`** class, which owns every filesystem interaction (`.git/` layout, reading/writing object files, the JSON index, branch ref files) and every higher-level Git operation (`add`, `commit`, `checkout`, `branch`, `log`, `status`). The CLI (`main()`) is a thin dispatch layer with no logic of its own beyond argument parsing and routing to `Repository` methods.

**Dependency direction:** `main() → Repository → GitObject (and subclasses)`, never reversed — `GitObject`/`Blob`/`Tree`/`Commit` have zero knowledge of `Repository` or the CLI, which is exactly the separation you'd want if this were ever split into multiple files.

**Important abstraction — content-addressable storage:** every object (blob, tree, or commit) is identified purely by the SHA-1 hash of its own serialized content (`GitObject.hash()`), and `Repository.store_object()` only writes to disk `if not obj_file.exists()` — meaning **identical content is automatically deduplicated** across the whole object store, exactly matching real Git's core design principle. This is correctly and cleanly implemented; it's the part of the codebase that most faithfully captures "how Git actually works."

---

## 4. Execution Flow

There is one entry point: `main()`, called unconditionally at the bottom of the file (see [§23 Common Pitfalls](#23-common-pitfalls) for why this specific detail matters). It:
1. Builds an `argparse` parser with one subparser per command (`init`, `add`, `commit`, `checkout`, `branch`, `log`, `status`).
2. If no subcommand is given, prints help and exits.
3. Otherwise, instantiates `Repository()` (always rooted at the current working directory — there's no way to point it at a different path via the CLI) and dispatches to the matching method, with a **repeated `if not repo.git_dir.exists(): print("Not a git repository"); return` guard duplicated in every branch except `init`** (see [§20 Coding Patterns](#20-coding-patterns)).
4. Wraps the whole dispatch in a single `try/except Exception as e: print(f"Error: {e}"); sys.exit(1)` — every command shares this one generic error-handling path; there's no command-specific error messaging beyond what each method already prints itself before raising (most methods print their own errors and return `None` rather than raising, so this top-level catch mostly only fires for genuinely unexpected exceptions).

---

## 5. Request Lifecycle

Not applicable in the web/API sense — there's no server, no request/response cycle, and no network layer. The closest analog is the **command lifecycle** described in [§4](#4-execution-flow): CLI argument parsing → repository-existence guard → one `Repository` method call → direct filesystem mutation → printed output.

---

## 6. Frontend Flow

Not applicable — this is a command-line tool with no UI beyond `print()` output.

---

## 7. Authentication & Authorization

Not applicable — this is a local, single-user CLI tool operating directly on the filesystem with the permissions of whoever runs it. There is no concept of identity beyond the free-text `--author` string attached to a commit (defaulting to `"Git-Implementation-in-Python user <user@Git-Implementation-in-Python.com>"`), which is **not verified or authenticated in any way** — exactly like real Git's `user.name`/`user.email` config, this is purely a label, not a security boundary.

---

## 8. Database Documentation

Not a database in the traditional sense, but the `.git/` directory *is* this tool's entire persistence layer, so it's documented here in that spirit:

```mermaid
erDiagram
    BLOB {
        string sha1_hash PK "content-addressed"
        bytes content "raw file bytes"
    }
    TREE {
        string sha1_hash PK
        array entries "list of (mode, name, child_hash)"
    }
    COMMIT {
        string sha1_hash PK
        string tree_hash FK
        array parent_hashes FK "0, 1 (normal), or theoretically more"
        string author
        string committer
        number timestamp
        string message
    }
    BRANCH_REF {
        string name PK "filename under refs/heads/"
        string commit_hash FK
    }
    HEAD {
        string ref_target "ref: refs/heads/<branch>"
    }
    INDEX {
        string file_path PK
        string blob_hash FK
    }

    TREE ||--o{ TREE : "may reference (subdirectory)"
    TREE ||--o{ BLOB : "may reference (file)"
    COMMIT ||--|| TREE : "snapshots"
    COMMIT ||--o{ COMMIT : "parent(s) of"
    BRANCH_REF ||--|| COMMIT : "points to"
    HEAD ||--|| BRANCH_REF : "points to (when not detached)"
    INDEX ||--o{ BLOB : "stages"
```

**Why the index is JSON instead of Git's real binary format:** simplicity and inspectability — a JSON file mapping `path → blob hash` is trivial to read, debug, and reason about, at the cost of not being Git-compatible and (as covered in the alert at the top) not correctly modeling "the next snapshot," since it's never seeded from the parent commit's tree.

**Why trees can nest (files vs. subtrees, mode `100644` vs. `40000`):** this is the standard Git approach to representing directory hierarchies as a tree of tree objects, each pointing to either blobs (files) or further trees (subdirectories) — correctly implemented here via `create_tree_from_index`'s recursive grouping of index paths by directory.

**No support for symlinks, executable files, or submodules** — only mode `100644` (regular file) and `40000` (directory) are ever produced; Git's other modes (`100755` executable, `120000` symlink, `160000` submodule) don't exist in this model.

---

## 9. API Documentation

Not applicable in the network-API sense. The "API" here is the CLI surface, which doubles as `Repository`'s public method contract — documented command-by-command:

### `init`
Creates `.git/{objects,refs/heads}`, writes `HEAD` pointing at `refs/heads/master`, and writes an empty JSON index. Refuses (returns `False`, prints "Repository already exists") if `.git/` already exists — it does not offer to reinitialize.

### `add <paths>...`
Dispatches per-path to `add_file` (single file: read bytes → `Blob` → hash → store → record in index) or `add_directory` (recursive `rglob("*")`, skipping any path containing a `.git` or `.pygit` component, staging every file found). Both write the same `blob_hash → index[path]` shape; there's no diffing against the currently-committed version before staging — every `add` re-hashes and re-records, relying on `store_object`'s existence check to avoid redundant disk writes for unchanged content.

### `commit -m <message> [--author <name/email>]`
Builds a tree purely from the current index (see the alert at the top for why this is the tool's central flaw), compares it against the parent commit's tree to detect a genuine no-op ("nothing to commit, working tree clean"), creates and stores a `Commit` object with the current branch's tip as its (sole) parent, advances the branch ref, and **clears the index**.

### `checkout <branch> [-b]`
See [§10](#10-business-logic) for the full mechanics, including the working-directory-destruction behavior that differs sharply from real Git's "refuse to switch if it would discard uncommitted changes" safety check.

### `branch [<name>] [-d]`
With no arguments, lists all branches (marking the current one with `*`). With a name, creates a new branch ref pointing at the current branch's tip (does **not** switch to it — matching real Git's `git branch <name>` semantics correctly). With `-d`, deletes a branch ref file outright, with **no check that the branch isn't the one currently checked out** (see [§23](#23-common-pitfalls)).

### `log [-n <count>]`
Walks `commit.parent_hashes[0]` (first-parent only — there's no merge-commit concept, so this is a simple linear walk) up to `max_count` times, printing hash/author/date/message for each.

### `status`
Three-way comparison between the working directory's current file hashes, the staging index, and the last commit's tree (rebuilt via `build_index_from_tree`) — classifies every path into staged (new/modified), unstaged-modified, untracked, or deleted. This is a genuinely correct and reasonably complete implementation of Git's `status` concept, done from scratch.

---

## 10. Business Logic

**The core "business rule" of this entire tool is: what does a commit actually contain?** As detailed in the alert at the top, the answer here is "exactly and only whatever is currently staged in the index" — with **no inheritance from the parent commit's tree**. This is the one place where the implementation's simplification crosses from "reasonable teaching shortcut" into "doesn't actually do what a version control tool needs to do." A correct implementation would need one of:
- Seed a fresh index from the current `HEAD` commit's tree at `checkout` time (so the index always starts as "everything in the checked-out commit"), and/or
- Have `create_tree_from_index` **merge** the current index's staged changes on top of the parent commit's tree (rather than using the index as the sole, complete source of truth for the new tree), and/or
- Simply not clear the index after `commit()`/`checkout()`, so it naturally continues to reflect "everything currently tracked."

Any of these would restore the expected "commits are cumulative, not additive-only-since-last-commit" property.

**`checkout`'s working-directory handling is a second, related design gap:** it unconditionally deletes every file tracked by the previous branch's tree and overwrites with the target branch's tree contents, with **no check for uncommitted local modifications first**. Real Git refuses to switch branches (with an error like "Your local changes... would be overwritten by checkout") if doing so would silently discard uncommitted work. This tool has no equivalent safety check — see [§23](#23-common-pitfalls) for the concrete risk this creates.

**Deliberate, reasonable simplifications (not bugs) worth knowing:**
- One shared `timestamp` per commit (no separate author-time vs. commit-time) — real Git tracks these independently (relevant for rebase/cherry-pick scenarios), but for a from-scratch educational clone with no rebase/amend support, a single timestamp is a sensible simplification.
- No merge commits, no `merge`/`rebase`/`cherry-pick` commands — `log` only ever needs to follow a single `parent_hashes[0]`, which is why it never needs to handle branching history.
- No `.gitignore` support — `add_directory` only excludes `.git`/`.pygit` path components by hardcoded name.

---

## 11. Data Flow

**Example: `python main.py add file.txt` → `python main.py commit -m "..."`**

```
File bytes on disk
    ↓ read_bytes()
Blob(content)                         # in-memory object
    ↓ .hash() → SHA-1 of "blob <size>\0<content>"
blob_hash                             # content address
    ↓ .serialize() → zlib-compress(header + content)
.git/objects/<xx>/<...>               # written to disk, deduplicated by store_object()
    ↓
index["file.txt"] = blob_hash         # .git/index (JSON) updated
    ↓ (on commit)
create_tree_from_index(): groups index paths by directory, recursively builds Tree objects
    ↓
tree_hash                             # stored the same way as a blob (hash → zlib → object file)
    ↓
Commit(tree_hash, parent_hashes=[previous tip], author, committer, message)
    ↓
commit_hash stored the same way
    ↓
refs/heads/<branch> overwritten with commit_hash
    ↓
.git/index reset to {}                # ⚠ see the alert — this is where files not re-added get lost next time
```

**Example: `python main.py checkout other-branch`**
```
Read current branch's tip commit → its tree → recursively list every file path it contains (files_to_clear)
    ↓
Delete every file in files_to_clear from the working directory (NO safety check for uncommitted changes)
    ↓
HEAD rewritten to point at refs/heads/other-branch
    ↓
Read other-branch's tip commit → its tree → recursively write every blob to the correct path (restore_tree)
    ↓
.git/index reset to {}
```

---

## 12. State Management

Not applicable in the application-state sense — this is a stateless-between-invocations CLI tool. All "state" is the `.git/` directory on disk: the JSON index (staging area), the object store (immutable, content-addressed, append-only in practice since objects are never deleted), and the branch ref files (the only genuinely *mutable* pointers in the whole system — everything else is either write-once (objects) or a simple text pointer (`HEAD`, branch refs)).

---

## 13. External Services

None. Zero third-party dependencies, zero network calls, zero cloud services — the entire tool is Python standard library operating on the local filesystem.

---

## 14. Environment Variables

None. There is no configuration beyond CLI arguments; author identity defaults to a hardcoded string (`"Git-Implementation-in-Python user <user@Git-Implementation-in-Python.com>"`) rather than reading from an environment variable or a config file (real Git reads `user.name`/`user.email` from `.gitconfig`) — worth noting as a possible small enhancement (see [§21](#21-project-conventions-for-future-development)) rather than a defect, since a fully working `--author` CLI override already exists.

---

## 15. Error Handling

**Two tiers:** most `Repository` methods **print a message and return `None`/`False`** for expected, "user did something reasonable but currently invalid" situations (e.g., "Not a git repository", "Repository already exists", "Branch 'x' not found", "nothing to commit, working tree clean") — these are handled gracefully and don't propagate as exceptions. Genuinely unexpected failures (a missing/corrupt object file, a malformed tree during parsing) **do** raise exceptions (`FileNotFoundError`, generic `Exception`), which are caught only at the very top of `main()` by one blanket `try/except Exception as e: print(f"Error: {e}")`, losing any stack trace or specific context about which operation failed.

**A few methods swallow exceptions silently and substitute an empty/default value** rather than surfacing them — e.g., `checkout`'s `except Exception: files_to_clear = set()` around the previous-branch tree-walk, and `get_files_from_tree_recursive`/`build_index_from_tree`'s `except Exception as e: print(f"Warning: ...")` (a print, not a raise, so a corrupted tree object degrades to "fewer files than expected" rather than a hard failure). This is a reasonable defensive choice for a `status`/`checkout` command that shouldn't be totally unusable just because one historical object is unreadable, but it does mean data-integrity problems can go unnoticed longer than they would with a stricter fail-fast approach.

> **Note:** this section is purely about software error-handling architecture and does not touch personal well-being topics.

---

## 16. Security

Not a meaningful attack surface in the traditional sense — this is a local CLI tool with no network exposure, no authentication, and no multi-user concerns. The only things worth noting:
- **No path-traversal protection** on `add <path>` — a path like `../../../etc/passwd` would be read and staged exactly as any other file, since `add_file`/`add_directory` do no containment checking relative to the repository root. Not a meaningful risk for a local single-user tool run intentionally by its own operator, but worth knowing if this were ever extended to accept untrusted input (e.g., a hypothetical future web wrapper).
- **`--author` is an unauthenticated free-text field**, exactly like real Git — anyone can commit as anyone. This matches Git's real-world behavior and isn't a defect specific to this tool.

---

## 17. Performance Considerations

**`Tree.add_entry()` fully re-serializes and re-sorts all entries on every single call** (`create_tree_recursive` calls it once per file/subdirectory while building a tree) — O(n log n) work repeated n times, giving O(n² log n) for building one tree with n entries. Irrelevant at the scale this tool would realistically be used at (a handful to a few hundred files), but would be the first thing to optimize (e.g., build the entries list first, sort once, then construct the `Tree`) if it were ever used on a large repository.

**No packfiles/compression across objects** — every object is stored as its own individually zlib-compressed file, exactly like real Git's "loose object" format with no packing step. This is a correct implementation of *one* of Git's two storage strategies (loose objects) but doesn't implement the other (packfiles), meaning storage efficiency would degrade linearly with commit count on a real, long-lived repository — a completely reasonable scope cut for an educational project.

---

## 18. Dependency Graph

```mermaid
graph TD
    main["main() (CLI)"] --> Repository
    Repository --> GitObject
    Repository --> Blob
    Repository --> Tree
    Repository --> Commit
    Blob --> GitObject
    Tree --> GitObject
    Commit --> GitObject
```

Everything is a single file with a simple, shallow inheritance hierarchy (`Blob`/`Tree`/`Commit` all extend `GitObject`) and one aggregating class (`Repository`) that uses all three. There is no circular dependency risk and nothing meaningfully "tightly coupled" beyond what's inherent to the domain (a `Repository` necessarily needs to know about all three object types).

---

## 19. Important Design Decisions

- **Mirroring Git's real on-disk layout (sharded object directories, `refs/heads/<name>` files, a text `HEAD` file) rather than inventing a simpler custom format.** *Inferred, high confidence, given the project's evident teaching purpose.* This makes the internal state directly inspectable with everyday shell tools, which is valuable for learning/demonstration even though it means reimplementing some of Git's more fiddly conventions (like the two-character object-directory sharding) that a purely custom design wouldn't need.
- **JSON for the staging index instead of Git's real binary index format.** *Inferred, high confidence.* Trades Git-compatibility for simplicity and human-readability — a reasonable trade for an educational clone, though it's also the file most directly implicated in the tool's central bug (see the alert at the top), since a JSON dict with no persistence-across-commits logic is what makes "the index is the sole source of truth for the next tree, with nothing carried forward" so easy to end up with by construction.
- **First-parent-only commit walking, no merge support.** *Inferred, high confidence, from the complete absence of any merge-related code.* A deliberate scope cut — supporting merges would require diff/three-way-merge logic that's a substantially larger undertaking than the rest of this tool.
- **A single shared timestamp per commit rather than independent author/committer times.** *Inferred, high confidence.* Reasonable given there's no amend/rebase/cherry-pick functionality that would ever need to distinguish "when was this content originally authored" from "when was this commit object created."

---

## 20. Coding Patterns

**The "not a git repository" guard is duplicated verbatim in every command branch of `main()` except `init`:**
```python
if not repo.git_dir.exists():
    print("Not a git repository")
    return
```
Repeated five times. A small, easy consolidation (e.g., a decorator, or a single check performed once before the `if/elif` chain for every command except `init`) would remove this duplication — worth doing if `main()` grows any further.

**`Repository` methods consistently `print()` their own success/failure messages** rather than returning a status object/enum for the CLI layer to format — meaning the `Repository` class is not cleanly separable from CLI concerns (you couldn't easily reuse it as a library in, say, a GUI or web wrapper without it printing to stdout along the way). Worth keeping in mind if this project's classes are ever imported elsewhere — see [§21](#21-project-conventions-for-future-development) and [§23](#23-common-pitfalls) regarding the `main()`-runs-on-import issue, which compounds this.

**Object (de)serialization is symmetric and self-contained per class** (`Blob`/`Tree`/`Commit` each know how to turn themselves into bytes and parse themselves back from bytes) — a clean, consistent pattern that any new object type (e.g., an annotated `Tag` object, if ever added) should follow exactly.

---

## 21. Project Conventions for Future Development

- **Fix the index/commit-snapshot bug first** (see the alert at the top) before adding any new feature — every other command's correctness (`status`, `checkout`, `log`) implicitly depends on commits actually containing what they should.
- **If splitting into multiple files:** `objects.py` (`GitObject`/`Blob`/`Tree`/`Commit`), `repository.py` (`Repository`), `cli.py` (`argparse` + `main()`) is the natural seam, matching the dependency graph in [§18](#18-dependency-graph).
- **Guard the `main()` call** with `if __name__ == "__main__": main()` before this module is ever imported anywhere else (tests, a future library use, a wrapper script) — see [§23](#23-common-pitfalls).
- **New commands** should follow the existing pattern exactly: an `argparse` subparser in `main()`, a repository-existence guard (or a shared helper that removes the current duplication — see [§20](#20-coding-patterns)), and a corresponding `Repository` method that both performs the operation and prints its own user-facing status messages.
- **Before adding `merge`, `reset`, `diff`, or `.gitignore` support** (the most obvious "real Git" features currently missing), fix the staging-index lifecycle bug first — several of these features (especially `reset` and `diff`) would be meaningless or actively confusing to implement on top of an index that doesn't correctly represent "everything currently tracked."
- **If adding a `checkout` safety check** (refusing to switch branches with uncommitted changes, matching real Git): compare `status()`'s working-directory-vs-last-commit logic against the target branch before deleting anything, and abort with a clear message if there would be data loss — this reuses logic that already exists in `status()`.

---

## 22. Files Worth Knowing

There is only one source file, `main.py` — everything is worth knowing. Within it, in order of importance to a returning maintainer:
- **`Repository.commit()` and `Repository.create_tree_from_index()`** — where the central bug lives; understand these two together before anything else.
- **`Repository.checkout()` and `restore_working_directory()`** — where the no-safety-check working-directory destruction happens.
- **`GitObject.hash()`/`serialize()`/`deserialize()`** — the foundation everything else builds on; correctly implemented and a good reference for how the rest of the object model should behave.

---

## 23. Common Pitfalls

- **Files silently disappear from history if you don't re-`add` everything before every commit.** See the alert at the top — this is not an edge case, it's the default behavior for any workflow where a user stages and commits incrementally (which is the normal way anyone would expect to use a version control tool).
- **`checkout` will destroy uncommitted changes with no warning.** Switching branches deletes every file tracked by the current branch's tree and overwrites with the target branch's content — if you have unsaved edits to a tracked file and haven't committed them, `checkout` will silently discard them.
- **`main()` runs immediately on import, with no `if __name__ == "__main__":` guard.** If you ever `import main` from a test file or another script, it will immediately attempt to parse `sys.argv` (whatever the importing process's argv happens to be) and execute a command — likely to error out or behave unpredictably, and definitely not what a test suite importing `Repository`/`GitObject`/etc. for unit testing would want.
- **`branch -d` will delete the currently checked-out branch with no protection.** Doing so leaves `HEAD` pointing at a now-nonexistent ref file; subsequent `log`/`status` calls will behave as if there's no history at all (`get_branch_commit` returns `None` for a missing ref file), even though the commits themselves still exist in the object store and are still reachable by re-creating the branch ref manually.
- **`checkout`'s `previous_commit_hash` variable is assigned inside a `try` block but read outside it.** If `get_branch_commit()` itself were ever to raise (it currently just reads a file and rarely would, but this is fragile by construction), the variable would never be bound, and the code path checking `if previous_commit_hash:` further down would raise a `NameError` rather than the intended graceful fallback. Worth hardening (initialize the variable to `None` before the `try` block) even though it's unlikely to trigger today.
- **`add_directory`'s "already up to date" message is misleading.** It only prints when the directory contains zero files at all (an empty directory), not when the directory's *content* is unchanged since the last `add` — re-adding a directory full of unmodified files will still report `"Added N files"`, even though nothing actually changed on disk (deduplication still happens correctly at the object-storage level via `store_object`; only the printed message is inaccurate).

---

## 24. Technical Debt

- **The staging-index lifecycle bug is the top item** — see the alert at the top of this document and [§10](#10-business-logic) for the concrete fix options.
- **Missing `checkout` safety check** for uncommitted changes — a real risk of silent data loss for anyone using this tool on real work rather than as a pure learning exercise.
- **No guard against deleting the current branch** (`branch -d`).
- **`main()` not guarded by `if __name__ == "__main__":`** — a small, quick fix that would make this module safely importable/testable.
- **Duplicated "not a git repository" guard** across every command branch in `main()` — a minor readability/maintenance cost, easy to consolidate.
- **No automated tests** — for a project whose entire value is "correctly reimplementing Git's semantics," this is the area where tests would have the highest payoff: even a small test suite exercising the add → commit → add → commit → checkout sequence would have caught the central staging-index bug immediately.

---

## 25. Glossary

- **Blob** — a Git object representing raw file content, addressed by the SHA-1 hash of `"blob <size>\0<content>"`.
- **Tree** — a Git object representing a directory listing: an ordered set of `(mode, name, child-object-hash)` entries, where a child can be a blob (file, mode `100644`) or another tree (subdirectory, mode `40000`).
- **Commit** — a Git object pointing at one tree (a full snapshot) plus zero or more parent commits, an author/committer/timestamp, and a message.
- **Loose object** — an individually zlib-compressed object file stored under `.git/objects/<first-2-hex>/<remaining-38-hex>`, as opposed to Git's other storage strategy (packfiles), which this tool doesn't implement.
- **Index / staging area** — the intermediate JSON file (`.git/index` here; a binary format in real Git) recording which blob hash is currently staged for each path, used to build the tree for the next commit.
- **Ref** — a named pointer to a commit; here, a plain text file under `.git/refs/heads/<branch-name>` containing a commit hash, exactly mirroring real Git's convention.
- **Detached state / first-parent walk** — this tool's `log` only ever follows `parent_hashes[0]`, since there are no merge commits (which would have more than one parent) to navigate.

---
