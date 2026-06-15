"""Command-line interface for deploy-to-stage."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from deploy_to_stage.config import default_config_path, get_command, load_config
from deploy_to_stage.deploy import CommandStepResult, ServerRunResult, run_command_on_server


def build_argument_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="deploy-to-stage",
        description=(
            "SSH to configured servers and run a named command workflow. "
            "Uses sudo when the server defines run_as."
        ),
    )
    parser.add_argument(
        "command",
        help="Name of a [[command]] block defined in config.toml",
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


def validate_command_name(command_name: str) -> str:
    """
    Validate the command name argument.

    Args:
        command_name: Command name from the command line.

    Returns:
        Stripped command name string.

    Raises:
        SystemExit: Name is empty or contains unsafe shell characters.
    """
    stripped_name = command_name.strip()
    if not stripped_name:
        print("error: command name must not be empty", file=sys.stderr)
        raise SystemExit(1)

    if "\n" in stripped_name or "\0" in stripped_name:
        print("error: command name contains invalid characters", file=sys.stderr)
        raise SystemExit(1)

    for forbidden_character in ('"', "$", "`", ";", "|", "&"):
        if forbidden_character in stripped_name:
            print(
                f"error: command name must not contain {forbidden_character!r}",
                file=sys.stderr,
            )
            raise SystemExit(1)

    return stripped_name


def print_step_result(step_result: CommandStepResult) -> None:
    """Print formatted output for one remote command step."""
    print(
        f"[{step_result.command_index}/{step_result.command_total}] "
        f"{step_result.command_string}"
    )

    if step_result.stdout:
        print(step_result.stdout)

    if step_result.stderr:
        print(step_result.stderr, file=sys.stderr)

    if step_result.error_message:
        print(f"error: {step_result.error_message}", file=sys.stderr)


def print_server_result(server_result: ServerRunResult) -> None:
    """Print formatted output for all steps on one server."""
    server = server_result.server
    print(f"=== {server.name} ({server.host}) ===")

    for step_result in server_result.step_results:
        print_step_result(step_result)


def main(argv: list[str] | None = None) -> None:
    """
    Entry point for the deploy-to-stage console script.

    Loads config, runs the named command on each configured server
    sequentially, and exits non-zero if any step on any server fails.
    """
    parser = build_argument_parser()
    args = parser.parse_args(argv)

    if args.verbose:
        logging.basicConfig(level=logging.DEBUG)

    command_name = validate_command_name(args.command)

    try:
        app_config = load_config(args.config)
        command_config = get_command(app_config, command_name)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    any_failed = False
    for server_name in command_config.servers:
        server = app_config.servers[server_name]
        server_result = run_command_on_server(
            server,
            command_config,
            verbose=args.verbose,
        )
        print_server_result(server_result)
        print()

        if any(step.exit_code != 0 for step in server_result.step_results):
            any_failed = True

    if any_failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
