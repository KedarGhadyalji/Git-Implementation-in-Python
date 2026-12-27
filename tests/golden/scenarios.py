"""Golden-master scenarios for the command-line interface.

Each scenario is a scripted session (file edits + CLI calls) executed in a
fresh temporary directory. The normalised transcript (command, exit status,
stdout, stderr) is compared with ``cli_transcripts.json``.

The stored transcripts were recorded from the ORIGINAL single-file
implementation (main.py, sha256 53f1e485...) *before* the Stage 2 refactor, so
they pin what the program really did - including its known bugs. A later stage
that changes behaviour on purpose must re-record the affected scenarios
(``python tests/golden/record.py``) and justify the diff in review.

Intentional deviations from the original, introduced in Stage 2 (2 of 177
transcript entries; both are error paths):

* ``checkout -b`` no longer prints "Created new branch X" *before* an error that
  happens later in the same checkout. Outcomes are now reported after the
  operation succeeds. Re-recorded in ``missing_tree_objects`` and
  ``truncated_blob``. Stage 6 makes checkout atomic, which removes the case.

Everything else (all normal output, all other error output, every exit code) is
byte-identical to the original after normalisation.

Intentional changes in Stage 3 (persistent index; fixes audit bugs A and D).
Each was reviewed individually:

* ``incremental_commits`` (was ``incremental_commits_bug_a``), ``nested_directories``:
  ``status`` no longer reports committed files as untracked/staged (they were
  missing from later commits) and now reports edits to committed files.
* ``branch_edge_cases``: on an unborn branch the persistent index lists files as
  staged, as real Git does. (Deleting the current branch is a Stage 5 fix.)
* ``corrupt_index``: a corrupt index is now an error instead of silently empty.
* ``missing_blob_during_checkout``, ``missing_tree_objects``, ``truncated_blob``:
  ``status`` after a *failed* checkout now exposes the inconsistent state
  instead of saying "clean". Stage 6 makes checkout atomic.
* New: ``staging_deletions``, ``sequential_commits_nested``, ``index_recovery``.

Every other scenario is byte-identical to the Stage 2 recording.

Stage 5 (branch management; fixes audit bug C). Each change was reviewed:

* ``branch_edge_cases``, ``checkout_edge_cases``: deleting the current branch,
  re-creating an existing one, ``checkout -b`` on an existing one, deleting a
  missing one and invalid names are now errors (exit status 1). ``feature/x`` now
  works instead of crashing, and ``branch ../../HEAD`` no longer overwrites
  the HEAD file, so the later ``log``/``status`` steps describe a healthy repository.
* New: ``branch_management``.

Rename (Stage 5): every recorded occurrence of the old project name became
"Git-Implementation-in-Python", and nothing else changed in that step.

Stage 6 (audit B, E, F): the data folder is ``.pygit``; checkout refuses to
lose work and never half-switches; an unreadable tree is an error.

Stage 7 (audit G, H): failures go to stderr with exit status 1, damaged objects
are reported as such, and both default authors are now the same.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path
from typing import Dict, List, Sequence

Step = Sequence[str]


def R(*args: str) -> Step:      # run the CLI
    return ("run", *args)


def W(path: str, text: str) -> Step:   # write a file
    return ("write", path, text)


def RM(path: str) -> Step:
    return ("remove", path)


def MK(path: str) -> Step:
    return ("mkdir", path)


def RMTREE(path: str) -> Step:
    return ("rmtree", path)


def CAT(path: str) -> Step:     # record a file's content in the transcript
    return ("read", path)


SCENARIOS: Dict[str, List[Step]] = {
    "basic_flow": [
        R("init"), R("status"), R("log"), R("branch"),
        W("a.txt", "A\n"), R("status"), R("add", "a.txt"), R("status"),
        R("commit", "-m", "first"), R("status"), R("log"),
        R("branch"), R("branch", "dev"), R("branch"),
        R("checkout", "dev"), R("status"),
        W("b.txt", "B\n"), R("add", "a.txt", "b.txt"),
        R("commit", "-m", "second", "--author", "Ada <ada@example.com>"),
        R("log"), R("log", "-n", "1"), R("log", "-n", "0"),
        R("checkout", "master"), R("branch"), CAT("b.txt"),
        R("checkout", "feat", "-b"), R("branch"), R("status"),
    ],
    "nested_directories": [
        R("init"),
        W("src/m.py", "m\n"), W("src/pkg/x.py", "x\n"), W("top.txt", "t\n"),
        R("add", "src", "top.txt"), R("status"), R("commit", "-m", "nested"),
        W("src/pkg/x.py", "x changed\n"), R("status"),
        R("add", "src"), R("status"), R("commit", "-m", "v2"),
        R("checkout", "other", "-b"),
        W("src/new.py", "n\n"), R("add", "src"), R("commit", "-m", "on other"),
        R("checkout", "master"), R("status"), CAT("src/pkg/x.py"),
        R("checkout", "other"), R("log"), R("add", "."), R("status"),
        MK("emptydir"), R("add", "emptydir"), R("add", "src"),
        R("add", "missing.txt"), R("add", "top.txt", "missing.txt", "src"),
    ],
    "incremental_commits": [
        R("init"),
        W("a.txt", "A\n"), R("add", "a.txt"), R("commit", "-m", "first"),
        W("b.txt", "B\n"), R("add", "b.txt"), R("commit", "-m", "second"),
        R("log"), R("status"),
        R("branch", "old"), R("checkout", "old"), R("status"),
        R("checkout", "master"), R("status"), CAT("a.txt"), CAT("b.txt"),
    ],
    "nothing_to_commit": [
        R("init"), R("commit", "-m", "empty"),
        W("a.txt", "A\n"), R("add", "a.txt"), R("commit", "-m", "first"),
        R("add", "a.txt"), R("commit", "-m", "again"), R("status"),
        R("commit", "-m", ""), R("log"),
    ],
    "branch_edge_cases": [
        R("init"), R("branch", "early"), R("branch"),
        W("f", "1\n"), R("add", "f"), R("commit", "-m", "c1"),
        R("branch", "-d", "nope"), R("branch", "-d"), R("branch", ""),
        R("branch", "feature/x"), R("branch", "old"),
        W("f", "2\n"), R("add", "f"), R("commit", "-m", "c2"),
        R("branch", "old"), R("branch"),
        R("branch", "-d", "old"), R("branch", "-d", "master"),
        R("log"), R("status"),
        W("g", "g\n"), R("add", "g"), R("commit", "-m", "orphan"), R("log"),
        R("branch", "bad name"), R("branch"),
        R("branch", "../../HEAD"), CAT(".pygit/HEAD"), R("status"), R("log"),
    ],
    "checkout_edge_cases": [
        R("init"), R("checkout", "early", "-b"), R("checkout", "nope"),
        W("f", "1\n"), R("add", "f"), R("commit", "-m", "c1"),
        R("checkout", "nope"), R("checkout", "dup", "-b"),
        R("checkout", "master"), R("checkout", "dup", "-b"),
        W("f", "UNSAVED\n"), R("checkout", "master"), CAT("f"),
        W("f", "UNSAVED2\n"), R("checkout", "topic", "-b"), CAT("f"),
        W("f", "2\n"), W("g", "dev-g\n"), R("add", "f", "g"),
        R("commit", "-m", "c2 on topic"),
        R("checkout", "master"), W("g", "MY-UNTRACKED\n"), R("checkout", "topic"),
        CAT("g"), R("status"),
    ],
    "staging_deletions": [
        R("init"),
        W("a.txt", "A\n"), W("b.txt", "B\n"), W("src/x.py", "x\n"), W("src/y.py", "y\n"),
        R("add", "."), R("commit", "-m", "one"), R("status"),
        RM("a.txt"), R("status"), R("add", "a.txt"), R("status"),
        R("commit", "-m", "drop a"), R("status"), R("log"),
        RM("src/x.py"), R("add", "src"), R("status"), R("commit", "-m", "drop x"),
        RMTREE("src"), R("status"), R("add", "src"), R("status"),
        R("commit", "-m", "drop src"), R("add", "src"), R("add", "never.txt"),
        W("b.txt", "B changed\n"), R("status"),
        W("n.txt", "n\n"), R("add", "."), R("status"), R("commit", "-m", "sync"),
        RM("b.txt"), RM("n.txt"), R("add", "b.txt", "n.txt"), R("commit", "-m", "empty"),
        R("status"), R("log"),
        W("emptied/f", "f\n"), R("add", "emptied"), R("commit", "-m", "dir"),
        RM("emptied/f"), R("status"), R("add", "emptied"), R("status"),
    ],
    "sequential_commits_nested": [
        R("init"),
        W("src/a.py", "a\n"), R("add", "src"), R("commit", "-m", "one"),
        R("branch", "old"),
        W("src/b.py", "b\n"), R("add", "src/b.py"), R("commit", "-m", "two"),
        W("docs/readme.md", "r\n"), R("add", "docs"), R("commit", "-m", "three"),
        W("src/a.py", "a changed\n"), R("status"), R("add", "src/a.py"), R("status"),
        R("commit", "-m", "four"), R("status"), R("log"),
        R("checkout", "old"), R("status"), CAT("src/a.py"), CAT("src/b.py"),
        R("checkout", "master"), R("status"), CAT("src/a.py"), CAT("src/b.py"), CAT("docs/readme.md"),
    ],
    "index_recovery": [
        R("init"), W("a", "A\n"), W("b", "B\n"), R("add", "a", "b"), R("commit", "-m", "c1"),
        RM(".pygit/index"), R("status"),
        W("c", "C\n"), R("add", "c"), R("status"), R("commit", "-m", "c2"), R("log"),
        ("corrupt_index",), R("status"), R("add", "c"), R("commit", "-m", "must not run"),
        CAT(".pygit/index"),
        RM(".pygit/index"), R("status"), R("commit", "-m", "nothing"),
    ],
    "branch_management": [
        R("init"), W("f.txt", "1\n"), R("add", "f.txt"), R("commit", "-m", "c1"),
        R("branch", "feature/login"), R("branch", "feature/signup"), R("branch"),
        R("branch", "feature"), R("branch", "feature/login/deep"),
        R("branch", "a"), R("branch", "a/b"),
        R("branch", "-d", "feature/login"), R("branch"), R("branch", "-d", "feature/signup"),
        R("branch", "feature"), R("branch"), R("branch", "-d", "feature"), R("branch", "-d", "nope"),
        R("branch", "bad name"), R("branch", "nul"), R("branch", "HEAD"), R("branch", "a<b"),
        R("branch", "x.lock"), R("branch", "../../index"),
        R("checkout", "team/work", "-b"), CAT(".pygit/HEAD"), R("status"), R("branch"),
        R("checkout", "team"), R("checkout", "master"), R("branch", "-d", "team/work"), R("branch"),
        R("checkout", "../../HEAD"), CAT(".pygit/HEAD"), R("checkout", "bad name", "-b"),
        R("checkout", "a", "-b"), R("checkout", "a/c", "-b"), R("status"),
    ],
    "outside_a_repository": [
        R("status"), R("log"), R("add", "x"), R("commit", "-m", "m"),
        R("checkout", "x"), R("branch"), R("branch", "x"),
        R("init"), R("init"), R("status"),
    ],
    "argparse_errors": [
        R(), R("-h"), R("frobnicate"), R("commit"), R("log", "-n", "abc"),
        R("checkout"), R("add"), R("init", "extra"), R("branch", "a", "b"),
        R("commit", "-h"),
    ],
    "corrupt_index": [
        R("init"), W("a", "A\n"), R("add", "a"), R("commit", "-m", "c1"),
        W("b", "B\n"), R("add", "b"), ("corrupt_index",),
        R("status"), R("add", "b"), CAT(".pygit/index"), R("commit", "-m", "x"), R("log"),
    ],
    "missing_blob_during_checkout": [
        R("init"), W("a.txt", "1\n"), W("b.txt", "2\n"),
        R("add", "a.txt", "b.txt"), R("commit", "-m", "c1"),
        R("checkout", "dev", "-b"), W("c.txt", "3\n"), W("a.txt", "4\n"),
        R("add", "a.txt", "b.txt", "c.txt"), R("commit", "-m", "c2"),
        R("checkout", "master"), ("drop_blob", "3\n"),
        R("checkout", "dev"), CAT(".pygit/HEAD"), CAT("a.txt"), CAT("b.txt"), CAT("c.txt"),
        R("status"), R("log"),
    ],
    "missing_tree_objects": [
        R("init"), W("src/x.py", "x\n"), W("y.txt", "y\n"),
        R("add", "src", "y.txt"), R("commit", "-m", "c1"),
        ("drop_subtree", "src"), R("status"), R("log"),
        R("checkout", "other", "-b"), R("checkout", "master"),
        ("drop_head_tree",), R("status"), R("log"), R("checkout", "other"),
    ],
    "truncated_blob": [
        R("init"), W("a.txt", "hello\n"), R("add", "a.txt"),
        ("truncate_blob", "hello\n"), R("add", "a.txt"),
        R("commit", "-m", "c1"), R("checkout", "other", "-b"),
        R("checkout", "master"), R("status"),
    ],
}


# --------------------------------------------------------------- engine ---
def _obj_path(tmp: Path, h: str) -> Path:
    return tmp / ".pygit" / "objects" / h[:2] / h[2:]


def _read_obj(tmp: Path, h: str) -> bytes:
    raw = zlib.decompress(_obj_path(tmp, h).read_bytes())
    return raw.split(b"\0", 1)[1]


def _head_commit(tmp: Path) -> str:
    ref = (tmp / ".pygit" / "HEAD").read_text().strip()[len("ref: "):]
    return (tmp / ".pygit" / ref).read_text().strip()


def _head_tree(tmp: Path) -> str:
    return _read_obj(tmp, _head_commit(tmp)).decode().split("\n")[0][5:]


def _tree_entries(tmp: Path, tree_hash: str):
    body, i, out = _read_obj(tmp, tree_hash), 0, []
    while i < len(body):
        n = body.index(b"\0", i)
        mode, name = body[i:n].decode().split(" ", 1)
        out.append((mode, name, body[n + 1:n + 21].hex()))
        i = n + 21
    return out


# Windows spells "file or folder is missing" differently from POSIX.
_MISSING = "[Errno 2] No such file or directory"
_WINDOWS_MISSING = (
    "[WinError 3] The system cannot find the path specified",
    "[WinError 2] The system cannot find the file specified",
)


def normalise(text: str, tmp: Path) -> str:
    root = str(tmp)
    # the temp dir as printed directly, and as repr() prints it inside OSError
    # messages (where Windows backslashes are doubled)
    for form in (root.replace("\\", "\\\\"), root):
        text = text.replace(form, "<TMP>")
    # Windows: show everything below the temp dir with forward slashes
    text = re.sub(r"<TMP>[^\s'\"]*", lambda m: re.sub(r"\\+", "/", m.group(0)), text)
    for msg in _WINDOWS_MISSING:
        text = text.replace(msg, _MISSING)
    text = re.sub(r"\b[0-9a-f]{40}\b", "<HASH>", text)
    text = re.sub(r"(?m)^Date: .*$", "Date: <DATE>", text)
    # Python 3.13.9 prints the choices without quotes; every other version quotes them.
    text = re.sub(r"\(choose from ([^)]*)\)",
                  lambda m: "(choose from " + m.group(1).replace("'", "") + ")", text)
    # argparse's own help text varies by Python version; map to one canonical form.
    text = text.replace("optional arguments:", "options:")  # 3.9 -> 3.10+
    text = re.sub(r"(-[A-Za-z]) ([A-Z_]+), (--[a-z-]+) \2", r"\1, \3 \2", text)  # 3.13
    return text


def run_scenario(entry: Path, steps: List[Step]) -> List[dict]:
    tmp = Path(tempfile.mkdtemp(prefix="golden-")).resolve()
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "COLUMNS": "80"}
    transcript: List[dict] = []
    try:
        for step in steps:
            kind, *a = step
            if kind == "run":
                p = subprocess.run([sys.executable, str(entry), *a], cwd=tmp, env=env,
                                   capture_output=True, text=True, timeout=60)
                transcript.append({
                    "cmd": " ".join(a) if a else "(no arguments)",
                    "exit": p.returncode,
                    "stdout": normalise(p.stdout, tmp),
                    "stderr": normalise(p.stderr, tmp),
                })
            elif kind == "write":
                (tmp / a[0]).parent.mkdir(parents=True, exist_ok=True)
                (tmp / a[0]).write_bytes(a[1].encode("utf-8"))  # not write_text: no CRLF
            elif kind == "remove":
                (tmp / a[0]).unlink()
            elif kind == "rmtree":
                shutil.rmtree(tmp / a[0])
            elif kind == "mkdir":
                (tmp / a[0]).mkdir(parents=True, exist_ok=True)
            elif kind == "read":
                f = tmp / a[0]
                transcript.append({"cmd": f"cat {a[0]}", "exit": 0,
                                   "stdout": (normalise(f.read_bytes().decode("utf-8"), tmp)
                                              if f.exists() else "<missing>"),
                                   "stderr": ""})
            elif kind == "corrupt_index":
                (tmp / ".pygit" / "index").write_text("{ not json")
            elif kind in ("drop_blob", "truncate_blob"):
                data = a[0].encode()
                h = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
                f = _obj_path(tmp, h)
                if kind == "drop_blob":
                    f.unlink()
                else:
                    f.write_bytes(f.read_bytes()[:5])
            elif kind == "drop_head_tree":
                _obj_path(tmp, _head_tree(tmp)).unlink()
            elif kind == "drop_subtree":
                sub = next(h for m, n, h in _tree_entries(tmp, _head_tree(tmp)) if n == a[0])
                _obj_path(tmp, sub).unlink()
            else:
                raise ValueError(f"unknown step {step!r}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return transcript
