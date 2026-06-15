"""Remote command execution over SSH using Fabric."""

from __future__ import annotations

import shlex
from dataclasses import dataclass

from deploy_to_stage.config import CommandConfig, ServerConfig
from deploy_to_stage.remote_path import build_remote_shell_command
from deploy_to_stage.ssh_resolve import build_fabric_connection


@dataclass(frozen=True)
class CommandStepResult:
    """Outcome of one remote command step on one server."""

    server: ServerConfig
    command_index: int
    command_total: int
    command_string: str
    stdout: str
    stderr: str
    exit_code: int
    error_message: str | None = None


@dataclass(frozen=True)
class ServerRunResult:
    """Outcome of running all command steps on one server."""

    server: ServerConfig
    step_results: tuple[CommandStepResult, ...]


def _run_remote_shell(
    connection,
    server: ServerConfig,
    shell_command: str,
    *,
    verbose: bool,
):
    """
    Run a login-shell command on the remote host.

    Uses ``sudo`` as ``server.run_as`` when set; otherwise runs as the SSH user.
    """
    login_shell_command = f"bash -lc {shlex.quote(shell_command)}"
    if server.run_as is not None:
        return connection.sudo(
            login_shell_command,
            user=server.run_as,
            warn=True,
            hide=not verbose,
        )
    return connection.run(
        login_shell_command,
        warn=True,
        hide=not verbose,
    )


def run_command_on_server(
    server: ServerConfig,
    command_config: CommandConfig,
    *,
    verbose: bool = False,
) -> ServerRunResult:
    """
    SSH to one server and run each configured command sequentially.

    When ``server.run_as`` is set, uses :meth:`fabric.connection.Connection.sudo`
    with that user and a login shell so their environment (PATH, etc.) is loaded.
    When ``run_as`` is omitted, runs as the SSH login user with no sudo.
    Stops remaining commands on this server after the first failure.

    Args:
        server: Target host and optional run-as user from config.
        command_config: Resolved command definition (servers, commands, workdir).
        verbose: When True, show remote command output (Fabric ``hide=False``).

    Returns:
        :class:`ServerRunResult` with one :class:`CommandStepResult` per step
        attempted (including the failing step).
    """
    command_total = len(command_config.commands)
    step_results: list[CommandStepResult] = []

    try:
        connection = build_fabric_connection(
            server.host,
            connect_user=server.connect_user,
        )
    except RuntimeError as exc:
        step_results.append(
            CommandStepResult(
                server=server,
                command_index=1,
                command_total=command_total,
                command_string=command_config.commands[0],
                stdout="",
                stderr="",
                exit_code=1,
                error_message=str(exc),
            )
        )
        return ServerRunResult(server=server, step_results=tuple(step_results))

    try:
        for command_index, command_string in enumerate(command_config.commands, start=1):
            shell_command = build_remote_shell_command(
                command_config.workdir,
                command_string,
            )

            try:
                result = _run_remote_shell(
                    connection,
                    server,
                    shell_command,
                    verbose=verbose,
                )
                stdout = result.stdout.strip() if result.stdout else ""
                stderr = result.stderr.strip() if result.stderr else ""

                error_message = None
                if result.failed:
                    error_message = (
                        stderr
                        if stderr
                        else f"Remote command exited with code {result.return_code}"
                    )

                step_result = CommandStepResult(
                    server=server,
                    command_index=command_index,
                    command_total=command_total,
                    command_string=command_string,
                    stdout=stdout,
                    stderr=stderr,
                    exit_code=result.return_code,
                    error_message=error_message,
                )
                step_results.append(step_result)

                if result.failed:
                    break
            except Exception as exc:
                step_results.append(
                    CommandStepResult(
                        server=server,
                        command_index=command_index,
                        command_total=command_total,
                        command_string=command_string,
                        stdout="",
                        stderr="",
                        exit_code=1,
                        error_message=str(exc),
                    )
                )
                break
    finally:
        connection.close()

    return ServerRunResult(server=server, step_results=tuple(step_results))
