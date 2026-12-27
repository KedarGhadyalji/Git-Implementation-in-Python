"""Checkout with unsaved work, compared with real Git (used only as a referee)."""
import shutil
import subprocess

import pytest

import git_from_scratch
from tests.test_known_bugs import _GIT_ENV

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")

# (path, text) edits made on master before `checkout dev`; None deletes.
# The flag says whether the edit is also staged.
CASES = {
    "clean": ([], False),
    "edit changed file": ([("f", "x")], False),
    "edit unchanged file": ([("same", "x")], False),
    "stage unchanged file": ([("same", "x")], True),
    "stage what the target has": ([("f", "2")], True),
    "delete changed file": ([("f", None)], False),
    "staged delete of changed file": ([("f", None)], True),
    "untracked in the way": ([("g", "mine")], False),
    "untracked but identical": ([("g", "g")], False),
    "unrelated untracked": ([("u", "u")], False),
    "untracked file where a folder goes": ([("d", "mine")], False),
}


def put(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8")) if text is not None else path.unlink()


def files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and not {".git", ".pygit"} & set(p.parts)}


@pytest.mark.parametrize("case", CASES)
def test_checkout_agrees_with_git(tmp_path, case):
    edits, staged = CASES[case]
    ours, theirs = tmp_path / "ours", tmp_path / "theirs"
    ours.mkdir()
    theirs.mkdir()
    repo = git_from_scratch.Repository(ours)
    repo.init()

    def git(*args):
        return subprocess.run(["git", "-c", "core.autocrlf=false", *args], cwd=theirs,
                              env=_GIT_ENV, capture_output=True)

    def both(changes, stage):
        for name, text in changes:
            put(ours, name, text)
            put(theirs, name, text)
            if stage:
                repo.add_path(name)
                git("add", "-A", "--", name)

    git("init", "-q")
    git("symbolic-ref", "HEAD", "refs/heads/master")
    both([("f", "1"), ("same", "s")], True)
    repo.commit("c1")
    git("commit", "-qm", "c1")
    repo.checkout("dev", True)
    git("checkout", "-qb", "dev")
    both([("f", "2"), ("g", "g"), ("d/e", "e")], True)
    repo.commit("c2")
    git("commit", "-qm", "c2")
    repo.checkout("master", False)
    git("checkout", "-q", "master")
    both(edits, staged)

    try:
        repo.checkout("dev", False)
        switched = True
    except git_from_scratch.errors.CheckoutConflictError:
        switched = False
    assert switched == (git("checkout", "-q", "dev").returncode == 0)
    assert files(ours) == files(theirs)
    listed = git("ls-files", "-s").stdout.decode().splitlines()
    assert repo.load_index() == {line.split("\t")[1]: line.split()[1] for line in listed}
