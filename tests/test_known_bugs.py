"""Regression tests for bugs confirmed in the Stage 0 audit.

Each test asserts the CORRECT behaviour and is currently expected to fail
(strict xfail). They are the acceptance criteria for the later stages: a fix
makes its test pass, strict mode flags it, and the marker is then deleted.

Letters refer to the audit report (section 4). Bugs that have been fixed move
out of this file into regular regression tests (A and D in Stage 3).
"""
from __future__ import annotations

import contextlib
import shutil
import os
import subprocess
import sys
from pathlib import Path

import pytest

import git_from_scratch as spawn
from tests.helpers import commit_paths, head_commit, known_bug, read, snapshot_git_dir, write

MAIN = Path(__file__).resolve().parent.parent / "main.py"


def attempt(fn, *args, **kwargs):
    """Run an operation that SHOULD be refused; the refusal style (exception
    vs message) is decided later, so tests only assert on resulting state."""
    with contextlib.suppress(Exception):
        return fn(*args, **kwargs)


def commit_file(repo, name, text, msg):
    write(repo, name, text)
    repo.add_path(name)
    return repo.commit(msg)


# ======================================================================
# B. Checkout safety
# ======================================================================
def _two_branches(repo):
    """master: f=1 ; dev: f=2 (+g.txt). Ends on master with a clean tree."""
    write(repo, "f.txt", "1")
    repo.add_path("f.txt")
    repo.commit("c1")
    repo.checkout("dev", create_branch=True)
    write(repo, "f.txt", "2")
    write(repo, "g.txt", "from-dev")
    repo.add_path("f.txt")
    repo.add_path("g.txt")
    repo.commit("c2")
    repo.checkout("master", create_branch=False)


@known_bug("B", 6, "checkout overwrites uncommitted edits to tracked files")
def test_checkout_refuses_to_discard_uncommitted_edit(repo):
    _two_branches(repo)
    write(repo, "f.txt", "UNSAVED")
    attempt(repo.checkout, "dev", False)
    assert read(repo, "f.txt") == "UNSAVED"
    assert repo.get_current_branch() == "master"


@known_bug("B", 6, "even `checkout -b new` and same-branch checkout wipe edits")
def test_checkout_new_branch_keeps_uncommitted_edit(repo):
    _two_branches(repo)
    write(repo, "f.txt", "UNSAVED")
    attempt(repo.checkout, "topic", True)
    assert read(repo, "f.txt") == "UNSAVED"


@known_bug("B", 6, "untracked files colliding with the target tree are overwritten")
def test_checkout_refuses_to_overwrite_untracked_file(repo):
    _two_branches(repo)
    write(repo, "g.txt", "MY-UNTRACKED-NOTES")
    attempt(repo.checkout, "dev", False)
    assert read(repo, "g.txt") == "MY-UNTRACKED-NOTES"


@known_bug("B", 6, "staged changes are silently discarded by checkout")
def test_checkout_does_not_silently_drop_staged_changes(repo):
    _two_branches(repo)
    write(repo, "f.txt", "STAGED")
    repo.add_path("f.txt")
    attempt(repo.checkout, "dev", False)
    assert repo.load_index().get("f.txt") == spawn.Blob(b"STAGED").hash() or (
        read(repo, "f.txt") == "STAGED"
    )


@known_bug("B", 6, "HEAD/files are mutated before the restore can fail")
def test_failed_checkout_leaves_repository_unchanged(repo):
    _two_branches(repo)  # on master, clean: f.txt == "1", no g.txt
    blob = spawn.Blob(b"from-dev").hash()
    (repo.objects_dir / blob[:2] / blob[2:]).unlink()  # dev now unrestorable
    before_head = (repo.git_dir / "HEAD").read_text()
    attempt(repo.checkout, "dev", False)
    assert (repo.git_dir / "HEAD").read_text() == before_head
    assert read(repo, "f.txt") == "1"
    assert not (repo.path / "g.txt").exists()


@known_bug("B", 6, "file<->directory conflict aborts after files were deleted")
def test_checkout_file_directory_conflict_is_atomic(repo):
    write(repo, "x/y.txt", "in-dir")
    repo.add_path("x")
    repo.commit("dir x")
    # craft a branch whose tree has a FILE named x
    blob = repo.store_object(spawn.Blob(b"i am a file\n"))
    tree = spawn.Tree()
    tree.add_entry("100644", "x", blob)
    commit = spawn.Commit(repo.store_object(tree), [], "a", "a", "file x")
    repo.set_branch_commit("filex", repo.store_object(commit))
    attempt(repo.checkout, "filex", False)
    # either the switch fully succeeded or nothing changed at all
    switched = repo.get_current_branch() == "filex"
    if switched:
        assert (repo.path / "x").is_file()
    else:
        assert read(repo, "x/y.txt") == "in-dir"


# ======================================================================
# C. Branch management
# ======================================================================
@known_bug("C", 5, "branch -d happily deletes the checked-out branch")
def test_cannot_delete_current_branch(repo):
    commit_file(repo, "f.txt", "1", "c1")
    attempt(repo.delete_branch, "master")
    assert (repo.heads_dir / "master").exists()


@known_bug("C", 5, "`branch <existing>` silently moves the branch pointer")
def test_branch_does_not_overwrite_existing_branch(repo):
    c1 = commit_file(repo, "f.txt", "1", "c1")
    repo.create_branch("old")
    commit_file(repo, "f.txt", "2", "c2")
    attempt(repo.create_branch, "old")
    assert repo.get_branch_commit("old") == c1


@known_bug("C", 5, "`checkout -b <existing>` is accepted instead of rejected")
def test_checkout_dash_b_rejects_existing_branch(repo):
    commit_file(repo, "f.txt", "1", "c1")
    repo.create_branch("dup")
    attempt(repo.checkout, "dup", True)
    assert repo.get_current_branch() == "master"


@known_bug("C", 5, "deleting a missing branch should be an error, not exit 0")
def test_deleting_missing_branch_is_an_error(repo):
    commit_file(repo, "f.txt", "1", "c1")
    with pytest.raises(Exception):
        repo.delete_branch("ghost")


@known_bug("C", 5, "branch names are not validated (corrupts HEAD, escapes refs/)")
@pytest.mark.parametrize(
    "bad_name",
    ["../../HEAD", "../../index", "a..b", "bad name", "x.lock", "trail/", "-lead", "a~b"],
)
def test_invalid_branch_names_leave_repository_untouched(repo, bad_name):
    commit_file(repo, "f.txt", "1", "c1")
    before = snapshot_git_dir(repo)
    attempt(repo.create_branch, bad_name)
    assert snapshot_git_dir(repo) == before


@known_bug("C", 5, "branch names are not validated on checkout -b either")
def test_checkout_dash_b_rejects_invalid_name(repo):
    commit_file(repo, "f.txt", "1", "c1")
    before = snapshot_git_dir(repo)
    attempt(repo.checkout, "../../HEAD", True)
    assert snapshot_git_dir(repo) == before


# ======================================================================
# E. Paths are not normalised or contained
# ======================================================================
@known_bug("E", 6, "add accepts paths outside the repository ('..')")
def test_add_rejects_paths_outside_repository(nested_repo):
    (nested_repo.path.parent / "secret.txt").write_text("outside")
    attempt(nested_repo.add_path, "../secret.txt")
    assert not any(k.startswith("..") for k in nested_repo.load_index())


@known_bug("E", 6, "'./a.txt' and 'a.txt' become two different index keys")
def test_add_normalises_dot_slash_paths(repo):
    write(repo, "a.txt", "A")
    repo.add_path("./a.txt")
    repo.add_path("a.txt")
    assert list(repo.load_index()) == ["a.txt"]


@known_bug("E", 6, "files inside .git can be staged")
def test_add_rejects_files_inside_git_dir(repo):
    attempt(repo.add_path, ".git/HEAD")
    assert not any(k.startswith(".git") for k in repo.load_index())


@known_bug("E", 6, "checkout trusts tree entry names (path traversal on restore)")
def test_checkout_refuses_tree_entries_that_escape_the_repo(nested_repo):
    r = nested_repo
    commit_file(r, "base.txt", "b", "base")
    blob = r.store_object(spawn.Blob(b"pwned\n"))
    tree = spawn.Tree()
    tree.add_entry("100644", "../escaped.txt", blob)
    evil = spawn.Commit(r.store_object(tree), [], "a", "a", "evil")
    r.set_branch_commit("evil", r.store_object(evil))
    attempt(r.checkout, "evil", False)
    assert not (r.path.parent / "escaped.txt").exists()


# ======================================================================
# G. Integrity and durability
# ======================================================================
@known_bug("G", 7, "load_object never verifies the object's hash")
def test_load_object_detects_tampering(repo):
    import zlib

    h = repo.store_object(spawn.Blob(b"original"))
    (repo.objects_dir / h[:2] / h[2:]).write_bytes(zlib.compress(b"blob 6\0TAMPER"))
    with pytest.raises(Exception):
        repo.load_object(h)


@known_bug("G", 7, "a truncated object file is never repaired by re-adding")
def test_truncated_object_is_repaired_on_readd(repo):
    write(repo, "a.txt", "hello\n")
    repo.add_path("a.txt")
    h = repo.load_index()["a.txt"]
    f = repo.objects_dir / h[:2] / h[2:]
    f.write_bytes(f.read_bytes()[:5])  # simulate a crash mid-write
    repo.add_path("a.txt")
    assert repo.load_object(h).content == b"hello\n"


# ======================================================================
# H. Smaller confirmed issues
# ======================================================================
@known_bug("H", 7, "Tree.from_content() leaves .content empty, so hash() is wrong")
def test_parsed_tree_rehashes_to_same_value():
    t = spawn.Tree([("100644", "a.txt", "a" * 40)])
    assert spawn.Tree.from_content(t.content).hash() == t.hash()


@known_bug("H", 7, "--author may contain newlines and inject commit headers")
def test_author_with_newline_cannot_inject_headers(repo):
    write(repo, "a.txt", "A")
    repo.add_path("a.txt")
    h = attempt(repo.commit, "m", "x <x@y>\ncommitter evil <e@e> 1")
    if h:
        lines = repo.load_object(h).content.decode().split("\n")
        assert sum(1 for line in lines if line.startswith("committer ")) == 1


def _cli(cwd, *args):
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([sys.executable, str(MAIN), *args], cwd=cwd, env=env,
                          capture_output=True, text=True, timeout=30)


@known_bug("H", 7, "failures such as 'not a repository' exit with status 0")
def test_cli_not_a_repository_exits_nonzero(tmp_path):
    assert _cli(tmp_path, "status").returncode != 0


@known_bug("H", 7, "'checkout <missing>' exits 0 and prints a literal '{branch}'")
def test_cli_checkout_missing_branch_exits_nonzero_with_clean_message(tmp_path):
    _cli(tmp_path, "init")
    (tmp_path / "f").write_text("1")
    _cli(tmp_path, "add", "f")
    _cli(tmp_path, "commit", "-m", "c1")
    r = _cli(tmp_path, "checkout", "nope")
    assert r.returncode != 0
    assert "{branch}" not in r.stdout + r.stderr


@known_bug("H", 7, "commands only work from the repository root")
def test_cli_works_from_subdirectory(tmp_path):
    _cli(tmp_path, "init")
    sub = tmp_path / "sub"
    sub.mkdir()
    assert "Not a git repository" not in _cli(sub, "status").stdout


# ======================================================================
# F. Foreign .git directories (decision 1: refuse to touch a real Git repo)
# ======================================================================
# Real Git is needed to build a faithful stand-in; skipped when unavailable.
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")

_GIT_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
_GIT_ENV.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
                GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")


def _real_git_repo(root: Path) -> None:
    for cmd in (["init", "-q"], ["symbolic-ref", "HEAD", "refs/heads/main"]):
        subprocess.run(["git", *cmd], cwd=root, env=_GIT_ENV, check=True)
    (root / "f.txt").write_text("hi\n")
    for cmd in (["add", "f.txt"], ["commit", "-q", "-m", "real"], ["branch", "other"]):
        subprocess.run(["git", *cmd], cwd=root, env=_GIT_ENV, check=True)


def _tree_snapshot(root: Path) -> dict:
    return {str(p.relative_to(root)): p.read_bytes()
            for p in sorted(root.rglob("*")) if p.is_file()}


_FOREIGN_OPS = {
    "add": lambda r: r.add_path("f.txt"),
    "commit": lambda r: r.commit("x"),
    "status": lambda r: r.status(),
    "init": lambda r: r.init(),
    "branch-create": lambda r: r.create_branch("x"),
    "branch-delete": lambda r: r.delete_branch("other"),
    "checkout": lambda r: r.checkout("other", False),
    "checkout-new": lambda r: r.checkout("newb", True),
}
_UNSAFE = {"branch-create", "branch-delete", "checkout", "checkout-new"}


@needs_git
@pytest.mark.parametrize(
    "op",
    [pytest.param(name, marks=known_bug("F", 6, "writes into a real Git repository (checkout "
                                          "overwrites its binary index with JSON)"))
     if name in _UNSAFE else name for name in _FOREIGN_OPS],
)
def test_operations_leave_a_real_git_repository_untouched(tmp_path, op):
    _real_git_repo(tmp_path)
    before = _tree_snapshot(tmp_path)
    attempt(_FOREIGN_OPS[op], spawn.Repository(tmp_path))
    assert _tree_snapshot(tmp_path) == before
