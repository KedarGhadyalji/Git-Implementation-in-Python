"""Real Git reads what this project writes (Git is only the referee)."""
import shutil
import subprocess

import pytest

from tests.helpers import write
from tests.test_known_bugs import _GIT_ENV

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


def test_git_accepts_our_objects_and_computes_the_same_tree(repo, tmp_path):
    # names chosen so that Git's folder ordering matters
    for name in ("a.b", "a/c", "a0", "z/y/x"):
        write(repo, name, name)
        repo.add_path(name)
    head = repo.commit("first")

    other = tmp_path / "git"
    subprocess.run(["git", "init", "-q", str(other)], env=_GIT_ENV, check=True)
    shutil.copytree(repo.objects_dir, other / ".git" / "objects", dirs_exist_ok=True)

    def git(*args):
        return subprocess.run(["git", *args], cwd=other, env=_GIT_ENV, check=True,
                              capture_output=True, text=True).stdout.strip()

    git("update-ref", "refs/heads/check", head)
    git("fsck", "--strict")
    git("read-tree", head)
    assert git("write-tree") == git("rev-parse", head + "^{tree}")
