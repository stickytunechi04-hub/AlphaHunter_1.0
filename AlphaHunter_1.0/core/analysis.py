"""
==========================================
ALPHA HUNTER
NORMALIZATION ENGINE
==========================================
"""

from core.utils import to_float, to_int, as_dict, as_list


def normalize_pair(pair):

    base = as_dict(pair.get("baseToken"))

    liquidity = as_dict(pair.get("liquidity"))

    volume = as_dict(pair.get("volume"))

    price_change = as_dict(pair.get("priceChange"))

    txns = as_dict(pair.get("txns"))

    m5 = as_dict(txns.get("m5"))

    h1 = as_dict(txns.get("h1"))

    h24 = as_dict(txns.get("h24"))

    boosts = as_dict(pair.get("boosts"))

    info = as_dict(pair.get("info"))

    websites = as_list(info.get("websites"))

    socials = as_list(info.get("socials"))

    website = ""
    twitter = ""
    telegram = ""

    if websites and isinstance(websites[0], dict):
        website = websites[0].get("url", "") or ""

    for social in socials:

        if not isinstance(social, dict):
            continue

        if social.get("type") == "twitter":
            twitter = social.get("url", "") or ""

        elif social.get("type") == "telegram":
            telegram = social.get("url", "") or ""

    return {

        # Identity
        "address": base.get("address", "") or "",
        "symbol": base.get("symbol", "") or "",
        "name": base.get("name", "") or "",
        "chain": pair.get("chainId", "") or "",
        "dex": pair.get("dexId", "") or "",

        # Price
        "price": to_float(pair.get("priceUsd")),

        # Market
        "liquidity": to_float(liquidity.get("usd")),
        "volume": to_float(volume.get("h24")),
        "volume_1h": to_float(volume.get("h1")),
        "volume_6h": to_float(volume.get("h6")),
        "fdv": to_float(pair.get("fdv")),
        "market_cap": to_float(pair.get("marketCap")),

        # Age
        "pair_created": to_int(pair.get("pairCreatedAt")),

        # Price movement
        "price_change_5m": to_float(price_change.get("m5")),
        "price_change_1h": to_float(price_change.get("h1")),
        "price_change_6h": to_float(price_change.get("h6")),
        "price_change_24h": to_float(price_change.get("h24")),

        # Transactions
        "buys_5m": to_int(m5.get("buys")),
        "sells_5m": to_int(m5.get("sells")),

        "buys_1h": to_int(h1.get("buys")),
        "sells_1h": to_int(h1.get("sells")),

        "buys_24h": to_int(h24.get("buys")),
        "sells_24h": to_int(h24.get("sells")),

        # Dex boosts
        "boosts": to_int(boosts.get("active")),

        # Narrative Intelligence
        "website": website,
        "twitter": twitter,
        "telegram": telegram,
        "image": info.get("imageUrl", "") or "",

        # Link
        "url": pair.get("url", "") or "",
        "pair_address": pair.get("pairAddress", "") or ""
    }


def best_pairs(coins):
    """
    A token can trade in many pools. Keep only the deepest
    (highest liquidity) pool per token address.
    """

    best = {}

    for coin in coins:

        address = coin.get("address")

        if not address:
            continue

        current = best.get(address)

        if current is None or coin["liquidity"] > current["liquidity"]:
            best[address] = coin

    return list(best.values())
