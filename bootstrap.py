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
