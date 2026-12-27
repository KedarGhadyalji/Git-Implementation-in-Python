# Results

Only measured or directly observed figures. Recorded 27 December 2026, version 1.0.0.

## Tests (Linux)

Python 3.12.3, Git 2.43.0.

| Measure                           | Result                                    |
| --------------------------------- | ----------------------------------------- |
| Tests                             | 412 passed, 0 failed, 0 expected failures |
| Duration of one run with coverage | about 22 s                                |
| Lint (`ruff check .`)             | no findings                               |

## Coverage

`pytest --cov=git_from_scratch`: **80%** of 876 statements. Command-line tests run in subprocesses, which this measurement does not follow, so `cli.py` and `__main__.py` show 0%. Excluding those two files it is **96%** (702 of 729).

| Module                                                 | Coverage |
| ------------------------------------------------------ | -------- |
| `errors.py`, `fileio.py`, `refnames.py`, `__init__.py` | 100%     |
| `index.py`, `objects.py`                               | 99%      |
| `storage.py`                                           | 97%      |
| `repository.py`                                        | 96%      |
| `worktree.py`                                          | 90%      |

## Size

| Part                            | Lines |
| ------------------------------- | ----- |
| Original single-file program    | 774   |
| `src/git_from_scratch/` now     | 1481  |
| Python files under `tests/` now | 2761  |

## Windows

An earlier stage, run by the author on Windows with Python 3.13.9: 323 passed, 1 skipped (needs symlinks), 21 expected failures, in 189.47 s. The final version's Windows figures are not recorded here.

## Not measured

No speed benchmarks. GitHub Actions results are not recorded here. macOS is untested.
