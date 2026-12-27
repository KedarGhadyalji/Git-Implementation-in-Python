"""Exit codes, error output and running from a sub-folder (audit H)."""
import os
import subprocess
import sys

import pytest

from tests.test_known_bugs import MAIN, _cli


@pytest.fixture
def project(tmp_path):
    (tmp_path / "f").write_bytes(b"1")
    for args in (["init"], ["add", "f"], ["commit", "-m", "c1"]):
        assert _cli(tmp_path, *args).returncode == 0
    return tmp_path


@pytest.mark.parametrize("args", [
    ["checkout", "nope"], ["commit", "-m", "again"], ["commit", "-m", ""],
    ["branch", "-d"], ["branch", ""], ["add", "missing"], ["add", ".."],
])
def test_failures_exit_with_status_1_without_a_traceback(project, args):
    result = _cli(project, *args)
    assert result.returncode == 1
    assert "Traceback" not in result.stdout + result.stderr


def test_add_and_status_work_from_a_sub_folder(project):
    sub = project / "sub"
    sub.mkdir()
    (sub / "g").write_bytes(b"g")
    assert _cli(sub, "add", "g").stdout == "Added g\n"
    assert "new file: sub/g" in _cli(sub, "status").stdout


def test_closed_pipe_prints_no_traceback(project):
    env = {**os.environ, "PYTHONUNBUFFERED": "1"}
    child = subprocess.Popen([sys.executable, str(MAIN), "log"], cwd=project, env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    child.stdout.close()  # the reader goes away, as with `| head`
    errors = child.stderr.read()
    child.wait(timeout=30)
    assert b"Traceback" not in errors
