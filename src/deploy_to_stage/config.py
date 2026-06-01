"""Load and validate deploy-to-stage TOML configuration."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any


def project_root() -> Path:
    """
    Return the repository root directory.

    For editable/source installs (``src/deploy_to_stage/`` layout), this is the
    parent of ``src/``. For wheel installs, falls back to the current working
    directory so ``config.toml`` can still be found when run from the checkout.
    """
    package_dir = Path(__file__).resolve().parent
    if package_dir.parent.name == "src":
        return package_dir.parent.parent
    return Path.cwd()


DEFAULT_CONFIG_FILENAME = "config.toml"


@dataclass(frozen=True)
class ServerConfig:
    """SSH target and application user for one host."""

    name: str
    host: str
    app_user: str
    connect_user: str | None = None


def default_config_path() -> Path:
    """Return the default path to ``config.toml`` in the project directory."""
    return project_root() / DEFAULT_CONFIG_FILENAME


def load_config(config_path: Path | None = None) -> list[ServerConfig]:
    """
    Load server entries from a TOML config file.

    Args:
        config_path: Path to config.toml. Uses :func:`default_config_path` when None.

    Returns:
        Validated list of :class:`ServerConfig` entries (one per ``[[server]]`` block).

    Raises:
        FileNotFoundError: Config file does not exist.
        ValueError: Config is missing required keys or has invalid structure.
    """
    resolved_path = config_path if config_path is not None else default_config_path()

    if not resolved_path.is_file():
        raise FileNotFoundError(
            f"Config file not found: {resolved_path}\n"
            f"Copy config.example.toml to {default_config_path().name} in "
            f"{project_root()} and edit it."
        )

    with resolved_path.open("rb") as config_file:
        raw_config: dict[str, Any] = tomllib.load(config_file)

    return _parse_servers(raw_config, resolved_path)


def _parse_servers(raw_config: dict[str, Any], config_path: Path) -> list[ServerConfig]:
    """Validate the ``server`` array from parsed TOML."""
    if "server" not in raw_config:
        raise ValueError(
            f"{config_path}: missing [[server]] entries. "
            "Add at least one [[server]] block to the config file."
        )

    server_entries = raw_config["server"]
    if not isinstance(server_entries, list):
        raise ValueError(f"{config_path}: 'server' must be an array of tables.")

    if len(server_entries) == 0:
        raise ValueError(f"{config_path}: at least one [[server]] block is required.")

    servers: list[ServerConfig] = []
    for index, entry in enumerate(server_entries):
        if not isinstance(entry, dict):
            raise ValueError(f"{config_path}: server[{index}] must be a table.")

        host = _require_string(entry, "host", config_path, index)
        app_user = _require_string(entry, "app_user", config_path, index)
        name = entry.get("name", host)
        if not isinstance(name, str) or not name.strip():
            raise ValueError(
                f"{config_path}: server[{index}].name must be a non-empty string when set."
            )

        connect_user = entry.get("connect_user")
        if connect_user is not None:
            if not isinstance(connect_user, str) or not connect_user.strip():
                raise ValueError(
                    f"{config_path}: server[{index}].connect_user must be a non-empty string."
                )

        servers.append(
            ServerConfig(
                name=name.strip(),
                host=host.strip(),
                app_user=app_user.strip(),
                connect_user=connect_user.strip() if connect_user else None,
            )
        )

    return servers


def _require_string(
    entry: dict[str, Any],
    key: str,
    config_path: Path,
    index: int,
) -> str:
    """Return a required non-empty string field from a server table."""
    if key not in entry:
        raise ValueError(f"{config_path}: server[{index}] is missing required '{key}'.")

    value = entry[key]
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f"{config_path}: server[{index}].{key} must be a non-empty string."
        )

    return value
