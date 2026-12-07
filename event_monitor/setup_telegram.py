"""Local wizard: python -m event_monitor.setup_telegram [--test]."""
import argparse
from getpass import getpass
import json
import os
from pathlib import Path
import re
import tempfile
from .notifications import DEFAULT_CONFIG, telegram_call, TelegramError


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--test", action="store_true", help="Send one explicit test message after setup")
    parser.add_argument("--timeout", type=float, default=10., help="Network timeout in seconds (default: 10)")
    args = parser.parse_args(argv)
    if not 1 <= args.timeout <= 60:
        parser.error("timeout must be between 1 and 60 seconds")
    print("Create a bot using @BotFather → /newbot. Open the bot and send /start.")
    token = getpass("Bot token (hidden input): ").strip()
    if not re.fullmatch(r"\d+:[A-Za-z0-9_-]+", token):
        parser.error("Invalid token format")
    try:
        print("Checking token (getMe)…")
        bot = telegram_call(token, "getMe", {}, timeout=args.timeout)
        print(f"Bot confirmed: @{bot.get('username', 'no username')}")
        print("Searching for a private chat (getUpdates)…")
        updates = telegram_call(token, "getUpdates", {"timeout": 0, "allowed_updates": ["message"]}, timeout=args.timeout)
        chats = {}
        for update in updates:
            chat = update.get("message", {}).get("chat", {})
            if chat.get("type") == "private":
                chats[str(chat["id"])] = chat.get("first_name", "Private chat")
        if not chats:
            print("No private chats found. Open your bot, send /start and run setup again.")
            return 1
        if len(chats) == 1:
            chat_id = next(iter(chats))
            print(f"Private chat found: {chats[chat_id]} ({chat_id})")
        else:
            for chat_id, name in chats.items():
                print(f"{chat_id}: {name}")
            print("If the chat is missing, send /start to the bot again and restart setup.")
            chat_id = input("Your numeric chat_id: ").strip()
            if chat_id not in chats:
                parser.error("Choose a private chat from getUpdates; setup requires a confirmed /start")
        path = args.config.resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(dir=path.parent, prefix="notifications-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump({"bot_token": token, "chat_id": chat_id, "sound": True}, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        print(f"Settings saved locally: {path}. Restart the application.")
        if args.test:
            telegram_call(token, "sendMessage", {"chat_id": chat_id, "text": "Display Color Utility: Test notification", "disable_notification": False}, timeout=args.timeout)
            print("Test message sent. Enable this chat's notifications in Telegram Desktop.")
    except TelegramError as exc:
        print(str(exc))  # Sanitized by telegram_call; no URL or token in errors.
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
