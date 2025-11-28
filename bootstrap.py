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

# ── MODULE: Swap ──────────────────────────────────────────────

def module_swap(cfg, dry_run=False):
    size_mb = cfg.get("swap_size_mb", 2048)
    section(f"Swap ({size_mb} MB)")
    r = run(["swapon", "--show"], check=False)
    if r.stdout.strip():
        log.info(f"    {warn('⚠')} Swap already configured — skipping")
        mark_complete("swap"); return
    swap_file = Path("/swapfile")
    run(["fallocate", "-l", f"{size_mb}M", str(swap_file)], dry_run=dry_run)
    if not dry_run: os.chmod(swap_file, 0o600)
    run(["mkswap", str(swap_file)], dry_run=dry_run)
    run(["swapon", str(swap_file)], dry_run=dry_run)
    fstab = Path("/etc/fstab")
    if not dry_run and "/swapfile" not in fstab.read_text():
        backup_file("/etc/fstab")
        with open(fstab, "a") as f: f.write("\n/swapfile none swap sw 0 0\n")
    run(["sysctl", "vm.swappiness=10"], dry_run=dry_run)
    if not dry_run:
        Path("/etc/sysctl.d/99-swappiness.conf").write_text("vm.swappiness=10\nvm.vfs_cache_pressure=50\n")
    log.info(f"    {ok('✔')} {size_mb} MB swap created at /swapfile")
    audit("swap_create", f"{size_mb}MB")
    section_ok("Swap"); mark_complete("swap")

# ── MODULE: Admin User ────────────────────────────────────────

def module_user(cfg, dry_run=False):
    username = cfg.get("admin_user", "deploy")
    password = cfg.get("admin_password", "")
    section(f"Admin User: {username}")
    if user_exists(username):
        log.info(f"    {warn('⚠')} User '{username}' already exists — skipping")
        mark_complete("user"); return
    run(["useradd", "-m", "-s", "/bin/bash", "-c", f"{username} admin account", username], dry_run=dry_run)
    if password and not dry_run:
        subprocess.run(["chpasswd"], input=f"{username}:{password}", capture_output=True, text=True)
    run(["usermod", "-aG", "sudo", username], dry_run=dry_run)
    ssh_dir = Path(f"/home/{username}/.ssh")
    if not dry_run:
        ssh_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        (ssh_dir / "authorized_keys").touch(mode=0o600)
        shutil.chown(str(ssh_dir), user=username, group=username)
        shutil.chown(str(ssh_dir / "authorized_keys"), user=username, group=username)
        sudoers_file = Path(f"/etc/sudoers.d/{username}")
        sudoers_file.write_text(f"{username} ALL=(ALL) NOPASSWD:ALL\n")
        os.chmod(sudoers_file, 0o440)
    log.info(f"    {ok('✔')} User '{username}' created with sudo access")
    audit("user_create", username)
    section_ok("Admin User"); mark_complete("user")

# ── MODULE: Docker ────────────────────────────────────────────

def module_docker(cfg, dry_run=False):
    section("Docker CE")
    if shutil.which("docker") and not dry_run:
        log.info(f"    {warn('⚠')} Docker already installed — skipping")
        mark_complete("docker"); return
    apt_install("ca-certificates", "curl", "gnupg", dry_run=dry_run)
    keyring_dir = Path("/etc/apt/keyrings")
    if not dry_run: keyring_dir.mkdir(mode=0o755, parents=True, exist_ok=True)
    log.info("    Fetching Docker GPG key…")
    run("curl -fsSL https://download.docker.com/linux/ubuntu/gpg"
        " | gpg --dearmor -o /etc/apt/keyrings/docker.gpg",
        shell=True, dry_run=dry_run)
    if not dry_run and Path("/etc/apt/keyrings/docker.gpg").exists():
        os.chmod("/etc/apt/keyrings/docker.gpg", 0o644)
    arch     = run(["dpkg", "--print-architecture"], check=False).stdout.strip() if not dry_run else "amd64"
    codename = run(["lsb_release", "-cs"], check=False).stdout.strip() if not dry_run else "jammy"
    docker_list = (f"deb [arch={arch} signed-by=/etc/apt/keyrings/docker.gpg] "
                   f"https://download.docker.com/linux/ubuntu {codename} stable")
    if not dry_run:
        Path("/etc/apt/sources.list.d/docker.list").write_text(docker_list + "\n")
    run(["apt-get", "update", "-qq"], dry_run=dry_run)
    apt_install("docker-ce", "docker-ce-cli", "containerd.io",
                "docker-buildx-plugin", "docker-compose-plugin", dry_run=dry_run)
    service_enable("docker", dry_run=dry_run)
    for u in (cfg.get("docker_users") or [cfg.get("admin_user","deploy")]):
        if user_exists(u):
            run(["usermod", "-aG", "docker", u], dry_run=dry_run)
            log.info(f"    {ok('✔')} Added '{u}' to docker group")
    daemon_cfg = {"log-driver":"json-file","log-opts":{"max-size":"10m","max-file":"3"},"live-restore":True}
    if not dry_run:
        Path("/etc/docker/daemon.json").parent.mkdir(exist_ok=True)
        Path("/etc/docker/daemon.json").write_text(json.dumps(daemon_cfg, indent=2))
    service_restart("docker", dry_run=dry_run)
    if not dry_run:
        r = run(["docker", "--version"], check=False)
        log.info(f"    {ok('✔')} {r.stdout.strip()}")
    audit("docker_install", "docker-ce with compose plugin")
    section_ok("Docker CE"); mark_complete("docker")

import textwrap

# ── MODULE: Git ───────────────────────────────────────────────

def module_git(cfg, dry_run=False):
    section("Git")
    apt_install("git", dry_run=dry_run)
    name  = cfg.get("git_user_name", "")
    email = cfg.get("git_user_email", "")
    if name:  run(["git","config","--global","user.name",  name],  dry_run=dry_run)
    if email: run(["git","config","--global","user.email", email], dry_run=dry_run)
    global_gitconfig = textwrap.dedent("""\
        [core]
            editor = vim
            autocrlf = input
        [pull]
            rebase = false
        [init]
            defaultBranch = main
        [color]
            ui = auto
        [alias]
            st = status
            co = checkout
            br = branch
            lg = log --oneline --graph --decorate
    """)
    gitconfig_path = Path("/root/.gitconfig")
    if not dry_run:
        if gitconfig_path.exists(): backup_file(str(gitconfig_path))
        gitconfig_path.write_text(global_gitconfig)
    r = run(["git", "--version"], check=False)
    log.info(f"    {ok('✔')} {r.stdout.strip() if not dry_run else 'git installed'}")
    audit("git_install", f"name={name} email={email}")
    section_ok("Git"); mark_complete("git")

# ── MODULE: SSH Hardening ─────────────────────────────────────

SSH_CONFIG = """\
# SSH Hardening — managed by bootstrap.py
Protocol 2
Port {ssh_port}
PermitRootLogin no
PasswordAuthentication no
ChallengeResponseAuthentication no
PubkeyAuthentication yes
AuthorizedKeysFile .ssh/authorized_keys
MaxAuthTries 3
MaxSessions 10
LoginGraceTime 30
ClientAliveInterval 300
ClientAliveCountMax 2
X11Forwarding no
AllowAgentForwarding no
AllowTcpForwarding no
PermitTunnel no
GatewayPorts no
PermitEmptyPasswords no
IgnoreRhosts yes
SyslogFacility AUTH
LogLevel VERBOSE
{allow_users_line}
"""

def module_ssh(cfg, dry_run=False):
    ssh_port   = cfg.get("ssh_port", 2222)
    allow_list = cfg.get("ssh_allow_users", [])
    section(f"SSH Hardening (port {ssh_port})")
    backup_file("/etc/ssh/sshd_config")
    allow_line = f"AllowUsers {' '.join(allow_list)}" if allow_list else "# AllowUsers (not restricted)"
    config_content = SSH_CONFIG.format(ssh_port=ssh_port, allow_users_line=allow_line)
    if not dry_run: Path("/etc/ssh/sshd_config").write_text(config_content)
    for key_type in ("rsa","ed25519","ecdsa"):
        key_file = f"/etc/ssh/ssh_host_{key_type}_key"
        if not Path(key_file).exists():
            run(["ssh-keygen","-t",key_type,"-f",key_file,"-N",""], dry_run=dry_run)
    r = run(["sshd","-t","-f","/etc/ssh/sshd_config"], check=False)
    if r.returncode != 0 and not dry_run:
        log.error(f"    sshd config validation failed: {r.stderr}")
        bak = load_state().get("backups",{}).get("/etc/ssh/sshd_config")
        if bak and Path(bak).exists(): shutil.copy2(bak, "/etc/ssh/sshd_config")
        return
    service_restart("ssh", dry_run=dry_run)
    log.info(f"    {ok('✔')} Root login disabled")
    log.info(f"    {ok('✔')} Password auth disabled")
    log.info(f"    {ok('✔')} SSH port set to {ssh_port}")
    log.info(f"    {warn('⚠')}  Ensure SSH key is in authorized_keys before closing session!")
    audit("ssh_harden", f"port={ssh_port} root_login=no password_auth=no")
    section_ok("SSH Hardening"); mark_complete("ssh")

# ── MODULE: UFW Firewall ──────────────────────────────────────

def module_ufw(cfg, dry_run=False):
    ssh_port    = cfg.get("ssh_port", 2222)
    extra_ports = cfg.get("ufw_allowed_ports", [80, 443])
    section("UFW Firewall")
    run(["ufw","--force","reset"],          dry_run=dry_run)
    run(["ufw","default","deny","incoming"],dry_run=dry_run)
    run(["ufw","default","allow","outgoing"],dry_run=dry_run)
    run(["ufw","allow",f"{ssh_port}/tcp","comment","SSH"], dry_run=dry_run)
    log.info(f"    {ok('✔')} Allow SSH on port {ssh_port}/tcp")
    for port in extra_ports:
        run(["ufw","allow",f"{port}/tcp","comment",f"port-{port}"], dry_run=dry_run)
        log.info(f"    {ok('✔')} Allow {port}/tcp")
    run(["ufw","limit",f"{ssh_port}/tcp"], dry_run=dry_run)
    log.info(f"    {ok('✔')} Rate limit on SSH port")
    run(["ufw","--force","enable"], dry_run=dry_run)
    if not dry_run:
        r = run(["ufw","status","verbose"], check=False)
        for line in r.stdout.splitlines(): log.info(f"    {dim(line)}")
    audit("ufw_configure", f"ssh={ssh_port} extra={extra_ports} default=deny-in/allow-out")
    section_ok("UFW Firewall"); mark_complete("ufw")

# ── MODULE: Monitoring ────────────────────────────────────────

def module_monitoring(cfg, dry_run=False):
    section("Monitoring Agents")
    if cfg.get("install_fail2ban", True):
        apt_install("fail2ban", dry_run=dry_run)
        jail_local = textwrap.dedent(f"""\
            [DEFAULT]
            bantime  = 3600
            findtime = 600
            maxretry = 5
            backend  = systemd

            [sshd]
            enabled  = true
            port     = {cfg.get('ssh_port', 2222)}
            logpath  = %(sshd_log)s
        """)
        if not dry_run:
            backup_file("/etc/fail2ban/jail.local")
            Path("/etc/fail2ban/jail.local").write_text(jail_local)
        service_enable("fail2ban", dry_run=dry_run)
        log.info(f"    {ok('✔')} fail2ban configured (5 retries / 1h ban)")
        audit("fail2ban_install", f"ssh_port={cfg.get('ssh_port',2222)}")
    if cfg.get("install_logwatch", True):
        apt_install("logwatch", dry_run=dry_run)
        logwatch_conf = "Output = mail\nFormat = html\nRange = yesterday\nDetail = Low\nService = All\n"
        if not dry_run:
            Path("/etc/logwatch/conf/logwatch.conf").write_text(logwatch_conf)
        log.info(f"    {ok('✔')} logwatch installed")
        audit("logwatch_install", "daily digest")
    if cfg.get("install_netdata", False):
        log.info("    Installing Netdata…")
        run("curl -fsSL https://my-netdata.io/kickstart.sh | bash -s -- --non-interactive --no-updates",
            shell=True, dry_run=dry_run, timeout=300)
        log.info(f"    {ok('✔')} Netdata installed (http://<server>:19999)")
        audit("netdata_install", "kickstart.sh")
    apt_install("sysstat", dry_run=dry_run)
    if not dry_run:
        cfg_path = Path("/etc/default/sysstat")
        if cfg_path.exists():
            cfg_path.write_text(cfg_path.read_text().replace('ENABLED="false"','ENABLED="true"'))
    service_enable("sysstat", dry_run=dry_run)
    log.info(f"    {ok('✔')} sysstat (sar/iostat) enabled")
    section_ok("Monitoring"); mark_complete("monitoring")

# ── MODULE: systemd / Kernel Hardening ───────────────────────

def module_systemd(cfg, dry_run=False):
    section("systemd / System Hardening")
    sysctl_rules = textwrap.dedent("""\
        # bootstrap.py sysctl hardening
        net.ipv4.conf.all.accept_redirects = 0
        net.ipv4.conf.default.accept_redirects = 0
        net.ipv4.conf.all.send_redirects = 0
        net.ipv4.conf.all.accept_source_route = 0
        net.ipv4.icmp_echo_ignore_broadcasts = 1
        net.ipv4.icmp_ignore_bogus_error_responses = 1
        net.ipv4.conf.all.rp_filter = 1
        net.ipv4.tcp_syncookies = 1
        net.ipv4.tcp_timestamps = 0
        kernel.randomize_va_space = 2
        fs.protected_hardlinks = 1
        fs.protected_symlinks = 1
        net.core.somaxconn = 65535
        net.ipv4.tcp_max_syn_backlog = 8096
    """)
    sysctl_path = Path("/etc/sysctl.d/99-bootstrap-hardening.conf")
    if not dry_run:
        sysctl_path.write_text(sysctl_rules)
        run(["sysctl","--system"], check=False)
    log.info(f"    {ok('✔')} sysctl hardening applied")
    audit("sysctl_harden", str(sysctl_path))
    for svc in ("avahi-daemon","cups","bluetooth"):
        r = run(["systemctl","is-active",svc], check=False)
        if r.returncode == 0:
            run(["systemctl","disable","--now",svc], dry_run=dry_run, check=False)
            log.info(f"    {ok('✔')} Disabled {svc}")
    apt_install("unattended-upgrades", dry_run=dry_run)
    run(["dpkg-reconfigure","-plow","unattended-upgrades"], dry_run=dry_run, check=False)
    service_enable("unattended-upgrades", dry_run=dry_run)
    log.info(f"    {ok('✔')} Unattended security upgrades enabled")
    journald_conf = "[Journal]\nStorage=persistent\nCompress=yes\nSystemMaxUse=500M\nMaxFileSec=1month\nForwardToSyslog=yes\n"
    journald_path = Path("/etc/systemd/journald.conf.d/bootstrap.conf")
    if not dry_run:
        journald_path.parent.mkdir(exist_ok=True)
        journald_path.write_text(journald_conf)
        run(["systemctl","restart","systemd-journald"], check=False)
    log.info(f"    {ok('✔')} journald configured (persistent, 500M max)")
    section_ok("systemd / System Hardening"); mark_complete("systemd")

# ── MODULE: Hostname & Timezone ───────────────────────────────

def module_hostname(cfg, dry_run=False):
    hostname = cfg.get("hostname", "")
    timezone = cfg.get("timezone", "UTC")
    section("Hostname & Timezone")
    if hostname:
        run(["hostnamectl","set-hostname",hostname], dry_run=dry_run)
        hosts_path = Path("/etc/hosts")
        if not dry_run:
            backup_file("/etc/hosts")
            content = hosts_path.read_text()
            content = re.sub(r"^127\.0\.1\.1\s+.*$", f"127.0.1.1 {hostname}",
                             content, flags=re.MULTILINE)
            if "127.0.1.1" not in content: content += f"\n127.0.1.1 {hostname}\n"
            hosts_path.write_text(content)
        log.info(f"    {ok('✔')} Hostname set to '{hostname}'")
        audit("hostname_set", hostname)
    run(["timedatectl","set-timezone",timezone], dry_run=dry_run)
    run(["timedatectl","set-ntp","true"],        dry_run=dry_run)
    log.info(f"    {ok('✔')} Timezone set to {timezone}")
    log.info(f"    {ok('✔')} NTP sync enabled")
    audit("timezone_set", timezone)
    section_ok("Hostname & Timezone"); mark_complete("hostname")

# ── Module registry ───────────────────────────────────────────

MODULES = {
    "update":     module_update,
    "packages":   module_packages,
    "swap":       module_swap,
    "user":       module_user,
    "docker":     module_docker,
    "git":        module_git,
    "ssh":        module_ssh,
    "ufw":        module_ufw,
    "monitoring": module_monitoring,
    "systemd":    module_systemd,
    "hostname":   module_hostname,
}

DEFAULT_CONFIG = {
    "hostname":"", "timezone":"UTC", "ssh_port":2222,
    "ssh_allow_users":[], "admin_user":"deploy", "admin_password":"",
    "swap_size_mb":2048, "ufw_allowed_ports":[80,443], "docker_users":[],
    "git_user_name":"", "git_user_email":"",
    "install_netdata":False, "install_logwatch":True, "install_fail2ban":True,
    "modules": list(MODULES.keys()),
}

def load_config(path=None):
    cfg = dict(DEFAULT_CONFIG)
    if path:
        try: cfg.update(json.loads(Path(path).read_text())); log.info(f"  Config: {path}")
        except Exception as e: log.error(f"Config load failed: {e}"); sys.exit(1)
    return cfg

def cmd_bootstrap(args, cfg):
    modules = [m.strip() for m in args.module.split(",")] if args.module else cfg.get("modules", list(MODULES.keys()))
    for m in modules:
        if m not in MODULES: log.error(f"Unknown module '{m}'"); sys.exit(1)
    dry_run = args.dry_run
    if dry_run: log.info(c(YELLOW+BOLD, "\n  ⚠  DRY-RUN MODE — no changes will be made\n"))
    log.info(c(BOLD+CYAN, f"\n  ╔══ Bootstrap starting {'═'*38}"))
    log.info(f"  ║  Host    : {socket.gethostname()}")
    log.info(f"  ║  Modules : {', '.join(modules)}")
    log.info(c(BOLD+CYAN, f"  ╚{'═'*59}"))
    t_start = time.time(); failed = []
    for module in modules:
        if is_complete(module) and not args.force:
            log.info(f"\n  {warn('⊙')} {module} — already complete (use --force to re-run)"); continue
        try:
            MODULES[module](cfg, dry_run=dry_run)
        except RunError as e:
            log.error(f"\n  {err('✗')} Module '{module}' FAILED: {e}")
            audit(f"module_{module}", str(e), status="error"); failed.append(module)
            if not args.continue_on_error: break
    elapsed = round(time.time()-t_start, 1)
    log.info(c(BOLD+CYAN, f"\n  ╔══ Bootstrap complete {'═'*37}"))
    log.info(f"  ║  Modules OK : {ok(str(len(modules)-len(failed)))}/{len(modules)}")
    if failed: log.info(f"  ║  Failed     : {err(', '.join(failed))}")
    log.info(f"  ║  Time taken : {elapsed}s")
    log.info(c(BOLD+CYAN, f"  ╚{'═'*59}\n"))
    if cfg.get("ssh_port") != 22:
        log.info(warn(f"  ⚠  SSH port changed to {cfg['ssh_port']} — update your SSH config!"))
    log.info(warn("  ⚠  Reboot recommended to apply all kernel/sysctl settings."))

def cmd_status(args, cfg):
    state = load_state(); complete = state.get("completed", [])
    print(c(BOLD+CYAN, f"\n  ╔══ Bootstrap Status {'═'*39}"))
    print(f"  ║  Hostname : {socket.gethostname()}")
    print(f"  ║  OS       : {platform.version()[:50]}")
    print(c(BOLD+CYAN, f"  ╠{'═'*59}"))
    for name in MODULES:
        done = name in complete
        icon = ok("✔ done    ") if done else warn("○ pending ")
        print(f"  ║  {icon}  {name}")
    print(c(BOLD+CYAN, f"  ╠{'═'*59}"))
    checks = {
        "docker":   shutil.which("docker") is not None,
        "git":      shutil.which("git") is not None,
        "ufw":      run_ok(["ufw","status"]),
        "fail2ban": run_ok(["systemctl","is-active","fail2ban"]),
        "swap":     Path("/swapfile").exists(),
    }
    for name, ok_flag in checks.items():
        icon = ok("✔") if ok_flag else err("✗")
        print(f"  ║  {icon}  {name}")
    print(c(BOLD+CYAN, f"  ╚{'═'*59}\n"))

def cmd_rollback(args, cfg):
    module = args.rollback_module; state = load_state(); baks = state.get("backups", {})
    module_files = {
        "ssh":      ["/etc/ssh/sshd_config"],
        "hostname": ["/etc/hosts","/etc/hostname"],
        "swap":     ["/etc/fstab"],
        "git":      ["/root/.gitconfig"],
    }
    files = module_files.get(module, [])
    if not files: log.warning(f"No rollback data for '{module}'."); return
    restored = 0
    for f in files:
        bak = baks.get(f)
        if bak and Path(bak).exists():
            shutil.copy2(bak, f); log.info(f"  {ok('✔')} Restored {f}"); restored += 1
        else:
            log.warning(f"  No backup found for {f}")
    if restored and module == "ssh": run_ok(["systemctl","restart","ssh"])
    if module in state["completed"]:
        state["completed"].remove(module); save_state(state)
    audit("rollback", module)

import argparse

def build_parser():
    parser = argparse.ArgumentParser(
        prog="bootstrap",
        description="🚀 Ubuntu Server Infrastructure Bootstrap Tool",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  sudo python3 bootstrap.py                     # full run\n"
            "  sudo python3 bootstrap.py --dry-run           # preview\n"
            "  sudo python3 bootstrap.py --module ssh,ufw    # specific modules\n"
            "  sudo python3 bootstrap.py status              # show state\n"
            "  sudo python3 bootstrap.py rollback ssh        # undo ssh config\n"
        ),
    )
    parser.add_argument("--config",  "-c", metavar="FILE")
    parser.add_argument("--module",  "-m", metavar="NAMES")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force",   action="store_true")
    parser.add_argument("--continue-on-error", action="store_true")
    parser.add_argument("--verbose", "-v", action="store_true")
    parser.add_argument("--version", action="version", version=f"bootstrap {VERSION}")
    sub = parser.add_subparsers(dest="subcommand")
    sub.add_parser("status", help="Show bootstrap state and live checks")
    p_rb = sub.add_parser("rollback", help="Restore backed-up config for a module")
    p_rb.add_argument("rollback_module", choices=list(MODULES.keys()), metavar="MODULE")
    return parser

def require_ubuntu():
    info = platform.freedesktop_os_release() if hasattr(platform,"freedesktop_os_release") else {}
    if info.get("ID","").lower() not in ("ubuntu","debian",""):
        log.warning("Targeting Ubuntu/Debian. Proceed with caution on other distros.")

def main():
    require_root(); require_ubuntu()
    parser = build_parser(); args = parser.parse_args()
    setup_logging(verbose=getattr(args,"verbose",False))
    cfg = load_config(getattr(args,"config",None))
    if args.subcommand == "status":        cmd_status(args, cfg)
    elif args.subcommand == "rollback":    cmd_rollback(args, cfg)
    else:                                  cmd_bootstrap(args, cfg)

if __name__ == "__main__":
    main()
