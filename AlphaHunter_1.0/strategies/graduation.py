"""
=========================================
GRADUATION strategy (silent paper test, Jan 2027)
=========================================

A pump.fun coin "graduates" when its bonding curve fills: its liquidity moves
to a real pool (PumpSwap, or Raydium for older ones). That is a NEW kind of
signal for this bot: a fresh, real pool of a coin that already attracted enough
buyers to fill the curve. Many still dump right after; this test measures it.

Candidates come from GeckoTerminal's PumpSwap pools, newest and busiest
(api/geckoterminal.py new_pool_addresses); market data from DexScreener.
Rules: config.GRADUATION.
"""

import time

from config import GRADUATION


def is_pump_mint(coin):
    return str(coin.get("address", "")).endswith("pump")


def pool_age_minutes(coin, now=None):
    created = coin.get("pair_created") or 0
    if not created:
        return None
    now = time.time() if now is None else now
    return (now * 1000 - created) / 60_000


def blockers(coin, now=None, rules=None):
    """Why a coin is NOT a fresh graduation (empty list = qualifies)."""

    R = rules or GRADUATION
    out = []

    if coin.get("chain") != "solana":
        out.append("not solana")
    # PumpSwap pools are where pump.fun coins graduate to (many mints don't end in "pump");
    # older graduations went to Raydium: accept those only for ...pump mints
    dex = str(coin.get("dex") or "").lower()
    if "pumpswap" in dex:
        pass
    elif any(d in dex for d in R["dexes"]) and is_pump_mint(coin):
        pass
    else:
        out.append(f"not a graduated pump.fun pool ({dex or '?'})")

    age = pool_age_minutes(coin, now)
    if age is None or age > R["max_pool_age_minutes"]:
        out.append(f"pool not fresh ({'?' if age is None else f'{age:.0f}m'}>{R['max_pool_age_minutes']}m)")

    if coin["liquidity"] < R["min_liquidity"]:
        out.append(f"liq ${coin['liquidity'] / 1000:.0f}K<${R['min_liquidity'] // 1000}K")

    if coin["buys_1h"] + coin["sells_1h"] < R["min_trades_1h"]:
        out.append(f"only {coin['buys_1h'] + coin['sells_1h']} trades/1h")

    if coin["price_change_5m"] < R["min_change_5m"]:
        out.append(f"dumping now {coin['price_change_5m']:+.0f}%")

    return out
