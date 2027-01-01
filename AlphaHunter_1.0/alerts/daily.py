"""
Daily summary: one Telegram message each evening (DAILY_SUMMARY_HOUR, PC local time).
Remembers the last day it sent (daily_state.json) so restarts don't repeat it.
"""

import json
import os
import time
from datetime import datetime

from alerts.commands import STATUS_WORDS, _pct
from config import DAILY_SUMMARY_HOUR, DAILY_STATE_FILE

NAMES = {"survivor": "Survivor", "wallets": "Smart Wallets", "wallets_one": "One Smart Wallet", "survivor_loose": "Survivor Loose", "survivor_v2": "Survivor v2 (test)", "graduation": "Graduation (test)",
         "launch": "Launch"}


def build_summary(data, now=None):

    import html

    now = time.time() if now is None else now
    day = [a for a in data["alerts"] if now - a["time"] < 86400]
    signals = [a for a in day if a["kind"] == "alert"]
    blocked = [a for a in day if a["kind"] != "alert"]

    lines = [f"🌙 <b>AlphaHunter daily summary</b> — {datetime.fromtimestamp(now):%a %d %b}", ""]

    if signals:
        lines.append(f"<b>{len(signals)} signals today</b> (1h result):")
        by = {}
        for a in signals:
            by.setdefault(a["strategy"], []).append(a)
        for key in ("survivor", "survivor_v2", "graduation", "wallets", "wallets_one", "survivor_loose", "launch"):
            group = by.get(key)
            if not group:
                continue
            h1 = [a["h1"] for a in group if isinstance(a["h1"], (int, float))]
            avg = f" · avg 1h {sum(h1) / len(h1):+.1f}%" if h1 else ""
            names = ", ".join(f"{html.escape(a['symbol'][:10])} {_pct(a['h1'])}" for a in group[:5])
            more = f" +{len(group) - 5} more" if len(group) > 5 else ""
            lines.append(f"• {NAMES.get(key, key)}: {len(group)}{avg}")
            lines.append(f"   {names}{more}")
    else:
        lines.append("No signals today.")

    if blocked:
        lines.append(f"🛡 {len(blocked)} coins blocked (rug check / copycat)")

    lines.append("")
    lines.append("<b>Progress to proven</b> (30 results, profit after costs):")
    for s in data["strategies"]:
        b = s["best"]
        best = f"{b['avg']:+.1f}%/trade · {b['n']}/{s['proof_n']}" if b else f"0/{s['proof_n']}"
        lines.append(f"• {html.escape(s['name'])}: {STATUS_WORDS[s['status']]} · {best}")

    w = data.get("wallets")
    if w:
        lines.append(f"👛 Wallets: {w['judged']:,} judged · {w['smart']} smart")

    proven = [s["name"] for s in data["strategies"] if s["status"] == "proven"]
    lines.append("")
    lines.append(f"✅ Proven: {', '.join(proven)} — time to talk about real money."
                 if proven else "🧪 Nothing proven yet — keep paper trading.")

    return "\n".join(lines)


class DailySummary:

    def __init__(self, send, get_data=None, hour=DAILY_SUMMARY_HOUR, state_file=DAILY_STATE_FILE):

        from dashboard.data import build

        self.send = send
        self.get_data = get_data or build
        self.hour = hour
        self.state_file = state_file
        self.last_day = self._load()

    def _load(self):
        if self.state_file and os.path.exists(self.state_file):
            try:
                with open(self.state_file) as f:
                    return json.load(f).get("last_day")
            except (OSError, ValueError):
                pass
        return None

    def _save(self):
        if self.state_file:
            with open(self.state_file, "w") as f:
                json.dump({"last_day": self.last_day}, f)

    def maybe_send(self, now=None):
        """Send once per day, at or after the configured hour. Returns True if sent."""

        if self.hour is None:
            return False

        now = time.time() if now is None else now
        local = datetime.fromtimestamp(now)
        today = local.strftime("%Y-%m-%d")

        if local.hour < self.hour or self.last_day == today:
            return False

        self.last_day = today          # mark first: a failing send must not spam every scan
        self._save()
        self.send(build_summary(self.get_data(), now))
        return True
