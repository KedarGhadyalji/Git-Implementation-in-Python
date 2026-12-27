"""Branch operations checked against real Git (a test oracle only; skipped without git).

The same sequence of branch operations is run through this package and through
real Git. After every operation both must agree on:

* whether it succeeded or was refused,
* the set of branches, and
* which branch is checked out.

Names that only this package refuses (the Windows-safety rules, and "@", which Git
accepts) are left out; tests/test_refnames.py covers those. Differences that are deliberate: Git lets
``checkout -b`` run before the first commit and lets ``branch -d`` refuse an
unmerged branch; neither is exercised here (``branch -D`` is used for Git).
"""

import os
import shutil
import subprocess

import pytest

import git_from_scratch
from git_from_scratch.errors import GitError
from tests.helpers import write

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")

ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
ENV.update(
    GIT_CONFIG_GLOBAL=os.devnull,
    GIT_CONFIG_SYSTEM=os.devnull,
    GIT_AUTHOR_NAME="t",
    GIT_AUTHOR_EMAIL="t@t",
    GIT_COMMITTER_NAME="t",
    GIT_COMMITTER_EMAIL="t@t",
)

B = lambda n: ("branch", n)  # noqa: E731  create
D = lambda n: ("delete", n)  # noqa: E731
CO = lambda n: ("checkout", n)  # noqa: E731
COB = lambda n: ("checkout_b", n)  # noqa: E731

SCENARIOS = {
    "create_and_refuse_duplicates": [
        B("a"),
        B("a"),
        B("b"),
        COB("b"),
        CO("master"),
        B("c/d"),
        B("c/d"),
    ],
    "nested_names_and_conflicts": [
        B("feature/login"),
        B("feature"),
        B("feature/login/deep"),
        B("feature/signup"),
        B("x/y/z"),
        B("x/y"),
        B("x"),
    ],
    "delete_rules": [
        B("old"),
        D("old"),
        D("old"),
        D("master"),
        COB("other"),
        D("other"),
        D("master"),
        CO("other"),
    ],
    "deleting_nested_frees_the_parent_name": [
        B("f/x"),
        B("f/y"),
        B("f"),
        D("f/x"),
        B("f"),
        D("f/y"),
        B("f"),
        D("f/x"),
    ],
    "checkout_rules": [
        COB("dup"),
        COB("dup"),
        CO("master"),
        CO("dup"),
        CO("missing"),
        CO("dup"),
        COB("n/m"),
        CO("n"),
    ],
    "folder_name_is_not_a_branch": [
        B("feature/x"),
        CO("feature"),
        D("feature"),
        CO("feature/x"),
        CO("master"),
        D("feature/x"),
    ],
    "invalid_names_are_refused_by_both": [
        B("bad name"),
        B("a..b"),
        B("x.lock"),
        B("a~b"),
        B("a^b"),
        B("a:b"),
        B("a?b"),
        B("a*b"),
        B("a[b"),
        B("/a"),
        B("a/"),
        B("a//b"),
        B("a."),
        B("a/.b"),
        B("a@{b"),
        B("HEAD"),
        COB("bad name"),
        COB("a..b"),
        CO("a..b"),
        D("a..b"),
    ],
    "valid_unusual_names_are_accepted_by_both": [
        B("v1.0"),
        B("release-1.2"),
        B("UPPER"),
        B("a.b"),
        B("x@y"),
        B("0"),
        B("a/b/c/d/e"),
        COB("hotfix/2024-01-01"),
        CO("v1.0"),
    ],
}


class Pair:
    def __init__(self, tmp):
        self.ours_root, self.git_root = tmp / "ours", tmp / "git"
        self.ours_root.mkdir()
        self.git_root.mkdir()
        self.repo = git_from_scratch.Repository(self.ours_root)
        self.repo.init()
        self._git("init", "-q")
        self._git("symbolic-ref", "HEAD", "refs/heads/master")
        write(self.repo, "f.txt", "1")
        self.repo.add_path("f.txt")
        self.repo.commit("c1")
        (self.git_root / "f.txt").write_bytes(b"1")
        self._git("add", "f.txt")
        self._git("commit", "-q", "-m", "c1")

    def _git(self, *args):
        return subprocess.run(
            ["git", *args], cwd=self.git_root, env=ENV, text=True, capture_output=True
        )

    def run(self, op):
        kind, name = op
        try:
            if kind == "branch":
                ours = self.repo.create_branch(name) is True
            elif kind == "delete":
                self.repo.delete_branch(name)
                ours = True
            elif kind == "checkout":
                ours = (
                    self.repo.checkout(name, False)
                    is git_from_scratch.CheckoutOutcome.SWITCHED
                )
            else:
                ours = (
                    self.repo.checkout(name, True)
                    is git_from_scratch.CheckoutOutcome.CREATED_AND_SWITCHED
                )
        except GitError:
            ours = False
        git = {
            "branch": lambda: self._git("branch", "--", name),
            "delete": lambda: self._git("branch", "-D", "--", name),
            "checkout": lambda: self._git("checkout", "-q", name, "--"),
            "checkout_b": lambda: self._git("checkout", "-q", "-b", name),
        }[kind]().returncode == 0
        return ours, git

    def branches(self):
        theirs = self._git(
            "for-each-ref", "--format=%(refname:short)", "refs/heads"
        ).stdout.split()
        return self.repo.list_branches(), sorted(theirs)

    def current(self):
        return (
            self.repo.get_current_branch(),
            self._git("symbolic-ref", "--short", "HEAD").stdout.strip(),
        )


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_branch_operations_match_real_git(tmp_path, name):
    pair = Pair(tmp_path)
    for step, op in enumerate(SCENARIOS[name]):
        ours, git = pair.run(op)
        where = f"[{name}] step {step} {op!r}"
        assert ours == git, f"{where}: succeeded here={ours}, in git={git}"
        mine, theirs = pair.branches()
        assert mine == theirs, f"{where}: branches differ: {mine} vs {theirs}"
        mine, theirs = pair.current()
        assert mine == theirs, f"{where}: current branch differs: {mine} vs {theirs}"
