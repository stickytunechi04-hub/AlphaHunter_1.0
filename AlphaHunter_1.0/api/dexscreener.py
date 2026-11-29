"""
=========================================
AlphaHunter DexScreener API
=========================================
"""

import requests

from config import REQUEST_TIMEOUT

DISCOVERY_URL = "https://api.dexscreener.com/token-profiles/latest/v1"
MARKET_URL = "https://api.dexscreener.com/latest/dex/tokens/{}"


def latest_profiles():

    print("Loading DexScreener...")

    response = requests.get(DISCOVERY_URL, timeout=REQUEST_TIMEOUT)

    response.raise_for_status()

    profiles = response.json()

    print(f"Latest Profiles: {len(profiles)}")

    return profiles


def market_data(token_addresses):
    """
    Fetch pairs for one address or a list of addresses.
    DexScreener accepts up to 30 comma-separated addresses per call.
    """

    if isinstance(token_addresses, (list, tuple)):
        token_addresses = ",".join(token_addresses)

    url = MARKET_URL.format(token_addresses)

    response = requests.get(url, timeout=REQUEST_TIMEOUT)

    response.raise_for_status()

    data = response.json()

    return data.get("pairs") or []
