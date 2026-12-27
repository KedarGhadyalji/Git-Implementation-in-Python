"""Damaged data is reported, never used (audit G, H)."""
import zlib

import pytest

import git_from_scratch
from git_from_scratch.errors import CorruptRepositoryError, InvalidCommitError
from tests.helpers import write


def object_file(repo, obj_hash):
    return repo.objects_dir / obj_hash[:2] / obj_hash[2:]


@pytest.mark.parametrize("damage", [b"", b"junk", zlib.compress(b"blob 3\0bad")])
def test_damaged_object_is_refused_then_repaired(repo, damage):
    blob = git_from_scratch.Blob(b"good")
    obj_hash = repo.store_object(blob)
    object_file(repo, obj_hash).write_bytes(damage)
    with pytest.raises(CorruptRepositoryError):
        repo.load_object(obj_hash)
    repo.store_object(blob)
    assert repo.load_object(obj_hash).content == b"good"


@pytest.mark.parametrize("value", ["", "nonsense", "../../x"])
def test_a_damaged_branch_file_is_reported(repo, value):
    (repo.heads_dir / "master").write_text(value)
    with pytest.raises(CorruptRepositoryError):
        repo.head_commit()


@pytest.mark.parametrize("message, author", [
    ("", "a <a@b>"), ("  \n", "a <a@b>"), ("m", "nobody"), ("m", "a <a\n@b>"), ("m", ""),
])
def test_unusable_commit_details_are_refused(repo, message, author):
    write(repo, "a", "a")
    repo.add_path("a")
    with pytest.raises(InvalidCommitError):
        repo.commit(message, author)
    assert repo.head_commit() is None


def test_multi_line_message_survives(repo):
    write(repo, "a", "a")
    repo.add_path("a")
    repo.commit("title\n\nbody")
    assert next(repo.history())[1].message == "title\n\nbody"
