from __future__ import annotations

import argparse
import email.utils
import ipaddress
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
from collections import Counter
from datetime import datetime
from pathlib import Path

from common import (
    BACKUP_ROOT,
    MONITOR_LOG_FILE,
    MONITOR_STATE_FILE,
    PROJECT_ROOT,
    BackupError,
    TelegramClient,
    load_json_state,
    push_monitor_heartbeat,
    read_heartbeat,
    save_json_state,
    setup_logging,
    truncate_text,
)

NGINX_LOG_DIR = PROJECT_ROOT / "infra" / "nginx" / "logs"
API_LOG_DIR = PROJECT_ROOT / "logs" / "api"
CERT_FILE = PROJECT_ROOT / "infra" / "ssl" / "live" / "eltorto.ru" / "fullchain.pem"
FAIL2BAN_LOG = Path("/var/log/fail2ban.log")
SPOOL_DIR = BACKUP_ROOT / "spool"

ACCESS_RE = re.compile(
    r'^(?P<ip>\S+) \S+ \S+ \[(?P<time>[^\]]+)\] "(?P<request>[^"]*)" '
    r'(?P<status>\d{3}) \S+ "(?P<referer>[^"]*)" "(?P<agent>[^"]*)"'
)
REQUEST_RE = re.compile(r"^(?P<method>[A-Z]+) (?P<target>\S+) HTTP/[\d.]+$")
API_IP_RE = re.compile(r"(?:from IP|IP) (?P<ip>[0-9a-fA-F:.]+)")
FAIL2BAN_RE = re.compile(r"\[(?P<jail>[^\]]+)\] (?:Ban|Unban) (?P<ip>[0-9a-fA-F:.]+)\s*$")

PROBE_RE = re.compile(
    r"(?i)(?:^|/)("
    r"wp-admin|wp-login\.php|wp-content|wp-includes|xmlrpc\.php|phpmyadmin|pma|"
    r"\.env|\.git|\.svn|\.aws|\.htaccess|\.htpasswd|\.DS_Store|"
    r"vendor/|server-status|actuator|config\.json|id_rsa"
    r")(?:$|[/?.])"
)

PROBE_SUMMARY_COOLDOWN = 1800
AUTH_WINDOW = 600
AUTH_THRESHOLD = 5
RATE_WINDOW = 600
RATE_THRESHOLD = 10
BURST_WINDOW = 600
BURST_THRESHOLD = 40
CSRF_WINDOW = 600
CSRF_THRESHOLD = 15
LOGIN_WINDOW = 600
LOGIN_THRESHOLD = 10
JWT_WINDOW = 600
JWT_THRESHOLD = 20
SERVER_ERROR_WINDOW = 300
SERVER_ERROR_THRESHOLD = 3
SERVER_ERROR_COOLDOWN = 900
ERROR_LOG_COOLDOWN = 1800
SPAM_WINDOW = 600
SPAM_THRESHOLD = 3
BACKUP_STALE_HOURS = 36
DISK_ALERT_PERCENT = 85
CERT_WARN_DAYS = 14
ALERT_COOLDOWN = 6 * 3600
MAX_ALERTS_PER_RUN = 8
MAX_TRACKED_IPS = 3000

STATE_DEFAULTS = {
    "files": {},
    "hits": {},
    "sent": {},
    "daily": {},
}


class RunContext:
    def __init__(self) -> None:
        self.requests = 0
        self.internal_requests = 0
        self.unique_ips: set[str] = set()
        self.ip_counts: Counter[str] = Counter()
        self.statuses: Counter[str] = Counter()
        self.paths_4xx: Counter[str] = Counter()
        self.paths_5xx: Counter[str] = Counter()
        self.probe_paths: Counter[str] = Counter()
        self.probe_ips: Counter[str] = Counter()
        self.sshd_bans = 0


class Alerts:
    def __init__(self, state: dict, now: float) -> None:
        self._state = state
        self._now = now
        self.items: list[dict] = []

    def add(self, key: str, title: str, ip: str, details: str, cooldown: int, sample: str = "") -> None:
        sent = self._state.setdefault("sent", {})
        last = sent.get(key)
        if last is not None and self._now - last < cooldown:
            return
        sent[key] = self._now
        self.items.append(
            {
                "title": title,
                "ip": ip,
                "details": details,
                "sample": sample,
                "time": datetime.fromtimestamp(self._now).strftime("%Y-%m-%d %H:%M"),
            }
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Scan nginx and API logs and send security alerts.")
    parser.add_argument("--digest", action="store_true", help="send the daily summary instead of scanning")
    parser.add_argument("--dry-run", action="store_true", help="print alerts instead of sending them")
    parser.add_argument("--nginx-log-dir", default=str(NGINX_LOG_DIR))
    parser.add_argument("--api-log-dir", default=str(API_LOG_DIR))
    parser.add_argument("--state-file", default=str(MONITOR_STATE_FILE))
    return parser.parse_args()


def reset_daily_if_needed(state: dict, now: float) -> None:
    today = datetime.fromtimestamp(now).strftime("%Y-%m-%d")
    daily = state.setdefault("daily", {})
    if daily.get("date") != today:
        state["daily"] = {
            "date": today,
            "requests": 0,
            "internal_requests": 0,
            "sshd_bans": 0,
            "ips": [],
            "ip_counts": {},
            "status": {},
            "paths_4xx": {},
            "paths_5xx": {},
            "alerts": 0,
            "alerts_sent": 0,
            "alerts_suppressed": 0,
        }


def read_new_lines(path: Path, state: dict) -> list[str]:
    if not path.is_file():
        return []
    stat = path.stat()
    entry = state.setdefault("files", {}).get(str(path))
    lines: list[str] = []
    rotated_tail: list[str] = []

    if entry is None or entry.get("offset", 0) > stat.st_size:
        offset = 0
    elif entry.get("inode") != stat.st_ino:
        previous_offset = entry.get("offset", 0)
        rotated = path.with_name(path.name + ".1")
        if rotated.is_file() and previous_offset < rotated.stat().st_size:
            with rotated.open("r", encoding="utf-8", errors="replace") as handle:
                handle.seek(previous_offset)
                rotated_tail = handle.readlines()
        offset = 0
    else:
        offset = entry["offset"]

    with path.open("r", encoding="utf-8", errors="replace") as handle:
        handle.seek(offset)
        lines = handle.readlines()
        offset = handle.tell()
    state["files"][str(path)] = {"inode": stat.st_ino, "offset": offset}
    return rotated_tail + lines


def add_hit(state: dict, key: str, now: float, window: int) -> int:
    hits = [timestamp for timestamp in state["hits"].get(key, []) if now - timestamp <= window]
    hits.append(now)
    state["hits"][key] = hits
    return len(hits)


def parse_access_line(line: str) -> dict | None:
    match = ACCESS_RE.match(line.strip())
    if not match:
        return None
    request = match.group("request")
    request_match = REQUEST_RE.match(request)
    if request_match:
        method = request_match.group("method")
        target = request_match.group("target")
        path = urllib.parse.urlsplit(target).path
    else:
        method = ""
        target = request
        path = ""
    return {
        "ip": match.group("ip"),
        "request": request,
        "method": method,
        "target": target,
        "path": path,
        "status": match.group("status"),
    }


def is_private_ip(value: str) -> bool:
    try:
        return ipaddress.ip_address(value).is_private
    except ValueError:
        return False


def process_access(lines: list[str], ctx: RunContext, state: dict, alerts: Alerts, now: float) -> None:
    for line in lines:
        event = parse_access_line(line)
        if not event:
            continue
        ip = event["ip"]
        status = event["status"]
        path = event["path"]
        decoded = urllib.parse.unquote(path)

        if is_private_ip(ip):
            ctx.internal_requests += 1
        else:
            ctx.requests += 1
            ctx.unique_ips.add(ip)
            ctx.ip_counts[ip] += 1
            ctx.statuses[status] += 1
            if status.startswith("4"):
                ctx.paths_4xx[path] += 1
        if status.startswith("5"):
            ctx.paths_5xx[path] += 1

        if PROBE_RE.search(decoded) or ".." in decoded:
            path_key = truncate_text(path, 120)
            ctx.probe_paths[path_key] += 1
            ctx.probe_ips[ip] += 1

        if path.lower().startswith("/api/auth/") and status in ("401", "403"):
            count = add_hit(state, f"auth:{ip}", now, AUTH_WINDOW)
            if count >= AUTH_THRESHOLD:
                alerts.add(
                    f"auth:{ip}",
                    "Неудачные попытки авторизации",
                    ip,
                    f"Событий за 10 минут: {count}",
                    AUTH_WINDOW,
                    event["request"],
                )

        if status == "429":
            count = add_hit(state, f"ratelimit:{ip}", now, RATE_WINDOW)
            if count >= RATE_THRESHOLD:
                alerts.add(
                    f"ratelimit:{ip}",
                    "Превышение лимита запросов",
                    ip,
                    f"429 за 10 минут: {count}",
                    RATE_WINDOW,
                    event["request"],
                )

        if status[0] == "4":
            count = add_hit(state, f"burst:{ip}", now, BURST_WINDOW)
            if count >= BURST_THRESHOLD:
                alerts.add(
                    f"burst:{ip}",
                    "Всплеск ошибок 4xx",
                    ip,
                    f"Ответов 4xx за 10 минут: {count}",
                    BURST_WINDOW,
                    event["request"],
                )

        if status[0] == "5":
            count = add_hit(state, "server-error:all", now, SERVER_ERROR_WINDOW)
            if count >= SERVER_ERROR_THRESHOLD:
                top = ", ".join(f"{name} ({size})" for name, size in ctx.paths_5xx.most_common(3))
                alerts.add(
                    "server-error:all",
                    "Ошибки сервера 5xx",
                    "—",
                    f"Ответов 5xx за 5 минут: {count}\nПути: {top}",
                    SERVER_ERROR_COOLDOWN,
                )

    if ctx.probe_paths:
        total = sum(ctx.probe_paths.values())
        top_paths = ", ".join(f"{name} ({size})" for name, size in ctx.probe_paths.most_common(5))
        top_ips = ", ".join(f"{name} ({size})" for name, size in ctx.probe_ips.most_common(5))
        alerts.add(
            "probe-summary",
            "Сканирование служебных путей",
            "—",
            f"Запросов: {total}, IP: {len(ctx.probe_ips)}\nТоп IP: {top_ips}\nПути: {top_paths}",
            PROBE_SUMMARY_COOLDOWN,
        )


def process_api_lines(lines: list[str], state: dict, alerts: Alerts, now: float) -> None:
    for line in lines:
        if not any(tag in line for tag in ("[SECURITY]", "[AUTH]", "[SYSTEM]", "[EMAIL]")):
            continue
        match = API_IP_RE.search(line)
        ip = match.group("ip").rstrip(".") if match else "unknown"
        message = truncate_text(line.split("] ", 2)[-1], 160)

        if "Spam review rejected" in line or "Spam order rejected" in line:
            count = add_hit(state, f"spam:{ip}", now, SPAM_WINDOW)
            if count >= SPAM_THRESHOLD:
                alerts.add(
                    f"spam:{ip}",
                    "Повторные попытки спама",
                    ip,
                    f"Отклонено за 10 минут: {count}",
                    SPAM_WINDOW,
                    message,
                )
            continue

        if "[EMAIL] Failed" in line:
            key = "email-failure:order" if "order" in line.lower() else "email-failure:review"
            alerts.add(
                key,
                "Не удалось отправить письмо",
                "—",
                message,
                1800,
            )
            continue

        if "Possible token theft" in line:
            alerts.add(
                f"token-theft:{ip}",
                "Похоже на кражу refresh-токена",
                ip,
                "Все сессии пользователя отозваны",
                1800,
                message,
            )
            continue

        if "[SYSTEM]" in line:
            is_error = any(
                marker in line
                for marker in ("[ERR]", "[FTL]", "Unhandled exception", "error occurred", "terminated unexpectedly")
            )
            if not is_error:
                continue
            alerts.add(
                "system-error",
                "Необработанная ошибка API",
                "—",
                message,
                900,
            )
            continue

        if "Failed login attempt" in line or "Locked account login attempt" in line:
            count = add_hit(state, f"login:{ip}", now, LOGIN_WINDOW)
            if count >= LOGIN_THRESHOLD:
                alerts.add(
                    f"login:{ip}",
                    "Подбор пароля",
                    ip,
                    f"Неудачных входов за 10 минут: {count}",
                    LOGIN_WINDOW,
                    message,
                )
            continue

        if "CSRF validation failed" in line:
            count = add_hit(state, f"csrf:{ip}", now, CSRF_WINDOW)
            if count >= CSRF_THRESHOLD:
                alerts.add(
                    f"csrf:{ip}",
                    "Ошибки CSRF",
                    ip,
                    f"Отклонено запросов за 10 минут: {count}",
                    CSRF_WINDOW,
                    message,
                )
            continue

        if "Rate limit exceeded" in line:
            count = add_hit(state, f"ratelimit-api:{ip}", now, RATE_WINDOW)
            if count >= JWT_THRESHOLD:
                alerts.add(
                    f"ratelimit-api:{ip}",
                    "API-лимит запросов",
                    ip,
                    f"Отклонено за 10 минут: {count}",
                    RATE_WINDOW,
                    message,
                )
            continue

        if "JWT forbidden" in line or "JWT challenge" in line or "JWT authentication failed" in line:
            count = add_hit(state, f"jwt:{ip}", now, JWT_WINDOW)
            if count >= JWT_THRESHOLD:
                alerts.add(
                    f"jwt:{ip}",
                    "Отказы авторизации JWT",
                    ip,
                    f"Событий за 10 минут: {count}",
                    JWT_WINDOW,
                    message,
                )


def process_error_lines(lines: list[str], alerts: Alerts, now: float) -> None:
    for line in lines:
        if "[error]" not in line and "[crit]" not in line and "[emerg]" not in line:
            continue
        ip_match = re.search(r"client: (?P<ip>[0-9a-fA-F:.]+)", line)
        ip = ip_match.group("ip").rstrip(".") if ip_match else "—"
        reason_match = re.search(r"\*?\d+: (?P<reason>.+)$", line)
        reason = truncate_text(reason_match.group("reason") if reason_match else line, 200)
        alerts.add(
            f"nginx-error:{reason[:80]}",
            "Ошибка nginx",
            ip,
            reason,
            ERROR_LOG_COOLDOWN,
        )


def process_fail2ban(lines: list[str], alerts: Alerts, ctx: RunContext) -> None:
    for line in lines:
        if " Ban " not in line:
            continue
        match = FAIL2BAN_RE.search(line.rstrip())
        if not match:
            continue
        jail = match.group("jail")
        ip = match.group("ip")
        if jail == "sshd":
            ctx.sshd_bans += 1
            continue
        alerts.add(
            f"fail2ban:{jail}:{ip}:{int(time.time() // 60)}",
            f"fail2ban [{jail}]: IP забанен",
            ip,
            truncate_text(line, 160),
            0,
        )


def format_alert(alert: dict) -> str:
    lines = [
        f"[SECURITY] {alert['title']}",
        f"IP: {alert['ip']}",
        alert["details"],
    ]
    if alert.get("sample"):
        lines.append(f"Пример: {alert['sample']}")
    lines.append(alert["time"])
    return "\n".join(lines)


def dispatch(items: list[dict], state: dict, logger, dry_run: bool, thread_setting: str) -> None:
    if not items:
        return
    selected = items[:MAX_ALERTS_PER_RUN]
    suppressed = len(items) - len(selected)
    client = None
    if not dry_run:
        client = TelegramClient.from_env(logger, thread_setting)

    for alert in selected:
        text = format_alert(alert)
        logger.info("alert: %s", text.replace("\n", " | "))
        if client is None:
            print(text)
            print()
            continue
        try:
            client.send_message(text)
        except BackupError as error:
            logger.error("failed to deliver alert: %s", error)

    if suppressed > 0:
        summary = f"[SECURITY] Ещё {suppressed} событий подавлены в этом запуске"
        logger.info(summary)
        if client is None:
            print(summary)
        else:
            try:
                client.send_message(summary)
            except BackupError as error:
                logger.error("failed to deliver summary: %s", error)

    daily = state.setdefault("daily", {})
    daily["alerts"] = daily.get("alerts", 0) + len(items)
    messages = len(selected) + (1 if suppressed > 0 else 0)
    daily["alerts_sent"] = daily.get("alerts_sent", 0) + messages
    daily["alerts_suppressed"] = daily.get("alerts_suppressed", 0) + suppressed


def merge_daily(state: dict, ctx: RunContext) -> None:
    daily = state.setdefault("daily", {})
    daily["requests"] = daily.get("requests", 0) + ctx.requests
    daily["internal_requests"] = daily.get("internal_requests", 0) + ctx.internal_requests
    daily["sshd_bans"] = daily.get("sshd_bans", 0) + ctx.sshd_bans
    ips = daily.setdefault("ips", [])
    ips.extend(ctx.unique_ips)
    if len(ips) > 5000:
        del ips[: len(ips) - 5000]

    ip_counts = Counter(daily.get("ip_counts", {}))
    ip_counts.update(ctx.ip_counts)
    if len(ip_counts) > MAX_TRACKED_IPS:
        ip_counts = Counter(dict(ip_counts.most_common(MAX_TRACKED_IPS)))
    daily["ip_counts"] = dict(ip_counts)

    for field, counter in (
        ("status", ctx.statuses),
        ("paths_4xx", ctx.paths_4xx),
        ("paths_5xx", ctx.paths_5xx),
    ):
        stored = Counter(daily.get(field, {}))
        stored.update(counter)
        daily[field] = dict(stored.most_common(50))


def prune_state(state: dict, now: float) -> None:
    state["hits"] = {
        key: hits
        for key, hits in state.get("hits", {}).items()
        if hits and now - hits[-1] <= 86400
    }
    state["sent"] = {
        key: timestamp
        for key, timestamp in state.get("sent", {}).items()
        if now - timestamp <= 7 * 86400
    }
    existing = {path for path in state.get("files", {}) if Path(path).exists()}
    state["files"] = {path: value for path, value in state.get("files", {}).items() if path in existing}


def certificate_days_left() -> int | None:
    if not CERT_FILE.is_file():
        return None
    try:
        result = subprocess.run(
            ["openssl", "x509", "-enddate", "-noout", "-in", str(CERT_FILE)],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0 or "=" not in result.stdout:
        return None
    expires = email.utils.parsedate_to_datetime(result.stdout.strip().split("=", 1)[1])
    return max(0, (expires - datetime.now(expires.tzinfo)).days)


def backup_age_hours(name: str, fallback_pattern: str | None = None) -> float | None:
    heartbeat = read_heartbeat(name)
    timestamp = heartbeat.get("timestamp")
    if isinstance(timestamp, (int, float)):
        return (time.time() - timestamp) / 3600
    if fallback_pattern:
        dumps = list(SPOOL_DIR.glob(fallback_pattern))
        if dumps:
            newest = max(item.stat().st_mtime for item in dumps)
            return (time.time() - newest) / 3600
    return None


def check_operations(alerts: Alerts) -> None:
    db_age = backup_age_hours("backup_db", "eltorto_db_*.dump")
    if db_age is not None and db_age > BACKUP_STALE_HOURS:
        alerts.add(
            "backup-db-stale",
            "Бэкап БД устарел",
            "—",
            f"Последний успешный: {db_age:.1f} ч назад",
            ALERT_COOLDOWN,
        )

    storage_age = backup_age_hours("backup_storage")
    if storage_age is not None and storage_age > BACKUP_STALE_HOURS:
        alerts.add(
            "backup-storage-stale",
            "Бэкап фото устарел",
            "—",
            f"Последний успешный: {storage_age:.1f} ч назад",
            ALERT_COOLDOWN,
        )

    total_disk, used_disk, free_disk = shutil.disk_usage(PROJECT_ROOT)
    used_percent = used_disk / total_disk * 100 if total_disk else 0
    if used_percent >= DISK_ALERT_PERCENT:
        alerts.add(
            "disk-space",
            "Мало места на диске",
            "—",
            f"Занято {used_percent:.0f}%, свободно {free_disk / 1024 ** 3:.1f} GB",
            ALERT_COOLDOWN,
        )

    cert_days = certificate_days_left()
    if cert_days is not None and cert_days <= CERT_WARN_DAYS:
        alerts.add(
            "cert-expiry",
            "Сертификат скоро истечёт",
            "—",
            f"Осталось {cert_days} дн.",
            12 * 3600,
        )


def fail2ban_bans() -> int | None:
    try:
        result = subprocess.run(
            ["fail2ban-client", "status"], capture_output=True, text=True, timeout=15
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return sum(int(value) for value in re.findall(r"Currently banned:\s*(\d+)", result.stdout))


def build_digest(state: dict) -> str:
    daily = state.get("daily", {})
    statuses = daily.get("status", {})
    top_ips = Counter(daily.get("ip_counts", {})).most_common(5)
    top_4xx = Counter(daily.get("paths_4xx", {})).most_common(5)
    total_disk, used_disk, free_disk = shutil.disk_usage(PROJECT_ROOT)
    cert_days = certificate_days_left()
    db_hours = backup_age_hours("backup_db", "eltorto_db_*.dump")
    storage_hours = backup_age_hours("backup_storage")
    bans = fail2ban_bans()

    lines = [
        f"[Дайджест] Eltorto за {daily.get('date', '—')}",
        f"Запросов: {daily.get('requests', 0)} (внутренних: {daily.get('internal_requests', 0)}), уникальных IP: {len(set(daily.get('ips', [])))}",
        "Статусы: " + ", ".join(f"{code}: {count}" for code, count in sorted(statuses.items())),
        "Топ IP: " + (", ".join(f"{ip} ({count})" for ip, count in top_ips) or "—"),
        "Топ 4xx: " + (", ".join(f"{path} ({count})" for path, count in top_4xx) or "—"),
        f"События: {daily.get('alerts', 0)}, сообщений: {daily.get('alerts_sent', 0)}, подавлено: {daily.get('alerts_suppressed', 0)}",
        f"Диск: занято {used_disk / total_disk * 100:.0f}%, свободно {free_disk / 1024 ** 3:.1f} GB из {total_disk / 1024 ** 3:.1f} GB",
        f"Сертификат: {cert_days} дн." if cert_days is not None else "Сертификат: нет данных",
        f"Последний бэкап БД: {db_hours:.1f} ч назад" if db_hours is not None else "Бэкап БД: нет данных",
        f"Последний бэкап фото: {storage_hours:.1f} ч назад" if storage_hours is not None else "Бэкап фото: нет данных",
        f"fail2ban, забанено: {bans} (sshd за сутки: {daily.get('sshd_bans', 0)})" if bans is not None else "fail2ban: нет данных",
    ]
    return "\n".join(lines)


def main() -> int:
    args = parse_args()
    logger = setup_logging("monitor", MONITOR_LOG_FILE)
    state_path = Path(args.state_file)
    state = load_json_state(state_path)
    for key, default in STATE_DEFAULTS.items():
        state.setdefault(key, default.copy())

    now = time.time()
    reset_daily_if_needed(state, now)

    if args.digest:
        text = build_digest(state)
        logger.info("digest: %s", text.replace("\n", " | "))
        if args.dry_run:
            print(text)
        else:
            TelegramClient.from_env(logger, "MONITOR_TELEGRAM_THREAD_ID").send_message(text)
        prune_state(state, now)
        save_json_state(state_path, state)
        push_monitor_heartbeat(logger, "digest")
        return 0

    alerts = Alerts(state, now)
    ctx = RunContext()
    nginx_dir = Path(args.nginx_log_dir)
    api_dir = Path(args.api_log_dir)

    process_access(read_new_lines(nginx_dir / "access.log", state), ctx, state, alerts, now)
    process_error_lines(read_new_lines(nginx_dir / "error.log", state), alerts, now)
    for api_log in sorted(api_dir.glob("eltorto-*.log"), key=lambda item: item.stat().st_mtime)[-2:]:
        process_api_lines(read_new_lines(api_log, state), state, alerts, now)
    process_fail2ban(read_new_lines(FAIL2BAN_LOG, state), alerts, ctx)
    check_operations(alerts)

    merge_daily(state, ctx)
    dispatch(alerts.items, state, logger, args.dry_run, "MONITOR_TELEGRAM_THREAD_ID")
    prune_state(state, now)
    save_json_state(state_path, state)
    push_monitor_heartbeat(logger, f"requests={ctx.requests}")
    logger.info("scan finished: %s requests, %s alerts", ctx.requests, len(alerts.items))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BackupError as error:
        fallback_logger = setup_logging("monitor", MONITOR_LOG_FILE)
        fallback_logger.error("%s", error)
        sys.exit(1)
