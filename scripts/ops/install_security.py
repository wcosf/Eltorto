from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from common import PROJECT_ROOT, get_setting

FILTER_SOURCE = Path(__file__).resolve().parent / "fail2ban" / "filter.d"
FAIL2BAN_FILTER_DIR = Path("/etc/fail2ban/filter.d")
FAIL2BAN_JAIL_DIR = Path("/etc/fail2ban/jail.d")
JAIL_FILE = FAIL2BAN_JAIL_DIR / "eltorto.local"
BAN_FILE = PROJECT_ROOT / "infra" / "nginx" / "ban.conf"
NGINX_ACCESS_LOG = PROJECT_ROOT / "infra" / "nginx" / "logs" / "access.log"
DEFAULT_IGNORE = "127.0.0.1/8 ::1 172.16.0.0/12"
BAN_HEADER = (
    "# Ручные постоянные баны nginx.\n"
    "# Автоматические баны выполняет fail2ban.\n"
    "# Формат: deny 1.2.3.4;\n"
)


def build_ignoreip() -> str:
    raw = get_setting("SECURITY_WHITELIST_IPS") or ""
    extra = raw.replace(",", " ").split()
    return " ".join([DEFAULT_IGNORE, *[item for item in extra if item]])


def build_jail() -> str:
    return f"""[DEFAULT]
ignoreip = {build_ignoreip()}
bantime = 1h
findtime = 10m
maxretry = 5
bantime.increment = true
bantime.factor = 2
bantime.maxtime = 1w
backend = auto

[eltorto-probe]
enabled = true
filter = eltorto-probe
logpath = {NGINX_ACCESS_LOG}
port = http,https
maxretry = 1
findtime = 24h
bantime = 24h

[eltorto-auth]
enabled = true
filter = eltorto-auth
logpath = {NGINX_ACCESS_LOG}
port = http,https
maxretry = 5
findtime = 10m
bantime = 1h

[eltorto-ratelimit]
enabled = true
filter = eltorto-ratelimit
logpath = {NGINX_ACCESS_LOG}
port = http,https
maxretry = 20
findtime = 10m
bantime = 1h

[eltorto-4xx]
enabled = true
filter = eltorto-4xx
logpath = {NGINX_ACCESS_LOG}
port = http,https
maxretry = 40
findtime = 10m
bantime = 1h
"""


def write_file(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8", newline="\n")
    os.chmod(path, 0o644)


def ensure_ban_file() -> bool:
    if BAN_FILE.is_dir():
        print(f"{BAN_FILE} is a directory, expected a file. Remove it and create an empty file.")
        return False
    if not BAN_FILE.exists():
        write_file(BAN_FILE, BAN_HEADER)
        print(f"created {BAN_FILE}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Install fail2ban filters and nginx log rotation.")
    parser.add_argument("--dry-run", action="store_true", help="print generated configs only")
    args = parser.parse_args()

    if not args.dry_run and os.name != "posix":
        print("this script is for Linux servers", file=sys.stderr)
        return 1

    if not args.dry_run and (not hasattr(os, "geteuid") or os.geteuid() != 0):
        print("run this script with sudo", file=sys.stderr)
        return 1

    if not NGINX_ACCESS_LOG.exists():
        print(f"warning: {NGINX_ACCESS_LOG} does not exist yet")

    jail = build_jail()
    if args.dry_run:
        print(jail)
        for source in sorted(FILTER_SOURCE.glob("*.conf")):
            print(f"# {source.name}")
            print(source.read_text(encoding="utf-8"))
        return 0

    if shutil.which("fail2ban-client") is None:
        print("fail2ban-client not found, install fail2ban first", file=sys.stderr)
        return 1

    FAIL2BAN_FILTER_DIR.mkdir(parents=True, exist_ok=True)
    FAIL2BAN_JAIL_DIR.mkdir(parents=True, exist_ok=True)

    for source in sorted(FILTER_SOURCE.glob("*.conf")):
        target = FAIL2BAN_FILTER_DIR / source.name
        content = source.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
        target.write_text(content, encoding="utf-8", newline="\n")
        os.chmod(target, 0o644)
        print(f"installed {target}")

    write_file(JAIL_FILE, jail)
    print(f"installed {JAIL_FILE}")

    if not ensure_ban_file():
        return 1

    check = subprocess.run(["fail2ban-client", "-t"], capture_output=True, text=True)
    if check.returncode != 0:
        print(check.stdout)
        print(check.stderr, file=sys.stderr)
        return 1

    reload_result = subprocess.run(["fail2ban-client", "reload"], capture_output=True, text=True)
    print(reload_result.stdout.strip())
    if reload_result.returncode != 0:
        print(reload_result.stderr, file=sys.stderr)
        return 1

    status = subprocess.run(["fail2ban-client", "status"], capture_output=True, text=True)
    print(status.stdout.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
