"""Characterization tests: object model, hashing, (de)serialization."""
import hashlib
import zlib

import git_from_scratch


def test_blob_hash_matches_real_git_vector():
    # `echo hello | git hash-object --stdin`
    assert git_from_scratch.Blob(b"hello\n").hash() == "ce013625030ba8dba906f756967f9e9ca394464a"


def test_empty_blob_hash_matches_real_git():
    assert git_from_scratch.Blob(b"").hash() == "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"


def test_empty_tree_hash_matches_real_git():
    assert git_from_scratch.Tree().hash() == "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


def test_hash_is_sha1_of_header_plus_content():
    blob = git_from_scratch.Blob(b"abc")
    expected = hashlib.sha1(b"blob 3\0abc").hexdigest()
    assert blob.hash() == expected


def test_serialize_is_zlib_of_header_plus_content():
    blob = git_from_scratch.Blob(b"some content")
    assert zlib.decompress(blob.serialize()) == b"blob 12\0some content"


def test_deserialize_round_trip_preserves_type_and_content():
    blob = git_from_scratch.Blob(b"\x00binary\xff\n")
    restored = git_from_scratch.GitObject.deserialize(blob.serialize())
    assert restored.type == "blob"
    assert restored.content == blob.content
    assert restored.hash() == blob.hash()


def test_tree_round_trip_preserves_entries():
    entries = [("100644", "a.txt", "a" * 40), ("40000", "sub", "b" * 40)]
    tree = git_from_scratch.Tree(list(entries))
    parsed = git_from_scratch.Tree.from_content(tree.content)
    assert sorted(parsed.entries) == sorted(entries)


def test_tree_hash_is_independent_of_insertion_order():
    t1, t2 = git_from_scratch.Tree(), git_from_scratch.Tree()
    t1.add_entry("100644", "a", "1" * 40)
    t1.add_entry("100644", "b", "2" * 40)
    t2.add_entry("100644", "b", "2" * 40)
    t2.add_entry("100644", "a", "1" * 40)
    assert t1.hash() == t2.hash()


def test_commit_serialization_layout():
    c = git_from_scratch.Commit("t" * 40, ["p" * 40], "A <a@x>", "C <c@x>", "msg", 1700000000)
    assert c.content.decode().split("\n") == [
        "tree " + "t" * 40,
        "parent " + "p" * 40,
        "author A <a@x> 1700000000 +0000",
        "committer C <c@x> 1700000000 +0000",
        "",
        "msg",
        "",  # the message ends with a newline, as in Git
    ]


def test_commit_round_trip_preserves_hash():
    c = git_from_scratch.Commit("t" * 40, [], "A <a@x>", "A <a@x>", "line1\n\nbody", 1700000000)
    restored = git_from_scratch.Commit.from_content(c.content)
    assert restored.hash() == c.hash()
    assert restored.message == "line1\n\nbody"
    assert restored.parent_hashes == []
