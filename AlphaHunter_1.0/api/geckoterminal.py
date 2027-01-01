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

from config import (REQUEST_TIMEOUT, GECKO_NETWORKS, GECKO_REFRESH_SECONDS,
                    GECKO_TRENDING_PAGES, GECKO_TOP_POOL_PAGES)

URL = "https://api.geckoterminal.com/api/v2/networks/{}/trending_pools"
TOP_URL = "https://api.geckoterminal.com/api/v2/networks/{}/pools?sort=h24_volume_usd_desc"


def source_urls(networks=None):
    """Every list we read: trending pages, then busiest-by-volume pages, per network."""

    urls = []
    for network in networks or GECKO_NETWORKS:
        for page in range(1, GECKO_TRENDING_PAGES + 1):
            urls.append(URL.format(network) + ("" if page == 1 else f"?page={page}"))
        for page in range(1, GECKO_TOP_POOL_PAGES + 1):
            urls.append(TOP_URL.format(network) + ("" if page == 1 else f"&page={page}"))
    return urls

_lists = {}        # url -> {"time": fetched at, "addresses": [...], "retry": time}
_errors = {}       # last error kind per url, for the console line


def token_address(pool):
    """Extract the base token address from a GeckoTerminal pool object."""

    try:
        token_id = pool["relationships"]["base_token"]["data"]["id"]
    except (KeyError, TypeError):
        return None

    if not isinstance(token_id, str) or "_" not in token_id:
        return None

    return token_id.split("_", 1)[1] or None


NEW_POOLS_URL = "https://api.geckoterminal.com/api/v2/networks/solana/new_pools"
PUMPSWAP_BUSY_URL = "https://api.geckoterminal.com/api/v2/networks/solana/dexes/pumpswap/pools?sort=h24_tx_count_desc"
_new = {"retry": float("-inf"), "page": 0, "pages": {}}


def graduation_urls():
    from config import GRAD_PUMPSWAP_PAGES
    return [NEW_POOLS_URL] + [PUMPSWAP_BUSY_URL + ("" if n == 1 else f"&page={n}")
                              for n in range(1, GRAD_PUMPSWAP_PAGES + 1)]


def _dex(pool):
    try:
        return pool["relationships"]["dex"]["data"]["id"]
    except (KeyError, TypeError):
        return ""


def new_pool_addresses(now=None, get=None):
    """Coins with a PumpSwap pool (= pump.fun graduations), for the graduation test:
    the newest Solana pools that are on PumpSwap, plus the busiest PumpSwap pools
    (fresh graduations trade the most). One list per call, each every GRAD_REFRESH_SECONDS.
    The strategy checks pool age and size with DexScreener data."""

    from config import GRAD_REFRESH_SECONDS
    from api.gecko_limit import limiter, is_rate_limited

    now = time.time() if now is None else now
    get = get or requests.get
    urls = graduation_urls()
    pages = _new.setdefault("pages", {})
    i = _new["page"] % len(urls)
    url = urls[i]

    if (now - pages.get(url, {}).get("time", float("-inf")) >= GRAD_REFRESH_SECONDS
            and now >= _new["retry"] and limiter.take(now)):
        try:
            response = get(url, timeout=REQUEST_TIMEOUT, headers={"Accept": "application/json"})
            response.raise_for_status()
            found = []
            for pool in response.json().get("data") or []:
                if url == NEW_POOLS_URL and _dex(pool) != "pumpswap":
                    continue                      # bonding-curve / other pools: not graduated
                address = token_address(pool)
                if address and address not in found:
                    found.append(address)
            pages[url] = {"time": now, "addresses": found}
            _new["page"] = i + 1
        except Exception as error:
            _new["retry"] = now + 60
            if is_rate_limited(error):
                limiter.cooldown(now)
    elif now - pages.get(url, {}).get("time", float("-inf")) < GRAD_REFRESH_SECONDS:
        _new["page"] = i + 1

    out = []
    for u in urls:
        for address in pages.get(u, {}).get("addresses", []):
            if address not in out:
                out.append(address)
    return out


def _error_kind(error):

    response = getattr(error, "response", None)
    if response is not None and getattr(response, "status_code", None):
        return str(response.status_code)
    return error.__class__.__name__


def trending_addresses(now=None, get=None, per_call=None):
    """Token addresses from trending + top pools on GECKO_NETWORKS.

    Spread out to avoid rate limits: each call refreshes at most `per_call`
    stale lists (oldest first); failed lists are retried a minute later.
    Returns every address currently known from all lists."""

    from config import GECKO_LISTS_PER_SCAN

    now = time.time() if now is None else now
    get = get or requests.get
    per_call = GECKO_LISTS_PER_SCAN if per_call is None else per_call
    urls = source_urls()

    stale = [u for u in urls
             if now - _lists.get(u, {}).get("time", float("-inf")) >= GECKO_REFRESH_SECONDS
             and now >= _lists.get(u, {}).get("retry", float("-inf"))]
    stale.sort(key=lambda u: _lists.get(u, {}).get("time", float("-inf")))

    from api.gecko_limit import limiter, is_rate_limited

    fetched = 0
    for url in stale[:per_call]:
        if not limiter.take(now):
            break
        entry = _lists.setdefault(url, {"addresses": []})
        try:
            response = get(url, timeout=REQUEST_TIMEOUT, headers={"Accept": "application/json"})
            response.raise_for_status()
            pools = response.json().get("data") or []
        except Exception as error:
            _errors[url] = _error_kind(error)
            entry["retry"] = now + 60
            if is_rate_limited(error):
                limiter.cooldown(now)
                break
            continue
        found = []
        for pool in pools:
            address = token_address(pool)
            if address and address not in found:
                found.append(address)
        entry.update(time=now, addresses=found, retry=float("-inf"))
        _errors.pop(url, None)
        fetched += 1

    addresses = []
    for url in urls:
        for address in _lists.get(url, {}).get("addresses", []):
            if address not in addresses:
                addresses.append(address)

    ok = sum(1 for u in urls if _lists.get(u, {}).get("addresses"))
    line = f"GeckoTerminal trending + top pools: {len(addresses)} tokens from {ok}/{len(urls)} lists"
    if _errors:
        kinds = {}
        for kind in _errors.values():
            kinds[kind] = kinds.get(kind, 0) + 1
        line += " (retrying: " + ", ".join(f"{n}× {k}" for k, n in kinds.items()) + ")"
    print(line)

    return addresses
