"""
=========================================
Coin checker  (/check in Telegram, --check-coin in the console)
=========================================

Paste any token address -> one safety report:
market data, rug / honeypot check, insiders, top holders, copycat names,
earlier blocks, and whether it fits the Survivor rules.

The verdict is never "safe" — only "no red flags found". A clean report
lowers the odds of a rug; it doesn't remove them.
"""

import html
import json
import os
import re
import time

import requests

from config import REQUEST_TIMEOUT, SAFETY_BLOCKED_FILE

SEARCH_URL = "https://api.dexscreener.com/latest/dex/search?q={}"

SOLANA_ADDRESS = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
EVM_ADDRESS = re.compile(r"^0x[0-9a-fA-F]{40}$")


def looks_like_address(text):

    text = (text or "").strip()

    return bool(SOLANA_ADDRESS.match(text) or EVM_ADDRESS.match(text))


COPY_WINDOW_DAYS = 7


def search_copies(symbol, get=None):
    """Tokens with exactly this symbol on DexScreener:
    {(chain, address lower): {"created": ms, "liquidity": usd}} (best pool per token)."""

    get = get or requests.get
    r = get(SEARCH_URL.format(requests.utils.quote(symbol)), timeout=REQUEST_TIMEOUT)
    r.raise_for_status()
    tokens = {}
    for pair in r.json().get("pairs") or []:
        base = pair.get("baseToken") or {}
        if str(base.get("symbol", "")).strip().upper() != symbol.strip().upper() or not base.get("address"):
            continue
        key = (pair.get("chainId"), base["address"].lower())
        liq = ((pair.get("liquidity") or {}).get("usd")) or 0
        created = pair.get("pairCreatedAt") or 0
        old = tokens.get(key)
        if old is None or liq > old["liquidity"]:
            tokens[key] = {"created": created, "liquidity": liq}
    return tokens


def copy_summary(tokens, chain, address, now):
    """-> (recent same-chain tokens incl. this one, all-time count, is this the biggest of the recent ones)"""

    me = (chain, address.lower())
    cutoff = (now - COPY_WINDOW_DAYS * 86400) * 1000
    recent = {k: v for k, v in tokens.items()
              if k[0] == chain and (k == me or not v["created"] or v["created"] >= cutoff)}
    recent.setdefault(me, {"created": 0, "liquidity": 0})
    biggest = max(recent, key=lambda k: recent[k]["liquidity"])
    return len(recent), len(tokens | {me: None}), biggest == me


def _blocked_before(chain, address, path=SAFETY_BLOCKED_FILE):

    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            blocked = json.load(f)
    except (OSError, ValueError):
        return None
    return blocked.get(f"{chain}:{address}")


def check_coin(address, market=None, safety=None, copies=None, now=None, blocked_file=SAFETY_BLOCKED_FILE):
    """-> report dict (see format_report)."""

    from api.dexscreener import market_data
    from core.analysis import normalize_pair
    from safety.checker import check_raw
    from strategies import survivor

    market = market or market_data
    safety = safety or check_raw
    copies = copies or search_copies
    now = time.time() if now is None else now
    address = address.strip()

    pairs = [normalize_pair(p) for p in market([address])]
    pairs = [c for c in pairs if c["address"].lower() == address.lower()]

    if not pairs:
        return {"found": False, "address": address}

    coin = max(pairs, key=lambda c: c["liquidity"])
    chain = coin["chain"]
    report = {"found": True, "address": coin["address"], "coin": coin, "chain": chain,
              "pools": len(pairs), "flags": [], "notes": []}

    # 1. rug / honeypot check
    try:
        result, raw = safety(chain, coin["address"])
        report["safety"] = {"safe": result.safe, "reasons": result.reasons, "note": result.note,
                            "status": result.status}
        if chain == "solana" and isinstance(raw, dict):
            from safety.rugcheck import insider_pct, top10_pct
            token = raw.get("token") if isinstance(raw.get("token"), dict) else {}
            report["insiders"] = insider_pct(raw, token)
            report["top10"] = top10_pct(raw)
    except Exception as error:
        report["safety"] = {"safe": None, "reasons": [f"rug check unavailable ({error.__class__.__name__})"],
                            "note": "", "status": "error"}

    s = report["safety"]
    if s["safe"] is False:
        report["flags"] += s["reasons"][:4]
    elif s["status"] == "unsupported":
        report["flags"].append(f"no rug check available for {chain}")
    elif s["status"] == "error":
        report["notes"].append("rug check unavailable right now — try again in a minute")

    earlier = _blocked_before(chain, coin["address"], blocked_file)
    if earlier:
        report["flags"].append("AlphaHunter blocked this coin earlier: " + "; ".join(earlier.get("reasons", [])[:2]))

    # 2. copycats: same chain, made in the last week (old tokens with a common name don't count)
    try:
        found = copies(coin["symbol"])
        if isinstance(found, int):                 # simple count (tests / old callers)
            recent, total, biggest = found, found, False
        else:
            found[(chain, coin["address"].lower())] = {"created": coin.get("pair_created") or 0,
                                                       "liquidity": coin["liquidity"]}
            recent, total, biggest = copy_summary(found, chain, coin["address"], now)
        report["copies"] = recent
        report["copies_total"] = total
        report["copy_is_biggest"] = biggest
        if recent >= 2 and not biggest:
            report["flags"].append(f"copycat name: {recent} tokens called {coin['symbol']} on {chain} this week "
                                   "— this is NOT the biggest one")
        elif recent >= 2:
            report["notes"].append(f"{recent} tokens called {coin['symbol']} on {chain} this week — this is the "
                                   "biggest (likely the original). Double-check the address.")
    except Exception:
        report["copies"] = None

    # 3. market red flags
    age = survivor.age_hours(coin, now)
    report["age_hours"] = age
    mcap = coin.get("market_cap") or coin["fdv"]
    if coin["liquidity"] < 10_000:
        report["flags"].append(f"tiny liquidity (${coin['liquidity']:,.0f}) — hard to sell")
    elif mcap and coin["liquidity"] / mcap < 0.03:
        report["flags"].append(f"thin pool: liquidity only {coin['liquidity'] / mcap:.1%} of market cap")
    if age is not None and age < 1:
        report["flags"].append(f"brand new ({age * 60:.0f} min old) — most rugs happen in the first hours")
    if coin["sells_1h"] > coin["buys_1h"] * 1.5 and coin["sells_1h"] >= 20:
        report["flags"].append(f"heavy selling last hour ({coin['buys_1h']} buys / {coin['sells_1h']} sells)")
    if coin["price_change_1h"] <= -20:
        report["flags"].append(f"dumping now: {coin['price_change_1h']:.0f}% in the last hour"
                               + (f" after {coin['price_change_24h']:+.0f}% in 24h" if coin["price_change_24h"] >= 100 else ""))
    if coin["price_change_24h"] <= -50:
        report["flags"].append(f"down {coin['price_change_24h']:.0f}% in 24h")

    # 4. survivor rules (info)
    report["survivor_blockers"] = survivor.blockers(coin, now)

    if s["safe"] is False or len(report["flags"]) >= 3:
        report["verdict"] = "high"
    elif report["flags"]:
        report["verdict"] = "caution"
    else:
        report["verdict"] = "clear"

    return report


def _money(v):

    return f"${v / 1e6:.2f}M" if v >= 1e6 else f"${v / 1e3:.1f}K" if v >= 1e3 else f"${v:.0f}"


def format_report(r):

    if not r["found"]:
        return (f"🔎 <code>{html.escape(r['address'])}</code>\n"
                "Not found on DexScreener (no trading pool yet, wrong address, or unsupported chain).")

    c = r["coin"]
    head = {"high": "🔴 <b>HIGH RISK</b>", "caution": "🟡 <b>CAUTION</b>",
            "clear": "🟢 <b>No red flags found</b> (not a guarantee)"}[r["verdict"]]
    age = r["age_hours"]
    age_text = "?" if age is None else f"{age * 60:.0f}m" if age < 1 else f"{age:.0f}h" if age < 48 else f"{age / 24:.0f}d"
    mcap = c.get("market_cap") or c["fdv"]

    lines = [
        f"🔎 <b>{html.escape(c['symbol'])}</b> ({html.escape(c['name'][:30])}) · {html.escape(r['chain'])}",
        head,
        "",
        f"Price ${c['price']:.10g} · 1h {c['price_change_1h']:+.0f}% · 24h {c['price_change_24h']:+.0f}%",
        f"Liquidity {_money(c['liquidity'])} · MCap {_money(mcap)} · Vol 24h {_money(c['volume'])}",
        f"Age {age_text} · 1h trades {c['buys_1h']} buys / {c['sells_1h']} sells",
    ]

    s = r["safety"]
    if s["safe"] is True and s["status"] == "checked":
        note = s["note"].replace("🛡", "").strip()
        lines.append(f"🛡 Rug check passed: {html.escape(note)}")
    if r.get("insiders") is not None or r.get("top10") is not None:
        ins = "?" if r.get("insiders") is None else f"{r['insiders']:.0f}%"
        top = "?" if r.get("top10") is None else f"{r['top10']:.0f}%"
        lines.append(f"👥 Insiders hold {ins} · top-10 wallets {top} (excl. pools)")
    if r.get("copies") == 1:
        extra = f" ({r['copies_total'] - 1} older/other-chain tokens share the name)" if r.get("copies_total", 1) > 1 else ""
        lines.append("👯 No copycats this week" + extra)

    if r["flags"]:
        lines.append("")
        lines.append("<b>Red flags:</b>")
        lines += [f"• {html.escape(f)}" for f in r["flags"]]
    for n in r["notes"]:
        lines.append(f"ℹ {html.escape(n)}")

    lines.append("")
    if r["survivor_blockers"]:
        lines.append("🏛 Survivor rules: no — " + html.escape(", ".join(r["survivor_blockers"][:3])))
    else:
        lines.append("🏛 Survivor rules: <b>fits</b>")

    if c.get("url"):
        lines.append(f'<a href="{html.escape(c["url"])}">Chart on DexScreener</a>')
    lines.append("Not financial advice.")

    return "\n".join(lines)
