"""Command-line interface: argument parsing and all user-facing output."""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Optional, Sequence

from .errors import GitError
from .repository import DEFAULT_AUTHOR, CheckoutOutcome, Repository, StatusReport

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Git-Implementation-in-Python - A simple git clone!")
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # init command
    subparsers.add_parser("init", help="Initialize a new repository")

    # add command
    add_parser = subparsers.add_parser(
        "add", help="Add files and directories to the staging area"
    )
    add_parser.add_argument("paths", nargs="+", help="Files and directories to add")

    # commit command
    commit_parser = subparsers.add_parser("commit", help="Create a new commit")
    commit_parser.add_argument(
        "-m",
        "--message",
        help="Commit message",
        required=True,
    )
    commit_parser.add_argument(
        "--author",
        help="Author name and email",
    )

    # checkout command
    checkout_parser = subparsers.add_parser("checkout", help="Move/Create a new branch")
    checkout_parser.add_argument("branch", help="Branch to switch to")
    checkout_parser.add_argument(
        "-b",
        "--create-branch",
        action="store_true",
        help="Create and switch to a new branch",
    )

    # branch command
    branch_parser = subparsers.add_parser("branch", help="List or manage branches")
    branch_parser.add_argument("name", nargs="?")
    branch_parser.add_argument(
        "-d",
        "--delete",
        action="store_true",
        help="Delete the branch",
    )

    # log command
    log_parser = subparsers.add_parser("log", help="Show commit history")
    log_parser.add_argument(
        "-n",
        "--max-count",
        type=int,
        default=10,
        help="Limit commits shown",
    )

    # status command
    subparsers.add_parser("status", help="Show repository status")

    return parser


# ------------------------------------------------------------- formatting ---
def _print_status(report: StatusReport) -> None:
    if report.staged:
        print("\nChanges to be committed:")
        for stage_status, file_path in report.staged:
            print(f"   {stage_status}: {file_path}")

    if report.unstaged:
        print("\nChanges not staged for commit:")
        for file_path in report.unstaged:
            print(f"   modified: {file_path}")

    if report.untracked:
        print("\nUntracked files:")
        for file_path in report.untracked:
            print(f"   {file_path}")

    if report.deleted:
        print("\nDeleted files:")
        for file_path in report.deleted:
            print(f"   deleted: {file_path}")

    if report.is_clean:
        print("\nnothing to commit, working tree clean")


def _fail(message: str) -> int:
    print(f"Error: {message}", file=sys.stderr)
    return 1


def _print_checkout(outcome: CheckoutOutcome, branch: str) -> int:
    if outcome is CheckoutOutcome.NO_COMMITS:
        return _fail("No commits yet, cannot create a branch")
    if outcome is CheckoutOutcome.NOT_FOUND:
        return _fail(
            f"Branch '{branch}' not found.\n"
            f"Use 'python main.py checkout -b {branch}' to create and switch to a new branch."
        )
    if outcome is CheckoutOutcome.CREATED_AND_SWITCHED:
        print(f"Created new branch {branch}")
    print(f"Switched to branch {branch}")
    return 0


# --------------------------------------------------------------- commands ---
def _run(args: argparse.Namespace) -> int:
    if args.command == "init":
        repo = Repository()
        if not repo.init():
            print("Repository already exists")
        else:
            print(f"Initialized empty Git repository in {repo.git_dir}")
        return 0

    repo = Repository.discover()
    cwd = Path.cwd().resolve()

    if args.command == "add":
        for path in args.paths:
            # typed paths are relative to where the command is run
            target = path if cwd == repo.path else os.path.join(str(cwd), path)
            result = repo.add_path(target)
            if result.kind == "file":
                print(f"Added {path}")
            elif result.kind == "removed":
                if result.removed == 1:
                    print(f"Removed {path}")
                else:
                    print(f"Removed {result.removed} files from {path}")
            else:
                if result.count > 0:
                    print(f"Added {result.count} files from directory {path}")
                if result.removed > 0:
                    print(f"Removed {result.removed} files from directory {path}")
                if result.count == 0 and result.removed == 0:
                    print(f"Directory {path} already up to date")

    elif args.command == "commit":
        author = DEFAULT_AUTHOR if args.author is None else args.author
        commit_hash = repo.commit(args.message, author)
        if commit_hash is None:
            print("nothing to commit, working tree clean")
            return 1
        else:
            print(f"Created commit {commit_hash} on branch {repo.get_current_branch()}")

    elif args.command == "checkout":
        outcome = repo.checkout(args.branch, args.create_branch)
        return _print_checkout(outcome, args.branch)

    elif args.command == "branch":
        if args.delete:
            if args.name is None:
                return _fail("Name the branch to delete")
            repo.delete_branch(args.name)
            print(f"Deleted branch {args.name}")
        elif args.name is not None:
            if not repo.create_branch(args.name):
                return _fail("No commits yet, cannot create a new branch")
            print(f"Created branch {args.name}")
        else:
            current_branch = repo.get_current_branch()
            for branch in repo.list_branches():
                marker = "* " if branch == current_branch else "  "
                print(f"{marker}{branch}")

    elif args.command == "log":
        if repo.head_commit() is None:
            print("No commits yet!")
            return
        for commit_hash, commit in repo.history(args.max_count):
            print(f"commit {commit_hash}")
            print(f"Author: {commit.author}")
            print(f"Date: {time.ctime(commit.timestamp)}")
            print(f"\n    {commit.message}\n")

    elif args.command == "status":
        report = repo.status()
        print(f"On branch {report.branch}")
        _print_status(report)

    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the CLI; returns the process exit status."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.command:
        parser.print_help()
        return 0

    # never crash on a file name the console cannot display
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    try:
        code = _run(args)
        sys.stdout.flush()
        return code
    except BrokenPipeError:  # e.g. `log | head`
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 1
    except KeyboardInterrupt:
        return 130
    except (GitError, OSError, ValueError) as e:
        return _fail(str(e))


if __name__ == "__main__":
    sys.exit(main())
