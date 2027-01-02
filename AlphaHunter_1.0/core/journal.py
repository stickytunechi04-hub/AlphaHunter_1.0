"""
Real-trade journal: your REAL money trades, logged by hand.

    python main.py --bought PUNCH 20        spent $20 buying PUNCH  (opens trade #1)
    python main.py --sold 1 23.40           got $23.40 back when selling trade #1
    python main.py --sold PUNCH 23.40       (or close the latest open PUNCH trade)
    python main.py --trades                 real profit so far + loss limit left
    python main.py --delete-trade 1         remove a mistaken entry

Enter what actually left and came back to your wallet in dollars, so fees,
slippage and price impact are all included automatically.

A hard loss limit (REAL_LOSS_LIMIT in config.py) stops new buys once real
losses reach it.
"""

import json
import os
import time
from datetime import datetime

from config import REAL_TRADES_FILE, REAL_LOSS_LIMIT, REAL_MAX_STAKE


class Journal:

    def __init__(self, path=REAL_TRADES_FILE, loss_limit=REAL_LOSS_LIMIT, max_stake=REAL_MAX_STAKE):

        self.path = path
        self.loss_limit = loss_limit
        self.max_stake = max_stake
        self.trades = self._load()

    def _load(self):

        if self.path and os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    data = json.load(f)
                return data if isinstance(data, list) else []
            except (OSError, ValueError):
                pass
        return []

    def _save(self):

        if not self.path:
            return
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.trades, f, indent=1)
        os.replace(tmp, self.path)

    # -- numbers ---------------------------------------------------------

    def closed(self):
        return [t for t in self.trades if t.get("received") is not None]

    def open(self):
        return [t for t in self.trades if t.get("received") is None]

    def profit(self):
        return round(sum(t["received"] - t["spent"] for t in self.closed()), 2)

    def loss_used(self):
        """Real money lost so far (0 while you are in profit)."""
        return max(0.0, -self.profit())

    def limit_hit(self):
        return self.loss_limit is not None and self.loss_used() >= self.loss_limit

    # -- actions ---------------------------------------------------------

    def buy(self, symbol, spent, now=None, address=None, price=None, chain=None):
        """Returns (ok, message). address/price/chain (optional, from the phone Trade card)
        let the bot watch the trade and ping at +20% / 6h."""

        now = time.time() if now is None else now
        symbol = str(symbol or "").strip()
        if not symbol or symbol == "?":
            return False, "❌ Enter the coin name, e.g.  PUNCH"
        try:
            spent = float(spent)
        except (TypeError, ValueError):
            return False, "❌ Amount must be a number of dollars, e.g.  --bought PUNCH 20"
        if spent <= 0:
            return False, "❌ Amount must be more than $0."
        if self.limit_hit():
            return False, (f"🛑 STOP — real losses have reached your ${self.loss_limit:g} limit. "
                           "No new trades. Check the results with Claude before doing anything else.")

        tid = max([t["id"] for t in self.trades], default=0) + 1
        others = self.open()
        trade = {"id": tid, "symbol": symbol.upper(), "spent": round(spent, 2),
                 "bought": now, "received": None, "sold": None}
        if address:
            trade.update(address=str(address), chain=chain or "solana")
        if price:
            trade["price"] = float(price)
        self.trades.append(trade)
        self._save()

        msg = f"✅ Trade #{tid} logged: spent ${spent:.2f} on {symbol.upper()}."
        if self.max_stake and spent > self.max_stake:
            msg += f"\n⚠ That is more than the agreed ${self.max_stake:g} per trade."
        if others:
            msg += f"\n⚠ You already have {len(others)} open trade(s). The rule is one at a time."
        msg += f"\n   When you sell:  python main.py --sold {tid} <dollars you got back>"
        return True, msg

    def sell(self, which, received, now=None):
        """which: trade number or symbol (latest open trade with that symbol)."""

        now = time.time() if now is None else now
        try:
            received = float(received)
        except (TypeError, ValueError):
            return False, "❌ Amount must be a number of dollars, e.g.  --sold 1 23.40"
        if received < 0:
            return False, "❌ Amount can't be negative (use 0 if the coin was worthless)."

        trade = None
        if str(which).isdigit():
            trade = next((t for t in self.open() if t["id"] == int(which)), None)
        else:
            mine = [t for t in self.open() if t["symbol"] == str(which).upper()]
            trade = mine[-1] if mine else None
        if not trade:
            return False, f"❌ No open trade '{which}'. See them with:  python main.py --trades"

        trade["received"] = round(received, 2)
        trade["sold"] = now
        self._save()

        pnl = trade["received"] - trade["spent"]
        msg = (f"{'🟢' if pnl >= 0 else '🔴'} Trade #{trade['id']} {trade['symbol']} closed: "
               f"${trade['spent']:.2f} → ${trade['received']:.2f}  ({pnl:+.2f}$, "
               f"{pnl / trade['spent'] * 100:+.1f}%)")
        if self.limit_hit():
            msg += (f"\n🛑 STOP — real losses reached your ${self.loss_limit:g} limit. "
                    "No new trades until we review.")
        return True, msg

    def mark(self, tid, **fields):
        """Save extra fields on a trade (e.g. which sell pings were sent). Re-reads the file first."""

        self.trades = self._load()
        trade = next((t for t in self.trades if t["id"] == tid), None)
        if trade:
            trade.update(fields)
            self._save()
        return trade is not None

    def delete(self, which):
        """Remove a mistaken entry by trade number."""

        trade = next((t for t in self.trades if str(t["id"]) == str(which)), None)
        if not trade:
            return False, f"❌ No trade #{which}."
        self.trades.remove(trade)
        self._save()
        return True, f"🗑 Trade #{trade['id']} {trade['symbol']} deleted."

    # -- report ----------------------------------------------------------

    def report(self):

        if not self.trades:
            return ("📒 Real-trade journal — no trades yet.\n"
                    "   Log a buy:  python main.py --bought SYMBOL DOLLARS")

        closed = self.closed()
        lines = ["📒 Real-trade journal (real money, all fees included)"]

        if closed:
            wins = sum(t["received"] > t["spent"] for t in closed)
            spent = sum(t["spent"] for t in closed)
            p = self.profit()
            lines.append(f"   Closed: {len(closed)} · {wins} won / {len(closed) - wins} lost "
                         f"({wins / len(closed):.0%} win) · total {p:+.2f}$ "
                         f"({p / spent * 100:+.1f}% of money traded)")
        if self.loss_limit is not None:
            used = self.loss_used()
            lines.append(f"   Loss limit: ${self.loss_limit:g} · used ${used:.2f} · "
                         f"left ${max(0, self.loss_limit - used):.2f}"
                         + ("   🛑 STOP — limit reached" if self.limit_hit() else ""))

        lines.append("")
        lines.append("   #   symbol      bought            spent     back      result")
        for t in self.trades:
            when = datetime.fromtimestamp(t["bought"]).strftime("%m-%d %H:%M")
            if t["received"] is None:
                lines.append(f"   {t['id']:<3} {t['symbol'][:10]:<10}  {when}  ${t['spent']:>7.2f}   open")
            else:
                pnl = t["received"] - t["spent"]
                lines.append(f"   {t['id']:<3} {t['symbol'][:10]:<10}  {when}  ${t['spent']:>7.2f}  "
                             f"${t['received']:>7.2f}  {pnl:+7.2f}$ ({pnl / t['spent'] * 100:+.0f}%)")
        return "\n".join(lines)
