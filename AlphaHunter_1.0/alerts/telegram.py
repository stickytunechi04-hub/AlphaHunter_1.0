"""
=========================================
AlphaHunter Telegram Notifier
=========================================

Reads credentials from environment variables (or a .env file):
    TELEGRAM_BOT_TOKEN   token from @BotFather
    TELEGRAM_CHAT_ID     your chat / group / channel id
"""

import os

import requests

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

API_URL = "https://api.telegram.org/bot{}/sendMessage"


class TelegramNotifier:

    def __init__(self, token=None, chat_id=None):

        self.token = token or os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("BOT_TOKEN")
        self.chat_id = chat_id or os.getenv("TELEGRAM_CHAT_ID") or os.getenv("CHAT_ID")

    @property
    def configured(self):

        return bool(self.token and self.chat_id)

    def send(self, text):

        if not self.configured:
            raise RuntimeError(
                "Telegram not configured: set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID"
            )

        try:
            response = requests.post(
                API_URL.format(self.token),
                data={
                    "chat_id": self.chat_id,
                    "text": text,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                },
                timeout=10,
            )

        except requests.RequestException as error:
            print(f"❌ Telegram connection error: {error}")
            return False

        if response.status_code != 200:
            print(f"❌ Telegram error {response.status_code}: {response.text[:200]}")
            return False

        return True


class ConsoleNotifier:
    """Dry-run notifier: prints alerts instead of sending them."""

    configured = True

    def send(self, text):

        print("\n--- ALERT (dry run) ---")
        print(text)
        print("-----------------------")
        return True
