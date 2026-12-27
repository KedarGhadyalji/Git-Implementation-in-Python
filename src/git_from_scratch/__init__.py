"""Git Implementation in Python: a learning-oriented re-implementation of Git's core."""
from .objects import Blob, Commit, GitObject, Tree
from .repository import AddResult, CheckoutOutcome, Repository, StatusReport
from .storage import ObjectStore

__version__ = "1.0.0"

__all__ = [
    "AddResult",
    "Blob",
    "CheckoutOutcome",
    "Commit",
    "GitObject",
    "ObjectStore",
    "Repository",
    "StatusReport",
    "Tree",
]
