"""Resolve SSH targets using OpenSSH (handles Include, ProxyJump, etc.)."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from fabric import Connection


@dataclass(frozen=True)
class OpenSshResolvedConfig:
    """Effective SSH settings for a host alias after OpenSSH config evaluation."""

    host_alias: str
    hostname: str
    user: str | None
    port: int
    identity_files: tuple[str, ...]
    proxy_jump: tuple[str, ...]


def resolve_openssh_config(host_alias: str) -> OpenSshResolvedConfig:
    """
    Resolve connection settings for a host alias via ``ssh -G``.

    OpenSSH applies ``Include``, ``Match``, and other directives that Paramiko's
    SSH config parser does not fully support.

    Args:
        host_alias: ``Host`` name from config.toml (SSH config alias).

    Returns:
        Parsed connection settings from OpenSSH.

    Raises:
        RuntimeError: ``ssh`` is missing or ``ssh -G`` failed.
    """
    try:
        completed = subprocess.run(
            ["ssh", "-G", host_alias],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(
            "OpenSSH client not found: install `ssh` and ensure it is on PATH."
        ) from exc

    if completed.returncode != 0:
        stderr = completed.stderr.strip() or completed.stdout.strip()
        raise RuntimeError(
            f"ssh -G {host_alias!r} failed (exit {completed.returncode}): {stderr}"
        )

    return _parse_ssh_g_output(host_alias, completed.stdout)


def build_fabric_connection(
    host_alias: str,
    *,
    connect_user: str | None = None,
    gateway: Connection | str | None = None,
) -> Connection:
    """
    Build a Fabric :class:`~fabric.connection.Connection` using OpenSSH resolution.

    Args:
        host_alias: SSH config ``Host`` alias (from deploy config ``host``).
        connect_user: Optional SSH login user override from TOML ``connect_user``.
        gateway: Optional explicit gateway; when omitted, ``ProxyJump`` from
            ``ssh -G`` is applied.

    Returns:
        Connection with resolved ``host``, keys, and jump host chain.
    """
    resolved = resolve_openssh_config(host_alias)
    login_user = connect_user if connect_user is not None else resolved.user

    connect_kwargs: dict[str, object] = {}
    expanded_identity_files = expand_local_identity_paths(resolved.identity_files)
    if expanded_identity_files:
        connect_kwargs["key_filename"] = list(expanded_identity_files)

    effective_gateway = gateway
    if effective_gateway is None and resolved.proxy_jump:
        effective_gateway = _build_proxy_jump_gateway(resolved.proxy_jump)

    connection = Connection(
        host_alias,
        user=login_user,
        port=resolved.port,
        gateway=effective_gateway,
        connect_kwargs=connect_kwargs,
    )

    if connection.host != resolved.hostname:
        connection.host = resolved.hostname

    return connection


def expand_local_identity_paths(identity_files: tuple[str, ...]) -> tuple[str, ...]:
    """
    Expand ``~`` in SSH identity paths for local Paramiko use.

    ``ssh -G`` reports paths as written in ssh_config; OpenSSH expands ``~`` at
    connect time, but Paramiko requires absolute or home-relative paths on the
    machine running deploy-to-stage.

    Args:
        identity_files: Raw ``identityfile`` values from ``ssh -G``.

    Returns:
        Expanded paths that exist on the local filesystem (non-existent entries
        are dropped so Paramiko does not fail before trying other keys/agent).
    """
    expanded_paths: list[str] = []
    for identity_path in identity_files:
        local_path = Path(identity_path).expanduser()
        if local_path.is_file():
            expanded_paths.append(str(local_path))
    return tuple(expanded_paths)


def _build_proxy_jump_gateway(proxy_jump_hosts: tuple[str, ...]) -> Connection | None:
    """
    Build nested Fabric connections for an OpenSSH ``ProxyJump`` chain.

    Args:
        proxy_jump_hosts: Hop host aliases in forward order (bastion first).

    Returns:
        Innermost gateway connection, or None when the hop list is empty.
    """
    previous_gateway: Connection | None = None
    for hop_alias in reversed(proxy_jump_hosts):
        previous_gateway = build_fabric_connection(
            hop_alias,
            gateway=previous_gateway,
        )
    return previous_gateway


def _parse_ssh_g_output(host_alias: str, stdout: str) -> OpenSshResolvedConfig:
    """
    Parse ``ssh -G`` stdout into :class:`OpenSshResolvedConfig`.

    Args:
        host_alias: Original host alias passed to ``ssh -G``.
        stdout: Standard output from ``ssh -G``.

    Returns:
        Parsed configuration values.
    """
    multi_values: dict[str, list[str]] = {}
    for line in stdout.splitlines():
        stripped_line = line.strip()
        if not stripped_line:
            continue
        parts = stripped_line.split(None, 1)
        if len(parts) != 2:
            continue
        key, value = parts[0].lower(), parts[1]
        multi_values.setdefault(key, []).append(value)

    hostname_values = multi_values.get("hostname", [host_alias])
    hostname = hostname_values[-1]

    user_values = multi_values.get("user")
    user = user_values[-1] if user_values else None

    port_values = multi_values.get("port", ["22"])
    port = int(port_values[-1])

    identity_files = tuple(multi_values.get("identityfile", ()))

    proxy_jump_hosts: list[str] = []
    for proxy_jump_value in multi_values.get("proxyjump", ()):
        proxy_jump_hosts.extend(
            hop.strip() for hop in proxy_jump_value.split(",") if hop.strip()
        )

    return OpenSshResolvedConfig(
        host_alias=host_alias,
        hostname=hostname,
        user=user,
        port=port,
        identity_files=identity_files,
        proxy_jump=tuple(proxy_jump_hosts),
    )
