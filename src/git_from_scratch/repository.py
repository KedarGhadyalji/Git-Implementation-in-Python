"""Repository operations: add, commit, branch, checkout, status, history.

Methods return data (or raise); they never print. Formatting is the job of
:mod:`git_from_scratch.cli`.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path, PurePath
from typing import Dict, Iterator, List, Optional, Set, Tuple

from .errors import (
    BranchConflictError,
    BranchExistsError,
    BranchNotFoundError,
    CurrentBranchError,
    CorruptRepositoryError,
    InvalidCommitError,
    NotARepositoryError,
)
from .index import Index, read_tree, write_tree
from .objects import Blob, Commit, GitObject, Tree
from .refnames import validate_branch_name
from .storage import ObjectStore, write_text_lf
from .worktree import (
    METADATA_DIR,
    apply_switch,
    drop_clashes,
    plan_switch,
    repo_key,
    working_files,
)

DEFAULT_AUTHOR = "Git-Implementation-in-Python User <user@Git-Implementation-in-Python.com>"


def index_key(path: PurePath, root: PurePath) -> str:
    """The index/tree form of a path inside the repository: relative to *root*,
    always with forward slashes. (``str(path)`` would use backslashes on Windows,
    but trees are split on ``/``.)"""
    return path.relative_to(root).as_posix()


def normalise_separators(path: str) -> str:
    """Turn the operating system's separator in a typed path into ``/``.

    A no-op on POSIX, where a backslash is an ordinary filename character.
    """
    for sep in (os.sep, os.altsep):
        if sep and sep != "/":
            path = path.replace(sep, "/")
    return path


class CheckoutOutcome(Enum):
    SWITCHED = "switched"
    CREATED_AND_SWITCHED = "created_and_switched"
    NOT_FOUND = "not_found"
    NO_COMMITS = "no_commits"


@dataclass(frozen=True)
class AddResult:
    """What ``add_path`` did.

    kind "file":      one file staged.
    kind "directory": *count* files staged, *removed* tracked files un-staged
                      because they no longer exist below that directory.
    kind "removed":   the path no longer exists; *removed* tracked entries were
                      dropped from the index (a staged deletion).
    """

    kind: str  # "file" | "directory" | "removed"
    path: str
    count: int
    removed: int = 0


@dataclass
class StatusReport:
    branch: str
    staged: List[Tuple[str, str]] = field(default_factory=list)  # (label, path)
    unstaged: List[str] = field(default_factory=list)
    untracked: List[str] = field(default_factory=list)
    deleted: List[str] = field(default_factory=list)

    @property
    def is_clean(self) -> bool:
        return not (self.staged or self.unstaged or self.untracked or self.deleted)


class Repository:
    def __init__(self, path: str | Path = "."):
        self.path = Path(path).resolve()
        # deliberately not ".git": a real Git repository is never written to
        self.git_dir = self.path / METADATA_DIR

        # .pygit/objects
        self.objects_dir = self.git_dir / "objects"

        # .pygit/refs
        self.ref_dir = self.git_dir / "refs"
        self.heads_dir = self.ref_dir / "heads"

        # HEAD file
        self.head_file = self.git_dir / "HEAD"

        # .pygit/index
        self.index_file = self.git_dir / "index"

        self.store = ObjectStore(self.objects_dir)
        self.index = Index(self.index_file)

    @classmethod
    def discover(cls, start: str | Path = ".") -> Repository:
        """The repository containing *start*, looking upwards like Git does."""
        here = Path(start).resolve()
        for folder in (here, *here.parents):
            if (folder / METADATA_DIR).is_dir():
                return cls(folder)
        raise NotARepositoryError("Not a git repository")

    @property
    def exists(self) -> bool:
        return self.git_dir.exists()

    def init(self) -> bool:
        """Create the repository layout. Returns False if one already exists."""
        if self.git_dir.exists():
            return False

        # create directories
        self.git_dir.mkdir()
        self.objects_dir.mkdir()
        self.ref_dir.mkdir()
        self.heads_dir.mkdir()

        # create initial HEAD pointing to a branch
        write_text_lf(self.head_file, "ref: refs/heads/master\n")

        self.save_index({})

        return True

    # ------------------------------------------------------- object plumbing
    def store_object(self, obj: GitObject) -> str:
        return self.store.store(obj)

    def load_object(self, obj_hash: str) -> GitObject:
        return self.store.load(obj_hash)

    def load_index(self) -> Dict[str, str]:
        """The staged snapshot. A missing index file is rebuilt from HEAD's tree
        (nothing is written until the next add/commit/checkout saves it)."""
        if not self.index.exists():
            commit_hash = self.head_commit()
            if commit_hash:
                commit = Commit.from_content(self.load_object(commit_hash).content)
                if commit.tree_hash:
                    return self.build_index_from_tree(commit.tree_hash)
            return {}
        return self.index.load()

    def save_index(self, index: Dict[str, str]) -> None:
        self.index.save(index)

    def build_index_from_tree(self, tree_hash: str, prefix: str = "") -> Dict[str, str]:
        return read_tree(self.store, tree_hash, prefix)

    def create_tree_from_index(self) -> str:
        return write_tree(self.store, self.load_index())

    # --------------------------------------------------------------- staging
    def add_file(self, path: str) -> None:
        key = repo_key(self.path, normalise_separators(path))
        full_path = self.path / key
        if not full_path.exists():
            raise FileNotFoundError(f"Path {path} not found")
        # Read the file content
        content = full_path.read_bytes()
        # Create BLOB object from the content
        blob = Blob(content)
        # store the blob object in database (.pygit/objects)
        blob_hash = self.store_object(blob)
        # Update index to include the file
        index = self.load_index()
        drop_clashes(index, key)
        index[key] = blob_hash
        self.save_index(index)

    def add_directory(self, path: str) -> Tuple[int, int]:
        """Stage every file below *path* and drop index entries below it whose
        files are gone. Returns ``(staged, removed)``."""
        key = repo_key(self.path, normalise_separators(path))
        full_path = self.path / key
        if not full_path.exists():
            raise FileNotFoundError(f"Directory {path} not found")
        if not full_path.is_dir():
            raise ValueError(f"{path} is not a directory")
        index = self.load_index()
        added_count = 0
        seen: Set[str] = set()
        # recursively traverse the directory
        for file_path in working_files(self.path, full_path):
            blob_hash = self.store_object(Blob(file_path.read_bytes()))
            rel_path = index_key(file_path, self.path)
            seen.add(rel_path)
            if index.get(rel_path) != blob_hash:  # count only real changes
                drop_clashes(index, rel_path)
                index[rel_path] = blob_hash
                added_count += 1

        # stage deletions: tracked files below this directory that are gone
        prefix = key + "/" if key else ""
        gone = [k for k in index if k.startswith(prefix) and k not in seen]
        for key in gone:
            del index[key]

        self.save_index(index)
        return added_count, len(gone)

    def add_path(self, path: str) -> AddResult:
        full_path = self.path / repo_key(self.path, normalise_separators(path))

        if not full_path.exists():
            removed = self._stage_removal(path)
            if removed == 0:
                raise FileNotFoundError(f"Path {path} not found")
            return AddResult("removed", path, 0, removed)

        if full_path.is_file():
            self.add_file(path)
            return AddResult("file", path, 1)
        elif full_path.is_dir():
            added, removed = self.add_directory(path)
            return AddResult("directory", path, added, removed)
        else:
            raise ValueError(f"{path} is neither a file nor a directory")

    def _stage_removal(self, path: str) -> int:
        """Drop tracked entries for a path that no longer exists on disk.

        Matches the file itself or, if it was a directory, everything below it.
        Returns how many index entries were removed.
        """
        key = repo_key(self.path, normalise_separators(path))
        prefix = key + "/"
        index = self.load_index()
        doomed = [k for k in index if k == key or k.startswith(prefix)]
        for k in doomed:
            del index[k]
        if doomed:
            self.save_index(index)
        return len(doomed)

    # ------------------------------------------------------------------ refs
    def get_current_branch(self) -> str:
        if not self.head_file.exists():
            return "master"

        head_content = self.head_file.read_text(encoding="utf-8").strip()
        if head_content.startswith("ref: refs/heads/"):
            return head_content[16:]

        return "HEAD"  # detached HEAD

    def get_branch_commit(self, current_branch: str) -> Optional[str]:
        branch_file = self.heads_dir / current_branch

        if branch_file.is_file():
            value = branch_file.read_text(encoding="utf-8").strip()
            if not re.fullmatch(r"[0-9a-f]{40}", value):
                raise CorruptRepositoryError(
                    f"Branch {current_branch!r} does not contain a commit hash"
                )
            return value

        return None

    def set_branch_commit(self, current_branch: str, commit_hash: str) -> None:
        """Point a branch at a commit. This is the only place a branch file is
        written, so the name is validated here: no caller, and no tampered HEAD,
        can make it write outside refs/heads."""
        validate_branch_name(current_branch)
        branch_file = self.heads_dir / current_branch
        branch_file.parent.mkdir(parents=True, exist_ok=True)
        write_text_lf(branch_file, commit_hash + "\n")

    def head_commit(self) -> Optional[str]:
        """Hash of the commit the current branch points at (None if no commits)."""
        return self.get_branch_commit(self.get_current_branch())

    # --------------------------------------------------------------- commits
    def commit(self, message: str, author: str = DEFAULT_AUTHOR) -> Optional[str]:
        """Commit the index. Returns the new commit hash, or None if there is
        nothing to commit."""
        # a newline in the author would inject extra header lines
        if not re.fullmatch(r"[^<>\n\r\0]+ <[^<>\n\r\0]*>", author):
            raise InvalidCommitError("Author must look like: Name <email>")
        if not message.strip() or "\0" in message:
            raise InvalidCommitError("Commit message must not be empty")

        current_branch = self.get_current_branch()
        parent_commit = self.get_branch_commit(current_branch)
        parent_hashes = [parent_commit] if parent_commit else []

        # The index always holds the complete snapshot of the next commit, so
        # the tree is built from it alone and earlier files carry forward.
        index = self.load_index()
        parent_tree: Optional[str] = None
        if parent_commit:
            parent_git_commit_obj = self.load_object(parent_commit)
            parent_tree = Commit.from_content(parent_git_commit_obj.content).tree_hash
        elif not index:
            return None  # nothing staged and no history to compare with

        tree_hash = self.create_tree_from_index()
        if tree_hash == parent_tree:
            return None  # snapshot identical to the parent: nothing to commit

        commit = Commit(
            tree_hash=tree_hash,
            parent_hashes=parent_hashes,
            author=author,
            committer=author,
            message=message,
        )
        commit_hash = self.store_object(commit)

        self.set_branch_commit(current_branch, commit_hash)
        return commit_hash

    def history(self, max_count: int = 10) -> Iterator[Tuple[str, Commit]]:
        """Yield ``(hash, commit)`` newest first, following first parents."""
        commit_hash = self.head_commit()

        count = 0
        while commit_hash and count < max_count:
            commit_obj = self.load_object(commit_hash)
            commit = Commit.from_content(commit_obj.content)

            yield commit_hash, commit

            commit_hash = commit.parent_hashes[0] if commit.parent_hashes else None
            count += 1

    # -------------------------------------------------------------- branches
    def _check_creatable(self, name: str) -> None:
        """Raise unless a new branch called *name* can be created.

        Refuses a name that already exists, and a name that would sit inside
        another branch (``feature/x`` while ``feature`` exists) or contain one
        (``feature`` while ``feature/x`` exists), because a path cannot be both
        a file and a folder.
        """
        target = self.heads_dir / name
        if target.is_file():
            raise BranchExistsError(f"A branch named {name!r} already exists")
        if target.is_dir():
            raise BranchConflictError(
                f"Cannot create branch {name!r}: there are branches below '{name}/'"
            )
        parts = name.split("/")
        for i in range(1, len(parts)):
            prefix = "/".join(parts[:i])
            if (self.heads_dir / prefix).is_file():
                raise BranchConflictError(
                    f"Cannot create branch {name!r}: the branch {prefix!r} already exists"
                )

    def create_branch(self, name: str) -> bool:
        """Point a new branch at the current commit.

        Returns False if there are no commits yet. Raises InvalidBranchNameError,
        BranchExistsError or BranchConflictError if the name cannot be used.
        """
        validate_branch_name(name)
        self._check_creatable(name)
        current_commit = self.head_commit()
        if current_commit:
            self.set_branch_commit(name, current_commit)
            return True
        return False

    def delete_branch(self, name: str) -> None:
        """Delete a branch.

        Raises BranchNotFoundError if there is no such branch and
        CurrentBranchError if it is the branch that is checked out.
        """
        validate_branch_name(name)
        target = self.heads_dir / name
        if not target.is_file():
            raise BranchNotFoundError(f"Branch {name!r} not found")

        current = self.heads_dir / self.get_current_branch()
        # compare the files, not the spellings: on a case-insensitive file system
        # "Master" and "master" are the same branch
        if target == current or (current.is_file() and os.path.samefile(target, current)):
            raise CurrentBranchError(
                f"Cannot delete the branch {name!r} because you are currently on it"
            )

        target.unlink()
        # drop folders left empty by a nested name such as feature/x
        parent = target.parent
        while parent != self.heads_dir and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent

    def list_branches(self) -> List[str]:
        """All branch names, sorted; nested names use '/' on every system."""
        branches = []
        for branch_file in self.heads_dir.rglob("*"):
            if branch_file.is_file():
                name = branch_file.relative_to(self.heads_dir).as_posix()
                if not any(part.startswith(".") for part in name.split("/")):
                    branches.append(name)
        return sorted(branches)

    # -------------------------------------------------------------- checkout
    def checkout(self, branch: str, create_branch: bool) -> CheckoutOutcome:
        """Switch to *branch*, creating it first when *create_branch* is true.

        Raises InvalidBranchNameError for a bad name, and BranchExistsError or
        BranchConflictError when asked to create a branch that cannot be created.
        """
        validate_branch_name(branch)  # before anything is read or written

        current = self._snapshot(self.head_commit())
        branch_file = self.heads_dir / branch
        if create_branch:
            self._check_creatable(branch)
            target_commit = self.head_commit()
            if not target_commit:
                return CheckoutOutcome.NO_COMMITS
        elif not branch_file.is_file():
            return CheckoutOutcome.NOT_FOUND
        else:
            target_commit = self.get_branch_commit(branch)

        # 1. decide and read everything; nothing is changed yet
        target = self._snapshot(target_commit)
        remove, write, new_index = plan_switch(
            self.path, current, target, self.load_index()
        )
        contents = {key: self.load_object(h).content for key, h in write.items()}

        # 2. apply, undoing it all if any step fails
        def finish() -> None:
            self.save_index(new_index)
            if create_branch:
                self.set_branch_commit(branch, target_commit)
            write_text_lf(self.head_file, f"ref: refs/heads/{branch}\n")

        metadata = [self.index_file, self.head_file, branch_file]
        apply_switch(self.path, remove, contents, finish, metadata)
        if create_branch:
            return CheckoutOutcome.CREATED_AND_SWITCHED
        return CheckoutOutcome.SWITCHED

    def _snapshot(self, commit_hash: Optional[str]) -> Dict[str, str]:
        """The files recorded by a commit ({} for no commit)."""
        if not commit_hash:
            return {}
        commit = Commit.from_content(self.load_object(commit_hash).content)
        return self.build_index_from_tree(commit.tree_hash) if commit.tree_hash else {}

    # ---------------------------------------------------------------- status
    def get_all_files(self) -> List[Path]:
        return working_files(self.path, self.path)

    def status(self) -> StatusReport:
        current_branch = self.get_current_branch()
        report = StatusReport(branch=current_branch)
        index = self.load_index()
        current_commit_hash = self.get_branch_commit(current_branch)

        last_index_files = self._snapshot(current_commit_hash)

        # figure out all the files present within the working directory
        on_disk: Dict[str, str] = {}  # file name -> hash
        for item in self.get_all_files():
            rel_path = index_key(item, self.path)

            on_disk[rel_path] = Blob(item.read_bytes()).hash()

        # what files are staged for commit
        for file_path in set(index.keys()) | set(last_index_files.keys()):
            index_hash = index.get(file_path)
            last_index_hash = last_index_files.get(file_path)

            if index_hash and not last_index_hash:
                report.staged.append(("new file", file_path))
            elif index_hash and last_index_hash and index_hash != last_index_hash:
                report.staged.append(("modified", file_path))
            elif last_index_hash and not index_hash:
                report.staged.append(("deleted", file_path))

        # what files have modified but not staged
        for file_path in on_disk:
            if file_path in index:
                if on_disk[file_path] != index[file_path]:
                    report.unstaged.append(file_path)

        # what files are untracked
        for file_path in on_disk:
            if file_path not in index:
                report.untracked.append(file_path)

        # what files have been deleted
        for file_path in index:
            if file_path not in on_disk:
                report.deleted.append(file_path)

        report.staged.sort()
        report.unstaged.sort()
        report.untracked.sort()
        report.deleted.sort()
        return report
