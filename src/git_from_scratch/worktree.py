"""Path containment, and switching the working directory without losing work."""
from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .errors import CheckoutConflictError, UnsafePathError
from .fileio import write_atomic
from .objects import Blob

METADATA_DIR = ".pygit"
# compared case-insensitively; "~1" forms are Windows short names
_PROTECTED = {".git", METADATA_DIR, "git~1", "pygit~1"}


def is_protected_name(name: str) -> bool:
    """True for a repository's own folder. Windows ignores trailing dots and
    spaces and letter case, so those spellings count too."""
    return name.rstrip(". ").casefold() in _PROTECTED


def check_entry_name(name: str) -> None:
    """Reject a tree entry name that could write anywhere but inside its folder."""
    bad = name in ("", ".", "..") or "/" in name or "\0" in name or is_protected_name(name)
    if os.name == "nt":
        bad = bad or "\\" in name or ":" in name
    if bad:
        raise UnsafePathError(f"Unsafe name in a tree: {name!r}")


def _inside(path: str, root: str) -> bool:
    path, root = os.path.normcase(path), os.path.normcase(root)
    return path == root or path.startswith(os.path.join(root, ""))


def repo_key(root: Path, typed: str) -> str:
    """Turn a typed path into its index key ("" for the repository root).

    Raises UnsafePathError if it leads outside the repository (directly or
    through a link) or into .git / .pygit.
    """
    full = os.path.normpath(os.path.join(str(root), typed))
    if not _inside(full, str(root)) or not _inside(os.path.realpath(full), os.path.realpath(root)):
        raise UnsafePathError(f"Path {typed!r} is outside the repository")
    parts = Path(os.path.relpath(full, str(root))).parts
    if any(is_protected_name(p) for p in parts):
        raise UnsafePathError(f"Path {typed!r} is inside a repository's own folder")
    return "/".join(parts)


def working_files(root: Path, top: Path) -> List[Path]:
    """Files below *top* that may be tracked."""
    real_root = os.path.realpath(root)
    return [
        p for p in top.rglob("*")
        if not any(is_protected_name(part) for part in p.relative_to(root).parts)
        and p.is_file()
        and _inside(os.path.realpath(p), real_root)
    ]


def _ancestors(key: str) -> List[str]:
    parts = key.split("/")
    return ["/".join(parts[:i]) for i in range(1, len(parts))]


def drop_clashes(index: Dict[str, str], key: str) -> None:
    """A path cannot be both a file and a folder: forget entries *key* replaces."""
    above = set(_ancestors(key))
    for other in [k for k in index if k in above or k.startswith(key + "/")]:
        del index[other]


def _disk_state(path: Path) -> Optional[str]:
    """None if absent, "dir", "link", or the blob hash of the file."""
    if path.is_symlink():
        return "link"
    if path.is_dir():
        return "dir"
    if path.is_file():
        return Blob(path.read_bytes()).hash()
    return None


def plan_switch(
    root: Path,
    current: Dict[str, str],
    target: Dict[str, str],
    index: Dict[str, str],
) -> Tuple[List[str], Dict[str, str], Dict[str, str]]:
    """Work out a checkout without changing anything.

    Returns (paths to remove, paths to write, new index). A path that is the
    same in both commits keeps its staged and unstaged changes, as in Git.
    Raises CheckoutConflictError if anything unsaved would be lost.
    """
    remove: List[str] = []
    write: Dict[str, str] = {}
    new_index = dict(index)
    conflicts = set()

    for key in sorted(set(current) | set(target)):
        old, new, staged = current.get(key), target.get(key), index.get(key)
        if old == new or staged == new:
            continue  # nothing to do, or the change is already staged
        disk = _disk_state(root / key)
        if staged != old or (disk not in (None, "dir", staged)):
            conflicts.add(key)
        elif new is None:
            del new_index[key]
            if disk not in (None, "dir"):
                remove.append(key)
        else:
            new_index[key] = new
            write[key] = new

    going = set(remove)
    for key in write:
        for parent in _ancestors(key):
            path = root / parent
            if path.is_symlink() or (path.is_file() and parent not in going):
                conflicts.add(parent)
        path = root / key
        if path.is_dir() and not path.is_symlink():
            for found in path.rglob("*"):
                name = found.relative_to(root).as_posix()
                if (found.is_symlink() or not found.is_dir()) and name not in going:
                    conflicts.add(name)

    for key in new_index:  # e.g. a staged file "x" against an incoming "x/y"
        conflicts.update(p for p in _ancestors(key) if p in new_index)

    if conflicts:
        listed = "".join(f"\n  {k}" for k in sorted(conflicts))
        raise CheckoutConflictError(
            "Checkout would lose uncommitted or untracked work in:" + listed
            + "\nCommit or move these first. Nothing was changed."
        )
    return remove, write, new_index


def _backup(path: Path):
    if path.is_symlink():
        return ("link", os.readlink(path), 0)
    if path.is_file():
        return ("file", path.read_bytes(), stat.S_IMODE(path.stat().st_mode))
    return None


def _prune(folder: Path, stop: Path) -> None:
    """Remove *folder* and its parents while they are empty, up to *stop*."""
    while folder != stop and folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()
        folder = folder.parent


def apply_switch(
    root: Path,
    remove: Sequence[str],
    contents: Dict[str, bytes],
    finish: Callable[[], None],
    metadata: Sequence[Path],
) -> None:
    """Change the files, then run *finish* (index, refs, HEAD). If anything
    fails, put every file back as it was and re-raise."""
    paths = [root / k for k in remove] + [root / k for k in contents] + list(metadata)
    saved = [(p, _backup(p)) for p in paths]
    try:
        for key in remove:
            (root / key).unlink()
            _prune((root / key).parent, root)
        for key, data in contents.items():
            path = root / key
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.is_symlink():
                path.unlink()
            elif path.is_dir():  # only empty folders can be left here
                for sub in sorted(path.rglob("*"), reverse=True):
                    sub.rmdir()
                path.rmdir()
            path.write_bytes(data)
        finish()
    except BaseException:
        # first take away what was added, then restore what was there
        for path, old in reversed(saved):
            if old is None:
                if path.is_file() or path.is_symlink():
                    path.unlink()
                folder = path.parent
                while not folder.exists():
                    folder = folder.parent
                _prune(folder, root)
        for path, old in saved:
            if old is None:
                continue
            kind, data, mode = old
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                if kind == "link":
                    if not path.is_symlink():
                        os.symlink(data, path)
                else:
                    write_atomic(path, data)
                    os.chmod(path, mode)
            except OSError:
                continue  # keep restoring the rest
        raise
