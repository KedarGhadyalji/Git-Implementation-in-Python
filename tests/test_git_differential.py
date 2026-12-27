"""Differential tests: run identical sessions through this implementation and
through real Git, and require the observable repository state to agree.

After EVERY operation we compare, between the two:

* the committed tree of HEAD       (path -> blob sha; blob shas are identical
                                    because the object format is compatible)
* the index                        (path -> blob sha)
* the files in the working tree    (path -> content)
* the status                       (staged / unstaged / deleted / untracked)
* whether a ``commit`` actually created a commit

Tree and commit *hashes* are not compared: tree ordering is a documented
difference and commits contain timestamps. Real Git is used only as a test
oracle (skipped when it is not installed); it never runs inside this project.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Set, Tuple

import pytest

import git_from_scratch

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")

# Never let an ambient GIT_DIR / GIT_WORK_TREE / config redirect git elsewhere.
ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
ENV.update(
    GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
    GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
    GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
)

Snapshot = Dict[str, object]


# --------------------------------------------------------------- real git ---
class RealGit:
    def __init__(self, root: Path):
        self.root = root
        self.run("init", "-q")
        self.run("symbolic-ref", "HEAD", "refs/heads/master")

    def run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=self.root, env=ENV, text=True,
                              capture_output=True, check=check)

    def add(self, *paths: str) -> None:
        self.run("add", "--", *paths)

    def commit(self, msg: str) -> bool:
        return self.run("commit", "-q", "-m", msg, check=False).returncode == 0

    def branch(self, name: str) -> None:
        self.run("branch", name)

    def checkout(self, name: str, create: bool) -> None:
        self.run("checkout", "-q", *(["-b"] if create else []), name)

    def head_tree(self) -> Dict[str, str]:
        if self.run("rev-parse", "-q", "--verify", "HEAD", check=False).returncode != 0:
            return {}
        return self._parse_tree(self.run("ls-tree", "-r", "HEAD").stdout)

    def index(self) -> Dict[str, str]:
        out: Dict[str, str] = {}
        for line in self.run("ls-files", "-s").stdout.splitlines():
            meta, path = line.split("\t", 1)
            out[path] = meta.split()[1]
        return out

    @staticmethod
    def _parse_tree(text: str) -> Dict[str, str]:
        out = {}
        for line in text.splitlines():
            meta, path = line.split("\t", 1)
            out[path] = meta.split()[2]
        return out

    def status(self) -> Dict[str, Set[Tuple[str, str]] | Set[str]]:
        staged: Set[Tuple[str, str]] = set()
        unstaged: Set[str] = set()
        deleted: Set[str] = set()
        untracked: Set[str] = set()
        label = {"A": "new file", "M": "modified", "D": "deleted"}
        for line in self.run("status", "--porcelain=v1", "-uall", "--no-renames").stdout.splitlines():
            x, y, path = line[0], line[1], line[3:]
            if x == "?" and y == "?":
                untracked.add(path)
                continue
            if x in label:
                staged.add((label[x], path))
            if y == "M":
                unstaged.add(path)
            elif y == "D":
                deleted.add(path)
        return {"staged": staged, "unstaged": unstaged, "deleted": deleted, "untracked": untracked}


# ------------------------------------------------------------- this repo ---
class Ours:
    def __init__(self, root: Path):
        self.root = root
        self.repo = git_from_scratch.Repository(root)
        self.repo.init()

    def add(self, *paths: str) -> None:
        for p in paths:
            self.repo.add_path(p)

    def commit(self, msg: str) -> bool:
        return self.repo.commit(msg) is not None

    def branch(self, name: str) -> None:
        assert self.repo.create_branch(name)

    def checkout(self, name: str, create: bool) -> None:
        self.repo.checkout(name, create)

    def head_tree(self) -> Dict[str, str]:
        h = self.repo.head_commit()
        if not h:
            return {}
        tree = git_from_scratch.Commit.from_content(self.repo.load_object(h).content).tree_hash
        return self.repo.build_index_from_tree(tree)

    def index(self) -> Dict[str, str]:
        return self.repo.load_index()

    def status(self):
        r = self.repo.status()
        return {"staged": set(r.staged), "unstaged": set(r.unstaged),
                "deleted": set(r.deleted), "untracked": set(r.untracked)}


def worktree(root: Path) -> Dict[str, str]:
    return {p.relative_to(root).as_posix(): p.read_bytes().decode("utf-8")
            for p in sorted(root.rglob("*")) if p.is_file() and ".git" not in p.parts and ".pygit" not in p.parts}


# ---------------------------------------------------------------- scenarios --
W = lambda path, text: ("write", path, text)       # noqa: E731
RM = lambda path: ("rm", path)                     # noqa: E731
RMDIR = lambda path: ("rmdir", path)               # noqa: E731
ADD = lambda *paths: ("add", *paths)               # noqa: E731
C = lambda msg: ("commit", msg)                    # noqa: E731
BR = lambda name: ("branch", name)                 # noqa: E731
CO = lambda name: ("checkout", name)               # noqa: E731
COB = lambda name: ("checkout_b", name)            # noqa: E731

SCENARIOS: Dict[str, List[tuple]] = {
    "sequential_commits": [
        W("a.txt", "A"), ADD("a.txt"), C("one"),
        W("b.txt", "B"), ADD("b.txt"), C("two"),
        W("d/c.txt", "C"), ADD("d"), C("three"),
        W("a.txt", "A2"), ADD("a.txt"), C("four"),
    ],
    "commit_edge_cases": [
        C("empty first commit"),
        W("a.txt", "A"), C("nothing staged yet"), ADD("a.txt"), C("one"),
        C("nothing new"), ADD("a.txt"), C("re-added identical"),
        W("a.txt", "changed"), C("modified but not staged"),
    ],
    "unstaged_and_staged_mixes": [
        W("a", "1"), ADD("a"), W("a", "2"),             # AM
        W("b", "1"), ADD("b"), RM("b"),                 # AD
        C("c1"),
        W("a", "3"), W("c", "new"),                     # unstaged mod + untracked
        ADD("a"), W("a", "4"),                          # staged mod + unstaged mod
    ],
    "file_deletions": [
        W("a", "A"), W("b", "B"), ADD("a", "b"), C("one"),
        RM("a"),                                        # unstaged deletion
        ADD("a"),                                       # staged deletion
        W("a", "back"),                                 # recreated -> untracked
        C("remove a"),
        ADD("a"), C("re-add a"),
    ],
    "delete_everything": [
        W("only", "x"), ADD("only"), C("one"),
        RM("only"), ADD("only"), C("empty tree"),
        W("again", "y"), ADD("again"), C("after empty"),
    ],
    "directory_operations": [
        W("src/a.py", "a"), W("src/deep/b.py", "b"), W("top", "t"),
        ADD("src", "top"), C("one"),
        RMDIR("src"), ADD("src"), C("drop src"),
        W("src/new.py", "n"), ADD("."), C("add dot"),
    ],
    "add_dot_with_everything": [
        W("a", "1"), W("b", "2"), W("c/d", "3"), ADD("."), C("one"),
        W("a", "changed"), RM("b"), W("e", "new"), RM("c/d"),
        ADD("."), C("sync"),
    ],
    "emptied_directory_still_exists": [
        W("d/a", "a"), W("d/b", "b"), W("k", "k"), ADD("."), C("one"),
        RM("d/a"), RM("d/b"), ADD("d"), C("two"),
    ],
    "directory_add_stages_inner_deletions": [
        W("s/a", "a"), W("s/b", "b"), W("t", "t"), ADD("s", "t"), C("one"),
        RM("s/a"), W("s/new", "n"), ADD("s"), C("two"),
    ],
    "branch_round_trip": [
        W("a", "A"), ADD("a"), C("one"), BR("old"),
        W("b", "B"), ADD("b"), C("two"),
        CO("old"), CO("master"),
        W("c", "C"), ADD("c"), C("three"),
        CO("old"), CO("master"),
    ],
    "branches_diverge": [
        W("base", "x"), ADD("base"), C("base"),
        COB("feature"),
        W("f", "feat"), ADD("f"), C("on feature"),
        RM("base"), ADD("base"), C("delete base on feature"),
        CO("master"),
        W("m", "main"), ADD("m"), C("on master"),
        CO("feature"), CO("master"),
        COB("third"), W("base", "changed"), ADD("base"), C("third change"),
        CO("feature"), CO("third"), CO("master"),
    ],
    "nested_checkout": [
        W("a/b/c.txt", "deep"), W("a/top.txt", "t"), ADD("a"), C("one"), COB("other"),
        W("a/b/c.txt", "changed"), W("a/b/new.txt", "n"), ADD("a"), C("two"),
        RM("a/top.txt"), ADD("a"), C("three"),
        CO("master"), CO("other"), CO("master"),
    ],
}


def apply(op: tuple, ours: Ours, real: RealGit) -> Dict[str, Tuple[bool, bool]]:
    kind, *a = op
    for side in (ours, real):
        root = side.root
        if kind == "write":
            (root / a[0]).parent.mkdir(parents=True, exist_ok=True)
            (root / a[0]).write_bytes(a[1].encode("utf-8"))  # not write_text: no CRLF
        elif kind == "rm":
            (root / a[0]).unlink()
        elif kind == "rmdir":
            shutil.rmtree(root / a[0])
    outcome: Dict[str, Tuple[bool, bool]] = {}
    if kind == "add":
        ours.add(*a)
        real.add(*a)
    elif kind == "commit":
        outcome["committed"] = (ours.commit(a[0]), real.commit(a[0]))
    elif kind == "branch":
        ours.branch(a[0]); real.branch(a[0])
    elif kind == "checkout":
        ours.checkout(a[0], False); real.checkout(a[0], False)
    elif kind == "checkout_b":
        ours.checkout(a[0], True); real.checkout(a[0], True)
    return outcome


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_state_matches_real_git_after_every_operation(tmp_path, name):
    (tmp_path / "ours").mkdir()
    (tmp_path / "git").mkdir()
    ours = Ours(tmp_path / "ours")
    real = RealGit(tmp_path / "git")

    for step, op in enumerate(SCENARIOS[name]):
        outcome = apply(op, ours, real)
        where = f"[{name}] step {step} {op!r}"
        if "committed" in outcome:
            mine, theirs = outcome["committed"]
            assert mine == theirs, f"{where}: did a commit happen? ours={mine} git={theirs}"
        assert ours.head_tree() == real.head_tree(), f"{where}: HEAD tree differs"
        assert ours.index() == real.index(), f"{where}: index differs"
        assert worktree(ours.root) == worktree(real.root), f"{where}: working tree differs"
        assert ours.status() == real.status(), f"{where}: status differs"
