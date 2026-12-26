"""
Backup of the bot's data files, sent to your own Telegram chat as a .zip.

Sent automatically with the evening summary, and any time with /backup.
.env (token / keys) is never included.

To restore on a new PC: stop the bot, unzip the file into the AlphaHunter_1.0
folder (next to main.py), say "yes" to replace files, start the bot again.
"""

import os
import time
import zipfile
from datetime import datetime

from config import (ALERT_STATE_FILE, TRACK_HISTORY_FILE, SAFETY_BLOCKED_FILE, WALLET_FILE, DAILY_STATE_FILE,
                    REAL_TRADES_FILE)

FILES = [TRACK_HISTORY_FILE, ALERT_STATE_FILE, WALLET_FILE, SAFETY_BLOCKED_FILE, DAILY_STATE_FILE,
         REAL_TRADES_FILE]
MAX_BYTES = 45 * 1024 * 1024        # Telegram bots may send files up to 50 MB


def make_backup(files=FILES, out_dir=".", now=None):
    """Zip the data files that exist. Returns (zip path, [names included])."""

    now = time.time() if now is None else now
    path = os.path.join(out_dir, f"alphahunter_backup_{datetime.fromtimestamp(now):%Y-%m-%d_%H%M}.zip")
    names = []

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            if not f or not os.path.exists(f) or os.path.basename(f).startswith(".env"):
                continue
            z.write(f, os.path.basename(f))
            names.append(os.path.basename(f))

    return path, names


def send_backup(send_document, files=FILES, out_dir=".", now=None):
    """Make the zip, send it, delete the local copy. Returns a short status text."""

    path, names = make_backup(files, out_dir, now)

    try:
        if not names:
            return "No data files to back up yet."
        size = os.path.getsize(path)
        if size > MAX_BYTES:
            return f"⚠ Backup too big for Telegram ({size / 1e6:.0f} MB)."
        caption = (f"💾 AlphaHunter backup · {len(names)} files · {size / 1024:.0f} KB\n"
                   "Restore: stop the bot, unzip into the AlphaHunter_1.0 folder, start again.")
        ok = send_document(path, caption)
        return "💾 Backup sent." if ok else "⚠ Backup could not be sent."
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
