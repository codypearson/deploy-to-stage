"""Format paths and shell commands for remote execution."""

from __future__ import annotations

import shlex


def format_remote_repo_cd_target(repo_path: str) -> str:
    """
    Build a ``cd`` target for the remote user's login environment.

    Paths starting with ``~/`` or that are relative (no leading ``/``) are
    resolved against ``$HOME`` on the server (the ``run_as`` user when sudo
    is used, otherwise the SSH login user). Absolute paths are passed through
    unchanged. This avoids single-quoted paths where tilde does not expand.

    Args:
        repo_path: Remote path from config (after basic validation).

    Returns:
        Shell fragment suitable for ``cd {fragment}`` under ``bash -lc``.
    """
    normalized_path = repo_path.strip()

    if normalized_path.startswith("/"):
        return shlex.quote(normalized_path)

    if normalized_path == "~":
        return '"${HOME}"'

    if normalized_path.startswith("~/"):
        relative_part = normalized_path[2:].lstrip("/")
        if not relative_part:
            return '"${HOME}"'
        return f'"${{HOME}}/{relative_part}"'

    if normalized_path.startswith("~"):
        return f'"$(eval echo {shlex.quote(normalized_path)})"'

    relative_part = normalized_path.lstrip("./")
    if not relative_part:
        return '"${HOME}"'
    return f'"${{HOME}}/{relative_part}"'


def build_remote_shell_command(workdir: str | None, command: str) -> str:
    """
    Build a shell command string for one remote step.

    When ``workdir`` is set, prefixes ``cd <workdir> &&`` before ``command``.

    Args:
        workdir: Optional remote working directory (absolute, ``~/…``, or
            relative to the remote user's home directory).
        command: Shell command to run after changing directory.

    Returns:
        Shell command string suitable for ``bash -lc``.
    """
    stripped_command = command.strip()
    if workdir is None:
        return stripped_command

    cd_target = format_remote_repo_cd_target(workdir)
    return f"cd {cd_target} && {stripped_command}"
