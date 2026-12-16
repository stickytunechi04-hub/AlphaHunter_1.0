"""
=========================================
AlphaHunter DexScreener API
=========================================
"""

import requests

from config import REQUEST_TIMEOUT, DISCOVERY_URLS

# one reused connection pool: much faster than a new TLS handshake per call (VPN/WARP)
session = requests.Session()
session.mount("https://", requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=8))

MARKET_URL = "https://api.dexscreener.com/latest/dex/tokens/{}"


def latest_profiles():
    """
    Pull new / boosted / trending tokens from every discovery feed.
    One broken feed doesn't stop the scan; if ALL fail, raise.
    """

    print("Loading DexScreener...")

    profiles = []
    errors = []

    for url in DISCOVERY_URLS:

        try:
            response = session.get(url, timeout=REQUEST_TIMEOUT)
            response.raise_for_status()
            data = response.json()

        except (requests.RequestException, ValueError) as error:
            errors.append(error)
            continue

        if isinstance(data, list):
            profiles.extend(p for p in data if isinstance(p, dict))

    if errors and not profiles:
        raise errors[0]

    print(f"Discovered {len(profiles)} token entries from {len(DISCOVERY_URLS) - len(errors)} feeds")

    return profiles


def market_data(token_addresses):
    """
    Fetch pairs for one address or a list of addresses.
    DexScreener accepts up to 30 comma-separated addresses per call.
    """

    if isinstance(token_addresses, (list, tuple)):
        token_addresses = ",".join(token_addresses)

    url = MARKET_URL.format(token_addresses)

    response = session.get(url, timeout=REQUEST_TIMEOUT)

    response.raise_for_status()

    data = response.json()

    return data.get("pairs") or []
