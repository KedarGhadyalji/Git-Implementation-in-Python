"""Loose-object storage: ``objects/<2 hex>/<38 hex>``, zlib-compressed."""
from __future__ import annotations

import hashlib
import zlib
from pathlib import Path

from .errors import CorruptRepositoryError, ObjectNotFoundError
from .fileio import write_atomic
from .objects import GitObject


def write_text_lf(path: Path, text: str) -> None:
    """Write *text* as UTF-8 with ``\\n`` line endings on every operating system.

    ``Path.write_text`` would produce ``\\r\\n`` on Windows, whereas Git itself
    always writes ``\\n`` to HEAD, refs and the like.
    """
    write_atomic(path, text.encode("utf-8"))


class ObjectStore:
    """Reads and writes Git objects below an ``objects`` directory."""

    def __init__(self, objects_dir: Path):
        self.objects_dir = objects_dir

    def _file(self, obj_hash: str) -> Path:
        if len(obj_hash) != 40 or set(obj_hash) - set("0123456789abcdef"):
            raise CorruptRepositoryError(f"Not an object hash: {obj_hash!r}")
        return self.objects_dir / obj_hash[:2] / obj_hash[2:]

    def store(self, obj: GitObject) -> str:
        """Write *obj* and return its hash. A damaged copy is replaced."""
        obj_hash = obj.hash()
        try:
            self.load(obj_hash)
        except CorruptRepositoryError:
            obj_file = self._file(obj_hash)
            obj_file.parent.mkdir(exist_ok=True)
            write_atomic(obj_file, obj.serialize())
        return obj_hash

    def load(self, obj_hash: str) -> GitObject:
        """Return the object with this hash, after checking that it really is.

        Raises ObjectNotFoundError or CorruptRepositoryError.
        """
        try:
            raw = self._file(obj_hash).read_bytes()
        except FileNotFoundError:
            raise ObjectNotFoundError(f"Object {obj_hash} not found") from None
        try:
            data = zlib.decompress(raw)
        except zlib.error as e:
            raise CorruptRepositoryError(f"Object {obj_hash} is corrupt ({e})") from e
        if hashlib.sha1(data).hexdigest() != obj_hash:
            raise CorruptRepositoryError(
                f"Object {obj_hash} is corrupt: its content does not match its hash"
            )
        return GitObject.deserialize(raw)
