"""
=========================================
Telegram commands (read-only)
=========================================

Type these in your bot's Telegram chat while the live watch runs:

    /status     is the bot running, last scan, connection
    /scorecard  every strategy: status, best plan, progress to 30
    /signals    the 10 newest signals with results
    /wallets    smart-wallet test progress
    /backup     send a .zip of the bot's data files (no keys)
    /check X    safety report for any coin address (or just paste the address)
    /help       this list

Only messages from TELEGRAM_CHAT_ID are answered; everyone else is ignored.
Nothing here can trade or change settings.
"""

import html
import threading
import time

import requests

API = "https://api.telegram.org/bot{}/{}"

HELP = ("🤖 <b>AlphaHunter commands</b>\n"
        "/status — is the bot running\n"
        "/scorecard — results per strategy\n"
        "/signals — newest signals\n"
        "/wallets — smart-wallet test\n"
        "/backup — send a backup of the data files\n"
        "/check ADDRESS — safety report for any coin (or just paste the address)\n"
        "/help — this list\n\n"
        "🧪 Paper trading — not financial advice.")

STATUS_WORDS = {"testing": "⏳ Testing", "promising": "🟡 Promising", "proven": "✅ Proven",
                "breakeven": "⚖ Break-even (not proven)",
                "losing": "❌ Losing"}


def _pct(v):
    if v is None:
        return "—"
    if isinstance(v, str):
        return v
    return f"{v:+.0f}%"


def _ago(t, now):
    if not t:
        return "never"
    m = int((now - t) / 60)
    return "just now" if m < 1 else f"{m} min ago" if m < 60 else f"{m // 60} h ago" if m < 1440 else f"{m // 1440} d ago"


####################################
# Replies (pure functions: easy to test)
####################################

def reply_status(info, data, now=None):

    now = time.time() if now is None else now
    up = now - info.get("started", now)
    today = [a for a in data["alerts"] if a["kind"] == "alert" and now - a["time"] < 86400]
    by = {}
    for a in today:
        by[a["strategy"]] = by.get(a["strategy"], 0) + 1

    healthy = info.get("failures", 0) == 0 and now - (info.get("last_scan") or 0) < 300
    lines = [
        f"{'🟢' if healthy else '🟠'} <b>AlphaHunter is running</b>",
        f"Up {int(up // 3600)}h {int(up % 3600 // 60)}m · scan #{info.get('scan_no', 0)} · "
        f"last scan {_ago(info.get('last_scan'), now)}",
    ]
    stats = info.get("stats")
    summ = stats.summary(now) if stats else None
    if summ:
        speed = (f"Scans last hour: {summ['per_hour']} (normal ≈{summ['normal']}) · "
                 f"avg scan {summ['avg']:.0f}s")
        if summ["per_hour"] < summ["normal"] * 0.5:
            speed += f"\n⚠ Slow — most time in: {summ['slowest']} ({summ['slowest_avg']:.0f}s per scan)"
        lines.append(speed)
    if info.get("paused_total"):
        lost = int(info["paused_total"] // 60)
        lines.append(f"😴 Paused (PC asleep/frozen) since start: {lost // 60}h {lost % 60}m")
    if info.get("failures"):
        lines.append(f"⚠ {info['failures']} failed scans in a row (internet / WARP?)")
    lines.append("Signals last 24h: " + (", ".join(f"{k} {v}" for k, v in sorted(by.items())) or "none"))
    if data.get("wallets"):
        w = data["wallets"]
        lines.append(f"👛 {w['judged']} wallets judged · {w['smart']} smart")
    return "\n".join(lines)


def reply_scorecard(data):

    lines = [f"📊 <b>Scorecard</b> (paper, after {data['cost_pct']:g}% costs)"]

    for s in data["strategies"]:
        b = s["best"]
        lines.append("")
        lines.append(f"<b>{html.escape(s['name'])}</b> — {STATUS_WORDS[s['status']]} · {s['alerts']} signals")
        if b:
            lines.append(f"   best: {html.escape(b['name'])} → <b>{b['avg']:+.1f}%</b>/trade "
                         f"({b['n']}/{s['proof_n']} results)")
        else:
            lines.append("   no results yet")

    proven = [s["name"] for s in data["strategies"] if s["status"] == "proven"]
    lines.append("")
    lines.append(f"✅ Proven: {', '.join(proven)}" if proven else
                 "🧪 Nothing proven yet — no real money.")
    return "\n".join(lines)


def reply_signals(data, n=10):

    rows = [a for a in data["alerts"] if a["kind"] == "alert"][:n]
    if not rows:
        return "No signals yet."
    lines = [f"🔔 <b>Newest {len(rows)} signals</b>  (1h / 6h / 24h)"]
    for a in rows:
        lines.append(f"{html.escape(a['symbol'][:12])} · {html.escape(a['strategy'])} · "
                     f"{_pct(a['h1'])} / {_pct(a['h6'])} / {_pct(a['h24'])}")
    return "\n".join(lines)


def reply_wallets(data):

    w = data.get("wallets")
    if not w:
        return "👛 Wallet test hasn't started yet."
    lines = [f"👛 <b>Smart-wallet test</b>",
             f"{w['judged']} wallets judged · {w['ready']} with 5+ buys · <b>{w['smart']} smart</b>",
             f"{w['pending']} buys waiting to be judged"]
    if w["top"]:
        lines.append("Best so far:")
        for x in w["top"][:3]:
            lines.append(f"   {'⭐' if x['smart'] else '·'} {x['wallet'][:5]}…{x['wallet'][-4:]} "
                         f"{x['n']} buys · avg {x['avg']:+.1f}% · win {x['win_rate']:.0%}")
    return "\n".join(lines)


####################################
# Polling
####################################

class CommandBot:

    def __init__(self, token, chat_id, send, status_info, get_data=None, http_get=None, check=None, backup=None):

        from dashboard.data import build
        from alerts.coincheck import check_coin, format_report

        self.token = token
        self.chat_id = str(chat_id)
        self.send = send
        self.status_info = status_info         # callable -> dict
        self.get_data = get_data or build
        self.http_get = http_get or requests.get
        self.offset = None
        self.backup = backup                   # callable -> status text, or None
        self.check = check or (lambda address: format_report(check_coin(address)))

    def _updates(self, timeout):

        params = {"timeout": timeout, "allowed_updates": '["message"]'}
        if self.offset is not None:
            params["offset"] = self.offset
        r = self.http_get(API.format(self.token, "getUpdates"), params=params, timeout=timeout + 10)
        r.raise_for_status()
        return r.json().get("result") or []

    def skip_old(self):
        """Ignore commands typed while the bot was off."""

        updates = self._updates(0)
        if updates:
            self.offset = updates[-1]["update_id"] + 1

    def answer(self, text):

        parts = (text or "").strip().split()
        cmd = parts[0].split("@")[0].lower() if parts else ""

        from alerts.coincheck import looks_like_address
        if cmd == "/check" or (len(parts) == 1 and looks_like_address(parts[0])):
            address = parts[1] if cmd == "/check" and len(parts) > 1 else parts[0] if cmd != "/check" else ""
            if not looks_like_address(address):
                return "Send <code>/check ADDRESS</code> — a Solana mint or a 0x… token address."
            self.send("🔎 Checking… (takes a few seconds)")
            return self.check(address)

        if cmd in ("/start", "/help"):
            return HELP
        if cmd == "/backup":
            return self.backup() if self.backup else "Backup needs Telegram file sending (live watch only)."
        if cmd not in ("/status", "/scorecard", "/signals", "/wallets"):
            return None

        data = self.get_data()
        if cmd == "/status":
            return reply_status(self.status_info(), data)
        if cmd == "/scorecard":
            return reply_scorecard(data)
        if cmd == "/signals":
            return reply_signals(data)
        return reply_wallets(data)

    def poll_once(self, timeout=25):

        handled = 0

        for update in self._updates(timeout):
            self.offset = update["update_id"] + 1
            msg = update.get("message") or {}
            if str((msg.get("chat") or {}).get("id")) != self.chat_id:
                continue                         # not the owner: ignore
            try:
                reply = self.answer(msg.get("text"))
            except Exception as error:
                reply = f"⚠ Couldn't read the data: {html.escape(str(error))}"
            if reply:
                self.send(reply)
                handled += 1

        return handled

    def run_forever(self):

        failures = 0
        while True:
            try:
                if self.offset is None:
                    self.skip_old()
                self.poll_once()
                failures = 0
            except requests.HTTPError as error:
                if error.response is not None and error.response.status_code in (401, 404):
                    return                     # bad token: stop polling (send() explains it once)
                failures += 1
                time.sleep(min(5 * failures, 60))
            except Exception:
                failures += 1
                time.sleep(min(5 * failures, 60))

    def start(self):

        thread = threading.Thread(target=self.run_forever, name="telegram-commands", daemon=True)
        thread.start()
        return thread
