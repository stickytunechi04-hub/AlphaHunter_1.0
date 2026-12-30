"""
=========================================
RugCheck (Solana) — https://rugcheck.xyz
=========================================

Free public API, no key:  GET /v1/tokens/{mint}/report

Parsed defensively: unknown or missing fields never crash,
they just aren't used. Verify live with:
    python main.py --check-token solana <MINT> --raw
"""

import requests

from config import (
    REQUEST_TIMEOUT,
    RUGCHECK_BLOCK_WARN_WORDS,
    RUGCHECK_MAX_INSIDER_PCT,
    RUGCHECK_MAX_TOP10_PCT,
)

URL = "https://api.rugcheck.xyz/v1/tokens/{}/report"


def fetch(mint):

    response = requests.get(URL.format(mint), timeout=(REQUEST_TIMEOUT, 30))

    response.raise_for_status()

    return response.json()


def _num(value):

    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def insider_pct(report, token):
    """% of supply currently held by linked insider wallet networks."""

    supply = _num(token.get("supply"))
    networks = report.get("insiderNetworks")

    if not supply or not isinstance(networks, list):
        return None

    held = sum(_num(n.get("currentHolding")) for n in networks if isinstance(n, dict))

    return held / supply * 100


def top10_pct(report):
    """% held by the 10 largest wallets, excluding pools, LP vaults and lockers."""

    holders = report.get("topHolders")

    if not isinstance(holders, list):
        return None

    excluded = set()

    def add(value):
        # fields may be plain address strings OR nested account objects
        if isinstance(value, str) and value:
            excluded.add(value)
        elif isinstance(value, dict):
            for key in ("pubkey", "address", "owner", "mint"):
                if isinstance(value.get(key), str) and value[key]:
                    excluded.add(value[key])

    for market in report.get("markets") or []:
        if isinstance(market, dict):
            for key in ("pubkey", "liquidityA", "liquidityB", "liquidityAAccount",
                        "liquidityBAccount", "lp"):
                add(market.get(key))

    known = report.get("knownAccounts") if isinstance(report.get("knownAccounts"), dict) else {}

    for address, info in known.items():
        if isinstance(info, dict) and str(info.get("type", "")).upper() in ("AMM", "LOCKER"):
            add(address)

    def key(value):
        return value if isinstance(value, str) else None

    real = [
        h for h in holders
        if isinstance(h, dict)
        and key(h.get("address")) not in excluded
        and key(h.get("owner")) not in excluded
    ]

    return sum(_num(h.get("pct")) for h in real[:10])


def evaluate(report):
    """-> (safe: bool, reasons: [str], note: str)"""

    if not isinstance(report, dict):
        return False, ["RugCheck: unreadable report"], ""

    reasons = []

    if report.get("rugged") is True:
        reasons.append("RugCheck: marked RUGGED")

    token = report.get("token") if isinstance(report.get("token"), dict) else {}

    if report.get("mintAuthority") or token.get("mintAuthority"):
        reasons.append("mint authority active (dev can print tokens)")

    if report.get("freezeAuthority") or token.get("freezeAuthority"):
        reasons.append("freeze authority active (dev can freeze wallets)")

    risks = report.get("risks") if isinstance(report.get("risks"), list) else []

    for risk in risks:

        if not isinstance(risk, dict):
            continue

        name = str(risk.get("name", "risk"))
        level = str(risk.get("level", "")).lower()
        value = risk.get("value")
        label = f"{name} {value}".strip() if value not in (None, "") else name

        if level == "danger":
            reasons.append(f"RugCheck danger: {label}")

        elif level == "warn" and any(w in name.lower() for w in RUGCHECK_BLOCK_WARN_WORDS):
            reasons.append(f"RugCheck warn: {label}")

    insiders = report.get("graphInsidersDetected")

    held_by_insiders = insider_pct(report, token)
    if held_by_insiders is not None and held_by_insiders > RUGCHECK_MAX_INSIDER_PCT:
        reasons.append(f"insider wallet networks hold {held_by_insiders:.0f}% of supply")

    top10 = top10_pct(report)
    if top10 is not None and top10 > RUGCHECK_MAX_TOP10_PCT:
        reasons.append(f"top-10 wallets hold {top10:.0f}% (excl. pools)")

    score = report.get("score_normalised", report.get("score"))

    note_parts = [f"score {score}"] if score is not None else []
    if held_by_insiders is not None:
        note_parts.append(f"insiders {held_by_insiders:.0f}%")
    if top10 is not None:
        note_parts.append(f"top10 {top10:.0f}%")
    if isinstance(insiders, (int, float)) and insiders > 0:
        note_parts.append(f"{int(insiders)} insider wallets")
    if not reasons:
        warn_names = [str(r.get("name")) for r in risks
                      if isinstance(r, dict) and str(r.get("level", "")).lower() == "warn"]
        if warn_names:
            note_parts.append("warn: " + ", ".join(warn_names[:3]))

    note = "🛡 RugCheck OK" + (f" ({'; '.join(note_parts)})" if note_parts else "")

    return not reasons, reasons, note
