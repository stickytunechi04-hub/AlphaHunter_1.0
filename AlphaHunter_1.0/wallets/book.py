"""
=========================================
Wallet-following test
=========================================

1. Read recent trades of pools the scanner sees (GeckoTerminal, free).
2. Remember each wallet's FIRST buy of each token (price + time).
3. One hour later, judge that buy with the real price then (after costs).
4. Wallets with enough good judged buys become "smart" (bots excluded).
5. When >= 2 smart wallets buy the same coin within 30 min -> paper alert
   (strategy "wallets"), scored by the normal tracker / fast-sell test.

A wallet is only judged on buys that are already >= 1h old, so a signal
never uses information from the future.
"""

import json
import os
import time
from datetime import datetime

import requests

from config import (
    REQUEST_TIMEOUT, TRADE_COST_PCT,
    WALLET_FILE, WALLET_MIN_BUY_USD, WALLET_EVAL_HOURS, WALLET_MIN_SCORED_BUYS,
    WALLET_MIN_AVG_PCT, WALLET_MIN_WIN_RATE, WALLET_BOT_TOKENS_PER_HOUR,
    WALLET_SIGNAL_MIN_WALLETS, WALLET_SIGNAL_WINDOW_MIN, WALLET_MAX_PENDING,
    WALLET_IGNORE_SYMBOLS, WALLET_MAX_BUY_PCT, WALLET_RESET_AVG_PCT,
)

def is_memecoin(coin):
    """False for wrapped coins / stablecoins (WETH, USDC, ...): buying those is not a signal."""
    return str(coin.get("symbol", "")).strip().upper() not in WALLET_IGNORE_SYMBOLS


TRADES_URL = "https://api.geckoterminal.com/api/v2/networks/{}/pools/{}/trades"

GECKO_NETWORK = {"solana": "solana", "base": "base", "bsc": "bsc", "ethereum": "eth"}


####################################
# Trades (GeckoTerminal)
####################################

def _num(value):

    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _time(value):

    if isinstance(value, (int, float)):
        return float(value)

    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def parse_trades(payload, token):
    """GeckoTerminal trades JSON -> [{wallet, kind, price, usd, time, tx}]
    'kind' is from the base token's side: buy = someone bought the token."""

    out = []
    token = str(token).lower()

    for item in (payload or {}).get("data") or []:

        a = item.get("attributes") if isinstance(item, dict) else None
        if not isinstance(a, dict):
            continue

        wallet = a.get("tx_from_address")
        kind = str(a.get("kind", "")).lower()
        when = _time(a.get("block_timestamp"))

        if not wallet or kind not in ("buy", "sell") or when is None:
            continue

        # price of OUR token: it is the "to" side of a buy, the "from" side of a sell
        if str(a.get("to_token_address", "")).lower() == token:
            price = _num(a.get("price_to_in_usd"))
        elif str(a.get("from_token_address", "")).lower() == token:
            price = _num(a.get("price_from_in_usd"))
        else:
            price = _num(a.get("price_to_in_usd") if kind == "buy" else a.get("price_from_in_usd"))

        out.append({"wallet": wallet, "kind": kind, "price": price,
                    "usd": _num(a.get("volume_in_usd")), "time": when,
                    "tx": a.get("tx_hash") or item.get("id")})

    return out


def fetch_trades(chain, pool, get=None):

    network = GECKO_NETWORK.get(chain)
    if not network or not pool:
        return None

    get = get or requests.get
    response = get(TRADES_URL.format(network, pool), timeout=REQUEST_TIMEOUT,
                   headers={"Accept": "application/json"})
    response.raise_for_status()

    return response.json()


####################################
# Wallet book
####################################

class WalletBook:

    def __init__(self, path=WALLET_FILE):

        self.path = path
        data = self._load()
        self.pending = data.get("pending", [])     # buys waiting to be judged
        self.stats = data.get("stats", {})         # wallet -> {n, sum, wins}
        self.bad_prices = 0                        # buys skipped because the price was impossible
        # wallets that only look great because of an impossible price reading: judge them again
        self.reset_wallets = [w for w, s in self.stats.items()
                              if s.get("n") and s["sum"] / s["n"] > WALLET_RESET_AVG_PCT]
        for w in self.reset_wallets:
            del self.stats[w]
        self.bots = set(data.get("bots", []))
        self.firsts = set(data.get("firsts", []))  # "wallet|chain:token" already counted
        self.recent = []                           # (time, wallet, chain, token) for signals
        self.activity = {}                         # wallet -> {token: last buy time}
        self.signalled = set(data.get("signalled", []))
        self.signalled_one = set(data.get("signalled_one", []))   # 1-wallet test

    def _load(self):

        if self.path and os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    data = json.load(f)
                return data if isinstance(data, dict) else {}
            except (OSError, ValueError):
                pass

        return {}

    def save(self):

        if not self.path:
            return

        data = {"pending": self.pending, "stats": self.stats, "bots": sorted(self.bots),
                "firsts": sorted(self.firsts)[-50000:], "signalled": sorted(self.signalled),
                "signalled_one": sorted(self.signalled_one)[-50000:]}
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, self.path)

    # -- 1/2: collect buys ------------------------------------------------

    def add_trades(self, chain, token, pool, trades, now=None):
        """Returns number of new first-buys stored."""

        now = time.time() if now is None else now
        added = 0

        for t in sorted(trades, key=lambda t: t["time"]):

            if t["kind"] != "buy" or t["usd"] < WALLET_MIN_BUY_USD or not t["price"]:
                continue

            wallet = t["wallet"]

            # bot filter: too many different tokens in the last hour
            seen = self.activity.setdefault(wallet, {})
            seen[f"{chain}:{token}"] = t["time"]
            for k in [k for k, v in seen.items() if v < t["time"] - 3600]:
                del seen[k]
            if len(seen) > WALLET_BOT_TOKENS_PER_HOUR:
                self.bots.add(wallet)

            if now - t["time"] <= WALLET_SIGNAL_WINDOW_MIN * 60:
                self.recent.append((t["time"], wallet, chain, token))

            key = f"{wallet}|{chain}:{token}"
            if key in self.firsts:
                continue

            self.firsts.add(key)
            self.pending.append({"wallet": wallet, "chain": chain, "address": token,
                                 "pair_address": pool, "price": t["price"], "time": t["time"]})
            added += 1

        if len(self.pending) > WALLET_MAX_PENDING:
            self.pending = self.pending[-WALLET_MAX_PENDING:]

        cutoff = now - WALLET_SIGNAL_WINDOW_MIN * 60
        self.recent = [r for r in self.recent if r[0] >= cutoff]

        return added

    # -- 3: judge buys ----------------------------------------------------

    def due(self, now=None):

        now = time.time() if now is None else now

        return [p for p in self.pending if now - p["time"] >= WALLET_EVAL_HOURS * 3600]

    def judge(self, prices, now=None, cost=TRADE_COST_PCT):
        """prices: {(chain, address): price now} for due buys. Missing = gone (-100%)."""

        now = time.time() if now is None else now
        due = self.due(now)
        if not due:
            return 0

        done = set()

        for p in due:
            price = prices.get((p["chain"], p["address"]))
            pct = -100.0 if not price else (price / p["price"] - 1) * 100
            done.add(id(p))
            if pct > WALLET_MAX_BUY_PCT:          # bad price reading: don't let it make a wallet "smart"
                self.bad_prices += 1
                continue
            pct = max(pct, -100.0) - cost
            s = self.stats.setdefault(p["wallet"], {"n": 0, "sum": 0.0, "wins": 0})
            s["n"] += 1
            s["sum"] += pct
            s["wins"] += pct > 0

        self.pending = [p for p in self.pending if id(p) not in done]

        return len(done)

    # -- 4: smart wallets -------------------------------------------------

    def is_smart(self, wallet):

        s = self.stats.get(wallet)
        if not s or wallet in self.bots or s["n"] < WALLET_MIN_SCORED_BUYS:
            return False

        return s["sum"] / s["n"] >= WALLET_MIN_AVG_PCT and s["wins"] / s["n"] >= WALLET_MIN_WIN_RATE

    def smart_wallets(self):

        return [w for w in self.stats if self.is_smart(w)]

    # -- 5: signals -------------------------------------------------------

    def signals(self, min_wallets=WALLET_SIGNAL_MIN_WALLETS, seen=None):
        """[(chain, token, [smart wallets])] not signalled before."""

        seen = self.signalled if seen is None else seen

        groups = {}
        for _, wallet, chain, token in self.recent:
            if self.is_smart(wallet):
                groups.setdefault((chain, token), set()).add(wallet)

        out = []
        for (chain, token), wallets in groups.items():
            key = f"{chain}:{token}"
            if len(wallets) >= min_wallets and key not in seen:
                seen.add(key)
                out.append((chain, token, sorted(wallets)))

        return out

    def summary(self):

        if not self.stats and not self.pending:
            return "👛 Wallets: collecting first buys…"

        ready = [(w, s) for w, s in self.stats.items()
                 if s["n"] >= WALLET_MIN_SCORED_BUYS and w not in self.bots]
        text = (f"👛 Wallets: {len(self.stats)} judged · {len(ready)} with {WALLET_MIN_SCORED_BUYS}+ buys · "
                f"{len(self.smart_wallets())} smart · {len(self.bots)} bots ignored · "
                f"{len(self.pending)} buys waiting 1h to be judged")
        if self.reset_wallets or self.bad_prices:
            text += (f"\n   🧹 Bad prices ignored: {self.bad_prices} buys · "
                     f"{len(self.reset_wallets)} wallets with impossible scores are being judged again")

        if ready:
            best = sorted(ready, key=lambda ws: -ws[1]["sum"] / ws[1]["n"])[:3]
            text += "\n   Best wallets so far (need avg ≥ +%g%% and win ≥ %.0f%% to be smart):" % (
                WALLET_MIN_AVG_PCT, WALLET_MIN_WIN_RATE * 100)
            for w, s in best:
                text += (f"\n      {w[:6]}…{w[-4:]}  {s['n']} buys  avg {s['sum'] / s['n']:+.1f}%  "
                         f"win {s['wins'] / s['n']:.0%}")

        return text


####################################
# One cycle (called from the live watch)
####################################

class WalletWatcher:

    def __init__(self, book=None, fetch=fetch_trades, price_lookup=None, pools_per_cycle=None,
                 cycle_seconds=None, limiter=None):

        from config import WALLET_POOLS_PER_CYCLE, WALLET_CYCLE_SECONDS
        from alerts.tracker import dexscreener_prices

        self.book = book or WalletBook()
        self.single = []                # 1-smart-wallet signals from the last cycle
        self.fetch = fetch
        self.price_lookup = price_lookup or dexscreener_prices
        self.pools_per_cycle = pools_per_cycle or WALLET_POOLS_PER_CYCLE
        self.cycle_seconds = WALLET_CYCLE_SECONDS if cycle_seconds is None else cycle_seconds
        self.last_cycle = float("-inf")
        self.sampled = {}        # pool -> last time its trades were read
        self.coins = {}          # (chain, token) -> latest coin snapshot
        self.errors = 0
        if limiter is None:
            from api.gecko_limit import limiter as shared
            limiter = shared
        self.limiter = limiter

    def cycle(self, coins, now=None):
        """Read trades, judge old buys. Returns [(coin, smart wallets)] signals."""

        now = time.time() if now is None else now
        self.single = []                # never replay last cycle's signals on skipped scans

        for c in coins:
            self.coins[(c.get("chain"), c["address"])] = c

        if now - self.last_cycle < self.cycle_seconds:
            return []

        self.last_cycle = now

        # least-recently sampled pools first, busiest first among equals
        candidates = [c for c in coins if c.get("pair_address") and c.get("chain") in GECKO_NETWORK
                      and is_memecoin(c)]
        candidates.sort(key=lambda c: (self.sampled.get(c["pair_address"], float("-inf")), -c.get("volume_1h", 0)))

        from api.gecko_limit import is_rate_limited

        for c in candidates[:self.pools_per_cycle]:
            if not self.limiter.take(now):
                break                         # shared GeckoTerminal budget used up
            self.sampled[c["pair_address"]] = now
            try:
                payload = self.fetch(c["chain"], c["pair_address"])
            except Exception as error:
                self.errors += 1
                if is_rate_limited(error):
                    self.limiter.cooldown(now)
                    break
                continue
            self.book.add_trades(c["chain"], c["address"], c["pair_address"],
                                 parse_trades(payload, c["address"]), now)

        due = self.book.due(now)
        if due:
            try:
                wanted = {(p["chain"], p["address"]): p for p in due}
                prices = self.price_lookup(list(wanted.values()))
                self.book.judge(prices, now)
            except Exception:
                pass          # unknown is not gone: try again next cycle

        out = []
        for chain, token, wallets in self.book.signals():
            coin = self.coins.get((chain, token))
            if coin and is_memecoin(coin):
                out.append((coin, wallets))

        # silent test: does copying just ONE smart wallet already make money?
        for chain, token, wallets in self.book.signals(1, self.book.signalled_one):
            coin = self.coins.get((chain, token))
            if coin and is_memecoin(coin):
                self.single.append((coin, wallets))

        self.book.save()

        return out
