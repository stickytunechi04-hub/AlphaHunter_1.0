"""
=========================================
GeckoTerminal discovery (free, no key)
=========================================

Trending pools per network include OLDER coins that are moving,
unlike DexScreener's feeds which are mostly brand-new launches.
We only take token addresses from here; market data still comes
from DexScreener so every coin is normalized the same way.

  GET https://api.geckoterminal.com/api/v2/networks/{network}/trending_pools
  pool.relationships.base_token.data.id == "<network>_<token address>"
"""

import time

import requests

from config import REQUEST_TIMEOUT, GECKO_NETWORKS, GECKO_REFRESH_SECONDS

URL = "https://api.geckoterminal.com/api/v2/networks/{}/trending_pools"

_cache = {"time": 0.0, "addresses": []}


def token_address(pool):
    """Extract the base token address from a GeckoTerminal pool object."""

    try:
        token_id = pool["relationships"]["base_token"]["data"]["id"]
    except (KeyError, TypeError):
        return None

    if not isinstance(token_id, str) or "_" not in token_id:
        return None

    return token_id.split("_", 1)[1] or None


def trending_addresses(now=None, get=None):
    """Token addresses from trending pools on GECKO_NETWORKS (cached)."""

    now = time.time() if now is None else now
    get = get or requests.get

    if now - _cache["time"] < GECKO_REFRESH_SECONDS:
        return list(_cache["addresses"])

    addresses = []
    failed = 0

    for network in GECKO_NETWORKS:

        try:
            response = get(URL.format(network), timeout=REQUEST_TIMEOUT,
                           headers={"Accept": "application/json"})
            response.raise_for_status()
            pools = response.json().get("data") or []
        except Exception:
            failed += 1
            continue

        for pool in pools:
            address = token_address(pool)
            if address and address not in addresses:
                addresses.append(address)

    if failed < len(GECKO_NETWORKS):     # keep the old list if everything failed
        _cache["time"] = now
        _cache["addresses"] = addresses

    print(f"GeckoTerminal trending: {len(addresses)} tokens"
          + (f" ({failed} networks failed)" if failed else ""))

    return list(_cache["addresses"])
