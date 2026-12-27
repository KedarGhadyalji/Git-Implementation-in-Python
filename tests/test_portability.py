"""Regression tests for the failures found on a real Windows run (Python 3.13.9).

Windows-only behaviour is exercised on every operating system by passing
Windows-style paths to the pure functions, or by emulating the separator, so
these keep protecting the fix even where the original bug cannot happen.
"""
import os
import pathlib
import re
from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest

import git_from_scratch
from git_from_scratch.repository import index_key, normalise_separators
from tests.golden.scenarios import normalise
from tests.helpers import write

WIN_TMP = PureWindowsPath(r"C:\Users\Some One\AppData\Local\Temp\golden-abc123")


# -- cause 1: index keys must use forward slashes on every OS -----------------
def test_index_key_uses_forward_slashes_for_windows_paths():
    root = PureWindowsPath(r"C:\proj")
    assert index_key(PureWindowsPath(r"C:\proj\src\deep\x.py"), root) == "src/deep/x.py"
    assert index_key(PureWindowsPath(r"C:\proj\top.txt"), root) == "top.txt"


def test_index_key_for_posix_paths():
    assert index_key(PurePosixPath("/proj/src/x.py"), PurePosixPath("/proj")) == "src/x.py"


def test_index_key_of_the_repository_root_is_dot():
    # add_directory relies on this to treat "add ." as "everything"
    assert index_key(PureWindowsPath(r"C:\proj"), PureWindowsPath(r"C:\proj")) == "."


def test_typed_windows_separators_become_slashes(monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(os, "sep", "\\")
        m.setattr(os, "altsep", "/")
        assert normalise_separators("src\\a\\b.py") == "src/a/b.py"
        assert normalise_separators("src/a.py") == "src/a.py"


def test_backslash_is_an_ordinary_character_on_posix(monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(os, "sep", "/")
        m.setattr(os, "altsep", None)
        assert normalise_separators("a\\b") == "a\\b"


# -- cause 2: file content must be written byte-for-byte ----------------------
def test_test_helper_writes_exact_bytes_without_newline_translation(repo):
    write(repo, "f.txt", "a\nb\n")
    assert (repo.path / "f.txt").read_bytes() == b"a\nb\n"


def test_hello_hashes_like_real_git_through_the_helper(repo):
    write(repo, "a.txt", "hello\n")
    repo.add_path("a.txt")
    assert repo.load_index()["a.txt"] == "ce013625030ba8dba906f756967f9e9ca394464a"


@pytest.fixture
def windows_text_writes(monkeypatch):
    """Make Path.write_text translate "\\n" to "\\r\\n", as it does on Windows."""
    original = pathlib.Path.write_text

    def write_text(self, data, encoding=None, errors=None, newline=None):
        if newline is None and isinstance(data, str):
            data = data.replace("\n", "\r\n")
        return original(self, data, encoding=encoding, errors=errors)

    monkeypatch.setattr(pathlib.Path, "write_text", write_text)


def test_repository_files_keep_lf_line_endings_on_every_os(tmp_path, windows_text_writes):
    """HEAD, branch refs and the index are written like Git writes them: LF only."""
    repo = git_from_scratch.Repository(tmp_path)
    repo.init()
    write(repo, "a.txt", "A\n")
    repo.add_path("a.txt")
    repo.commit("one")
    repo.create_branch("dev")
    repo.checkout("feature", create_branch=True)
    files = [repo.head_file, repo.heads_dir / "master", repo.heads_dir / "dev",
             repo.heads_dir / "feature", repo.index_file]
    for f in files:
        data = f.read_bytes()
        assert data and b"\r" not in data, f"{f.name} contains a carriage return"
    assert repo.head_file.read_bytes() == b"ref: refs/heads/feature\n"


# -- cause 3: golden transcripts are normalised across OS and Python ----------
def test_normalise_shows_windows_paths_with_forward_slashes():
    text = "Initialized empty Git repository in " + str(WIN_TMP / ".pygit") + "\n"
    assert normalise(text, WIN_TMP) == "Initialized empty Git repository in <TMP>/.pygit\n"


def test_normalise_handles_paths_inside_os_error_messages():
    # OSError prints the path with repr(), which doubles Windows backslashes
    missing = str(WIN_TMP / ".pygit" / "refs" / "heads" / "feature" / "x")
    text = f"Error: [WinError 3] The system cannot find the path specified: {missing!r}\n"
    assert normalise(text, WIN_TMP) == (
        "Error: [Errno 2] No such file or directory: '<TMP>/.pygit/refs/heads/feature/x'\n"
    )


def test_normalise_leaves_posix_output_alone():
    # PurePosixPath, not Path: a Path with a fixed POSIX location renders with backslashes on Windows
    tmp = PurePosixPath("/tmp/golden-xyz")
    text = "Error: [Errno 2] No such file or directory: '/tmp/golden-xyz/.pygit/x'\n"
    assert normalise(text, tmp) == "Error: [Errno 2] No such file or directory: '<TMP>/.pygit/x'\n"


def test_normalise_accepts_argparse_choices_with_or_without_quotes():
    # Python 3.13.9 omits the quotes; other versions include them
    assert normalise("(choose from 'a', 'b')", PurePosixPath("/x")) == "(choose from a, b)"
    assert normalise("(choose from a, b)", PurePosixPath("/x")) == "(choose from a, b)"


# -- guard: the bug class behind the Windows-only test failure -----------------
def test_tests_never_give_path_a_fixed_posix_location():
    """A Path built from a fixed POSIX location renders with backslashes on
    Windows, so comparing it with POSIX text fails there but not on Linux.
    Use PurePosixPath for such values."""
    bad = re.compile(r"(?<![A-Za-z])Path\(\s*r?[\"']/")
    offenders = []
    for f in sorted(Path(__file__).parent.rglob("*.py")):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if bad.search(line):
                offenders.append(f"{f.name}:{n}")
    assert not offenders, offenders
