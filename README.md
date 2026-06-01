# deploy-to-stage

SSH to each server in a TOML config, run commands as the configured application user via Fabric's `sudo`, print the current Git branch, and run `git pull` in a repository path you pass on the command line.

## Prerequisites

- **Python 3.11+**
- **SSH access** to each host (typically via `~/.ssh/config` `Host` aliases matching the `host` values in config)
- **Non-interactive sudo**: the SSH user must be able to `sudo` as each `app_user` without a password prompt (Fabric uses `sudo -u <app_user>`)
- **Git repository** at the same absolute path on every server; `git pull` uses each server’s existing remotes and credentials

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

2. Add one `[[server]]` block per host. Repeated `[[server]]` headers build the `server` array in TOML:

   ```toml
   [[server]]
   name = "stage-web-1"
   host = "stage-web-1"       # SSH config Host alias or user@hostname
   app_user = "deploy"        # Fabric sudo -u <app_user>
   # connect_user = "ubuntu"  # optional SSH login user override

   [[server]]
   name = "stage-web-2"
   host = "stage-web-2"
   app_user = "deploy"
   ```

| Field | Required | Description |
|-------|----------|-------------|
| `host` | yes | SSH target; use a `Host` name from `~/.ssh/config` when possible |
| `app_user` | yes | Unix user passed to Fabric `sudo(..., user=...)` |
| `name` | no | Label in CLI output; defaults to `host` |
| `connect_user` | no | SSH user if different from your SSH config default |

## Usage

```bash
deploy-to-stage /var/www/myapp
deploy-to-stage ~/source/myapp    # under each server's app_user $HOME
deploy-to-stage source/myapp      # relative to app_user $HOME
```

Options:

- `-c`, `--config PATH` — config file (default: `config.toml` in this repository)
- `-v`, `--verbose` — enable debug logging for SSH/Fabric

Example output:

```
=== stage-web-1 (stage-web-1) ===
branch: main
Already up to date.

=== stage-web-2 (stage-web-2) ===
branch: main
...
```

Exit code `0` if every server succeeds; `1` if any server fails (SSH, sudo, or git).

## Development (venv)

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
deploy-to-stage /var/www/myapp
```

Editable install registers the same `deploy-to-stage` console script as pipx.

## How it works

For each `[[server]]` entry, the tool:

1. Resolves each `host` alias with OpenSSH (`ssh -G`), so `Include`, `ProxyJump`, and `IdentityFile` match normal `ssh` behavior
2. Opens an SSH connection with [Fabric](https://www.fabfile.org/) using that resolved target
3. Runs `connection.sudo('bash -lc ...', user=<app_user>)` to `cd`, print the branch, and `git pull`
4. Prints the branch and pull output, then continues to the next server

Servers are processed one at a time so logs stay readable.
