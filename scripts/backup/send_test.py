from __future__ import annotations

import argparse
import sys

from backup_common import BackupError, TelegramClient, local_time_label, setup_logging

DEFAULT_TEXT = "Привет! Это тест канала бэкапов Eltorto. Если вы видите это сообщение, бот настроен верно."


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Send a test message to the backup Telegram topic.")
    parser.add_argument("--text", default=DEFAULT_TEXT, help="message text to send")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    logger = setup_logging("backup_send_test")
    try:
        client = TelegramClient.from_env(logger)
        me = client.get_me()
        logger.info("bot authorized: @%s (id %s)", me.get("username"), me.get("id"))
        chat = client.get_chat()
        title = chat.get("title") or chat.get("username") or chat.get("id")
        logger.info("target chat: %s (type %s)", title, chat.get("type"))
        text = f"{args.text}\n{local_time_label()}"
        client.send_message(text)
        logger.info("test message delivered")
        return 0
    except BackupError as error:
        logger.error("%s", error)
        return 1
    except Exception as error:
        logger.exception("unexpected failure: %s", error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
