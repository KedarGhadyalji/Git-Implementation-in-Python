"""Repository operations: add, commit, branch, checkout, status, history.

Methods return data (or raise); they never print. Formatting is the job of
:mod:`git_from_scratch.cli`.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path, PurePath
from typing import Dict, Iterator, List, Optional, Set, Tuple

from .errors import (
    BranchConflictError,
    BranchExistsError,
    BranchNotFoundError,
    CurrentBranchError,
)
from .index import Index, read_tree, write_tree
from .objects import Blob, Commit, GitObject, Tree
from .refnames import validate_branch_name
from .storage import ObjectStore, write_text_lf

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
        self.git_dir = self.path / ".git"

        # .git/objects
        self.objects_dir = self.git_dir / "objects"

        # .git/refs
        self.ref_dir = self.git_dir / "refs"
        self.heads_dir = self.ref_dir / "heads"

        # HEAD file
        self.head_file = self.git_dir / "HEAD"

        # .git/index
        self.index_file = self.git_dir / "index"

        self.store = ObjectStore(self.objects_dir)
        self.index = Index(self.index_file)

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
        full_path = self.path / path
        if not full_path.exists():
            raise FileNotFoundError(f"Path {path} not found")
        # Read the file content
        content = full_path.read_bytes()
        # Create BLOB object from the content
        blob = Blob(content)
        # store the blob object in database (.git/objects)
        blob_hash = self.store_object(blob)
        # Update index to include the file
        index = self.load_index()
        index[normalise_separators(path)] = blob_hash
        self.save_index(index)

    def add_directory(self, path: str) -> Tuple[int, int]:
        """Stage every file below *path* and drop index entries below it whose
        files are gone. Returns ``(staged, removed)``."""
        full_path = self.path / path
        if not full_path.exists():
            raise FileNotFoundError(f"Directory {path} not found")
        if not full_path.is_dir():
            raise ValueError(f"{path} is not a directory")
        index = self.load_index()
        added_count = 0
        seen: Set[str] = set()
        # recursively traverse the directory
        for file_path in full_path.rglob("*"):
            if file_path.is_file():
                if ".git" in file_path.parts:
                    continue
                if ".pygit" in file_path.parts:
                    continue

                # create & store blob object
                content = file_path.read_bytes()
                blob = Blob(content)
                blob_hash = self.store_object(blob)
                # update index
                rel_path = index_key(file_path, self.path)
                index[rel_path] = blob_hash
                seen.add(rel_path)
                added_count += 1

        # stage deletions: tracked files below this directory that are gone
        rel_dir = index_key(full_path, self.path)
        prefix = "" if rel_dir == "." else rel_dir + "/"
        gone = [k for k in index if k.startswith(prefix) and k not in seen]
        for key in gone:
            del index[key]

        self.save_index(index)
        return added_count, len(gone)

    def add_path(self, path: str) -> AddResult:
        full_path = self.path / path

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
        key = Path(normalise_separators(path)).as_posix()
        prefix = key.rstrip("/") + "/"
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
            return branch_file.read_text(encoding="utf-8").strip()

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

        # computed the files to clear from the previous branch
        previous_branch = self.get_current_branch()
        files_to_clear: Set[str] = set()
        previous_commit_hash: Optional[str] = None
        try:
            previous_commit_hash = self.get_branch_commit(previous_branch)
            if previous_commit_hash:
                prev_commit_object = self.load_object(previous_commit_hash)
                prev_commit = Commit.from_content(prev_commit_object.content)
                if prev_commit.tree_hash:
                    files_to_clear = set(self.build_index_from_tree(prev_commit.tree_hash))
        except Exception:
            files_to_clear = set()

        # created/moved to a new branch
        created = False
        if create_branch:
            self._check_creatable(branch)
            if not previous_commit_hash:
                return CheckoutOutcome.NO_COMMITS
            self.set_branch_commit(branch, previous_commit_hash)
            created = True
        elif not (self.heads_dir / branch).is_file():
            return CheckoutOutcome.NOT_FOUND

        # KNOWN ISSUE (audit B): HEAD moves and tracked files are deleted before
        # anything is verified, so a failure below leaves a half-switched repo,
        # and uncommitted work is overwritten without any check.
        write_text_lf(self.head_file, f"ref: refs/heads/{branch}\n")

        # restore working directory
        self.restore_working_directory(branch, files_to_clear)
        return CheckoutOutcome.CREATED_AND_SWITCHED if created else CheckoutOutcome.SWITCHED

    def restore_tree(self, tree_hash: str, path: Path) -> None:
        tree_obj = self.load_object(tree_hash)
        tree = Tree.from_content(tree_obj.content)
        for mode, name, obj_hash in tree.entries:
            # KNOWN ISSUE (audit E): `name` is trusted, so an entry such as
            # "../x" writes outside the repository.
            file_path = path / name
            if mode.startswith("100"):
                blob_obj = self.load_object(obj_hash)
                blob = Blob(blob_obj.content)
                file_path.write_bytes(blob.content)
            elif mode.startswith("400"):
                file_path.mkdir(exist_ok=True)
                self.restore_tree(obj_hash, file_path)

    def restore_working_directory(self, branch: str, files_to_clear: Set[str]) -> None:
        target_commit_hash = self.get_branch_commit(branch)
        if not target_commit_hash:
            return

        # remove files tracked by previous branch
        for rel_path in sorted(files_to_clear):
            file_path = self.path / rel_path
            try:
                if file_path.is_file():
                    file_path.unlink()
                # Uncomment if you want this functionality (removing empty directories)
                # elif file_path.is_dir():
                #     if not any(file_path.iterdir()):
                #         file_path.rmdir()
            except Exception:
                pass

        target_commit_obj = self.load_object(target_commit_hash)
        target_commit = Commit.from_content(target_commit_obj.content)

        new_index: Dict[str, str] = {}
        if target_commit.tree_hash:
            self.restore_tree(target_commit.tree_hash, self.path)
            new_index = self.build_index_from_tree(target_commit.tree_hash)

        # the index mirrors the checked-out commit
        self.save_index(new_index)

    # ---------------------------------------------------------------- status
    def get_all_files(self) -> List[Path]:
        files = []

        for item in self.path.rglob("*"):
            if ".git" in item.parts:
                continue

            if item.is_file():
                files.append(item)

        return files

    def status(self) -> StatusReport:
        current_branch = self.get_current_branch()
        report = StatusReport(branch=current_branch)
        index = self.load_index()
        current_commit_hash = self.get_branch_commit(current_branch)

        # build the index of the latest commit
        last_index_files: Dict[str, str] = {}
        if current_commit_hash:
            try:
                commit_obj = self.load_object(current_commit_hash)
                commit = Commit.from_content(commit_obj.content)
                if commit.tree_hash:
                    last_index_files = self.build_index_from_tree(commit.tree_hash)
            except Exception:
                last_index_files = {}

        # figure out all the files present within the working directory
        working_files: Dict[str, str] = {}  # file name -> hash
        for item in self.get_all_files():
            rel_path = index_key(item, self.path)

            try:
                content = item.read_bytes()
                blob = Blob(content)
                working_files[rel_path] = blob.hash()
            except Exception:
                continue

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
        for file_path in working_files:
            if file_path in index:
                if working_files[file_path] != index[file_path]:
                    report.unstaged.append(file_path)

        # what files are untracked
        for file_path in working_files:
            if file_path not in index:
                report.untracked.append(file_path)

        # what files have been deleted
        for file_path in index:
            if file_path not in working_files:
                report.deleted.append(file_path)

        report.staged.sort()
        report.unstaged.sort()
        report.untracked.sort()
        report.deleted.sort()
        return report
