"""Shared helpers for the test-suite (no test logic lives here)."""
from __future__ import annotations

from pathlib import Path
from typing import Set

import pytest

import git_from_scratch


def known_bug(code: str, stage: int, reason: str):
    """Mark a test that documents a confirmed bug from the audit.

    strict xfail (see pyproject.toml): when the bug is fixed the test starts
    passing, pytest reports it as a failure, and the marker must be removed.
    """
    return pytest.mark.xfail(
        strict=True, reason=f"Bug {code} (planned fix: stage {stage}) - {reason}"
    )


def write(repo: git_from_scratch.Repository, rel: str, text: str) -> Path:
    p = repo.path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    # Bytes, not write_text(): on Windows write_text turns "\n" into "\r\n",
    # which changes the content and therefore the blob hash.
    p.write_bytes(text.encode("utf-8"))
    return p


def read(repo: git_from_scratch.Repository, rel: str) -> str:
    return (repo.path / rel).read_bytes().decode("utf-8")


def head_commit(repo: git_from_scratch.Repository) -> str | None:
    return repo.head_commit()


def commit_paths(repo: git_from_scratch.Repository, commit_hash: str) -> Set[str]:
    """All file paths recorded in a commit's tree (recursive)."""
    commit = git_from_scratch.Commit.from_content(repo.load_object(commit_hash).content)
    return set(repo.build_index_from_tree(commit.tree_hash))


def snapshot_git_dir(repo: git_from_scratch.Repository) -> dict[str, bytes]:
    """path -> bytes for every file under .pygit (to prove nothing changed)."""
    return {
        str(p.relative_to(repo.git_dir)): p.read_bytes()
        for p in sorted(repo.git_dir.rglob("*"))
        if p.is_file()
    }
