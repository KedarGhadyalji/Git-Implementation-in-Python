"""Command-line interface: argument parsing and all user-facing output."""
from __future__ import annotations

import argparse
import sys
import time
from typing import Optional, Sequence

from .repository import CheckoutOutcome, Repository, StatusReport

# NOTE: differs from repository.DEFAULT_AUTHOR ("User" vs "user"); preserved
# from the original implementation. To be unified in a later stage.
CLI_DEFAULT_AUTHOR = "Spawn user <user@Spawn.com>"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Spawn - A simple git clone!")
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


def _print_checkout(outcome: CheckoutOutcome, branch: str) -> None:
    if outcome is CheckoutOutcome.NO_COMMITS:
        print("No commits yet, cannot create a branch")
    elif outcome is CheckoutOutcome.NOT_FOUND:
        print(f"Branch '{branch}' not found.")
        # Known issue (audit H): the placeholder below is never interpolated.
        print("Use 'python3 main.py checkout -b {branch}' to create and switch to a new branch.")
    else:
        if outcome is CheckoutOutcome.CREATED_AND_SWITCHED:
            print(f"Created new branch {branch}")
        print(f"Switched to branch {branch}")


# --------------------------------------------------------------- commands ---
def _run(args: argparse.Namespace, repo: Repository) -> None:
    if args.command == "init":
        if not repo.init():
            print("Repository already exists")
            return
        print(f"Initialized empty Git repository in {repo.git_dir}")
        return

    if not repo.exists:
        print("Not a git repository")
        return

    if args.command == "add":
        for path in args.paths:
            result = repo.add_path(path)
            if result.kind == "file":
                print(f"Added {result.path}")
            elif result.kind == "removed":
                if result.removed == 1:
                    print(f"Removed {result.path}")
                else:
                    print(f"Removed {result.removed} files from {result.path}")
            else:
                if result.count > 0:
                    print(f"Added {result.count} files from directory {result.path}")
                if result.removed > 0:
                    print(f"Removed {result.removed} files from directory {result.path}")
                if result.count == 0 and result.removed == 0:
                    print(f"Directory {result.path} already up to date")

    elif args.command == "commit":
        author = args.author or CLI_DEFAULT_AUTHOR
        commit_hash = repo.commit(args.message, author)
        if commit_hash is None:
            print("nothing to commit, working tree clean")
        else:
            print(f"Created commit {commit_hash} on branch {repo.get_current_branch()}")

    elif args.command == "checkout":
        outcome = repo.checkout(args.branch, args.create_branch)
        _print_checkout(outcome, args.branch)

    elif args.command == "branch":
        # Truthiness (not `is None`) on purpose: `branch ""` and `branch -d`
        # with no name fall through to listing, as in the original.
        if args.delete and args.name:
            if repo.delete_branch(args.name):
                print(f"Deleted branch {args.name}")
            else:
                print(f"Branch {args.name} not found")
        elif args.name:
            if repo.create_branch(args.name):
                print(f"Created branch {args.name}")
            else:
                print("No commits yet, cannot create a new branch")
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
        # Header first: library warnings (read_tree) print while the report is
        # computed, and the original emitted this line before them.
        print(f"On branch {repo.get_current_branch()}")
        _print_status(repo.status())


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the CLI; returns the process exit status."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.command:
        parser.print_help()
        return 0

    repo = Repository()
    try:
        _run(args, repo)
    except Exception as e:
        print(f"Error: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
