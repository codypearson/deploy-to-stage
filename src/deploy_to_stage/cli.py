"""Command-line interface for deploy-to-stage."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from deploy_to_stage.config import default_config_path, load_config
from deploy_to_stage.deploy import DeployResult, deploy_server, format_pull_output


def build_argument_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="deploy-to-stage",
        description=(
            "SSH to each configured server, run git branch and git pull "
            "as the configured app user in the given repository path."
        ),
    )
    parser.add_argument(
        "repo_path",
        help=(
            "Path to the git repository on each remote server: absolute, "
            "~/… under the app user's home, or relative to that home"
        ),
    )
    parser.add_argument(
        "-c",
        "--config",
        type=Path,
        default=None,
        metavar="PATH",
        help=f"Path to config.toml (default: {default_config_path()})",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Show Fabric SSH debug output",
    )
    return parser


def validate_repo_path(repo_path: str) -> str:
    """
    Validate the repository path argument.

    Args:
        repo_path: Path from the command line.

    Returns:
        Stripped path string.

    Raises:
        SystemExit: Path is empty or contains unsafe shell characters.
    """
    stripped_path = repo_path.strip()
    if not stripped_path:
        print("error: repo_path must not be empty", file=sys.stderr)
        raise SystemExit(1)

    if "\n" in stripped_path or "\0" in stripped_path:
        print("error: repo_path contains invalid characters", file=sys.stderr)
        raise SystemExit(1)

    for forbidden_character in ('"', "$", "`", ";", "|", "&"):
        if forbidden_character in stripped_path:
            print(
                f"error: repo_path must not contain {forbidden_character!r}",
                file=sys.stderr,
            )
            raise SystemExit(1)

    return stripped_path


def print_server_result(result: DeployResult) -> None:
    """Print formatted output for one server deploy result."""
    server = result.server
    print(f"=== {server.name} ({server.host}) ===")

    if result.branch:
        print(f"branch: {result.branch}")
    elif result.exit_code == 0:
        print("branch: (detached or unknown)")

    pull_output = format_pull_output(result.stdout)
    if pull_output:
        print(pull_output)

    if result.stderr:
        print(result.stderr, file=sys.stderr)

    if result.error_message:
        print(f"error: {result.error_message}", file=sys.stderr)


def main(argv: list[str] | None = None) -> None:
    """
    Entry point for the deploy-to-stage console script.

    Loads config, deploys to each server sequentially, and exits non-zero
    if any server fails.
    """
    parser = build_argument_parser()
    args = parser.parse_args(argv)

    if args.verbose:
        logging.basicConfig(level=logging.DEBUG)

    repo_path = validate_repo_path(args.repo_path)

    try:
        servers = load_config(args.config)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    any_failed = False
    for server in servers:
        result = deploy_server(server, repo_path, verbose=args.verbose)
        print_server_result(result)
        print()

        if result.exit_code != 0:
            any_failed = True

    if any_failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
