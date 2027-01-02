"""
AlphaHunter phone app — open it on your phone over your home Wi-Fi.

    python main.py --phone-setup     # once: creates a PIN in .env, shows the address

After that the bot starts the phone app by itself (start_alphahunter.bat).
On the phone: open the address in Chrome, enter the PIN, then
⋮ menu → "Add to Home screen".

Safety:
  * only answers devices on your own network (private addresses)
  * PIN required; 5 wrong PINs locks that device out for 15 minutes
  * it can only log trades in your journal — it never trades, never sends
    money and never shows .env / tokens. The Trade card's BUY / SELL buttons
    only OPEN Phantom on the right coin; you confirm every trade in Phantom.
"""

import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import threading
import time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs

from config import PHONE_PORT, REAL_TRADES_FILE, TRACK_HISTORY_FILE, WALLET_FILE

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
MAX_TRIES = 5
LOCK_SECONDS = 15 * 60
COOKIE = "ah_phone"


# -- helpers ----------------------------------------------------------------

def session_token(pin):
    """Stable per PIN, so a bot restart doesn't log the phone out."""
    return hashlib.sha256(f"alphahunter-phone:{pin}".encode()).hexdigest()


def is_private(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if a.version == 6 and a.ipv4_mapped:
        a = a.ipv4_mapped
    return a.is_private or a.is_loopback


def lan_ip():
    """This PC's address on the home network (what the phone should open)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))          # no packet is sent
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def trade_card(recent, journal, now, fetch=None):
    """The simple Trade card: one alert to buy (or why not), and your open trades with live % and targets."""

    from config import TRADE_ALERT_FRESH_HOURS
    from core import trade_watch

    open_trades = journal.open()
    live = {}
    watched = [t["address"] for t in open_trades if t.get("address")]
    if watched:
        try:
            live = trade_watch.prices(watched, fetch)
        except Exception:
            live = {}
    opened = [dict(t, **trade_watch.plan(t, live.get(t.get("address")), now)) for t in open_trades]

    traded = {t.get("address") for t in journal.trades}
    fresh = [a for a in recent if a["chain"] == "solana" and a["address"] not in traded
             and now - a["time"] <= TRADE_ALERT_FRESH_HOURS * 3600]
    alert, wait = None, None
    if journal.limit_hit():
        wait = "🛑 Loss limit reached — no new trades."
    elif opened:
        wait = "One trade at a time — finish the open trade first."
    elif not fresh:
        wait = "No fresh 🏛 Survivor alert right now. Nothing to buy — wait for the ntfy ping."
    else:
        a = fresh[0]
        alert = {"symbol": a["symbol"], "address": a["address"], "chain": a["chain"], "time": a["time"],
                 "note": a.get("note", ""), **trade_watch.phantom_links(a["address"])}
    return {"alert": alert, "wait": wait, "open": opened, "stake": journal.max_stake}


def app_data(history_file, wallet_file, journal_path, info=None, now=None, fetch=None):
    """Everything the phone screen shows, in one JSON object."""

    from dashboard import data
    from core.journal import Journal

    now = time.time() if now is None else now
    built = data.build(history_file, wallet_file, now=now, limit=400)

    def summary(key, plan_name=None):
        surv = next((s for s in built["strategies"] if s["key"] == key), None)
        if not surv:
            return None
        best = surv.get("best") or {}
        if plan_name:                      # judge a test on its own planned exit, not the best one
            best = next((p for p in surv["plans"] if p["name"] == plan_name and p["n"]), {})
        return {"status": surv["status"], "alerts": surv["alerts"], "proof_n": surv["proof_n"],
                "plan": best.get("name") or plan_name, "n": best.get("n", 0), "avg": best.get("avg"),
                "win_rate": best.get("win_rate"), "total": best.get("total_per_100"),
                "last_alert": surv["last_alert"]}

    survivor = summary("survivor")
    survivor_v2 = summary("survivor_v2", plan_name="Sell at +30%, else 6h")

    recent = [a for a in built["alerts"] if a["strategy"] == "survivor" and a["kind"] == "alert"][:15]

    bot = None
    if info is not None:
        last = info.get("last_scan")
        bot = {"scan_no": info.get("scan_no", 0), "last_scan": last,
               "failures": info.get("failures", 0), "started": info.get("started"),
               "paused_total": info.get("paused_total", 0),
               "ok": bool(last) and now - last < 300 and not info.get("failures")}

    j = Journal(path=journal_path)
    closed = j.closed()
    journal = {"loss_limit": j.loss_limit, "max_stake": j.max_stake, "profit": j.profit(),
               "loss_used": j.loss_used(), "limit_hit": j.limit_hit(),
               "closed": len(closed), "wins": sum(t["received"] > t["spent"] for t in closed),
               "trades": list(reversed(j.trades))[:50]}

    return {"now": now, "data_updated": built["data_updated"], "cost_pct": built["cost_pct"],
            "bot": bot, "survivor": survivor, "survivor_v2": survivor_v2, "recent": recent, "journal": journal,
            "trade": trade_card(recent, j, now, fetch)}


def check_text(address, check=None):
    """Bot's safety report for any coin address, as plain text for the phone."""

    import html as _html
    import re
    from alerts.coincheck import looks_like_address, check_coin, format_report

    if not looks_like_address(address):
        return {"ok": False, "msg": "❌ That doesn't look like a coin address. Copy it from Phantom (⋯ → copy address)."}
    try:
        text = (check or (lambda a: format_report(check_coin(a))))(address)
    except Exception as error:
        return {"ok": False, "msg": f"❌ Check failed: {error}"}
    plain = _html.unescape(re.sub(r"<[^>]+>", "", text))
    return {"ok": True, "msg": plain}


# -- web server -------------------------------------------------------------

class PhoneHandler(BaseHTTPRequestHandler):

    pin = None
    history_file = TRACK_HISTORY_FILE
    wallet_file = WALLET_FILE
    journal_path = REAL_TRADES_FILE
    info = None
    price_fetch = None   # tests replace the DexScreener call
    failed = {}          # ip -> [count, locked_until]
    lock = threading.Lock()

    # plumbing
    def _send(self, body, ctype="application/json", status=200, headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _static(self, name, ctype):
        with open(os.path.join(STATIC, name), "rb") as f:
            self._send(f.read(), ctype)

    def _ip(self):
        return self.client_address[0]

    def _authed(self):
        token = session_token(self.pin)
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE and hmac.compare_digest(v, token):
                return True
        return False

    def _same_origin(self):
        origin = self.headers.get("Origin")
        if not origin:
            return True                      # old browsers / same-page form posts
        host = self.headers.get("Host", "")
        return origin.split("://", 1)[-1] == host

    def _body(self):
        n = min(int(self.headers.get("Content-Length") or 0), 10_000)
        raw = self.rfile.read(n).decode("utf-8", "replace")
        if "json" in self.headers.get("Content-Type", ""):
            try:
                return json.loads(raw) or {}
            except ValueError:
                return {}
        return {k: v[0] for k, v in parse_qs(raw).items()}

    def _locked(self, now):
        with self.lock:
            count, until = self.failed.get(self._ip(), (0, 0))
            return until > now

    def _fail(self, now):
        with self.lock:
            count, until = self.failed.get(self._ip(), (0, 0))
            count += 1
            self.failed[self._ip()] = [0, now + LOCK_SECONDS] if count >= MAX_TRIES else [count, 0]

    # routes
    def do_GET(self):
        if not is_private(self._ip()):
            return self._send("forbidden", "text/plain", 403)
        path = self.path.split("?", 1)[0]

        if path == "/manifest.json":
            return self._static("manifest.json", "application/manifest+json")
        if path == "/icon.svg":
            return self._static("icon.svg", "image/svg+xml")
        if path == "/":
            return self._static("phone.html" if self._authed() else "phone_login.html",
                                "text/html; charset=utf-8")
        if path == "/api/app":
            if not self._authed():
                return self._send({"error": "login"}, status=401)
            try:
                return self._send(app_data(self.history_file, self.wallet_file,
                                           self.journal_path, self.info, fetch=self.price_fetch))
            except Exception as error:
                return self._send({"error": str(error)}, status=500)
        self._send("not found", "text/plain", 404)

    def do_POST(self):
        if not is_private(self._ip()) or not self._same_origin():
            return self._send("forbidden", "text/plain", 403)
        path = self.path.split("?", 1)[0]
        now = time.time()

        if path == "/login":
            if self._locked(now):
                return self._send({"ok": False, "msg": "Too many wrong PINs — wait 15 minutes."}, status=429)
            pin = str(self._body().get("pin", "")).strip()
            if pin and hmac.compare_digest(pin, self.pin):
                with self.lock:
                    self.failed.pop(self._ip(), None)
                cookie = (f"{COOKIE}={session_token(self.pin)}; Path=/; HttpOnly; "
                          f"SameSite=Strict; Max-Age={180 * 86400}")
                return self._send({"ok": True}, headers={"Set-Cookie": cookie})
            self._fail(now)
            return self._send({"ok": False, "msg": "Wrong PIN."}, status=403)

        if path == "/logout":
            return self._send({"ok": True}, headers={"Set-Cookie": f"{COOKIE}=; Path=/; Max-Age=0"})

        if not self._authed():
            return self._send({"ok": False, "msg": "Please log in again."}, status=401)

        body = self._body()
        if path == "/api/check":
            return self._send(check_text(str(body.get("address", "")).strip()))

        from core.journal import Journal
        journal = Journal(path=self.journal_path)
        if path == "/api/buy":
            address = str(body.get("address") or "").strip() or None
            price = None
            if address:
                from core.trade_watch import prices
                try:
                    price = prices([address], self.price_fetch).get(address)
                except Exception:
                    price = None
            ok, msg = journal.buy(str(body.get("symbol", "")).strip(), body.get("dollars"),
                                  address=address, price=price)
            if ok and address and not price:
                msg += "\n⚠ Couldn't read the price now, so no +20% ping for this one. Watch Phantom."
        elif path == "/api/delete":
            ok, msg = journal.delete(str(body.get("trade", "")).strip())
        elif path == "/api/sell":
            ok, msg = journal.sell(str(body.get("trade", "")).strip(), body.get("dollars"))
        else:
            return self._send("not found", "text/plain", 404)
        self._send({"ok": ok, "msg": msg}, status=200 if ok else 400)

    def log_message(self, *args):
        pass


def make_server(pin, port=PHONE_PORT, host="0.0.0.0", info=None,
                history_file=None, wallet_file=None, journal_path=None):

    if not pin or len(str(pin)) < 4:
        raise ValueError("PHONE_PIN must be at least 4 characters")
    handler = type("BoundPhone", (PhoneHandler,), {
        "pin": str(pin), "info": info, "failed": {}, "lock": threading.Lock(),
        "history_file": history_file or TRACK_HISTORY_FILE,
        "wallet_file": wallet_file if wallet_file is not None else WALLET_FILE,
        "journal_path": journal_path or REAL_TRADES_FILE,
    })
    return ThreadingHTTPServer((host, port), handler)


def start_in_background(pin, info=None, port=PHONE_PORT):
    """Start inside the bot. Returns the phone address, or None if it couldn't start."""

    try:
        server = make_server(pin, port=port, info=info)
    except (OSError, ValueError) as error:
        print(f"⚠ Phone app not started: {error}")
        return None
    threading.Thread(target=server.serve_forever, daemon=True, name="phone-app").start()
    return f"http://{lan_ip()}:{port}"


class AddressWatch(threading.Thread):
    """Tell the phone (via ntfy/Telegram) when this PC's Wi-Fi address changes."""

    def __init__(self, send, port=PHONE_PORT, every=300, get_ip=None):
        super().__init__(daemon=True, name="phone-address")
        self.send, self.port, self.every = send, port, every
        self.get_ip = get_ip or lan_ip
        self.last = self.get_ip()

    def check(self):
        ip = self.get_ip()
        if ip != self.last and ip != "127.0.0.1":
            self.last = ip
            try:
                self.send(f"📱 Phone app has a new address: http://{ip}:{self.port}")
            except Exception:
                pass
            return True
        return False

    def run(self):
        while True:
            time.sleep(self.every)
            self.check()


# -- one-time setup ---------------------------------------------------------

def setup(env_path=".env", make_pin=None, port=PHONE_PORT):

    make_pin = make_pin or (lambda: f"{secrets.randbelow(10 ** 6):06d}")
    lines = []
    if os.path.exists(env_path):
        with open(env_path, encoding="utf-8") as f:
            lines = f.read().splitlines()

    pin = next((l.split("=", 1)[1].strip() for l in lines
                if l.strip().startswith("PHONE_PIN=") and l.split("=", 1)[1].strip()), None)
    created = pin is None
    if created:
        pin = make_pin()
        lines.append(f"PHONE_PIN={pin}")
        with open(env_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    return "\n".join([
        ("✅ Phone app PIN created" if created else "ℹ Phone app already set up") + " (saved in .env)",
        "",
        f"   Your PIN:  {pin}      ← keep it private, don't paste it in chats",
        f"   Address:   http://{lan_ip()}:{port}",
        "",
        "Next:",
        "  1. Restart the bot (start_alphahunter.bat). If Windows asks about the firewall,",
        "     tick 'Private networks' and click Allow.",
        "  2. On your phone (on the SAME Wi-Fi as this PC) open the address in Chrome.",
        "  3. Enter the PIN, then Chrome menu ⋮ → 'Add to Home screen'.",
    ])
