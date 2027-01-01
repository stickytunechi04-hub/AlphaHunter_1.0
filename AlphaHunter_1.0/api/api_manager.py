"""
=========================================
AlphaHunter API Manager
=========================================
"""

from api.dexscreener import latest_profiles, market_data
from api.geckoterminal import new_pool_addresses, trending_addresses
from config import MAX_PAIRS

MARKET_WORKERS = 4


def fetch_pairs():

    profiles = latest_profiles()

    ########################################
    # Unique token addresses (keep order)
    ########################################

    addresses = []
    seen = set()

    for profile in profiles:

        address = profile.get("tokenAddress")

        if not address or address in seen:
            continue

        seen.add(address)
        addresses.append(address)

    ########################################
    # GeckoTerminal trending (older coins that are moving)
    ########################################

    try:
        for address in trending_addresses():
            if address not in seen:
                seen.add(address)
                addresses.append(address)
    except Exception as error:
        print(f"⚠ GeckoTerminal skipped: {error}")

    # newest Solana pools: pump.fun graduations (silent graduation test)
    try:
        fresh = [a for a in new_pool_addresses() if a not in seen]
        seen.update(fresh)
        addresses += fresh
        if fresh:
            print(f"GeckoTerminal new pools: {len(fresh)} pump.fun coins")
    except Exception as error:
        print(f"⚠ GeckoTerminal new pools skipped: {error}")

    ########################################
    # Batched market lookups
    ########################################

    all_pairs = []
    batches = [addresses[i:i + MAX_PAIRS] for i in range(0, len(addresses), MAX_PAIRS)]

    def fetch(batch):
        try:
            return market_data(batch)
        except Exception as error:
            print(f"⚠ Market batch failed: {error}")
            return []

    # a few lookups at once (DexScreener allows ~300/min): a scan is several times faster
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=MARKET_WORKERS) as pool:
        for pairs in pool.map(fetch, batches):          # keeps the original order
            all_pairs.extend(pairs)

    print(f"Downloaded {len(all_pairs)} market pairs")

    return all_pairs
