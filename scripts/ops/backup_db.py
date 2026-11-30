from __future__ import annotations

import subprocess
import sys
import time
from datetime import datetime

from common import (
    SPOOL_DIR,
    BackupError,
    TelegramClient,
    ensure_directory,
    human_size,
    local_time_label,
    send_alert,
    setup_logging,
    sha256_file,
    trim_files,
    write_heartbeat,
)

CONTAINER_NAME = "eltorto_postgres"
DATABASE_NAME = "eltorto_pg"
DATABASE_USER = "postgres"
SPOOL_KEEP = 3


def dump_database(destination):
    command = [
        "docker",
        "exec",
        CONTAINER_NAME,
        "pg_dump",
        "-U",
        DATABASE_USER,
        "-Fc",
        DATABASE_NAME,
    ]
    result = subprocess.run(command, capture_output=True)
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", "replace").strip()
        raise BackupError(f"pg_dump failed: {stderr or 'unknown error'}")
    if not result.stdout:
        raise BackupError("pg_dump returned empty output")
    destination.write_bytes(result.stdout)


def build_caption(path, digest):
    lines = [
        "Бэкап БД Eltorto",
        f"Время: {local_time_label()}",
        f"Файл: {path.name}",
        f"Размер: {human_size(path.stat().st_size)}",
        f"sha256: {digest}",
        f"Источник: pg_dump -Fc, база {DATABASE_NAME}",
    ]
    return "\n".join(lines)


def main() -> int:
    logger = setup_logging("backup_db")
    try:
        ensure_directory(SPOOL_DIR)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dump_path = SPOOL_DIR / f"eltorto_db_{stamp}.dump"

        logger.info("dumping database %s from container %s", DATABASE_NAME, CONTAINER_NAME)
        dump_database(dump_path)
        logger.info("dump created: %s (%s)", dump_path.name, human_size(dump_path.stat().st_size))

        digest = sha256_file(dump_path)
        client = TelegramClient.from_env(logger)
        client.send_document(dump_path, build_caption(dump_path, digest))
        logger.info("dump delivered to Telegram")

        trim_files(SPOOL_DIR, "eltorto_db_*.dump", SPOOL_KEEP, logger)
        write_heartbeat(
            "backup_db",
            {
                "timestamp": time.time(),
                "file": dump_path.name,
                "size": dump_path.stat().st_size,
            },
        )
        return 0
    except BackupError as error:
        logger.error("%s", error)
        send_alert(f"[ALERT] Бэкап БД не удался\n{error}", logger)
        return 1
    except Exception as error:
        logger.exception("unexpected failure: %s", error)
        send_alert(f"[ALERT] Бэкап БД не удался\n{str(error)[:300]}", logger)
        return 1


if __name__ == "__main__":
    sys.exit(main())
