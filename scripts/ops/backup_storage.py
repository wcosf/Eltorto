from __future__ import annotations

import shutil
import sys
import tarfile
import time
from datetime import datetime
from pathlib import Path

from common import (
    SPOOL_DIR,
    STORAGE_DIR,
    TELEGRAM_PART_SIZE,
    BackupError,
    TelegramClient,
    ensure_directory,
    human_size,
    local_time_label,
    send_alert,
    setup_logging,
    sha256_file,
    write_heartbeat,
)

CHUNK_SIZE = 4 * 1024 * 1024
MAX_PARTS = 50
SPACE_FACTOR = 2.2
SPACE_MARGIN = 200 * 1024 * 1024


def scan_storage(root: Path) -> tuple[int, int]:
    files = 0
    size = 0
    for item in root.rglob("*"):
        if item.is_file():
            files += 1
            size += item.stat().st_size
    return files, size


def ensure_free_space(storage_size: int) -> None:
    required = int(storage_size * SPACE_FACTOR) + SPACE_MARGIN
    free = shutil.disk_usage(SPOOL_DIR).free
    if free < required:
        raise BackupError(
            f"not enough free space in {SPOOL_DIR}: need {human_size(required)}, "
            f"available {human_size(free)}"
        )


def build_archive(destination: Path, logger) -> int:
    if not STORAGE_DIR.is_dir():
        raise BackupError(f"storage directory not found: {STORAGE_DIR}")
    files, storage_size = scan_storage(STORAGE_DIR)
    if files == 0:
        raise BackupError(f"storage directory is empty: {STORAGE_DIR}")
    ensure_free_space(storage_size)
    logger.info("archiving %s files (%s) from %s", files, human_size(storage_size), STORAGE_DIR)
    with tarfile.open(destination, "w:gz", compresslevel=6) as archive:
        archive.add(STORAGE_DIR, arcname="storage")
    if destination.stat().st_size == 0:
        raise BackupError("archive is empty")
    logger.info("archive created: %s (%s)", destination.name, human_size(destination.stat().st_size))
    return files


def split_archive(source: Path, logger) -> list[Path]:
    total_size = source.stat().st_size
    part_count = max(1, -(-total_size // TELEGRAM_PART_SIZE))
    if part_count > MAX_PARTS:
        logger.warning(
            "archive needs %s parts (%s), consider object storage instead of Telegram",
            part_count,
            human_size(total_size),
        )
    width = max(2, len(str(part_count)))
    parts: list[Path] = []
    with source.open("rb") as handle:
        for index in range(1, part_count + 1):
            part = source.with_name(
                f"{source.name}.part{index:0{width}d}of{part_count:0{width}d}"
            )
            with part.open("wb") as target:
                remaining = TELEGRAM_PART_SIZE
                while remaining > 0:
                    chunk = handle.read(min(remaining, CHUNK_SIZE))
                    if not chunk:
                        break
                    target.write(chunk)
                    remaining -= len(chunk)
            parts.append(part)
    return parts


def purge_stale_archives(max_age_days: int, logger) -> None:
    deadline = time.time() - max_age_days * 86400
    for stale in SPOOL_DIR.glob("eltorto_storage_*"):
        if stale.stat().st_mtime < deadline:
            stale.unlink(missing_ok=True)
            logger.info("removed stale file %s", stale.name)


def build_caption(index: int, total: int, part: Path, archive_size: int, files: int, digest: str) -> str:
    restore_prefix = part.name.rsplit(".part", 1)[0]
    lines = [
        "Бэкап фото Eltorto",
        f"Время: {local_time_label()}",
        f"Часть {index} из {total}",
        f"Файл: {part.name} ({human_size(part.stat().st_size)})",
        f"Архив: {human_size(archive_size)}, файлов: {files}",
        f"sha256 архива: {digest}",
        f"Восстановление: cat {restore_prefix}.part* | tar -xzf -",
    ]
    return "\n".join(lines)


def main() -> int:
    logger = setup_logging("backup_storage")
    archive: Path | None = None
    parts: list[Path] = []
    try:
        ensure_directory(SPOOL_DIR)
        purge_stale_archives(3, logger)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        archive = SPOOL_DIR / f"eltorto_storage_{stamp}.tar.gz"

        files = build_archive(archive, logger)
        archive_size = archive.stat().st_size
        digest = sha256_file(archive)
        parts = split_archive(archive, logger)
        logger.info("archive split into %s parts", len(parts))

        client = TelegramClient.from_env(logger)
        for index, part in enumerate(parts, start=1):
            caption = build_caption(index, len(parts), part, archive_size, files, digest)
            client.send_document(part, caption)
            logger.info("part %s/%s delivered: %s", index, len(parts), part.name)

        for part in parts:
            part.unlink(missing_ok=True)
        archive.unlink(missing_ok=True)
        write_heartbeat(
            "backup_storage",
            {
                "timestamp": time.time(),
                "files": files,
                "archive_size": archive_size,
                "parts": len(parts),
            },
        )
        logger.info("storage backup completed")
        return 0
    except BackupError as error:
        logger.error("%s", error)
        send_alert(f"[ALERT] Бэкап фото не удался\n{error}", logger)
        return 1
    except Exception as error:
        logger.exception("unexpected failure: %s", error)
        send_alert(f"[ALERT] Бэкап фото не удался\n{str(error)[:300]}", logger)
        return 1


if __name__ == "__main__":
    sys.exit(main())
