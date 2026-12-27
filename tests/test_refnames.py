"""Branch-name rules, including a cross-check against `git check-ref-format`."""
import os
import shutil
import subprocess

import pytest

from git_from_scratch.errors import InvalidBranchNameError
from git_from_scratch.refnames import validate_branch_name

VALID = [
    "master", "main", "feature", "feature/x", "a/b/c", "v1.0", "release-1.2", "fix_bug",
    "UPPER", "a.b", "x@y", "0", "hotfix/2024-01-01", "a-", "a/b-c", "\u00fcn\u00ef", "\u00e9/\u00f6",
]

# (name, text that must appear in the explanation)
INVALID = [
    ("", "empty"), ("HEAD", "reserved"), ("@", "reserved"),
    ("-x", "starts with '-'"), ("--force", "starts with '-'"),
    ("a b", "' '"), ("a~b", "'~'"), ("a^b", "'^'"), ("a:b", "':'"), ("a?b", "'?'"),
    ("a*b", "'*'"), ("a[b", "'['"), ("a\\b", "'\\\\'"),
    ("a..b", "'..'"), ("../../HEAD", "'..'"), ("a@{b", "'@{'"),
    ("/a", "begins or ends"), ("a/", "begins or ends"), ("a//b", "begins or ends"),
    ("a.", "ends with '.'"), (".a", "begins with '.'"), ("a/.b", "begins with '.'"),
    ("a.lock", "'.lock'"), ("a/b.lock", "'.lock'"),
    ("a\tb", "control"), ("a\x7fb", "control"), ("a\nb", "control"),
    # stricter than Git, so the same names are safe as files on Windows
    ("a<b", "'<'"), ("a>b", "'>'"), ('a"b', "'\"'"), ("a|b", "'|'"),
    ("con", "reserved device"), ("NUL", "reserved device"), ("aux.txt", "reserved device"),
    ("a/com1", "reserved device"), ("LPT9", "reserved device"), ("a./b", "ends with '.'"),
]


@pytest.mark.parametrize("name", VALID)
def test_valid_names_are_returned_unchanged(name):
    assert validate_branch_name(name) == name


@pytest.mark.parametrize("name, reason", INVALID, ids=[repr(n) for n, _ in INVALID])
def test_invalid_names_are_refused_with_a_reason(name, reason):
    with pytest.raises(InvalidBranchNameError) as info:
        validate_branch_name(name)
    assert reason in str(info.value)
    assert "is not a valid branch name" in str(info.value)


# -- cross-check with real Git (a test oracle only; skipped without git) -------
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
_ENV.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)

EXTRA = ["a.b.c", "a/.", "a/..", "x/y.", "foo.lock/bar", "a@", "@a", "a%b", "a#b", "a'b", "a;b",
         "a&b", "a=b", "a,b", "a!b", "a(b)", "a{b", "a}b", "a+b", "a$b", "a/b/c/d/e", "1/2/3",
         "release/v1.0.0", "feature/new-thing_2", "\u00fc", "a b/c"]


def _stricter_than_git(name):
    """The documented reasons this package refuses a name that Git accepts."""
    parts = name.split("/")
    return (name == "@"                                  # Git accepts it; here it is reserved (shorthand for HEAD)
            or any(ch in name for ch in '<>"|')
            or any(p.endswith(".") for p in parts)
            or any(p.split(".")[0].lower() in {"con", "prn", "aux", "nul"}
                   | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)} for p in parts))


# Git's extra rules for *branch* names, on top of the ref-name rules
BRANCH_ONLY = ("HEAD",)


@needs_git
@pytest.mark.parametrize("name", VALID + [n for n, _ in INVALID] + EXTRA, ids=repr)
def test_never_more_permissive_than_git(name):
    try:
        validate_branch_name(name)
        ours_ok = True
    except InvalidBranchNameError:
        ours_ok = False

    if name in BRANCH_ONLY or name.startswith("-"):
        assert not ours_ok  # git refuses these as branch names (and they would look like options)
        return
    # the pure ref-name check; --branch would also expand shorthand such as "@"
    git_ok = subprocess.run(["git", "check-ref-format", "refs/heads/" + name], env=_ENV,
                            capture_output=True).returncode == 0
    if ours_ok:
        assert git_ok, f"{name!r} is accepted here but refused by git"
    elif git_ok:
        assert _stricter_than_git(name), f"{name!r} is refused here for no documented reason"
