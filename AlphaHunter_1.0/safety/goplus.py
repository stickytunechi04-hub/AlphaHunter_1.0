"""
=========================================
GoPlus token security (EVM chains) — https://gopluslabs.io
=========================================

Free public API, no key:
  GET /api/v1/token_security/{chain_id}?contract_addresses={address}

Values come back as strings ("0"/"1", "0.05"). Parsed defensively.
Verify live with:
    python main.py --check-token bsc <ADDRESS> --raw
"""

import requests

from config import REQUEST_TIMEOUT, GOPLUS_MAX_TAX, GOPLUS_MAX_TOP10_PCT

URL = "https://api.gopluslabs.io/api/v1/token_security/{}"

# DexScreener chainId -> GoPlus chain id
CHAIN_IDS = {
    "ethereum": "1",
    "bsc": "56",
    "base": "8453",
    "arbitrum": "42161",
    "polygon": "137",
    "avalanche": "43114",
    "optimism": "10",
}


def supports(chain):

    return chain in CHAIN_IDS


def fetch(chain, address):

    response = requests.get(
        URL.format(CHAIN_IDS[chain]),
        params={"contract_addresses": address},
        timeout=(REQUEST_TIMEOUT, 30),
    )

    response.raise_for_status()

    data = response.json()

    result = data.get("result") or {}

    # keyed by (usually lowercase) address
    return result.get(address.lower()) or result.get(address) or (
        next(iter(result.values())) if len(result) == 1 else None
    )


def _flag(info, key):

    return str(info.get(key, "")).strip() == "1"


def _num(value, default=0.0):

    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def evaluate(info):
    """-> (safe: bool, reasons: [str], note: str)"""

    if not isinstance(info, dict) or not info:
        return False, ["GoPlus: token not found / no data yet"], ""

    reasons = []

    checks = [
        ("is_honeypot", "HONEYPOT (cannot sell)"),
        ("cannot_sell_all", "cannot sell all tokens"),
        ("owner_change_balance", "owner can change balances"),
        ("hidden_owner", "hidden owner"),
        ("selfdestruct", "contract can self-destruct"),
        ("transfer_pausable", "transfers can be paused"),
        ("is_blacklisted", "has blacklist function"),
        ("slippage_modifiable", "owner can change tax"),
    ]

    for key, text in checks:
        if _flag(info, key):
            reasons.append(text)

    if str(info.get("is_open_source", "")).strip() == "0":
        reasons.append("contract not verified (closed source)")

    buy_tax = _num(info.get("buy_tax"))
    sell_tax = _num(info.get("sell_tax"))

    if buy_tax > GOPLUS_MAX_TAX or sell_tax > GOPLUS_MAX_TAX:
        reasons.append(f"high tax buy {buy_tax:.0%} / sell {sell_tax:.0%}")

    holders = info.get("holders") if isinstance(info.get("holders"), list) else []

    top10 = sum(
        _num(h.get("percent"))
        for h in holders[:10]
        if isinstance(h, dict)
        and str(h.get("is_contract", "0")) != "1"
        and str(h.get("is_locked", "0")) != "1"
    )

    if top10 > GOPLUS_MAX_TOP10_PCT:
        reasons.append(f"top-10 wallets hold {top10:.0%}")

    lp = info.get("lp_holders") if isinstance(info.get("lp_holders"), list) else []

    lp_locked = sum(
        _num(h.get("percent"))
        for h in lp
        if isinstance(h, dict) and (
            str(h.get("is_locked", "0")) == "1"
            or "dead" in str(h.get("tag", "")).lower()
            or str(h.get("address", "")).lower().startswith("0x000000000000000000000000000000000000dead")
        )
    )

    note = f"🛡 GoPlus OK (tax {buy_tax:.0%}/{sell_tax:.0%}, top10 {top10:.0%}"
    note += f", LP locked {lp_locked:.0%})" if lp else ")"

    return not reasons, reasons, note
