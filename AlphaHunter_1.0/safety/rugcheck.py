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

from config import REQUEST_TIMEOUT, RUGCHECK_BLOCK_WARN_WORDS

URL = "https://api.rugcheck.xyz/v1/tokens/{}/report"


def fetch(mint):

    response = requests.get(URL.format(mint), timeout=(REQUEST_TIMEOUT, 30))

    response.raise_for_status()

    return response.json()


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

    score = report.get("score_normalised", report.get("score"))

    note_parts = [f"score {score}"] if score is not None else []
    if isinstance(insiders, (int, float)) and insiders > 0:
        note_parts.append(f"{int(insiders)} insider wallets")
    if not reasons:
        warn_names = [str(r.get("name")) for r in risks
                      if isinstance(r, dict) and str(r.get("level", "")).lower() == "warn"]
        if warn_names:
            note_parts.append("warn: " + ", ".join(warn_names[:3]))

    note = "🛡 RugCheck OK" + (f" ({'; '.join(note_parts)})" if note_parts else "")

    return not reasons, reasons, note
