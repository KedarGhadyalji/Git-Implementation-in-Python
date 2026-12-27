"""Fixtures. Every test runs inside an isolated temporary directory."""
from __future__ import annotations

from pathlib import Path

import pytest

import git_from_scratch

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _isolate_from_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Safety net: tests can never touch the real project or its repository.

    * cwd is forced to the temp dir, so an accidental ``Repository()`` or CLI
      call resolves there rather than in the project checkout;
    * the temp dir must not live inside the project tree.
    """
    resolved = tmp_path.resolve()
    assert PROJECT_ROOT not in resolved.parents and resolved != PROJECT_ROOT, (
        f"tmp_path {resolved} is inside the project; refusing to run"
    )
    monkeypatch.chdir(resolved)


@pytest.fixture
def repo(tmp_path: Path, capsys) -> git_from_scratch.Repository:
    """A freshly initialised repository in its own temp directory."""
    r = git_from_scratch.Repository(tmp_path)
    assert r.init() is True
    capsys.readouterr()  # discard the "Initialized..." line
    return r


@pytest.fixture
def nested_repo(tmp_path: Path, capsys) -> git_from_scratch.Repository:
    """Repository at <tmp>/outer/repo, so '../x' stays inside the sandbox."""
    root = tmp_path / "outer" / "repo"
    root.mkdir(parents=True)
    r = git_from_scratch.Repository(root)
    assert r.init() is True
    capsys.readouterr()
    return r
