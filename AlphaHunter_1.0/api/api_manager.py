"""
=========================================
AlphaHunter API Manager
=========================================
"""

from api.dexscreener import latest_profiles, market_data
from api.geckoterminal import trending_addresses
from config import MAX_PAIRS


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

    ########################################
    # Batched market lookups
    ########################################

    all_pairs = []

    for i in range(0, len(addresses), MAX_PAIRS):

        batch = addresses[i:i + MAX_PAIRS]

        try:
            all_pairs.extend(market_data(batch))

        except Exception as error:
            print(f"⚠ Batch {i // MAX_PAIRS + 1} failed: {error}")
            continue

    print(f"Downloaded {len(all_pairs)} market pairs")

    return all_pairs
