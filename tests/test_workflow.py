"""Characterization tests: add -> commit -> log -> branch -> checkout.

These pin behaviour that works today and must keep working through every
refactoring stage. Scenarios that depend on a known bug live in
test_known_bugs.py instead.
"""
import pytest

import git_from_scratch as spawn
from tests.helpers import commit_paths, head_commit, read, write


# ---------------------------------------------------------------- staging --
def test_add_file_stores_blob_and_updates_index(repo):
    write(repo, "a.txt", "hello\n")
    repo.add_path("a.txt")
    assert repo.load_index() == {"a.txt": "ce013625030ba8dba906f756967f9e9ca394464a"}
    assert repo.load_object("ce013625030ba8dba906f756967f9e9ca394464a").content == b"hello\n"


def test_add_multiple_files(repo):
    write(repo, "a.txt", "A")
    write(repo, "b.txt", "B")
    repo.add_path("a.txt")
    repo.add_path("b.txt")
    assert set(repo.load_index()) == {"a.txt", "b.txt"}


def test_add_directory_recurses(repo):
    write(repo, "src/x.py", "x")
    write(repo, "src/deep/y.py", "y")
    repo.add_path("src")
    assert set(repo.load_index()) == {"src/x.py", "src/deep/y.py"}


def test_add_missing_path_raises(repo):
    with pytest.raises(FileNotFoundError):
        repo.add_path("nope.txt")


def test_readd_after_modification_updates_hash(repo):
    write(repo, "a.txt", "v1")
    repo.add_path("a.txt")
    first = repo.load_index()["a.txt"]
    write(repo, "a.txt", "v2")
    repo.add_path("a.txt")
    assert repo.load_index()["a.txt"] != first


# ---------------------------------------------------------------- commits --
def test_first_commit_records_tree_and_advances_branch(repo):
    write(repo, "a.txt", "A")
    repo.add_path("a.txt")
    h = repo.commit("first")
    assert h is not None
    assert head_commit(repo) == h
    commit = spawn.Commit.from_content(repo.load_object(h).content)
    assert commit.parent_hashes == []
    assert commit.message == "first"
    assert commit_paths(repo, h) == {"a.txt"}


def test_commit_supports_nested_directories(repo):
    write(repo, "top.txt", "t")
    write(repo, "d/e/leaf.txt", "l")
    repo.add_path("top.txt")
    repo.add_path("d")
    h = repo.commit("nested")
    assert commit_paths(repo, h) == {"top.txt", "d/e/leaf.txt"}


def test_second_commit_has_first_as_parent(repo):
    write(repo, "a.txt", "A")
    repo.add_path("a.txt")
    c1 = repo.commit("one")
    write(repo, "a.txt", "A2")
    repo.add_path("a.txt")
    c2 = repo.commit("two")
    assert c1 != c2
    parent = spawn.Commit.from_content(repo.load_object(c2).content).parent_hashes
    assert parent == [c1]


def test_workaround_readding_everything_keeps_all_files(repo):
    """Today's only way to get cumulative commits; must stay valid after the fix."""
    write(repo, "a.txt", "A")
    repo.add_path("a.txt")
    repo.commit("one")
    write(repo, "b.txt", "B")
    repo.add_path("a.txt")
    repo.add_path("b.txt")
    c2 = repo.commit("two")
    assert commit_paths(repo, c2) == {"a.txt", "b.txt"}


def test_commit_with_nothing_staged_is_rejected(repo):
    assert repo.commit("empty") is None


def test_commit_identical_tree_is_rejected(repo):
    write(repo, "a.txt", "A")
    repo.add_path("a.txt")
    repo.commit("one")
    repo.add_path("a.txt")  # same content again
    assert repo.commit("duplicate") is None


def test_commit_records_custom_author(repo):
    write(repo, "a.txt", "A")
    repo.add_path("a.txt")
    h = repo.commit("m", author="Ada <ada@example.com>")
    c = spawn.Commit.from_content(repo.load_object(h).content)
    assert c.author == "Ada <ada@example.com>"


def test_history_lists_commits_newest_first_and_honours_limit(repo):
    hashes = []
    for i in range(3):
        write(repo, "a.txt", f"v{i}")
        repo.add_path("a.txt")
        hashes.append(repo.commit(f"msg-{i}"))
    assert [h for h, _ in repo.history(10)] == hashes[::-1]
    assert [c.message for _, c in repo.history(10)] == ["msg-2", "msg-1", "msg-0"]
    assert [c.message for _, c in repo.history(2)] == ["msg-2", "msg-1"]
    assert list(repo.history(0)) == []


def test_history_without_commits(repo):
    assert repo.head_commit() is None
    assert list(repo.history()) == []


# --------------------------------------------------------------- branches --
def _one_commit(repo):
    write(repo, "f.txt", "1")
    repo.add_path("f.txt")
    return repo.commit("c1")


def test_branch_creates_ref_at_current_commit_without_switching(repo):
    c1 = _one_commit(repo)
    assert repo.create_branch("feature") is True
    assert repo.get_branch_commit("feature") == c1
    assert repo.get_current_branch() == "master"


def test_list_branches_is_sorted(repo):
    _one_commit(repo)
    repo.create_branch("zeta")
    repo.create_branch("feature")
    assert repo.list_branches() == ["feature", "master", "zeta"]


def test_branch_before_first_commit_is_a_noop(repo):
    assert repo.create_branch("feature") is False
    assert not (repo.heads_dir / "feature").exists()


def test_delete_other_branch(repo):
    _one_commit(repo)
    repo.create_branch("feature")
    assert repo.delete_branch("feature") is True
    assert not (repo.heads_dir / "feature").exists()


def test_delete_missing_branch_reports_false(repo):
    assert repo.delete_branch("ghost") is False


# --------------------------------------------------------------- checkout --
def test_checkout_new_branch_switches_head(repo):
    c1 = _one_commit(repo)
    outcome = repo.checkout("feature", create_branch=True)
    assert outcome is spawn.CheckoutOutcome.CREATED_AND_SWITCHED
    assert repo.get_current_branch() == "feature"
    assert repo.get_branch_commit("feature") == c1
    assert read(repo, "f.txt") == "1"


def test_checkout_unknown_branch_does_not_switch(repo):
    _one_commit(repo)
    outcome = repo.checkout("ghost", create_branch=False)
    assert outcome is spawn.CheckoutOutcome.NOT_FOUND
    assert repo.get_current_branch() == "master"


def test_checkout_new_branch_without_commits_is_refused(repo):
    outcome = repo.checkout("feature", create_branch=True)
    assert outcome is spawn.CheckoutOutcome.NO_COMMITS
    assert not (repo.heads_dir / "feature").exists()


def test_checkout_existing_branch_reports_plain_switch(repo):
    _one_commit(repo)
    repo.create_branch("dev")
    assert repo.checkout("dev", create_branch=False) is spawn.CheckoutOutcome.SWITCHED


def test_checkout_switches_and_restores_clean_working_tree(repo):
    _one_commit(repo)
    repo.checkout("dev", create_branch=True)
    write(repo, "f.txt", "2")
    repo.add_path("f.txt")
    repo.commit("c2-on-dev")
    repo.checkout("master", create_branch=False)
    assert read(repo, "f.txt") == "1"
    repo.checkout("dev", create_branch=False)
    assert read(repo, "f.txt") == "2"


def test_checkout_restores_nested_directories(repo):
    write(repo, "a/b/c.txt", "deep")
    repo.add_path("a")
    repo.commit("nested")
    repo.checkout("other", create_branch=True)
    write(repo, "a/b/c.txt", "changed")
    repo.add_path("a")
    repo.commit("changed on other")
    repo.checkout("master", create_branch=False)
    assert read(repo, "a/b/c.txt") == "deep"


# ----------------------------------------------------------------- status --
def test_status_reports_staged_new_file(repo):
    write(repo, "a.txt", "A")
    repo.add_path("a.txt")
    report = repo.status()
    assert report.branch == "master"
    assert report.staged == [("new file", "a.txt")]
    assert not report.is_clean


def test_status_reports_untracked_file(repo):
    write(repo, "u.txt", "U")
    assert repo.status().untracked == ["u.txt"]


def test_status_of_empty_repository_is_clean(repo):
    assert repo.status().is_clean


def test_status_reports_staged_file_deleted_from_working_tree(repo):
    write(repo, "a.txt", "A")
    repo.add_path("a.txt")
    (repo.path / "a.txt").unlink()
    report = repo.status()
    assert report.deleted == ["a.txt"]
    assert report.staged == [("new file", "a.txt")]


def test_status_reports_modified_after_staging(repo):
    write(repo, "a.txt", "v1")
    repo.add_path("a.txt")
    write(repo, "a.txt", "v2")
    assert repo.status().unstaged == ["a.txt"]
