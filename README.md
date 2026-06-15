# deploy-to-stage

SSH to configured servers and run named command workflows. Commands, target servers, working directory, and shell steps are defined in `config.toml`; you pass only the command name on the CLI. When a server sets `run_as`, commands run via Fabric `sudo` as that user; otherwise they run as the SSH login user.

## Prerequisites

- **Python 3.11+**
- **SSH access** to each host (typically via `~/.ssh/config` `Host` aliases matching the `host` values in config)
- **Non-interactive sudo** (when `run_as` is set): the SSH user must be able to `sudo` as `run_as` without a password prompt

## Install with pipx

From a clone of this repository:

```bash
pipx install .
```

Or from an absolute path:

```bash
pipx install /path/to/deploy-to-stage
```

After install, `deploy-to-stage` is on your `PATH`. Keep `config.toml` in the repository and pass `-c /path/to/deploy-to-stage/config.toml` if you run the command from another directory.

## Configuration

1. Copy the example config in the project directory and edit it:

   ```bash
   cp config.example.toml config.toml
   ```

2. Add one `[[server]]` block per host and one `[[command]]` block per named workflow.

### Servers

```toml
[[server]]
name = "stage-web-1"
host = "stage-web-1"       # SSH config Host alias or user@hostname
run_as = "deploy"          # optional; sudo as this user (omit to use SSH login user)
# connect_user = "ubuntu"  # optional SSH login user override
```

| Field | Required | Description |
|-------|----------|-------------|
| `host` | yes | SSH target; use a `Host` name from `~/.ssh/config` when possible |
| `name` | no | Label in CLI output and command references; defaults to `host` |
| `run_as` | no | Unix user for Fabric `sudo(..., user=...)`; omit to run as the SSH login user |
| `connect_user` | no | SSH user if different from your SSH config default |

### Commands

```toml
[[command]]
name = "pull-myapp"
servers = ["stage-web-1", "stage-web-2"]
workdir = "~/source/myapp"
commands = [
    "git rev-parse --abbrev-ref HEAD",
    "git pull",
]
```

| Field | Required | Description |
|-------|----------|-------------|
| `name` | yes | CLI argument; must be unique |
| `extends` | no | Inherit from another `[[command]]` by name (see below) |
| `servers` | conditional | Non-empty list of `server.name` values; required after extends resolution |
| `commands` | conditional | Shell commands to run sequentially; required after extends resolution |
| `workdir` | no | Remote path applied before every command (`cd <workdir> && …`) |

Paths in `workdir` may be absolute, `~/…`, or relative to the remote user's `$HOME` on each server (the `run_as` user when set, otherwise the SSH login user).

Each command string runs as a separate `bash -lc` invocation. When `run_as` is set, Fabric uses `sudo`; otherwise the command runs directly over SSH. When `workdir` is set, every step is prefixed with `cd <workdir> &&`.

### `extends` inheritance

A command may set `extends = "other-command"` to inherit from another block. Chains are supported (`C extends B extends A`).

| Field | Rule |
|-------|------|
| `servers` | Child overrides parent; omitted fields inherit from the nearest ancestor |
| `workdir` | Same override-then-inherit behavior |
| `commands` | Ancestor commands first, then each descendant's commands appended |

```toml
[[command]]
name = "pull-base"
servers = ["stage-web-1", "stage-web-2"]
workdir = "~/source/myapp"
commands = [
    "git rev-parse --abbrev-ref HEAD",
    "git pull",
]

[[command]]
name = "pull-and-migrate"
extends = "pull-base"
commands = [
    "php artisan migrate --force",
]

[[command]]
name = "pull-iad1"
extends = "pull-base"
servers = ["stage-web-1"]
```

## Usage

```bash
deploy-to-stage pull-myapp
deploy-to-stage pull-and-migrate
```

Options:

- `-c`, `--config PATH` — config file (default: `config.toml` in this repository)
- `-v`, `--verbose` — enable debug logging for SSH/Fabric

Example output:

```
=== stage-web-1 (stage-web-1) ===
[1/2] git rev-parse --abbrev-ref HEAD
main
[2/2] git pull
Already up to date.

=== stage-web-2 (stage-web-2) ===
[1/2] git rev-parse --abbrev-ref HEAD
main
[2/2] git pull
...
```

Exit code `0` if every step on every server succeeds; `1` if any step fails (SSH, sudo, or remote command). Remaining steps on a failed server are skipped; processing continues to the next server.

## Development (venv)

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
deploy-to-stage pull-myapp
```

Editable install registers the same `deploy-to-stage` console script as pipx.

## How it works

For the named `[[command]]` entry, the tool:

1. Resolves any `extends` chain into a final server list, workdir, and command sequence
2. For each referenced server, resolves the `host` alias with OpenSSH (`ssh -G`), so `Include`, `ProxyJump`, and `IdentityFile` match normal `ssh` behavior
3. Opens an SSH connection with [Fabric](https://www.fabfile.org/) using that resolved target
4. Runs each command in a login shell (`bash -lc`), using `sudo` as `run_as` when configured or the SSH user otherwise, optionally prefixed with `cd <workdir> &&`
5. Prints step-oriented output, then continues to the next server

Servers are processed one at a time so logs stay readable.
