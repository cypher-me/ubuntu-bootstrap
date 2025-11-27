#!/usr/bin/env python3
"""
bootstrap.py — Ubuntu Server Infrastructure Bootstrap Tool
Concepts: Infrastructure automation, server lifecycle operations
Tools   : Linux CLI, Bash, Python, UFW, systemd
"""

import os, sys, subprocess, logging, json, socket
from pathlib import Path
from datetime import datetime

VERSION    = "1.0.0"
AUDIT_FILE = Path("/var/log/bootstrap_audit.log")
STATE_FILE = Path("/var/lib/bootstrap_state.json")
BACKUP_DIR = Path("/var/backups/bootstrap")

RESET="\033[0m"; BOLD="\033[1m"; DIM="\033[2m"
RED="\033[91m";  GREEN="\033[92m"; YELLOW="\033[93m"; CYAN="\033[96m"

def c(code, text): return f"{code}{text}{RESET}" if sys.stdout.isatty() else text
def ok(t):   return c(GREEN,  t)
def warn(t): return c(YELLOW, t)
def err(t):  return c(RED,    t)
def hi(t):   return c(CYAN,   t)
def bold(t): return c(BOLD,   t)
def dim(t):  return c(DIM,    t)

def setup_logging(verbose=False):
    handlers = [logging.StreamHandler(sys.stdout)]
    try:
        AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(AUDIT_FILE))
    except PermissionError:
        pass
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(message)s",
                        handlers=handlers)

log = logging.getLogger("bootstrap")

def audit(action, detail, status="ok"):
    entry = {"ts": datetime.now().isoformat(), "host": socket.gethostname(),
             "action": action, "detail": detail, "status": status}
    try:
        AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(AUDIT_FILE, "a") as f:
            f.write(json.dumps(entry) + "\n")
    except Exception:
        pass

import shutil, platform, re, time

class RunError(Exception):
    pass

def run(cmd, check=True, capture=True, shell=False, env=None, timeout=300, dry_run=False):
    cmd_str = cmd if isinstance(cmd, str) else " ".join(cmd)
    log.debug(f"  $ {cmd_str}")
    if dry_run:
        log.info(f"  [DRY-RUN] {cmd_str}")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
    merged = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
    if env: merged.update(env)
    result = subprocess.run(cmd, capture_output=capture, text=True,
                            shell=shell, env=merged, timeout=timeout)
    if check and result.returncode != 0:
        raise RunError(f"Command failed: {cmd_str}\n{result.stderr.strip()}")
    return result

def run_ok(cmd, **kw):
    try: run(cmd, check=True, **kw); return True
    except Exception: return False

def require_root():
    if os.geteuid() != 0:
        log.error("Must be run as root or with sudo."); sys.exit(1)

def load_state():
    if STATE_FILE.exists():
        try: return json.loads(STATE_FILE.read_text())
        except Exception: pass
    return {"completed": [], "backups": {}}

def save_state(state):
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(state, indent=2))
    except Exception as e:
        log.warning(f"Could not save state: {e}")

def mark_complete(module):
    state = load_state()
    if module not in state["completed"]: state["completed"].append(module)
    save_state(state)

def is_complete(module):
    return module in load_state()["completed"]

def backup_file(path):
    src = Path(path)
    if not src.exists(): return ""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dst   = BACKUP_DIR / f"{src.name}.{stamp}.bak"
    shutil.copy2(src, dst)
    state = load_state(); state["backups"][str(src)] = str(dst); save_state(state)
    return str(dst)

SECTION_WIDTH = 62
def section(title):     log.info(c(BOLD+CYAN, f"\n  ┌─ {title} {'─'*(SECTION_WIDTH-len(title)-4)}"))
def section_ok(title):  log.info(c(GREEN, f"  └─ {title} complete {'─'*(SECTION_WIDTH-len(title)-12)}✔"))

def apt_install(*packages, dry_run=False):
    run(["apt-get", "install", "-y", "-qq", *packages], dry_run=dry_run)
    for pkg in packages: audit("apt_install", pkg)

def service_enable(name, dry_run=False):
    run(["systemctl", "enable", name], dry_run=dry_run)
    run(["systemctl", "start",  name], dry_run=dry_run)
    log.info(f"    {ok('✔')} {name} enabled + started")

def service_restart(name, dry_run=False):
    run(["systemctl", "restart", name], dry_run=dry_run)

def package_installed(name):
    r = run(["dpkg", "-s", name], check=False)
    return r.returncode == 0 and "installed" in r.stdout

import pwd
def user_exists(username):
    try: pwd.getpwnam(username); return True
    except KeyError: return False

# ── MODULE: System Update ─────────────────────────────────────

def module_update(cfg, dry_run=False):
    section("System Update")
    run(["apt-get", "update",  "-qq"], dry_run=dry_run)
    run(["apt-get", "upgrade", "-y", "-qq"], dry_run=dry_run)
    run(["apt-get", "autoremove", "-y", "-qq"], dry_run=dry_run)
    log.info(f"    {ok('✔')} System packages updated")
    audit("system_update", "apt upgrade -y")
    section_ok("System Update"); mark_complete("update")

# ── MODULE: Essential Packages ────────────────────────────────

ESSENTIAL_PACKAGES = [
    "curl", "wget", "vim", "nano", "htop", "tree", "unzip", "zip",
    "ca-certificates", "gnupg", "lsb-release", "software-properties-common",
    "build-essential", "net-tools", "dnsutils", "tcpdump", "nmap",
    "rsync", "cron", "logrotate", "ufw", "fail2ban",
]

def module_packages(cfg, dry_run=False):
    section("Essential Packages")
    log.info(f"    Installing {len(ESSENTIAL_PACKAGES)} packages…")
    apt_install(*ESSENTIAL_PACKAGES, dry_run=dry_run)
    log.info(f"    {ok('✔')} All essential packages installed")
    section_ok("Essential Packages"); mark_complete("packages")
