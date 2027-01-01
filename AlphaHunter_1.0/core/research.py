"""
Rule research: which coin details separate Survivor winners from losers?

    python main.py --research

Every Survivor + Survivor-loose trade is scored with the live sell plan
(sell at +20%, else at 6h, minus costs), then grouped by one detail at a
time (chain, 1h rise, liquidity, ...). Survivor-loose is included because it
has 3x more trades: its extra coins show what happens just OUTSIDE today's
rules.

Read it with care: small groups (n < 10) are mostly luck. A rule change is
only worth testing if a group is clearly better AND has a decent n.
"""

import time
from datetime import datetime, timezone

from alerts.tracker import OutcomeTracker
from config import SELL_PLANS, TRADE_COST_PCT

PLAN = SELL_PLANS.get("survivor", {"take_profit": 20, "max_hours": 6})


def _f(r, key):
    v = (r.get("features") or {}).get(key)
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def details(r):
    """The coin details we group by (None if unknown)."""

    buys, sells = _f(r, "buys_1h"), _f(r, "sells_1h")
    liq, vol = _f(r, "liquidity"), _f(r, "volume")
    created = _f(r, "pair_created")
    if created and created > 1e12:            # DexScreener gives milliseconds
        created /= 1000
    return {
        "chain": r.get("chain") or "?",
        "rise_1h": _f(r, "price_change_1h"),
        "rise_24h": _f(r, "price_change_24h"),
        "rise_5m": _f(r, "price_change_5m"),
        "liquidity": liq,
        "mcap": _f(r, "market_cap") or _f(r, "fdv"),
        "buy_ratio": (buys / sells) if buys is not None and sells else None,
        "trades_1h": (buys or 0) + (sells or 0) if buys is not None or sells is not None else None,
        "turnover": (vol / liq) if vol is not None and liq else None,
        "age_days": ((r["time"] - created) / 86400) if created else None,
        "hour_utc": datetime.fromtimestamp(r["time"], timezone.utc).hour,
        "score": r.get("score"),
    }


BUCKETS = [
    ("chain", None),
    ("rise_1h", [(None, 5, "<5%"), (5, 10, "5–10%"), (10, 20, "10–20%"), (20, None, "20%+")]),
    ("rise_24h", [(None, 20, "<20%"), (20, 50, "20–50%"), (50, 100, "50–100%"), (100, None, "100%+")]),
    ("rise_5m", [(None, 0, "falling"), (0, 2, "0–2%"), (2, None, "2%+")]),
    ("liquidity", [(None, 100e3, "<$100k"), (100e3, 250e3, "$100–250k"), (250e3, 1e6, "$250k–1M"), (1e6, None, "$1M+")]),
    ("mcap", [(None, 1e6, "<$1M"), (1e6, 5e6, "$1–5M"), (5e6, 20e6, "$5–20M"), (20e6, None, "$20M+")]),
    ("buy_ratio", [(None, 1.1, "<1.1"), (1.1, 1.3, "1.1–1.3"), (1.3, 1.6, "1.3–1.6"), (1.6, None, "1.6+")]),
    ("trades_1h", [(None, 200, "<200"), (200, 500, "200–500"), (500, 1500, "500–1500"), (1500, None, "1500+")]),
    ("turnover", [(None, 2, "<2x"), (2, 5, "2–5x"), (5, 10, "5–10x"), (10, None, "10x+")]),
    ("age_days", [(None, 7, "3–7d"), (7, 30, "1–4 wk"), (30, 180, "1–6 mo"), (180, None, "6 mo+")]),
    ("hour_utc", [(0, 6, "00–06"), (6, 12, "06–12"), (12, 18, "12–18"), (18, 24, "18–24")]),
    ("score", [(None, 40, "<40"), (40, 55, "40–55"), (55, 65, "55–65"), (65, None, "65+")]),
]


def label(value, buckets):
    if value is None:
        return "unknown"
    for lo, hi, name in buckets:
        if (lo is None or value >= lo) and (hi is None or value < hi):
            return name
    return "other"


def results(tracker, records, plan=PLAN, cost=TRADE_COST_PCT):
    """[(record, % result after costs)] — same trades as the scorecard's
    sell-plan test (exact timing, finished)."""

    out = []
    for r in tracker.unique_trades(records):
        got = tracker.fastsell([r], plan["take_profit"], None, plan["max_hours"])
        if got:
            out.append((r, got[0] - cost))
    return out


def timed_entry(r, kind, level, window_h=6, tp=20, hold_h=6, cost=TRADE_COST_PCT):
    """Wait for a better moment to buy, using the recorded 5-minute price path.

    kind "dip":     buy once the price is `level`% BELOW the alert price (within window_h)
    kind "confirm": buy once the price is `level`% ABOVE it, at least 30 min after the alert
    Then sell at +tp% from OUR buy price, else hold_h hours after buying.
    -> % result after costs, None if never bought, "?" if the path is too short to know."""

    path = sorted(r.get("path") or [])
    if not path:
        return "?"
    entry = None
    for i, (m, g) in enumerate(path):
        if m > window_h * 60:
            break
        if (kind == "dip" and g <= -level) or (kind == "confirm" and m >= 30 and g >= level):
            entry = (i, m, 1 + g / 100)
            break
    if entry is None:
        return None if path[-1][0] >= window_h * 60 else "?"
    i, m0, price0 = entry
    last = None
    for m, g in path[i + 1:]:
        if m > m0 + hold_h * 60:
            break
        rel = ((1 + g / 100) / price0 - 1) * 100
        if rel >= tp:
            return tp - cost
        last = (m, rel)
    if path[-1][0] < m0 + hold_h * 60 - 30:      # tracking stopped early (rug / gone) -> unknown
        return "?"
    return (last[1] if last else 0.0) - cost


def summarize(rows):
    if not rows:
        return None
    vals = [p for _, p in rows]
    return {"n": len(vals), "avg": sum(vals) / len(vals),
            "win": sum(v > 0 for v in vals) / len(vals), "total": sum(vals)}


def line(name, s, base_avg=None):
    if not s:
        return f"   {name:<14} n=0"
    flag = ""
    if base_avg is not None and s["n"] >= 10:
        if s["avg"] >= base_avg + 3:
            flag = "  ⬆ better"
        elif s["avg"] <= base_avg - 3:
            flag = "  ⬇ worse"
    small = "  (small — luck?)" if s["n"] < 10 else ""
    return (f"   {name:<14} n={s['n']:<4} avg {s['avg']:+6.1f}%  win {s['win']:4.0%}  "
            f"total {s['total']:+6.0f}$/100{flag}{small}")


def report(history_file=None, now=None):

    tracker = OutcomeTracker(history_file=history_file) if history_file else OutcomeTracker()
    alerts = [r for r in tracker.records if tracker.is_alert(r)]
    strict = results(tracker, [r for r in alerts if r.get("strategy") == "survivor"])
    loose = results(tracker, [r for r in alerts if r.get("strategy") == "survivor_loose"])

    seen = {(r["chain"], r["address"], int(r["time"] // 3600)) for r, _ in strict}
    combined = strict + [(r, p) for r, p in loose
                         if (r["chain"], r["address"], int(r["time"] // 3600)) not in seen]

    out = [f"🔬 Survivor rule research — plan: sell at +{PLAN['take_profit']}% or {PLAN['max_hours']}h, "
           f"after {TRADE_COST_PCT}% costs", ""]
    base_s, base_c = summarize(strict), summarize(combined)
    out.append(line("Survivor", base_s))
    out.append(line("Surv+loose", base_c))
    if not combined:
        out.append("\nNo finished trades yet.")
        return "\n".join(out)

    base = base_c["avg"]
    for key, buckets in BUCKETS:
        out.append("")
        out.append(f"▸ {key}  (Survivor + loose)")
        groups = {}
        for r, p in combined:
            v = details(r)[key]
            name = v if buckets is None else label(v, buckets)
            groups.setdefault(name, []).append((r, p))
        order = [b[2] for b in buckets] + ["unknown"] if buckets else sorted(groups, key=lambda g: -len(groups[g]))
        for name in order:
            if name in groups:
                out.append(line(str(name)[:14], summarize(groups[name]), base))

    # repeat alerts on the same coin
    out.append("")
    out.append("▸ first alert on a coin vs repeat alerts (Survivor + loose)")
    first, again, seen_coin = [], [], set()
    for r, p in sorted(combined, key=lambda x: x[0]["time"]):
        key = (r["chain"], r["address"])
        (again if key in seen_coin else first).append((r, p))
        seen_coin.add(key)
    out.append(line("first time", summarize(first), base))
    out.append(line("repeat", summarize(again), base))

    # other sell targets on the same coins (+10% is recorded for every alert)
    out.append("")
    out.append("▸ sell target test (sell at +X%, else at 6h)")
    al = [r for r in alerts if r.get("strategy") in ("survivor", "survivor_loose")]
    groups = [("Survivor", [r for r in al if r.get("strategy") == "survivor"]),
              ("Surv+loose", al),
              ("Solana only", [r for r in al if r.get("chain") == "solana"]),
              ("Solana, 7d+ old", [r for r in al if r.get("chain") == "solana"
                                   and (details(r)["age_days"] or 0) >= 7])]
    for name, recs in groups:
        parts = []
        for tp in (10, 20, 30):
            sm = summarize(results(tracker, recs, plan={"take_profit": tp, "max_hours": PLAN["max_hours"]}))
            parts.append(f"+{tp}%: " + (f"{sm['avg']:+.1f}% (n={sm['n']}, win {sm['win']:.0%})" if sm else "–"))
        out.append(f"   {name:<16} " + " · ".join(parts))

    # buy-timing test: wait for a dip or a confirmation instead of buying at the alert
    out.append("")
    out.append("▸ buy-timing test (5-min price path; sell +20% from buy, else 6h after buying)")
    sets = [("Survivor", "survivor"), ("Surv+loose", ("survivor", "survivor_loose")),
            ("Survivor v2", "survivor_v2"), ("Graduation", "graduation"), ("Launch", "launch")]
    for name, strat in sets:
        strat = (strat,) if isinstance(strat, str) else strat
        recs = tracker.unique_trades([r for r in tracker.records
                                      if tracker.is_alert(r) and r.get("strategy") in strat])
        parts = []
        for label_, kind, lvl in (("at alert", "dip", 0), ("dip -5%", "dip", 5), ("dip -10%", "dip", 10),
                                  ("dip -20%", "dip", 20), ("up +5% after 30m", "confirm", 5)):
            got = [timed_entry(r, kind, lvl) for r in recs]
            vals = [v for v in got if isinstance(v, float)]
            if vals:
                parts.append(f"{label_}: {sum(vals) / len(vals):+.1f}% "
                             f"(n={len(vals)}, win {sum(v > 0 for v in vals) / len(vals):.0%})")
            else:
                parts.append(f"{label_}: –")
        out.append(f"   {name}")
        out += [f"      {p}" for p in parts]

    out += ["", "⬆/⬇ = at least 3 points better/worse than average with n ≥ 10.",
            "Small groups are mostly luck — paste this to Claude and we'll judge together."]
    return "\n".join(out)
