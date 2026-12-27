"""Path containment (audit E): unit tests of git_from_scratch.worktree."""
import os

import pytest

from git_from_scratch.errors import UnsafePathError
from git_from_scratch.worktree import check_entry_name, drop_clashes, repo_key


@pytest.mark.parametrize("typed, key", [
    ("a.txt", "a.txt"), ("./a.txt", "a.txt"), ("d/../a.txt", "a.txt"),
    ("d//e", "d/e"), (".", ""), (".gitignore", ".gitignore"),
])
def test_paths_are_normalised(tmp_path, typed, key):
    assert repo_key(tmp_path, typed) == key


def test_absolute_path_inside_is_accepted(tmp_path):
    assert repo_key(tmp_path, str(tmp_path / "a")) == "a"


@pytest.mark.parametrize("typed", [
    "..", "../x", "d/../../x", ".git", ".git/HEAD", ".GIT/config", ".pygit/index",
    "d/.pygit", "GIT~1/x",
])
def test_unsafe_paths_are_refused(tmp_path, typed):
    with pytest.raises(UnsafePathError):
        repo_key(tmp_path, typed)


@pytest.mark.parametrize("name", ["", ".", "..", "a/b", ".git", ".PyGit", ".pygit.", "a\0"])
def test_unsafe_tree_names_are_refused(name):
    with pytest.raises(UnsafePathError):
        check_entry_name(name)


def test_link_leading_outside_is_refused(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    try:
        os.symlink(tmp_path, root / "out", target_is_directory=True)
    except OSError:
        pytest.skip("needs symlinks")
    with pytest.raises(UnsafePathError):
        repo_key(root, "out/secret")


def test_a_file_replaces_a_folder_of_the_same_name():
    index = {"x": "1", "y/z": "2", "keep": "3"}
    drop_clashes(index, "x/new")
    drop_clashes(index, "y")
    assert index == {"keep": "3"}
