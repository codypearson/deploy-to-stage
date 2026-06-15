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
    """SSH target and optional user to run remote commands as."""

    name: str
    host: str
    run_as: str | None = None
    connect_user: str | None = None


@dataclass(frozen=True)
class RawCommandConfig:
    """Command block as parsed from TOML before ``extends`` resolution."""

    name: str
    extends: str | None = None
    servers: list[str] | None = None
    commands: list[str] | None = None
    workdir: str | None = None


@dataclass(frozen=True)
class CommandConfig:
    """Fully resolved command ready for execution."""

    name: str
    servers: list[str]
    commands: list[str]
    workdir: str | None = None


@dataclass(frozen=True)
class AppConfig:
    """Validated application configuration."""

    servers: dict[str, ServerConfig]
    commands: dict[str, CommandConfig]


def default_config_path() -> Path:
    """Return the default path to ``config.toml`` in the project directory."""
    return project_root() / DEFAULT_CONFIG_FILENAME


def load_config(config_path: Path | None = None) -> AppConfig:
    """
    Load and validate server and command entries from a TOML config file.

    Args:
        config_path: Path to config.toml. Uses :func:`default_config_path` when None.

    Returns:
        Validated :class:`AppConfig` with resolved commands and server map.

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

    servers = _parse_servers(raw_config, resolved_path)
    server_map = _index_servers_by_name(servers, resolved_path)
    raw_commands = _parse_raw_commands(raw_config, resolved_path)
    resolved_commands = _resolve_command_extends(raw_commands, resolved_path)
    _validate_command_server_references(resolved_commands, server_map, resolved_path)

    return AppConfig(servers=server_map, commands=resolved_commands)


def get_command(app_config: AppConfig, command_name: str) -> CommandConfig:
    """
    Return a resolved command by name.

    Args:
        app_config: Loaded application configuration.
        command_name: CLI command name matching a ``[[command]].name``.

    Returns:
        The resolved :class:`CommandConfig`.

    Raises:
        ValueError: No command with that name exists.
    """
    stripped_name = command_name.strip()
    command = app_config.commands.get(stripped_name)
    if command is None:
        available = ", ".join(sorted(app_config.commands))
        raise ValueError(
            f"Unknown command {stripped_name!r}. "
            f"Available commands: {available or '(none)'}"
        )
    return command


def _index_servers_by_name(
    servers: list[ServerConfig],
    config_path: Path,
) -> dict[str, ServerConfig]:
    """Build a server map keyed by ``name``, rejecting duplicates."""
    server_map: dict[str, ServerConfig] = {}
    for server in servers:
        if server.name in server_map:
            raise ValueError(
                f"{config_path}: duplicate server name {server.name!r}. "
                "Each [[server]].name must be unique."
            )
        server_map[server.name] = server
    return server_map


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

        host = _require_string(entry, "host", config_path, "server", index)
        name = entry.get("name", host)
        if not isinstance(name, str) or not name.strip():
            raise ValueError(
                f"{config_path}: server[{index}].name must be a non-empty string when set."
            )

        run_as = entry.get("run_as")
        if run_as is not None:
            if not isinstance(run_as, str) or not run_as.strip():
                raise ValueError(
                    f"{config_path}: server[{index}].run_as must be a non-empty string."
                )
            run_as = run_as.strip()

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
                run_as=run_as,
                connect_user=connect_user.strip() if connect_user else None,
            )
        )

    return servers


def _parse_raw_commands(
    raw_config: dict[str, Any],
    config_path: Path,
) -> dict[str, RawCommandConfig]:
    """Validate ``command`` array entries from parsed TOML."""
    if "command" not in raw_config:
        raise ValueError(
            f"{config_path}: missing [[command]] entries. "
            "Add at least one [[command]] block to the config file."
        )

    command_entries = raw_config["command"]
    if not isinstance(command_entries, list):
        raise ValueError(f"{config_path}: 'command' must be an array of tables.")

    if len(command_entries) == 0:
        raise ValueError(f"{config_path}: at least one [[command]] block is required.")

    raw_commands: dict[str, RawCommandConfig] = {}
    for index, entry in enumerate(command_entries):
        if not isinstance(entry, dict):
            raise ValueError(f"{config_path}: command[{index}] must be a table.")

        name = _require_string(entry, "name", config_path, "command", index)

        if name in raw_commands:
            raise ValueError(
                f"{config_path}: duplicate command name {name!r}. "
                "Each [[command]].name must be unique."
            )

        extends = entry.get("extends")
        if extends is not None:
            if not isinstance(extends, str) or not extends.strip():
                raise ValueError(
                    f"{config_path}: command[{index}].extends must be a non-empty string."
                )
            extends = extends.strip()
            if extends == name:
                raise ValueError(
                    f"{config_path}: command {name!r} cannot extend itself."
                )

        servers = _parse_optional_string_list(
            entry,
            "servers",
            config_path,
            "command",
            index,
        )
        commands = _parse_optional_string_list(
            entry,
            "commands",
            config_path,
            "command",
            index,
        )

        workdir = entry.get("workdir")
        if workdir is not None:
            if not isinstance(workdir, str) or not workdir.strip():
                raise ValueError(
                    f"{config_path}: command[{index}].workdir must be a non-empty string."
                )
            workdir = workdir.strip()

        raw_commands[name] = RawCommandConfig(
            name=name,
            extends=extends,
            servers=servers,
            commands=commands,
            workdir=workdir,
        )

    return raw_commands


def _resolve_command_extends(
    raw_commands: dict[str, RawCommandConfig],
    config_path: Path,
) -> dict[str, CommandConfig]:
    """
    Resolve ``extends`` chains into fully merged :class:`CommandConfig` entries.

    Merge rules:
    - ``servers`` and ``workdir``: child overrides parent; omitted fields inherit.
    - ``commands``: ancestor commands first, then each descendant's commands appended.
    """
    resolved: dict[str, CommandConfig] = {}
    resolving: set[str] = set()

    def resolve_one(command_name: str) -> CommandConfig:
        if command_name in resolved:
            return resolved[command_name]

        if command_name in resolving:
            raise ValueError(
                f"{config_path}: circular extends chain involving command {command_name!r}."
            )

        raw_command = raw_commands.get(command_name)
        if raw_command is None:
            raise ValueError(
                f"{config_path}: command {command_name!r} is not defined."
            )

        resolving.add(command_name)

        chain: list[RawCommandConfig] = []
        current: RawCommandConfig | None = raw_command
        visited_extends: set[str] = set()

        while current is not None:
            chain.append(current)
            if current.extends is None:
                break

            if current.extends in visited_extends:
                raise ValueError(
                    f"{config_path}: circular extends chain involving command "
                    f"{command_name!r}."
                )
            visited_extends.add(current.extends)

            parent = raw_commands.get(current.extends)
            if parent is None:
                raise ValueError(
                    f"{config_path}: command {current.name!r} extends unknown command "
                    f"{current.extends!r}."
                )
            current = parent

        chain.reverse()

        merged_servers: list[str] | None = None
        merged_workdir: str | None = None
        merged_commands: list[str] = []

        for link in chain:
            if link.servers is not None:
                if len(link.servers) == 0:
                    raise ValueError(
                        f"{config_path}: command {link.name!r}.servers must not be empty."
                    )
                merged_servers = link.servers

            if link.workdir is not None:
                merged_workdir = link.workdir

            if link.commands is not None:
                if len(link.commands) == 0:
                    raise ValueError(
                        f"{config_path}: command {link.name!r}.commands must not be empty."
                    )
                merged_commands.extend(link.commands)

        resolving.discard(command_name)

        if merged_servers is None:
            raise ValueError(
                f"{config_path}: command {command_name!r} has no servers after resolving "
                f"extends; set servers on this command or an ancestor."
            )

        if not merged_commands:
            raise ValueError(
                f"{config_path}: command {command_name!r} has no commands after resolving "
                f"extends; set commands on this command or an ancestor."
            )

        command_config = CommandConfig(
            name=command_name,
            servers=list(merged_servers),
            commands=list(merged_commands),
            workdir=merged_workdir,
        )
        resolved[command_name] = command_config
        return command_config

    for command_name in raw_commands:
        resolve_one(command_name)

    return resolved


def _validate_command_server_references(
    commands: dict[str, CommandConfig],
    server_map: dict[str, ServerConfig],
    config_path: Path,
) -> None:
    """Ensure each command's ``servers`` list references defined server names."""
    for command in commands.values():
        for server_name in command.servers:
            if server_name not in server_map:
                available = ", ".join(sorted(server_map))
                raise ValueError(
                    f"{config_path}: command {command.name!r} references unknown server "
                    f"{server_name!r}. Available servers: {available or '(none)'}"
                )


def _parse_optional_string_list(
    entry: dict[str, Any],
    key: str,
    config_path: Path,
    section: str,
    index: int,
) -> list[str] | None:
    """Parse an optional array of non-empty strings from a config table."""
    if key not in entry:
        return None

    value = entry[key]
    if not isinstance(value, list):
        raise ValueError(
            f"{config_path}: {section}[{index}].{key} must be an array of strings."
        )

    parsed_values: list[str] = []
    for item_index, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            raise ValueError(
                f"{config_path}: {section}[{index}].{key}[{item_index}] "
                "must be a non-empty string."
            )
        parsed_values.append(item.strip())

    return parsed_values


def _require_string(
    entry: dict[str, Any],
    key: str,
    config_path: Path,
    section: str,
    index: int,
) -> str:
    """Return a required non-empty string field from a config table."""
    if key not in entry:
        raise ValueError(
            f"{config_path}: {section}[{index}] is missing required '{key}'."
        )

    value = entry[key]
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f"{config_path}: {section}[{index}].{key} must be a non-empty string."
        )

    return value.strip()
