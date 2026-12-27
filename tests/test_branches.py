"""Branch management: create, delete, list and switch, and everything they refuse.

Fixes audit bug C: the current branch could be deleted, an existing branch could
be silently moved, branch names were not validated (``branch ../../HEAD``
overwrote the HEAD file), and nested names such as feature/x crashed.
"""
import os

import pytest

import git_from_scratch
from git_from_scratch.errors import (
    BranchConflictError,
    BranchExistsError,
    BranchNotFoundError,
    CurrentBranchError,
    InvalidBranchNameError,
)
from tests.helpers import commit_paths, read, snapshot_git_dir, write

BAD_NAMES = ["../../HEAD", "../../index", "a..b", "bad name", "x.lock", "trail/", "-lead", "a~b",
             "HEAD", "a<b", "nul", ""]


def one_commit(repo, text="1", msg="c1"):
    write(repo, "f.txt", text)
    repo.add_path("f.txt")
    return repo.commit(msg)


# ------------------------------------------------------------------ create ---
def test_create_branch_points_at_the_current_commit(repo):
    c1 = one_commit(repo)
    assert repo.create_branch("feature") is True
    assert repo.get_branch_commit("feature") == c1


def test_create_nested_branch_makes_folders_and_lists_it(repo):
    one_commit(repo)
    assert repo.create_branch("feature/login") is True
    assert (repo.heads_dir / "feature" / "login").is_file()
    assert repo.list_branches() == ["feature/login", "master"]


def test_branch_does_not_overwrite_existing_branch(repo):
    c1 = one_commit(repo)
    repo.create_branch("old")
    one_commit(repo, "2", "c2")
    with pytest.raises(BranchExistsError):
        repo.create_branch("old")
    assert repo.get_branch_commit("old") == c1


def test_branch_inside_an_existing_branch_is_a_conflict(repo):
    one_commit(repo)
    repo.create_branch("a")
    before = snapshot_git_dir(repo)
    with pytest.raises(BranchConflictError):
        repo.create_branch("a/b")
    assert snapshot_git_dir(repo) == before


def test_branch_containing_existing_branches_is_a_conflict(repo):
    one_commit(repo)
    repo.create_branch("a/b")
    before = snapshot_git_dir(repo)
    with pytest.raises(BranchConflictError):
        repo.create_branch("a")
    assert snapshot_git_dir(repo) == before


@pytest.mark.parametrize("bad_name", BAD_NAMES)
def test_invalid_branch_names_leave_the_repository_untouched(repo, bad_name):
    one_commit(repo)
    before = snapshot_git_dir(repo)
    with pytest.raises(InvalidBranchNameError):
        repo.create_branch(bad_name)
    assert snapshot_git_dir(repo) == before


# ------------------------------------------------------------------ delete ---
def test_cannot_delete_current_branch(repo):
    one_commit(repo)
    before = snapshot_git_dir(repo)
    with pytest.raises(CurrentBranchError):
        repo.delete_branch("master")
    assert (repo.heads_dir / "master").exists()
    assert snapshot_git_dir(repo) == before


def test_deleting_a_missing_branch_is_an_error(repo):
    one_commit(repo)
    with pytest.raises(BranchNotFoundError):
        repo.delete_branch("ghost")


def test_deleted_name_can_be_used_again(repo):
    c1 = one_commit(repo)
    repo.create_branch("tmp")
    repo.delete_branch("tmp")
    assert repo.list_branches() == ["master"]
    repo.create_branch("tmp")
    assert repo.get_branch_commit("tmp") == c1


def test_deleting_a_nested_branch_removes_only_empty_folders(repo):
    one_commit(repo)
    repo.create_branch("a/b")
    repo.create_branch("a/c")
    repo.delete_branch("a/b")
    assert (repo.heads_dir / "a").is_dir() and repo.list_branches() == ["a/c", "master"]
    repo.delete_branch("a/c")
    assert not (repo.heads_dir / "a").exists()
    assert repo.heads_dir.is_dir()


def test_deleting_the_last_nested_branch_frees_the_parent_name(repo):
    one_commit(repo)
    repo.create_branch("f/x")
    repo.delete_branch("f/x")
    assert repo.create_branch("f") is True


def test_deleting_the_last_branch_keeps_the_refs_folder(repo):
    """HEAD can point at a branch that has no commits yet; then 'master' is not the
    current branch and may be deleted, which must not remove refs/heads itself."""
    one_commit(repo)
    repo.head_file.write_bytes(b"ref: refs/heads/unborn\n")
    repo.delete_branch("master")
    assert repo.heads_dir.is_dir()
    assert repo.list_branches() == []


@pytest.mark.parametrize("bad_name", ["../../index", "../../HEAD", "a..b"])
def test_deleting_with_an_unsafe_name_never_touches_files(repo, bad_name):
    one_commit(repo)
    before = snapshot_git_dir(repo)
    with pytest.raises(InvalidBranchNameError):
        repo.delete_branch(bad_name)
    assert snapshot_git_dir(repo) == before


@pytest.mark.skipif(os.name == "nt", reason="needs symlinks")
def test_cannot_delete_current_branch_through_another_spelling(repo):
    """On a case-insensitive file system 'Master' and 'master' are one file.
    A symlink gives the same situation on any system: two names, one branch."""
    one_commit(repo)
    (repo.heads_dir / "Alias").symlink_to(repo.heads_dir / "master")
    with pytest.raises(CurrentBranchError):
        repo.delete_branch("Alias")
    assert (repo.heads_dir / "master").is_file()


# ---------------------------------------------------------------- checkout ---
def test_checkout_dash_b_rejects_existing_branch(repo):
    one_commit(repo)
    repo.create_branch("dup")
    with pytest.raises(BranchExistsError):
        repo.checkout("dup", create_branch=True)
    assert repo.get_current_branch() == "master"


@pytest.mark.parametrize("bad_name", BAD_NAMES)
def test_checkout_dash_b_rejects_invalid_names(repo, bad_name):
    one_commit(repo)
    before = snapshot_git_dir(repo)
    with pytest.raises(InvalidBranchNameError):
        repo.checkout(bad_name, create_branch=True)
    assert snapshot_git_dir(repo) == before


@pytest.mark.parametrize("bad_name", ["../../HEAD", "a..b", "bad name"])
def test_checkout_rejects_invalid_names_without_dash_b(repo, bad_name):
    one_commit(repo)
    before = snapshot_git_dir(repo)
    with pytest.raises(InvalidBranchNameError):
        repo.checkout(bad_name, create_branch=False)
    assert snapshot_git_dir(repo) == before


def test_checkout_a_nested_branch(repo):
    c1 = one_commit(repo)
    outcome = repo.checkout("feature/x", create_branch=True)
    assert outcome is git_from_scratch.CheckoutOutcome.CREATED_AND_SWITCHED
    assert repo.head_file.read_bytes() == b"ref: refs/heads/feature/x\n"
    assert repo.get_current_branch() == "feature/x"
    assert repo.head_commit() == c1
    write(repo, "g.txt", "g")
    repo.add_path("g.txt")
    c2 = repo.commit("on feature/x")
    assert repo.get_branch_commit("feature/x") == c2
    repo.checkout("master", create_branch=False)
    assert not (repo.path / "g.txt").exists()
    repo.checkout("feature/x", create_branch=False)
    assert read(repo, "g.txt") == "g"
    assert commit_paths(repo, c2) == {"f.txt", "g.txt"}


def test_checkout_of_a_folder_name_is_not_a_branch(repo):
    one_commit(repo)
    repo.create_branch("feature/x")
    before = snapshot_git_dir(repo)
    assert repo.checkout("feature", create_branch=False) is git_from_scratch.CheckoutOutcome.NOT_FOUND
    assert snapshot_git_dir(repo) == before


def test_checkout_dash_b_conflict_changes_nothing(repo):
    one_commit(repo)
    repo.create_branch("a")
    before = snapshot_git_dir(repo)
    with pytest.raises(BranchConflictError):
        repo.checkout("a/b", create_branch=True)
    assert snapshot_git_dir(repo) == before


# ------------------------------------------------------- low-level safety ---
def test_set_branch_commit_refuses_unsafe_names(repo):
    before = snapshot_git_dir(repo)
    with pytest.raises(InvalidBranchNameError):
        repo.set_branch_commit("../../HEAD", "a" * 40)
    assert snapshot_git_dir(repo) == before


def test_a_tampered_head_cannot_make_commit_write_outside_refs(nested_repo):
    r = nested_repo
    (r.git_dir / "HEAD").write_bytes(b"ref: refs/heads/../../evil\n")
    write(r, "a.txt", "A")
    r.add_path("a.txt")
    with pytest.raises(InvalidBranchNameError):
        r.commit("must not be written")
    assert not list(r.path.parent.rglob("evil"))


# ------------------------------------------------------------------- list ---
def test_list_branches_is_sorted_and_includes_nested_names(repo):
    one_commit(repo)
    for name in ("zeta", "feature/b", "feature/a", "alpha"):
        repo.create_branch(name)
    assert repo.list_branches() == ["alpha", "feature/a", "feature/b", "master", "zeta"]


def test_list_branches_ignores_hidden_files(repo):
    one_commit(repo)
    (repo.heads_dir / ".hidden").write_text("x")
    assert repo.list_branches() == ["master"]
