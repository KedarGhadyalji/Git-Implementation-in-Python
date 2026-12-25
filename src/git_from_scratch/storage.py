"""Loose-object storage: ``objects/<2 hex>/<38 hex>``, zlib-compressed."""
from __future__ import annotations

from pathlib import Path

from .objects import GitObject


def write_text_lf(path: Path, text: str) -> None:
    """Write *text* as UTF-8 with ``\\n`` line endings on every operating system.

    ``Path.write_text`` would produce ``\\r\\n`` on Windows, whereas Git itself
    always writes ``\\n`` to HEAD, refs and the like.
    """
    path.write_bytes(text.encode("utf-8"))


class ObjectStore:
    """Reads and writes Git objects below an ``objects`` directory."""

    def __init__(self, objects_dir: Path):
        self.objects_dir = objects_dir

    def store(self, obj: GitObject) -> str:
        """Write *obj* (if not already present) and return its hash."""
        obj_hash = obj.hash()
        obj_dir = self.objects_dir / obj_hash[:2]
        obj_file = obj_dir / obj_hash[2:]

        # KNOWN ISSUE (audit G): the write is not atomic and an existing file
        # is trusted without verification, so a truncated object is permanent.
        if not obj_file.exists():
            obj_dir.mkdir(exist_ok=True)
            obj_file.write_bytes(obj.serialize())

        return obj_hash

    def load(self, obj_hash: str) -> GitObject:
        """Return the object with this hash.

        Raises FileNotFoundError if it is not in the store.
        """
        obj_dir = self.objects_dir / obj_hash[:2]
        obj_file = obj_dir / obj_hash[2:]

        if not obj_file.exists():
            raise FileNotFoundError(f"Object {obj_hash} not found")

        # KNOWN ISSUE (audit G): the content is never re-hashed to check that
        # it matches the requested hash.
        return GitObject.deserialize(obj_file.read_bytes())
