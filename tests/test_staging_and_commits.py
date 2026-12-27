"""The index is the complete snapshot of the next commit (Stage 3).

Fixes audit bug A (commits lost earlier files) and, as a consequence, bug D
(``status`` called a modified or deleted committed file "clean"). Also covers
staging deletions and the safety of the persistent index.
"""
import pytest

import git_from_scratch
from git_from_scratch.errors import CorruptIndexError
from tests.helpers import commit_paths, head_commit, read, write

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


def commit_file(repo, name, text, msg):
    write(repo, name, text)
    repo.add_path(name)
    return repo.commit(msg)


def head_tree(repo) -> str:
    return git_from_scratch.Commit.from_content(repo.load_object(head_commit(repo)).content).tree_hash


# ------------------------------------------------- sequential commits (A) --
def test_second_commit_contains_both_files(repo):
    commit_file(repo, "a.txt", "A", "add A")
    c2 = commit_file(repo, "b.txt", "B", "add B")
    assert commit_paths(repo, c2) == {"a.txt", "b.txt"}


def test_files_accumulate_over_many_commits(repo):
    seen = []
    for name in ["a", "b", "c", "d"]:
        h = commit_file(repo, name, name.upper(), f"add {name}")
        seen.append(name)
        assert commit_paths(repo, h) == set(seen)


def test_nested_files_accumulate_across_commits(repo):
    commit_file(repo, "src/x.py", "x", "x")
    c2 = commit_file(repo, "src/y.py", "y", "y")
    assert commit_paths(repo, c2) == {"src/x.py", "src/y.py"}


def test_untouched_files_keep_their_blob_across_commits(repo):
    commit_file(repo, "keep.txt", "same", "one")
    first = repo.build_index_from_tree(head_tree(repo))["keep.txt"]
    commit_file(repo, "other.txt", "x", "two")
    assert repo.build_index_from_tree(head_tree(repo))["keep.txt"] == first


def test_modifying_one_file_keeps_the_others(repo):
    commit_file(repo, "a.txt", "A", "one")
    commit_file(repo, "b.txt", "B", "two")
    c3 = commit_file(repo, "a.txt", "A2", "three")
    flat = repo.build_index_from_tree(
        git_from_scratch.Commit.from_content(repo.load_object(c3).content).tree_hash)
    assert set(flat) == {"a.txt", "b.txt"}
    assert flat["a.txt"] == git_from_scratch.Blob(b"A2").hash()
    assert flat["b.txt"] == git_from_scratch.Blob(b"B").hash()


def test_checkout_round_trip_keeps_both_files(repo):
    """add A -> commit -> add B -> commit -> checkout elsewhere and back."""
    commit_file(repo, "a.txt", "A", "add A")
    repo.create_branch("old")  # pointer at commit 1
    commit_file(repo, "b.txt", "B", "add B")
    assert read(repo, "a.txt") == "A" and read(repo, "b.txt") == "B"

    repo.checkout("old", create_branch=False)
    assert (repo.path / "a.txt").exists()
    assert not (repo.path / "b.txt").exists()  # B is not part of commit 1

    repo.checkout("master", create_branch=False)
    assert read(repo, "a.txt") == "A"
    assert read(repo, "b.txt") == "B"


# ------------------------------------------------- the index is persistent --
def test_commit_does_not_clear_the_index(repo):
    commit_file(repo, "a.txt", "A", "add A")
    assert "a.txt" in repo.load_index()


def test_index_equals_head_tree_after_commit(repo):
    commit_file(repo, "a.txt", "A", "one")
    commit_file(repo, "d/b.txt", "B", "two")
    assert repo.load_index() == repo.build_index_from_tree(head_tree(repo))


def test_checkout_resets_index_to_the_target_tree(repo):
    commit_file(repo, "a.txt", "A", "one")
    repo.create_branch("old")
    commit_file(repo, "b.txt", "B", "two")
    repo.checkout("old", create_branch=False)
    assert set(repo.load_index()) == {"a.txt"}
    repo.checkout("master", create_branch=False)
    assert set(repo.load_index()) == {"a.txt", "b.txt"}


def test_modification_is_not_committed_until_added(repo):
    commit_file(repo, "a.txt", "v1", "one")
    write(repo, "a.txt", "v2")
    assert repo.commit("no add") is None
    repo.add_path("a.txt")
    c = repo.commit("with add")
    assert c is not None
    assert repo.build_index_from_tree(head_tree(repo))["a.txt"] == git_from_scratch.Blob(b"v2").hash()


# ------------------------------------------------------ staging deletions --
def test_deleted_file_can_be_staged_and_committed(repo):
    commit_file(repo, "a.txt", "A", "A")
    commit_file(repo, "b.txt", "B", "B")
    (repo.path / "a.txt").unlink()
    result = repo.add_path("a.txt")  # staging a deletion
    assert (result.kind, result.removed) == ("removed", 1)
    c3 = repo.commit("remove A")
    assert commit_paths(repo, c3) == {"b.txt"}


def test_deleting_a_file_does_not_affect_history(repo):
    c1 = commit_file(repo, "a.txt", "A", "one")
    (repo.path / "a.txt").unlink()
    repo.add_path("a.txt")
    repo.commit("remove")
    assert commit_paths(repo, c1) == {"a.txt"}


def test_adding_a_missing_untracked_path_is_still_an_error(repo):
    with pytest.raises(FileNotFoundError):
        repo.add_path("never-existed.txt")


def test_deleted_directory_is_staged_as_a_whole(repo):
    commit_file(repo, "keep.txt", "k", "one")
    write(repo, "src/a.py", "a")
    write(repo, "src/deep/b.py", "b")
    repo.add_path("src")
    repo.commit("src")
    import shutil
    shutil.rmtree(repo.path / "src")
    result = repo.add_path("src")
    assert (result.kind, result.removed) == ("removed", 2)
    assert commit_paths(repo, repo.commit("drop src")) == {"keep.txt"}


def test_adding_a_directory_also_stages_deletions_inside_it(repo):
    write(repo, "src/a.py", "a")
    write(repo, "src/b.py", "b")
    write(repo, "top.txt", "t")
    repo.add_path("src")
    repo.add_path("top.txt")
    repo.commit("c1")
    (repo.path / "src" / "a.py").unlink()
    result = repo.add_path("src")
    assert (result.kind, result.count, result.removed) == ("directory", 0, 1)  # b.py is unchanged
    assert commit_paths(repo, repo.commit("c2")) == {"src/b.py", "top.txt"}


def test_adding_a_directory_whose_files_are_all_gone_stages_the_deletions(repo):
    """The directory still exists but is empty: nothing staged, all removed."""
    write(repo, "d/a", "a")
    write(repo, "d/b", "b")
    write(repo, "keep", "k")
    repo.add_path(".")
    repo.commit("c1")
    (repo.path / "d" / "a").unlink()
    (repo.path / "d" / "b").unlink()
    assert (repo.path / "d").is_dir()
    result = repo.add_path("d")
    assert (result.kind, result.count, result.removed) == ("directory", 0, 2)
    assert commit_paths(repo, repo.commit("c2")) == {"keep"}


def test_add_dot_stages_new_modified_and_deleted_files(repo):
    for n in ("a", "b", "c"):
        write(repo, n, n)
    repo.add_path(".")
    repo.commit("c1")
    write(repo, "a", "changed")
    (repo.path / "b").unlink()
    write(repo, "new", "n")
    repo.add_path(".")
    flat = repo.load_index()
    assert set(flat) == {"a", "c", "new"}
    assert flat["a"] == git_from_scratch.Blob(b"changed").hash()


def test_committing_the_deletion_of_every_file_gives_the_empty_tree(repo):
    commit_file(repo, "only.txt", "x", "one")
    (repo.path / "only.txt").unlink()
    repo.add_path("only.txt")
    assert repo.commit("empty") is not None
    assert head_tree(repo) == EMPTY_TREE


def test_first_commit_with_nothing_staged_is_still_rejected(repo):
    assert repo.commit("empty") is None
    assert head_commit(repo) is None


def test_nothing_to_commit_writes_no_objects(repo):
    before = {p for p in repo.objects_dir.rglob("*") if p.is_file()}
    repo.commit("nothing")
    assert {p for p in repo.objects_dir.rglob("*") if p.is_file()} == before


# ------------------------------------------------------------------ status --
def test_status_is_clean_after_each_commit(repo):
    commit_file(repo, "a.txt", "A", "one")
    assert repo.status().is_clean
    commit_file(repo, "b.txt", "B", "two")
    assert repo.status().is_clean


def test_status_reports_modified_committed_file(repo):
    commit_file(repo, "f.txt", "v1", "c1")
    write(repo, "f.txt", "v2")
    report = repo.status()
    assert report.unstaged == ["f.txt"]
    assert not report.is_clean


def test_status_reports_deleted_committed_file(repo):
    commit_file(repo, "f.txt", "v1", "c1")
    (repo.path / "f.txt").unlink()
    report = repo.status()
    assert report.deleted == ["f.txt"]
    assert not report.is_clean


def test_status_reports_staged_modification_and_deletion(repo):
    commit_file(repo, "m.txt", "v1", "c1")
    commit_file(repo, "d.txt", "x", "c2")
    write(repo, "m.txt", "v2")
    repo.add_path("m.txt")
    (repo.path / "d.txt").unlink()
    repo.add_path("d.txt")
    report = repo.status()
    assert report.staged == [("deleted", "d.txt"), ("modified", "m.txt")]
    assert report.unstaged == [] and report.deleted == [] and report.untracked == []


def test_file_recreated_after_staged_deletion_is_untracked(repo):
    commit_file(repo, "a.txt", "A", "c1")
    (repo.path / "a.txt").unlink()
    repo.add_path("a.txt")
    write(repo, "a.txt", "back")
    report = repo.status()
    assert report.staged == [("deleted", "a.txt")]
    assert report.untracked == ["a.txt"]


def test_status_after_checkout_is_clean(repo):
    commit_file(repo, "a.txt", "A", "one")
    repo.create_branch("old")
    commit_file(repo, "b.txt", "B", "two")
    repo.checkout("old", create_branch=False)
    assert repo.status().is_clean


# --------------------------------------------------- index safety (bug G) --
def test_corrupt_index_is_reported_and_left_untouched(repo):
    write(repo, "a.txt", "A")
    (repo.git_dir / "index").write_text("{ not json")
    with pytest.raises(CorruptIndexError):
        repo.add_path("a.txt")
    assert (repo.git_dir / "index").read_text() == "{ not json"


@pytest.mark.parametrize("payload", ["[]", '"x"', '{"a": 1}', '{"a": ["b"]}', ""])
def test_index_with_unexpected_structure_is_rejected(repo, payload):
    (repo.git_dir / "index").write_text(payload)
    with pytest.raises(CorruptIndexError):
        repo.load_index()


def test_corrupt_index_cannot_silently_drop_history(repo):
    """The hazard the persistent index created: never commit from a bad index."""
    commit_file(repo, "a.txt", "A", "one")
    write(repo, "b.txt", "B")
    (repo.git_dir / "index").write_text("{ not json")
    with pytest.raises(CorruptIndexError):
        repo.add_path("b.txt")
    with pytest.raises(CorruptIndexError):
        repo.commit("would lose a.txt")
    assert commit_paths(repo, head_commit(repo)) == {"a.txt"}


def test_missing_index_is_rebuilt_from_head(repo):
    commit_file(repo, "a.txt", "A", "one")
    commit_file(repo, "d/b.txt", "B", "two")
    (repo.git_dir / "index").unlink()
    assert set(repo.load_index()) == {"a.txt", "d/b.txt"}
    assert repo.status().is_clean
    write(repo, "c.txt", "C")
    repo.add_path("c.txt")  # saves the rebuilt index plus the new file
    assert commit_paths(repo, repo.commit("three")) == {"a.txt", "d/b.txt", "c.txt"}


def test_missing_index_without_commits_is_empty(repo):
    (repo.git_dir / "index").unlink()
    assert repo.load_index() == {}
