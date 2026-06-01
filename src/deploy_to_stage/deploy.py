"""Remote git operations over SSH using Fabric."""

from __future__ import annotations

import shlex
from dataclasses import dataclass

from deploy_to_stage.config import ServerConfig
from deploy_to_stage.remote_path import build_git_shell_command
from deploy_to_stage.ssh_resolve import build_fabric_connection


@dataclass(frozen=True)
class DeployResult:
    """Outcome of git branch and pull on one server."""

    server: ServerConfig
    branch: str | None
    stdout: str
    stderr: str
    exit_code: int
    error_message: str | None = None


def deploy_server(
    server: ServerConfig,
    repo_path: str,
    *,
    verbose: bool = False,
) -> DeployResult:
    """
    SSH to one server, run git branch and git pull as ``server.app_user``.

    Uses :meth:`fabric.connection.Connection.sudo` with ``user=app_user`` and
    a login shell so the app user's environment (PATH, etc.) is loaded.

    Args:
        server: Target host and application user from config.
        repo_path: Repository path on the remote host (absolute, ``~/…``, or
            relative to the app user's home directory).
        verbose: When True, show remote command output (Fabric ``hide=False``).

    Returns:
        :class:`DeployResult` with branch name (if detectable) and command output.
    """
    try:
        connection = build_fabric_connection(
            server.host,
            connect_user=server.connect_user,
        )
    except RuntimeError as exc:
        return DeployResult(
            server=server,
            branch=None,
            stdout="",
            stderr="",
            exit_code=1,
            error_message=str(exc),
        )

    git_command = build_git_shell_command(repo_path)
    sudo_command = f"bash -lc {shlex.quote(git_command)}"

    try:
        result = connection.sudo(
            sudo_command,
            user=server.app_user,
            warn=True,
            hide=not verbose,
        )
        stdout = result.stdout.strip() if result.stdout else ""
        stderr = result.stderr.strip() if result.stderr else ""
        branch = _parse_branch_from_stdout(stdout)

        error_message = None
        if result.failed:
            error_message = (
                stderr
                if stderr
                else f"Remote command exited with code {result.return_code}"
            )

        return DeployResult(
            server=server,
            branch=branch,
            stdout=stdout,
            stderr=stderr,
            exit_code=result.return_code,
            error_message=error_message,
        )
    except Exception as exc:
        return DeployResult(
            server=server,
            branch=None,
            stdout="",
            stderr="",
            exit_code=1,
            error_message=str(exc),
        )
    finally:
        connection.close()


def _parse_branch_from_stdout(stdout: str) -> str | None:
    """
    Extract the current branch from command stdout.

    ``git rev-parse --abbrev-ref HEAD`` prints the first line; remaining lines
    are from ``git pull``.
    """
    if not stdout:
        return None

    lines = stdout.splitlines()
    if not lines:
        return None

    branch_line = lines[0].strip()
    return branch_line if branch_line else None


def format_pull_output(stdout: str) -> str:
    """Return git pull output (everything after the branch line)."""
    if not stdout:
        return ""

    lines = stdout.splitlines()
    if len(lines) <= 1:
        return ""

    return "\n".join(lines[1:]).strip()
