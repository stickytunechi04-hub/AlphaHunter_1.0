"""
Trade card helpers: Phantom buy/sell links, live prices for your open real
trades, and the sell pings ("🎯 +20% — SELL NOW", "⏰ 6h — sell now").

The app NEVER trades: the buttons only open Phantom on the right coin, and you
confirm there. Nothing here touches your wallet or its keys.
"""

import time
from urllib.parse import quote

from config import REAL_TRADES_FILE, TRADE_HOLD_HOURS, TRADE_TAKE_PROFIT


def phantom_links(address, chain="solana", side="buy"):
    """Phone: Phantom's official swap deeplink with the coin in the buy (or sell) box.
    PC: Phantom's web trade page for the coin (Buy / Sell tabs on the right)."""
    if chain != "solana" or not address:
        return {}
    coin = quote(f"solana:101/address:{address}", safe="")
    phone = ("https://phantom.app/ul/v1/swap/?buy=" + coin + "&sell=" if side == "buy"
             else "https://phantom.app/ul/v1/swap/?buy=&sell=" + coin)
    return {"phone": phone, "pc": f"https://trade.phantom.com/token/{address}"}


def prices(addresses, fetch=None):
    """address -> USD price (most liquid pair), one DexScreener call. Missing = not returned."""

    addresses = [a for a in dict.fromkeys(addresses) if a]
    if not addresses:
        return {}
    if fetch is None:
        from api.dexscreener import market_data as fetch
    best = {}
    for pair in fetch(addresses[:30]) or []:
        address = (pair.get("baseToken") or {}).get("address")
        if address not in addresses:
            continue
        liq = float((pair.get("liquidity") or {}).get("usd") or 0)
        try:
            price = float(pair.get("priceUsd") or 0)
        except (TypeError, ValueError):
            continue
        if price > 0 and liq >= best.get(address, (-1, 0))[0]:
            best[address] = (liq, price)
    return {a: p for a, (liq, p) in best.items()}


def plan(trade, price=None, now=None):
    """Targets and live state for one open trade."""

    now = time.time() if now is None else now
    entry = trade.get("price")
    deadline = trade["bought"] + TRADE_HOLD_HOURS * 3600
    out = {"deadline": deadline, "late": now >= deadline, "take_profit": TRADE_TAKE_PROFIT,
           "target_value": round(trade["spent"] * (1 + TRADE_TAKE_PROFIT / 100), 2),
           "target_price": entry * (1 + TRADE_TAKE_PROFIT / 100) if entry else None,
           "price": price, "pct": None, "value": None, "sell": False}
    if entry and price:
        out["pct"] = round((price / entry - 1) * 100, 1)
        out["value"] = round(trade["spent"] * price / entry, 2)
    out["sell"] = out["late"] or (out["pct"] is not None and out["pct"] >= TRADE_TAKE_PROFIT)
    out.update(phantom_links(trade.get("address"), trade.get("chain") or "solana", side="sell"))
    return out


class TradeWatch:
    """Called every scan: pings the phone once at +20% and once at 6h for each open real trade."""

    def __init__(self, send, journal_path=REAL_TRADES_FILE, fetch=None):
        self.send, self.journal_path, self.fetch = send, journal_path, fetch

    def check(self, now=None):

        from core.journal import Journal

        now = time.time() if now is None else now
        journal = Journal(path=self.journal_path)
        open_trades = journal.open()
        if not open_trades:
            return []
        live = {}
        watched = [t["address"] for t in open_trades if t.get("address") and t.get("price")]
        if watched:
            try:
                live = prices(watched, self.fetch)
            except Exception as error:
                print(f"⚠ Trade watch price check failed: {error}")

        sent = []
        for t in open_trades:
            p = plan(t, live.get(t.get("address")), now)
            if p["pct"] is not None and p["pct"] >= TRADE_TAKE_PROFIT and not t.get("tp_sent"):
                msg = (f"🎯 {t['symbol']} is {p['pct']:+.0f}% (≈${p['value']:.2f}) — SELL NOW\n"
                       f"Open the AlphaHunter app → 🔴 SELL in Phantom (100%) → then tap Sold.")
                if self.send(msg):
                    journal.mark(t["id"], tp_sent=now)
                    sent.append(msg)
            elif p["late"] and not t.get("time_sent"):
                now_txt = f" (now {p['pct']:+.0f}%)" if p["pct"] is not None else ""
                msg = (f"⏰ {t['symbol']}: {TRADE_HOLD_HOURS:g} hours are up{now_txt} — SELL NOW, win or lose.\n"
                       f"Open the AlphaHunter app → 🔴 SELL in Phantom (100%) → then tap Sold.")
                if self.send(msg):
                    journal.mark(t["id"], time_sent=now)
                    sent.append(msg)
        return sent
