"""Exceptions raised deliberately by this package."""
from __future__ import annotations


class GitError(Exception):
    """Base class for errors this package raises on purpose."""


class CorruptIndexError(GitError):
    """The index file exists but cannot be parsed into ``{path: blob_hash}``."""


class BranchError(GitError):
    """Base class for problems with a branch."""


class InvalidBranchNameError(BranchError):
    """The text is not usable as a branch name."""


class BranchExistsError(BranchError):
    """A branch with that name already exists."""


class BranchNotFoundError(BranchError):
    """There is no branch with that name."""


class BranchConflictError(BranchError):
    """The name clashes with an existing branch: one would sit inside the other
    (``feature`` and ``feature/x`` cannot both exist)."""


class CurrentBranchError(BranchError):
    """The operation is not allowed on the branch that is checked out."""


class UnsafePathError(GitError):
    """A path leads outside the repository or into its own folder."""


class CheckoutConflictError(GitError):
    """Checking out would overwrite or delete work that is not committed."""


class NotARepositoryError(GitError):
    """There is no repository here or in any folder above."""


class CorruptRepositoryError(GitError):
    """A stored object or reference is missing, damaged or not what it claims."""


class ObjectNotFoundError(CorruptRepositoryError, FileNotFoundError):
    """An object that should be in the store is not there."""


class InvalidCommitError(GitError):
    """An author or message that cannot be written into a commit safely."""
