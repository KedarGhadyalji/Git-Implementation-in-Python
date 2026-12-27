"""Characterization tests: repository layout and loose-object storage."""
import zlib

import pytest

import git_from_scratch


def test_init_creates_git_layout(tmp_path, capsys):
    r = git_from_scratch.Repository(tmp_path)
    assert r.init() is True
    assert (tmp_path / ".pygit" / "objects").is_dir()
    assert (tmp_path / ".pygit" / "refs" / "heads").is_dir()
    assert (tmp_path / ".pygit" / "HEAD").read_text() == "ref: refs/heads/master\n"
    assert r.load_index() == {}


def test_init_twice_returns_false_and_keeps_repo(repo):
    assert repo.init() is False


def test_store_object_writes_sharded_zlib_file(repo):
    blob = git_from_scratch.Blob(b"payload")
    h = repo.store_object(blob)
    f = repo.objects_dir / h[:2] / h[2:]
    assert f.is_file()
    assert zlib.decompress(f.read_bytes()) == b"blob 7\0payload"


def test_store_object_deduplicates_identical_content(repo):
    h1 = repo.store_object(git_from_scratch.Blob(b"same"))
    h2 = repo.store_object(git_from_scratch.Blob(b"same"))
    assert h1 == h2
    assert len([p for p in repo.objects_dir.rglob("*") if p.is_file()]) == 1


def test_load_object_round_trip(repo):
    h = repo.store_object(git_from_scratch.Blob(b"data"))
    obj = repo.load_object(h)
    assert (obj.type, obj.content) == ("blob", b"data")


def test_load_missing_object_raises(repo):
    with pytest.raises(FileNotFoundError):
        repo.load_object("0" * 40)
