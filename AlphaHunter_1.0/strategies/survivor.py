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

import time

from config import SURVIVOR, SURVIVOR_LOOSE

RULES = {"survivor": SURVIVOR, "survivor_loose": SURVIVOR_LOOSE}


def age_hours(coin, now=None):

    created = coin.get("pair_created") or 0

    if not created:
        return None

    now = time.time() if now is None else now

    return (now * 1000 - created) / 3_600_000


def blockers(coin, now=None, rules=None):

    R = rules or SURVIVOR
    out = []

    age = age_hours(coin, now)
    if age is None or age < R["min_age_hours"]:
        out.append(f"too new ({'?' if age is None else f'{age:.0f}h'}<{R['min_age_hours']}h)")

    liq = coin["liquidity"]
    if liq < R["min_liquidity"]:
        out.append(f"liq ${liq / 1000:.0f}K<${R['min_liquidity'] // 1000}K")

    mcap = coin.get("market_cap") or coin["fdv"]
    if not (R["min_mcap"] <= mcap <= R["max_mcap"]):
        out.append(f"mcap ${mcap / 1e6:.2f}M out of range")

    if mcap and liq / mcap < R["min_depth"]:
        out.append(f"thin pool ({liq / mcap:.0%} of mcap)")

    if coin["volume"] < R["min_volume_24h"]:
        out.append(f"vol24h ${coin['volume'] / 1000:.0f}K")

    buys, sells = coin["buys_1h"], coin["sells_1h"]
    if buys + sells < R["min_trades_1h"]:
        out.append(f"only {buys + sells} trades/1h")

    if buys <= sells * R["min_buy_ratio_1h"]:
        out.append(f"selling {buys}/{sells}")

    lo, hi = R["change_1h"]
    if not (lo <= coin["price_change_1h"] <= hi):
        out.append(f"1h {coin['price_change_1h']:+.0f}% not in {lo}..{hi}%")

    lo, hi = R["change_24h"]
    if not (lo <= coin["price_change_24h"] <= hi):
        out.append(f"24h {coin['price_change_24h']:+.0f}% not in {lo}..{hi}%")

    if coin["price_change_5m"] < R["min_change_5m"]:
        out.append(f"dropping now {coin['price_change_5m']:+.1f}%")

    return out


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
