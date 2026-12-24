"""Exceptions raised deliberately by this package."""
from __future__ import annotations


class GitError(Exception):
    """Base class for errors this package raises on purpose."""


class CorruptIndexError(GitError):
    """The index file exists but cannot be parsed into ``{path: blob_hash}``."""
