"""
=========================================
AlphaHunter ntfy notifier (backup for Telegram)
=========================================

ntfy (https://ntfy.sh) sends push notifications to the free ntfy phone app.
No account and no phone number needed: anyone who knows the topic name can
read it, so the topic is a long random name kept only in .env:

    NTFY_TOPIC    e.g. alphahunter-3f9c2a7b1d4e8f60a2c5
    NTFY_SERVER   optional, default https://ntfy.sh

Set it up with:  python main.py --ntfy-setup
"""

import html
import os
import re
import secrets
import time

import requests

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

DEFAULT_SERVER = "https://ntfy.sh"
MAX_CHARS = 3900                     # ntfy turns longer messages into attachments


def plain_text(text):
    """Telegram-style HTML -> plain text for the phone notification."""

    text = re.sub(r"<a\s+href=\"([^\"]+)\"[^>]*>(.*?)</a>", r"\2 (\1)", text, flags=re.S)
    text = re.sub(r"<br\s*/?>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip()


class NtfyNotifier:

    ATTEMPTS = 3

    def __init__(self, topic=None, server=None, post=None):

        self.topic = (topic or os.getenv("NTFY_TOPIC") or "").strip()
        self.server = (server or os.getenv("NTFY_SERVER") or DEFAULT_SERVER).rstrip("/")
        self.post = post or requests.post

    @property
    def configured(self):

        return bool(self.topic)

    @property
    def url(self):

        return f"{self.server}/{self.topic}"

    def send(self, text):

        if not self.configured:
            raise RuntimeError("ntfy not configured: run  python main.py --ntfy-setup")

        body = plain_text(text)[:MAX_CHARS].encode("utf-8")

        for attempt in range(1, self.ATTEMPTS + 1):
            try:
                response = self.post(self.url, data=body, timeout=(10, 30))
            except requests.RequestException as error:
                print(f"⚠ ntfy attempt {attempt}/{self.ATTEMPTS} failed: {error.__class__.__name__}")
                if attempt < self.ATTEMPTS:
                    time.sleep(2 * attempt)
                continue

            if response.status_code == 429:
                print("⚠ ntfy rate limit, waiting 10s")
                time.sleep(10)
                continue
            if response.status_code != 200:
                print(f"❌ ntfy error {response.status_code}: {response.text[:200]}")
                return False
            return True

        print("❌ ntfy unreachable after retries")
        return False

    def send_document(self, path, caption=""):
        """Backups are NOT uploaded to ntfy (files there are readable by anyone with the
        topic). The data stays safe on the PC."""

        return False


class MultiNotifier:
    """Sends to every channel; succeeds if at least one channel got the message."""

    configured = True

    def __init__(self, notifiers):

        self.notifiers = list(notifiers)

    def send(self, text):

        ok = False
        for n in self.notifiers:
            try:
                ok = n.send(text) or ok
            except Exception as error:
                print(f"⚠ {n.__class__.__name__} failed: {error}")
        return ok

    def send_document(self, path, caption=""):

        ok = False
        for n in self.notifiers:
            try:
                ok = n.send_document(path, caption) or ok
            except Exception as error:
                print(f"⚠ {n.__class__.__name__} file failed: {error}")
        return ok


def setup(env_path=".env", make_topic=None, test=True):
    """Create a private random topic in .env (once) and send a test message.
    Returns the text to show the user."""

    make_topic = make_topic or (lambda: "alphahunter-" + secrets.token_hex(10))

    lines = []
    if os.path.exists(env_path):
        with open(env_path, encoding="utf-8") as f:
            lines = f.read().splitlines()

    topic = next((l.split("=", 1)[1].strip() for l in lines
                  if l.strip().startswith("NTFY_TOPIC=") and l.split("=", 1)[1].strip()), None)
    created = topic is None
    if created:
        topic = make_topic()
        lines.append(f"NTFY_TOPIC={topic}")
        with open(env_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    sent = None
    if test:
        sent = NtfyNotifier(topic=topic).send("✅ AlphaHunter test: ntfy alerts work!")

    return "\n".join([
        ("✅ Created" if created else "ℹ Already set up:") + " your private ntfy topic (saved in .env)",
        "",
        "On your phone:",
        "  1. Install the free app 'ntfy' (Play Store / App Store)",
        "  2. Tap +  (Subscribe to topic)",
        f"  3. Type this topic exactly:  {topic}",
        "  4. Tap Subscribe",
        "",
        "⚠ Keep this topic private — anyone who knows it can read your alerts.",
        "",
        {True: "📲 Test message sent — it should appear in the app once you subscribe.",
         False: "❌ Test message failed — check your internet, then run this again.",
         None: ""}[sent],
        "Then restart the bot: alerts will go to ntfy (and Telegram too, once it's back).",
    ]).rstrip()
