"""Compatibility shim so ``python main.py <command>`` keeps working.

The implementation now lives in the ``git_from_scratch`` package under ``src/``.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from git_from_scratch.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
