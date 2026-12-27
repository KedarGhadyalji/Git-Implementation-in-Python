"""The staging area, and conversion between it and tree objects.

The index is a flat ``{path: blob_hash}`` mapping persisted as JSON. (Real Git
uses a binary format; see "Known limitations" in the README.)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

from .errors import CorruptIndexError
from .objects import Tree
from .storage import ObjectStore, write_text_lf


class Index:
    """The JSON file holding the staged ``{path: blob_hash}`` mapping.

    The index is the complete snapshot that the next commit will record, not
    just a list of recent changes.
    """

    def __init__(self, path: Path):
        self.path = path

    def exists(self) -> bool:
        return self.path.exists()

    def load(self) -> Dict[str, str]:
        """Return the staged mapping ({} if there is no index file).

        Raises CorruptIndexError if the file is not a valid mapping, instead of
        guessing: silently treating it as empty would make the next commit drop
        every tracked file.
        """
        if not self.path.exists():
            return {}

        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except ValueError as e:
            raise CorruptIndexError(
                f"Index file {self.path} is corrupt ({e}); "
                "delete it to rebuild the index from HEAD"
            ) from e

        if not isinstance(data, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in data.items()
        ):
            raise CorruptIndexError(
                f"Index file {self.path} has an unexpected structure; "
                "delete it to rebuild the index from HEAD"
            )
        return data

    def save(self, entries: Dict[str, str]) -> None:
        # KNOWN ISSUE (audit G): not an atomic write.
        write_text_lf(self.path, json.dumps(entries, indent=2))


def write_tree(store: ObjectStore, entries: Dict[str, str]) -> str:
    """Store the tree (and sub-trees) described by a flat path mapping.

    Returns the hash of the root tree. An empty mapping yields the empty tree.
    """
    if not entries:
        return store.store(Tree())

    dirs: Dict[str, Dict] = {}
    files: Dict[str, str] = {}

    for file_path, blob_hash in entries.items():
        parts = file_path.split("/")

        if len(parts) == 1:
            # file in root
            files[parts[0]] = blob_hash
        else:
            dir_name = parts[0]
            if dir_name not in dirs:
                dirs[dir_name] = {}

            current = dirs[dir_name]
            for part in parts[1:-1]:
                if part not in current:
                    current[part] = {}

                current = current[part]

            current[parts[-1]] = blob_hash

    def create_tree_recursive(entries_dict: Dict) -> str:
        tree = Tree()

        for name, blob_hash in entries_dict.items():
            if isinstance(blob_hash, str):
                tree.add_entry("100644", name, blob_hash)

            if isinstance(blob_hash, dict):
                subtree_hash = create_tree_recursive(blob_hash)
                tree.add_entry("40000", name, subtree_hash)

        return store.store(tree)

    root_entries: Dict = {**files}
    for dir_name, dir_contents in dirs.items():
        root_entries[dir_name] = dir_contents

    return create_tree_recursive(root_entries)


def read_tree(store: ObjectStore, tree_hash: str, prefix: str = "") -> Dict[str, str]:
    """Flatten a tree into ``{path: blob_hash}`` (the inverse of write_tree)."""
    flat: Dict[str, str] = {}
    try:
        tree = Tree.from_content(store.load(tree_hash).content)
        for mode, name, obj_hash in tree.entries:
            full_name = f"{prefix}{name}"
            if mode.startswith("100"):
                flat[full_name] = obj_hash
            elif mode.startswith("400"):
                flat.update(read_tree(store, obj_hash, f"{full_name}/"))
    except Exception as e:
        # KNOWN ISSUE (audit G): unreadable trees are reported and skipped, so
        # callers silently see a partial result. Replaced by real errors in stage 7.
        print(f"Warning: Could not read tree {tree_hash}: {e}")

    return flat
