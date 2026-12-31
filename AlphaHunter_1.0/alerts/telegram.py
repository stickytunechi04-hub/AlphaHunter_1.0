"""
=========================================
AlphaHunter Telegram Notifier
=========================================

Reads credentials from environment variables (or a .env file):
    TELEGRAM_BOT_TOKEN   token from @BotFather
    TELEGRAM_CHAT_ID     your chat / group / channel id
"""

import os
import time

import requests

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

API_URL = "https://api.telegram.org/bot{}/sendMessage"
DOC_URL = "https://api.telegram.org/bot{}/sendDocument"


class TelegramNotifier:

    ATTEMPTS = 3

    def __init__(self, token=None, chat_id=None):

        self.token = token or os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("BOT_TOKEN")
        self.chat_id = chat_id or os.getenv("TELEGRAM_CHAT_ID") or os.getenv("CHAT_ID")
        self.rejected = False      # token refused (401/404): stop trying until restart

    @property
    def configured(self):

        return bool(self.token and self.chat_id)

    def send(self, text):

        if not self.configured:
            raise RuntimeError(
                "Telegram not configured: set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID"
            )

        if self.rejected:
            return False

        payload = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }

        for attempt in range(1, self.ATTEMPTS + 1):

            try:
                response = requests.post(
                    API_URL.format(self.token),
                    data=payload,
                    timeout=(10, 30),       # (connect, read) seconds
                )

            except requests.RequestException as error:
                print(f"⚠ Telegram attempt {attempt}/{self.ATTEMPTS} failed: "
                      f"{error.__class__.__name__}")
                if attempt < self.ATTEMPTS:
                    time.sleep(2 * attempt)
                continue

            if response.status_code == 429:          # rate limited by Telegram
                wait = response.json().get("parameters", {}).get("retry_after", 5)
                print(f"⚠ Telegram rate limit, waiting {wait}s")
                time.sleep(wait)
                continue

            if response.status_code in (401, 404):      # bad / deleted bot token
                self.rejected = True
                print("❌ Telegram bot token rejected (bot deleted or token wrong). Telegram is OFF "
                      "until you fix TELEGRAM_BOT_TOKEN in .env (or remove it). ntfy alerts still work.")
                return False

            if response.status_code != 200:
                print(f"❌ Telegram error {response.status_code}: {response.text[:200]}")
                return False

            return True

        print("❌ Telegram unreachable after retries (slow connection or blocked)")
        return False

    def send_document(self, path, caption=""):
        """Send a file (e.g. the backup zip) to your chat. Returns True on success."""

        if not self.configured:
            raise RuntimeError("Telegram not configured")

        for attempt in range(1, self.ATTEMPTS + 1):
            try:
                with open(path, "rb") as f:
                    response = requests.post(
                        DOC_URL.format(self.token),
                        data={"chat_id": self.chat_id, "caption": caption[:1000]},
                        files={"document": (os.path.basename(path), f)},
                        timeout=(10, 120),
                    )
            except requests.RequestException as error:
                print(f"⚠ Telegram file attempt {attempt}/{self.ATTEMPTS} failed: "
                      f"{error.__class__.__name__}")
                if attempt < self.ATTEMPTS:
                    time.sleep(2 * attempt)
                continue

            if response.status_code == 200:
                return True
            print(f"❌ Telegram file error {response.status_code}: {response.text[:200]}")
            return False

        return False


class ConsoleNotifier:
    """Dry-run notifier: prints alerts instead of sending them."""

    configured = True

    def send(self, text):

        print("\n--- ALERT (dry run) ---")
        print(text)
        print("-----------------------")
        return True

    def send_document(self, path, caption=""):

        print(f"\n--- FILE (dry run) --- {path}\n{caption}")
        return True
