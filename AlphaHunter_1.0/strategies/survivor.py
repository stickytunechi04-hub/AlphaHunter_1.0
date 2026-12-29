"""
=========================================
SURVIVOR strategy
=========================================

Only coins that already lived through the rug phase:
old enough, deep liquidity, real trading, a healthy (not vertical)
uptrend, and not dumping right now. Thresholds: config.SURVIVOR.

blockers(coin) -> list of reasons it does NOT qualify (empty = qualifies)
score(coin)    -> 0-100, used only to rank qualifying coins
"""

import re
import time

from config import SURVIVOR, SURVIVOR_LOOSE, SURVIVOR_V2

RULES = {"survivor": SURVIVOR, "survivor_loose": SURVIVOR_LOOSE, "survivor_v2": SURVIVOR_V2}


def age_hours(coin, now=None):

    created = coin.get("pair_created") or 0

    if not created:
        return None

    now = time.time() if now is None else now

    return (now * 1000 - created) / 3_600_000


# Not memecoins: wrapped majors, stablecoins, tokenized stocks. They barely
# move, so after ~3% trading costs they can only lose.
NOT_MEMES = {
    "SOL", "WSOL", "ETH", "WETH", "BTC", "WBTC", "CBBTC", "BNB", "WBNB", "AVAX",
    "WAVAX", "MATIC", "POL", "USDC", "USDT", "DAI", "USDE", "USDS", "FDUSD",
    "PYUSD", "USD1", "EURC", "JITOSOL", "MSOL", "BSOL", "JUPSOL", "STETH",
    "WSTETH", "CBETH", "RETH", "WEETH", "XAUT", "PAXG",
}
TOKENIZED_STOCK = re.compile(r"^[A-Z]{1,6}[cx]$")   # GOOGLc, NVDAc, ANTc, TSLAx ...


def not_a_meme(coin):

    symbol = (coin.get("symbol") or "").strip()

    if symbol.upper() in NOT_MEMES:
        return "wrapped/stablecoin"

    # crvUSD, USDe, cirBTC, wstETH, ... (lowercase prefix = wrapped/staked variant)
    if "USD" in symbol.upper() or re.match(r"^[a-z]{1,6}(BTC|ETH|SOL)$", symbol):
        return "wrapped/stablecoin"

    if TOKENIZED_STOCK.match(symbol):
        return "tokenized stock"

    return None


def swing(coin):
    """Biggest recent move in either direction (1h / 6h / 24h), in %."""

    return max(abs(coin.get(k) or 0) for k in
               ("price_change_1h", "price_change_6h", "price_change_24h"))


def check(coin, now=None, rules=None):
    """[(reason key, readable reason)] — empty list = qualifies."""

    R = rules or SURVIVOR
    out = []

    def no(key, text):
        out.append((key, text))

    kind = not_a_meme(coin)
    if kind:
        no("not a memecoin", kind)

    if R.get("chains") and coin.get("chain") not in R["chains"]:
        no("other chain", f"chain {coin.get('chain')} not in {'/'.join(R['chains'])}")

    age = age_hours(coin, now)
    if age is None or age < R["min_age_hours"]:
        no("too new", f"too new ({'?' if age is None else f'{age:.0f}h'}<{R['min_age_hours']}h)")

    liq = coin["liquidity"]
    if liq < R["min_liquidity"]:
        no("low liquidity", f"liq ${liq / 1000:.0f}K<${R['min_liquidity'] // 1000}K")

    mcap = coin.get("market_cap") or coin["fdv"]
    if not (R["min_mcap"] <= mcap <= R["max_mcap"]):
        no("mcap out of range", f"mcap ${mcap / 1e6:.2f}M out of range")

    if mcap and liq / mcap < R["min_depth"]:
        no("thin pool", f"thin pool ({liq / mcap:.0%} of mcap)")

    if coin["volume"] < R["min_volume_24h"]:
        no("low volume", f"vol24h ${coin['volume'] / 1000:.0f}K")

    turnover = coin["volume"] / max(liq, 1)
    if turnover < R.get("min_turnover", 0):
        no("sleepy (low turnover)", f"sleepy: vol {turnover:.1f}x liq<{R['min_turnover']}x")

    moved = swing(coin)
    if moved < R.get("min_swing", 0):
        no("flat (barely moves)", f"flat: moves {moved:.0f}%<{R['min_swing']}%")

    buys, sells = coin["buys_1h"], coin["sells_1h"]
    if buys + sells < R["min_trades_1h"]:
        no("few trades", f"only {buys + sells} trades/1h")

    if buys <= sells * R["min_buy_ratio_1h"]:
        no("more selling", f"selling {buys}/{sells}")

    lo, hi = R["change_1h"]
    if not (lo <= coin["price_change_1h"] <= hi):
        no("1h move out of range", f"1h {coin['price_change_1h']:+.0f}% not in {lo}..{hi}%")

    lo, hi = R["change_24h"]
    if not (lo <= coin["price_change_24h"] <= hi):
        no("24h move out of range", f"24h {coin['price_change_24h']:+.0f}% not in {lo}..{hi}%")

    if coin["price_change_5m"] < R["min_change_5m"]:
        no("dropping now", f"dropping now {coin['price_change_5m']:+.1f}%")

    return out


def blockers(coin, now=None, rules=None):

    return [text for _, text in check(coin, now, rules)]


class RejectionStats:
    """Counts why coins fail the survivor rules, for a periodic console summary."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.scans = 0
        self.coins = 0
        self.passed = 0
        self.reasons = {}          # key -> coins failing it
        self.only = {}             # key -> coins failing ONLY that rule (near misses)
        self.near = {}             # key -> example symbols

    def add(self, coins, now=None, rules=None):

        self.scans += 1

        for coin in coins:
            keys = sorted({k for k, _ in check(coin, now, rules)})
            self.coins += 1
            if not keys:
                self.passed += 1
            for k in keys:
                self.reasons[k] = self.reasons.get(k, 0) + 1
            if len(keys) == 1:
                k = keys[0]
                self.only[k] = self.only.get(k, 0) + 1
                names = self.near.setdefault(k, [])
                if coin["symbol"] not in names and len(names) < 3:
                    names.append(coin["symbol"])

    def summary(self, label):

        if not self.coins:
            return f"{label}: no coins seen yet"

        top = sorted(self.reasons.items(), key=lambda kv: -kv[1])[:5]
        lines = [f"{label} — why coins were rejected ({self.scans} scans, "
                 f"{self.coins} coin checks, {self.passed} passed):"]
        lines += [f"      {k:<22} {n / self.coins:>4.0%}" for k, n in top]
        if self.only:
            near = ", ".join(f"{k} ×{n} ({'/'.join(self.near[k])})"
                             for k, n in sorted(self.only.items(), key=lambda kv: -kv[1])[:4])
            lines.append(f"      near misses (failed 1 rule only): {near}")
        return "\n".join(lines)


def score(coin, now=None):
    """Rank qualifying coins: steady trend, strong buying, deep pool, high activity."""

    points = 0.0

    # trend quality: reward 1h in the sweet spot 8-25%
    h1 = coin["price_change_1h"]
    points += 25 if 8 <= h1 <= 25 else 15 if 3 <= h1 <= 40 else 0

    # buy pressure (1h)
    ratio = coin["buys_1h"] / max(coin["sells_1h"], 1)
    points += min((ratio - 1) * 25, 25)

    # depth: liquidity relative to market cap
    mcap = coin.get("market_cap") or coin["fdv"] or 1
    points += min(coin["liquidity"] / mcap / 0.20 * 20, 20)

    # activity: volume vs liquidity (turnover)
    points += min(coin["volume"] / max(coin["liquidity"], 1) / 3 * 15, 15)

    # survived longer = more trust (cap at 30 days)
    age = age_hours(coin, now) or 0
    points += min(age / (24 * 30) * 15, 15)

    return round(max(0, min(points, 100)))
