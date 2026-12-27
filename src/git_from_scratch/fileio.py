"""Atomic file writes: a reader sees the old content or the new, never half."""
from __future__ import annotations

import os
import secrets
import stat
from pathlib import Path


def write_atomic(path: Path, data: bytes) -> None:
    """Write to a temporary file beside *path*, flush it to disk, then rename it
    over *path*. An existing file keeps its permissions."""
    temp = path.with_name(f".tmp-{secrets.token_hex(8)}")
    try:
        with open(temp, "xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if path.is_file():
            os.chmod(temp, stat.S_IMODE(path.stat().st_mode))
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()
