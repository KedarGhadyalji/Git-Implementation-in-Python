"""Rules for branch names.

These are Git's own rules for a name under ``refs/heads`` (``git check-ref-format``),
plus a few that are stricter, because here a branch is a file and the same
repository may be used on Windows:

* the single character ``@`` is refused (Git accepts it, but it is Git's shorthand
  for ``HEAD`` and would be confusing);
* the characters ``< > " |`` are refused (invalid in Windows file names);
* a part of the name that ends with ``.`` is refused (Windows drops the dot, so
  ``a./b`` and ``a/b`` would be the same file);
* reserved Windows device names (``con``, ``nul``, ``com1`` ...) are refused,
  because writing a file with such a name writes to a device instead.
"""
from __future__ import annotations

from .errors import InvalidBranchNameError

# characters Git forbids anywhere in a ref name
_GIT_FORBIDDEN = set(" ~^:?*[\\")
# characters Git allows but Windows file names do not
_WINDOWS_FORBIDDEN = set('<>"|')
_WINDOWS_DEVICES = {"con", "prn", "aux", "nul"} | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)}


def _problem(name: str) -> str:
    """Why *name* is not a valid branch name, or "" if it is valid."""
    if not name:
        return "it is empty"
    if name in ("HEAD", "@"):
        return "that name is reserved"  # HEAD: Git refuses it too; @: stricter than Git
    if name.startswith("-"):
        return "it starts with '-'"
    for ch in name:
        if ord(ch) < 32 or ord(ch) == 127:
            return "it contains a control character"
        if ch in _GIT_FORBIDDEN or ch in _WINDOWS_FORBIDDEN:
            return f"it contains {ch!r}"
    if ".." in name:
        return "it contains '..'"
    if "@{" in name:
        return "it contains '@{'"
    if name.startswith("/") or name.endswith("/") or "//" in name:
        return "it begins or ends with '/' or contains '//'"
    for part in name.split("/"):
        if part.startswith("."):
            return "a part of it begins with '.'"
        if part.endswith(".lock"):
            return "a part of it ends with '.lock'"
        if part.endswith("."):
            return "a part of it ends with '.'"
        if part.split(".")[0].lower() in _WINDOWS_DEVICES:
            return f"{part!r} is a reserved device name on Windows"
    return ""


def validate_branch_name(name: str) -> str:
    """Return *name* unchanged if it is a valid branch name.

    Raises InvalidBranchNameError, saying why, otherwise.
    """
    problem = _problem(name)
    if problem:
        raise InvalidBranchNameError(f"{name!r} is not a valid branch name ({problem})")
    return name
