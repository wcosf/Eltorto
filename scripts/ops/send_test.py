from __future__ import annotations

import argparse
import sys

from common import BackupError, TelegramClient, local_time_label, setup_logging

DEFAULT_TEXT = "Привет! Это тест канала бэкапов Eltorto. Если вы видите это сообщение, бот настроен верно."


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Send a test message to a Telegram topic.")
    parser.add_argument("--text", default=DEFAULT_TEXT, help="message text to send")
    parser.add_argument("--alerts", action="store_true", help="send to the alerts topic instead of backups")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    thread_setting = "MONITOR_TELEGRAM_THREAD_ID" if args.alerts else "BACKUP_TELEGRAM_THREAD_ID"
    logger = setup_logging("backup_send_test")
    try:
        client = TelegramClient.from_env(logger, thread_setting)
        me = client.get_me()
        logger.info("bot authorized: @%s (id %s)", me.get("username"), me.get("id"))
        chat = client.get_chat()
        title = chat.get("title") or chat.get("username") or chat.get("id")
        logger.info("target chat: %s (type %s)", title, chat.get("type"))
        text = f"{args.text}\n{local_time_label()}"
        client.send_message(text)
        logger.info("test message delivered to %s", thread_setting)
        return 0
    except BackupError as error:
        logger.error("%s", error)
        return 1
    except Exception as error:
        logger.exception("unexpected failure: %s", error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
