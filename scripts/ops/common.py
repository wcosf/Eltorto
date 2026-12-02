from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / "infra" / ".env"
STORAGE_DIR = PROJECT_ROOT / "storage"
BACKUP_ROOT = Path("/var/backups/eltorto")
SPOOL_DIR = BACKUP_ROOT / "spool"
STATE_DIR = Path("/var/lib/eltorto")
MONITOR_STATE_FILE = STATE_DIR / "monitor.json"
LOG_DIR = Path("/var/log/eltorto")
LOG_FILE = LOG_DIR / "backup.log"
MONITOR_LOG_FILE = LOG_DIR / "monitor.log"

TELEGRAM_API_ROOT = "https://api.telegram.org/bot{token}/{method}"
TELEGRAM_PART_SIZE = 45 * 1024 * 1024
TELEGRAM_DOCUMENT_LIMIT = 50 * 1024 * 1024
REQUEST_TIMEOUT = 300
MAX_ATTEMPTS = 3
RETRY_DELAYS = (15, 60)


class BackupError(RuntimeError):
    pass


class TelegramError(BackupError):
    pass


class TelegramPermanentError(TelegramError):
    pass


class TelegramRetryAfter(TelegramError):
    def __init__(self, seconds: int) -> None:
        super().__init__(f"flood control, retry after {seconds} s")
        self.seconds = seconds


def load_env(path: Path = ENV_FILE) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def get_setting(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    if value:
        return value
    value = load_env().get(name, "").strip()
    return value or None


def setup_logging(name: str, log_file: Path = LOG_FILE) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S")
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)
    try:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except OSError:
        pass
    return logger


def ensure_directory(path: Path, mode: int = 0o700) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    try:
        path.chmod(mode)
    except OSError:
        pass
    return path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def human_size(size: int) -> str:
    units = ("B", "KB", "MB", "GB")
    value = float(size)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{size} B"


def local_time_label() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")


def trim_files(directory: Path, pattern: str, keep: int, logger: logging.Logger) -> None:
    files = sorted(directory.glob(pattern), key=lambda item: item.stat().st_mtime, reverse=True)
    for stale in files[keep:]:
        stale.unlink(missing_ok=True)
        logger.info("removed old file %s", stale.name)


@dataclass(frozen=True)
class TelegramConfig:
    token: str
    chat_id: str
    thread_id: str | None = None


class TelegramClient:
    def __init__(self, config: TelegramConfig, logger: logging.Logger) -> None:
        self._config = config
        self._logger = logger

    @classmethod
    def from_env(
        cls, logger: logging.Logger, thread_setting: str = "BACKUP_TELEGRAM_THREAD_ID"
    ) -> "TelegramClient":
        token = get_setting("BACKUP_TELEGRAM_BOT_TOKEN")
        chat_id = get_setting("BACKUP_TELEGRAM_CHAT_ID")
        thread_id = get_setting(thread_setting) or get_setting("BACKUP_TELEGRAM_THREAD_ID")
        missing = [
            name
            for name, value in (
                ("BACKUP_TELEGRAM_BOT_TOKEN", token),
                ("BACKUP_TELEGRAM_CHAT_ID", chat_id),
            )
            if not value
        ]
        if missing:
            raise BackupError(f"missing settings in {ENV_FILE}: {', '.join(missing)}")
        return cls(TelegramConfig(token=token, chat_id=chat_id, thread_id=thread_id), logger)

    def get_me(self) -> dict:
        return self._request("getMe", {})

    def get_chat(self) -> dict:
        return self._request("getChat", {"chat_id": self._config.chat_id})

    def send_message(self, text: str) -> dict:
        fields = {
            "chat_id": self._config.chat_id,
            "message_thread_id": self._config.thread_id,
            "text": text,
            "disable_web_page_preview": "true",
        }
        return self._request("sendMessage", fields)

    def send_document(self, path: Path, caption: str) -> dict:
        size = path.stat().st_size
        if size > TELEGRAM_DOCUMENT_LIMIT:
            raise BackupError(
                f"{path.name} is {human_size(size)}, Telegram accepts at most 50 MB per file"
            )
        fields = {
            "chat_id": self._config.chat_id,
            "message_thread_id": self._config.thread_id,
            "caption": caption,
            "disable_web_page_preview": "true",
        }
        result = self._request(
            "sendDocument",
            fields,
            {"document": (path.name, path.read_bytes())},
        )
        stored_size = (result.get("document") or {}).get("file_size")
        if stored_size is not None and stored_size != size:
            raise BackupError(
                f"size mismatch for {path.name}: local {size} bytes, Telegram stored {stored_size}"
            )
        return result

    def _request(self, method: str, fields: dict, files: dict | None = None) -> dict:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                return self._post(method, fields, files)
            except TelegramRetryAfter as error:
                if attempt == MAX_ATTEMPTS:
                    raise
                self._logger.warning("%s: %s", method, error)
                time.sleep(error.seconds)
            except TelegramPermanentError:
                raise
            except (TelegramError, OSError, ValueError) as error:
                if attempt == MAX_ATTEMPTS:
                    raise
                delay = RETRY_DELAYS[min(attempt - 1, len(RETRY_DELAYS) - 1)]
                self._logger.warning(
                    "%s failed (%s), retry %s/%s in %s s",
                    method,
                    error,
                    attempt,
                    MAX_ATTEMPTS,
                    delay,
                )
                time.sleep(delay)
        raise BackupError(f"{method}: retries exhausted")

    @staticmethod
    def _build_request(
        url: str, method: str, fields: dict, files: dict | None
    ) -> urllib.request.Request:
        if not files:
            encoded_fields = {
                name: str(value) for name, value in fields.items() if value is not None
            }
            if not encoded_fields:
                return urllib.request.Request(url, method="GET")
            body = urllib.parse.urlencode(encoded_fields).encode("utf-8")
            request = urllib.request.Request(url, data=body, method="POST")
            request.add_header("Content-Type", "application/x-www-form-urlencoded")
            return request

        boundary = "----EltortoFormBoundary" + format(random.getrandbits(64), "016x")
        body = bytearray()
        for name, value in fields.items():
            if value is None:
                continue
            body.extend(f"--{boundary}\r\n".encode())
            body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
            body.extend(str(value).encode("utf-8"))
            body.extend(b"\r\n")
        for name, (filename, payload) in files.items():
            body.extend(f"--{boundary}\r\n".encode())
            body.extend(
                f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'.encode()
            )
            body.extend(b"Content-Type: application/octet-stream\r\n\r\n")
            body.extend(payload)
            body.extend(b"\r\n")
        body.extend(f"--{boundary}--\r\n".encode())

        request = urllib.request.Request(url, data=bytes(body), method="POST")
        request.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
        return request

    def _post(self, method: str, fields: dict, files: dict | None = None) -> dict:
        url = TELEGRAM_API_ROOT.format(token=self._config.token, method=method)
        request = self._build_request(url, method, fields, files)
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raw = error.read().decode("utf-8", "replace")
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                raise TelegramError(
                    f"{method}: HTTP {error.code} {error.reason}: {raw[:500] or 'empty response'}"
                ) from error
            description = payload.get("description") or raw[:500]
            if error.code == 429:
                retry_after = int((payload.get("parameters") or {}).get("retry_after", 30))
                raise TelegramRetryAfter(retry_after) from error
            if 400 <= error.code < 500:
                raise TelegramPermanentError(
                    f"{method}: HTTP {error.code}: {description}"
                ) from error
            raise TelegramError(f"{method}: HTTP {error.code}: {description}") from error

        if not payload.get("ok"):
            raise TelegramError(f"{method}: {payload.get('description', 'unknown error')}")
        return payload["result"]


def load_json_state(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_json_state(path: Path, state: dict) -> None:
    ensure_directory(path.parent)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def truncate_text(text: str, limit: int = 160) -> str:
    compact = " ".join(text.split())
    return compact if len(compact) <= limit else compact[: limit - 1] + "…"


def heartbeat_path(name: str) -> Path:
    return STATE_DIR / f"{name}.json"


def write_heartbeat(name: str, payload: dict) -> None:
    save_json_state(heartbeat_path(name), payload)


def read_heartbeat(name: str) -> dict:
    return load_json_state(heartbeat_path(name))


def send_alert(text: str, logger: logging.Logger) -> None:
    try:
        TelegramClient.from_env(logger, "MONITOR_TELEGRAM_THREAD_ID").send_message(text)
    except Exception as error:
        logger.error("failed to send alert: %s", error)


def push_monitor_heartbeat(logger: logging.Logger, message: str = "ok") -> None:
    url = get_setting("MONITOR_KUMA_PUSH_URL")
    if not url:
        return
    parsed = urllib.parse.urlsplit(url)
    query = dict(urllib.parse.parse_qsl(parsed.query))
    query.update({"status": "up", "msg": message, "ping": ""})
    target = urllib.parse.urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, urllib.parse.urlencode(query), parsed.fragment)
    )
    try:
        with urllib.request.urlopen(target, timeout=15) as response:
            response.read()
    except Exception as error:
        logger.warning("kuma push failed: %s", error)
