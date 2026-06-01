"""Format repository paths for remote shells (app user HOME, not local)."""

from __future__ import annotations

import shlex


def format_remote_repo_cd_target(repo_path: str) -> str:
    """
    Build a ``cd`` target for the remote app user's login environment.

    Paths starting with ``~/`` or that are relative (no leading ``/``) are
    resolved against ``$HOME`` on the server. Absolute paths are passed through
    unchanged. This avoids single-quoted paths where tilde does not expand.

    Args:
        repo_path: Repository path from the CLI (after basic validation).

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


def build_git_shell_command(repo_path: str) -> str:
    """
    Build the git branch and pull command run inside a login shell.

    Args:
        repo_path: Repository path on the remote host (absolute, ``~/…``, or
            relative to the app user's home directory).

    Returns:
        Shell command string (cd, show current branch, pull).
    """
    cd_target = format_remote_repo_cd_target(repo_path)
    # rev-parse works on Git versions before 2.22 (--show-current).
    return (
        f"cd {cd_target} && "
        "git rev-parse --abbrev-ref HEAD && "
        "git pull"
    )
