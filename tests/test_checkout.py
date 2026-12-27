"""Checkout safety (audit B): carry what is safe, refuse the rest, roll back."""
import os
from pathlib import Path

import pytest

from git_from_scratch.errors import CheckoutConflictError
from tests.helpers import read, snapshot_git_dir, write


def commit(repo, files, message):
    for name, text in files.items():
        write(repo, name, text)
        repo.add_path(name)
    repo.commit(message)


@pytest.fixture
def two(repo):
    """master: f, same. dev: f changed, d/g added. Ends on master."""
    commit(repo, {"f": "1", "same": "s"}, "c1")
    repo.checkout("dev", True)
    commit(repo, {"f": "2", "d/g": "g"}, "c2")
    repo.checkout("master", False)
    return repo


def test_clean_switch_adds_and_removes_files_and_empty_folders(two):
    assert not (two.path / "d").exists()
    two.checkout("dev", False)
    assert (read(two, "f"), read(two, "d/g")) == ("2", "g")
    two.checkout("master", False)
    assert read(two, "f") == "1" and not (two.path / "d").exists()
    assert two.status().is_clean


def test_changes_to_files_that_do_not_differ_are_carried(two):
    write(two, "same", "edited")
    write(two, "new", "n")
    two.add_path("new")
    two.checkout("dev", False)
    assert read(two, "same") == "edited"
    assert two.status().staged == [("new file", "new")]
    assert two.status().unstaged == ["same"]


def test_refusal_names_the_file_and_changes_nothing(two):
    write(two, "d/g", "mine")
    before = snapshot_git_dir(two)
    with pytest.raises(CheckoutConflictError, match="d/g"):
        two.checkout("dev", False)
    assert snapshot_git_dir(two) == before
    assert read(two, "f") == "1" and read(two, "d/g") == "mine"


@pytest.mark.parametrize("failing", ["g", "HEAD"])
def test_a_write_that_fails_midway_is_rolled_back(two, monkeypatch, failing):
    before = snapshot_git_dir(two)
    real = Path.write_bytes
    failed = []

    def write_bytes(path, data):
        if path.name == failing and not failed:
            failed.append(path)
            raise OSError("disk full")
        return real(path, data)

    replace = os.replace

    def fail_replace(source, target):
        if Path(target).name == failing and not failed:
            failed.append(target)
            raise OSError("disk full")
        return replace(source, target)

    monkeypatch.setattr(Path, "write_bytes", write_bytes)
    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError):
        two.checkout("dev", False)
    assert failed
    assert snapshot_git_dir(two) == before
    assert read(two, "f") == "1" and not (two.path / "d").exists()


def test_failed_checkout_b_leaves_no_branch(two, monkeypatch):
    def boom(index):
        raise OSError("disk full")

    monkeypatch.setattr(two, "save_index", boom)
    with pytest.raises(OSError):
        two.checkout("topic", True)
    assert two.list_branches() == ["dev", "master"]
    assert two.get_current_branch() == "master"
