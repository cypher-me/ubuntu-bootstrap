# Ubuntu Bootstrap

Production-oriented Ubuntu/Debian server bootstrap utility written in Python.

## What this project does

`bootstrap.py` provisions a fresh server in modular steps, including package setup, Docker installation, SSH hardening, firewall rules, monitoring tools, and baseline system hardening.

Key characteristics:

- Modular execution (`--module`) so you can run only what you need
- Idempotency tracking (completed modules are skipped unless `--force`)
- Dry-run mode (`--dry-run`) for safe previews
- Backups and rollback support for selected configuration files
- Audit logging and runtime status checks

---

## Repository structure

- `bootstrap.py` — main bootstrap CLI and module implementations

---

## Requirements

- OS: Ubuntu or Debian (other distros may work, but are not the target)
- Python: 3.8+
- Privileges: root (`sudo`) required for system changes
- Network: required for package installation and remote downloads (e.g., Docker repo)

---

## Quick start

Run full bootstrap:

```bash
sudo python3 bootstrap.py
```

Preview without changing the system:

```bash
sudo python3 bootstrap.py --dry-run
```

Run only selected modules:

```bash
sudo python3 bootstrap.py --module ssh,ufw
```

Check state:

```bash
sudo python3 bootstrap.py status
```

Rollback a module (where supported):

```bash
sudo python3 bootstrap.py rollback ssh
```

---

## CLI reference

### Main command

```bash
sudo python3 bootstrap.py [options]
```

Options:

- `-c, --config FILE` — load JSON config overrides
- `-m, --module NAMES` — comma-separated modules to run
- `--dry-run` — print actions without applying changes
- `--force` — re-run modules marked complete
- `--continue-on-error` — continue remaining modules after a failure
- `-v, --verbose` — enable verbose logging
- `--version` — print version and exit

Subcommands:

- `status` — show module completion and live checks
- `rollback MODULE` — restore known backups for that module

---

## Modules

The following modules are available (in default execution order):

1. `update` — apt update/upgrade/autoremove
2. `packages` — install baseline utilities
3. `swap` — create `/swapfile`, update swappiness and `/etc/fstab`
4. `user` — create sudo admin user with SSH directory setup
5. `docker` — install Docker CE + Compose plugin, configure daemon
6. `git` — install Git and write global root config
7. `ssh` — harden `sshd_config` (disable root/password auth, custom port)
8. `ufw` — reset/configure firewall, allow SSH + configured TCP ports
9. `monitoring` — fail2ban/logwatch/sysstat (+ optional netdata)
10. `systemd` — sysctl/journald hardening + unattended upgrades
11. `hostname` — set hostname, `/etc/hosts`, timezone, and NTP

---

## Configuration

Pass a JSON file with `--config` to override defaults.

Default values:

```json
{
	"hostname": "",
	"timezone": "UTC",
	"ssh_port": 2222,
	"ssh_allow_users": [],
	"admin_user": "deploy",
	"admin_password": "",
	"swap_size_mb": 2048,
	"ufw_allowed_ports": [80, 443],
	"docker_users": [],
	"git_user_name": "",
	"git_user_email": "",
	"install_netdata": false,
	"install_logwatch": true,
	"install_fail2ban": true,
	"modules": [
		"update",
		"packages",
		"swap",
		"user",
		"docker",
		"git",
		"ssh",
		"ufw",
		"monitoring",
		"systemd",
		"hostname"
	]
}
```

Example config (`server.json`):

```json
{
	"hostname": "prod-web-01",
	"timezone": "Europe/Berlin",
	"ssh_port": 2222,
	"ssh_allow_users": ["deploy"],
	"admin_user": "deploy",
	"swap_size_mb": 4096,
	"ufw_allowed_ports": [80, 443],
	"docker_users": ["deploy"],
	"git_user_name": "Infra Bot",
	"git_user_email": "infra@example.com",
	"install_netdata": false
}
```

Run with config:

```bash
sudo python3 bootstrap.py --config server.json
```

---

## State, backups, and logs

`bootstrap.py` persists runtime state and backups at:

- State file: `/var/lib/bootstrap_state.json`
- Audit log: `/var/log/bootstrap_audit.log`
- Backups: `/var/backups/bootstrap/`

Rollback currently maps to these files:

- `ssh` → `/etc/ssh/sshd_config`
- `hostname` → `/etc/hosts`, `/etc/hostname`
- `swap` → `/etc/fstab`
- `git` → `/root/.gitconfig`

---

## Safety notes

This tool changes critical system configuration. Before running on production:

- Test on a disposable VM first
- Ensure SSH public key access works before closing your session
- Confirm custom SSH port access through cloud/network security groups
- Keep console/out-of-band access available for recovery
- Reboot after hardening changes to ensure all kernel/sysctl effects are applied

---
## Troubleshooting

- **`Must be run as root or with sudo.`**
	Run commands with `sudo`.

- **APT/package command failures**
	Verify network, package mirrors, and DNS, then re-run with `--verbose`.

- **SSH lockout risk after hardening**
	Validate key login and firewall/port reachability before disconnecting.

- **Module marked complete but you need to rerun it**
	Use `--force` or remove module state entry in `/var/lib/bootstrap_state.json`.

---

## Suggested workflow

1. Create a config file for your environment.
2. Run `--dry-run` and review output.
3. Execute selected modules first (`ssh`, `ufw`, etc.) in controlled order.
4. Run full bootstrap.
5. Verify with `status` and reboot if advised.
