#!/usr/bin/env python3
"""
bootstrap.py — Ubuntu Server Infrastructure Bootstrap Tool (scaffold)
Concepts: Infrastructure automation, server lifecycle operations
"""

import os
import sys
import subprocess

VERSION = "1.0.0"

def require_root():
    if os.geteuid() != 0:
        print("Must be run as root or with sudo.")
        sys.exit(1)

def run(cmd, check=True):
    result = subprocess.run(cmd, capture_output=True, text=True,
                            env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"})
    if check and result.returncode != 0:
        print(f"Failed: {' '.join(cmd)}\n{result.stderr.strip()}")
        sys.exit(result.returncode)
    return result

if __name__ == "__main__":
    require_root()
    print(f"bootstrap.py {VERSION} starting...")
