from __future__ import annotations

import os
import sys

from common import (
    BACKUP_ROOT,
    LOG_DIR,
    PROJECT_ROOT,
    SPOOL_DIR,
    STATE_DIR,
    ensure_directory,
)

CRON_FILE = "/etc/cron.d/eltorto-ops"
LOGROTATE_FILE = "/etc/logrotate.d/eltorto-ops"


def build_cron() -> str:
    script_dir = PROJECT_ROOT / "scripts" / "ops"
    python = sys.executable or "/usr/bin/python3"
    cron_log = LOG_DIR / "cron.log"
    lines = [
        "SHELL=/bin/bash",
        "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        'MAILTO=""',
        "",
        f"30 3 * * * root cd {PROJECT_ROOT} && {python} {script_dir / 'backup_db.py'} >> {cron_log} 2>&1",
        f"40 3 * * * root cd {PROJECT_ROOT} && {python} {script_dir / 'backup_storage.py'} >> {cron_log} 2>&1",
        f"*/5 * * * * root cd {PROJECT_ROOT} && {python} {script_dir / 'monitor.py'} >> {cron_log} 2>&1",
        f"55 23 * * * root cd {PROJECT_ROOT} && {python} {script_dir / 'monitor.py'} --digest >> {cron_log} 2>&1",
        "",
    ]
    return "\n".join(lines)


def build_logrotate() -> str:
    return "\n".join(
        [
            f"{LOG_DIR}/*.log {{",
            "    weekly",
            "    rotate 8",
            "    compress",
            "    missingok",
            "    notifempty",
            "    copytruncate",
            "}",
            "",
            f"{PROJECT_ROOT}/infra/nginx/logs/access.log",
            f"{PROJECT_ROOT}/infra/nginx/logs/error.log {{",
            "    daily",
            "    rotate 14",
            "    compress",
            "    delaycompress",
            "    missingok",
            "    notifempty",
            "    create 0640 root root",
            "    sharedscripts",
            "    postrotate",
            "        docker exec eltorto_nginx nginx -s reopen >/dev/null 2>&1 || true",
            "    endscript",
            "}",
            "",
        ]
    )


def write_file(path: str, content: str, mode: int) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
    os.chmod(path, mode)


def main() -> int:
    if not hasattr(os, "geteuid") or os.geteuid() != 0:
        print("run this script with sudo", file=sys.stderr)
        return 1

    ensure_directory(BACKUP_ROOT, 0o700)
    ensure_directory(SPOOL_DIR, 0o700)
    ensure_directory(STATE_DIR, 0o700)
    ensure_directory(LOG_DIR, 0o750)

    write_file(CRON_FILE, build_cron(), 0o644)
    write_file(LOGROTATE_FILE, build_logrotate(), 0o644)

    print(f"written {CRON_FILE}")
    print(build_cron())
    print(f"written {LOGROTATE_FILE}")
    print(build_logrotate())
    return 0


if __name__ == "__main__":
    sys.exit(main())
