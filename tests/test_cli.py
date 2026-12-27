"""Characterization tests for the command-line interface (real subprocesses)."""
import os
import subprocess
import sys
from pathlib import Path

MAIN = Path(__file__).resolve().parent.parent / "main.py"
ENV = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}


def run(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(MAIN), *args],
        cwd=cwd, env=ENV, capture_output=True, text=True, timeout=30,
    )


def test_no_arguments_prints_help(tmp_path):
    r = run(tmp_path)
    assert r.returncode == 0
    assert "usage:" in r.stdout


def test_unknown_command_is_rejected_by_argparse(tmp_path):
    r = run(tmp_path, "frobnicate")
    assert r.returncode == 2
    assert "invalid choice" in r.stderr


def test_commit_requires_message(tmp_path):
    run(tmp_path, "init")
    r = run(tmp_path, "commit")
    assert r.returncode == 2


def test_commands_outside_a_repository_say_so(tmp_path):
    for cmd in (["status"], ["log"], ["add", "x"], ["commit", "-m", "m"]):
        assert "Not a git repository" in run(tmp_path, *cmd).stdout


def test_init_creates_repository(tmp_path):
    r = run(tmp_path, "init")
    assert r.returncode == 0
    assert "Initialized empty Git repository" in r.stdout
    assert (tmp_path / ".pygit" / "HEAD").is_file()


def test_end_to_end_cli_flow(tmp_path):
    run(tmp_path, "init")
    (tmp_path / "hello.txt").write_text("hi\n")
    assert "Added hello.txt" in run(tmp_path, "add", "hello.txt").stdout
    out = run(tmp_path, "commit", "-m", "first", "--author", "Ada <ada@x.org>").stdout
    assert "Created commit" in out and "master" in out
    log = run(tmp_path, "log").stdout
    assert "Author: Ada <ada@x.org>" in log and "first" in log
    assert "Created branch dev" in run(tmp_path, "branch", "dev").stdout
    assert "* master" in run(tmp_path, "branch").stdout
    assert "Switched to branch dev" in run(tmp_path, "checkout", "dev").stdout
    assert "On branch dev" in run(tmp_path, "status").stdout
