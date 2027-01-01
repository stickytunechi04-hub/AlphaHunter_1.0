"""
Everything the dashboard shows, as plain JSON-ready data.
Read-only: it only reads the files the live bot writes.
"""

import os
import time

from config import (
    TRACK_HISTORY_FILE, TRADE_COST_PCT, WALLET_FILE, WALLET_MIN_SCORED_BUYS,
    FASTSELL_TAKE_PROFIT, FASTSELL_STOP_LOSS, STRATEGY_NOTIFY, SELL_PLANS,
)
from alerts.tracker import OutcomeTracker, _pct

PROOF_N = 30     # results needed before a strategy can be called proven

STRATEGIES = [
    ("survivor", "Survivor", "Older coins (3+ days) that are moving up with real buying"),
    ("wallets", "Smart Wallets", "Coins bought by 2+ wallets with a proven record"),
    ("wallets_one", "One Smart Wallet", "Coins bought by just 1 proven wallet (test)"),
    ("survivor_v2", "Survivor v2 (test)", "Solana only, 7+ days old, sell at +30% or 6h (paper test)"),
    ("graduation", "Graduation (test)", "pump.fun coins right after their curve fills and they move to a real pool (paper test)"),
    ("survivor_loose", "Survivor Loose", "Relaxed survivor rules (research)"),
    ("launch", "Launch", "Brand-new coins (research — proven losing)"),
]


def _round(x, digits=1):
    return None if x is None else round(x, digits)


def checkpoint_stats(records, hours):

    out = []

    for h in hours:
        res = [r["checks"][str(h)]["pct"] for r in records if str(h) in r["checks"]]
        if not res:
            out.append({"hours": h, "n": 0})
            continue
        out.append({"hours": h, "n": len(res), "win_rate": _round(sum(p > 0 for p in res) / len(res), 3),
                    "avg": _round(sum(res) / len(res)), "best": _round(max(res)),
                    "worst": _round(min(res)), "rugged": sum(p <= -90 for p in res)})

    return out


def plans(tracker, records, cost=TRADE_COST_PCT):
    """Every simulated sell plan for these alerts: [{name, n, avg, win_rate, total, exact}]"""

    news = tracker.unique_trades(records)
    out = []

    for name, returns, approx in tracker.simulate_exits(news):
        out.append(_plan(name, [x - cost for x in returns], exact=approx == 0))

    for name, returns in tracker.sell_plans(news):
        out.append(_plan(name, [x - cost for x in returns], exact=True))

    return out


def _plan(name, returns, exact):

    if not returns:
        return {"name": name, "n": 0, "exact": exact}

    return {"name": name, "n": len(returns), "exact": exact,
            "avg": _round(sum(returns) / len(returns)),
            "win_rate": _round(sum(x > 0 for x in returns) / len(returns), 3),
            "total_per_100": _round(sum(returns), 0)}


def verdict(plan_list):
    """status: testing / promising / proven / breakeven / losing, judged on the best plan."""

    scored = [p for p in plan_list if p["n"] and p["exact"]]
    proven = [p for p in scored if p["n"] >= PROOF_N]

    if proven:
        best = max(proven, key=lambda p: p["avg"])
        from config import PROVEN_MIN_AVG
        if best["avg"] >= PROVEN_MIN_AVG:
            return "proven", best
        return ("breakeven" if best["avg"] > 0 else "losing"), best

    if scored:
        best = max(scored, key=lambda p: p["avg"])
        return ("promising" if best["avg"] > 0 else "testing"), best

    return "testing", None


DEFAULT_PLAN = {"take_profit": 30, "max_hours": 1}


def equity(tracker, records, plan=None, stake=100, cost=TRADE_COST_PCT):
    """Running profit if you put $stake into every signal and followed the sell plan.

    Signals with exact timing use the real plan (sell at +take_profit% or after
    max_hours). Older signals without timing use their result at max_hours
    (marked exact=False). Costs are taken off every trade."""

    plan = plan or DEFAULT_PLAN
    tp, hours = plan["take_profit"], plan["max_hours"]
    news = tracker.unique_trades(records)

    points, total, peak, drawdown = [], 0.0, 0.0, 0.0

    for r in news:
        got = tracker.fastsell([r], tp, None, hours)
        exact = bool(got)
        pct = got[0] if got else tracker._exit_result(r, hours)
        if pct is None:
            continue                                  # not finished yet
        profit = stake * (pct - cost) / 100
        total += profit
        peak = max(peak, total)
        drawdown = max(drawdown, peak - total)
        points.append({"t": r["time"], "symbol": r["symbol"], "pct": _round(pct - cost),
                       "profit": _round(profit, 2), "total": _round(total, 2), "exact": exact})

    return {"plan": f"Sell at +{tp}% or after {hours}h", "stake": stake, "points": points,
            "trades": len(points), "total": _round(total, 2), "max_drawdown": _round(drawdown, 2),
            "estimated": sum(not p["exact"] for p in points),
            "wins": sum(p["profit"] > 0 for p in points)}


def alert_row(r):

    peak = _pct(r.get("peak_price") or 0, r["price"]) if r.get("price") else None

    def check(h):
        c = r["checks"].get(str(h))
        if c is None:
            return "missed" if h in r.get("missed", []) else None
        return "GONE" if c.get("gone") else _round(c["pct"])

    return {
        "time": r["time"], "symbol": r["symbol"], "chain": r.get("chain", ""),
        "address": r["address"], "url": r.get("url", ""),
        "strategy": r.get("strategy", "launch"), "kind": r.get("kind", "alert"),
        "reason": r.get("reason", "NEW"), "grade": r.get("grade", ""), "score": r.get("score"),
        "note": r.get("note", ""), "price": r["price"],
        "h1": check(1), "h6": check(6), "h24": check(24), "peak": _round(peak),
    }


def wallet_summary(path=WALLET_FILE):

    if not path or not os.path.exists(path):
        return None

    from wallets.book import WalletBook

    book = WalletBook(path)
    ready = [(w, s) for w, s in book.stats.items()
             if s["n"] >= WALLET_MIN_SCORED_BUYS and w not in book.bots]
    top = sorted(ready, key=lambda ws: -ws[1]["sum"] / ws[1]["n"])[:10]

    return {
        "judged": len(book.stats), "ready": len(ready), "smart": len(book.smart_wallets()),
        "bots": len(book.bots), "pending": len(book.pending),
        "top": [{"wallet": w, "n": s["n"], "avg": _round(s["sum"] / s["n"]),
                 "win_rate": _round(s["wins"] / s["n"], 3), "smart": book.is_smart(w)}
                for w, s in top],
    }


def build(history_file=TRACK_HISTORY_FILE, wallet_file=WALLET_FILE, now=None, limit=300):

    now = time.time() if now is None else now
    tracker = OutcomeTracker(history_file=history_file)
    records = tracker.records
    alerts = [r for r in records if tracker.is_alert(r)]
    shadow = [r for r in records if not tracker.is_alert(r)]

    strategies = []
    for key, name, about in STRATEGIES:
        group = [r for r in alerts if r.get("strategy", "launch") == key]
        plan_list = plans(tracker, group)
        status, best = verdict(plan_list)
        peaks = [_pct(r["peak_price"], r["price"]) for r in group if r.get("price")]
        strategies.append({
            "key": key, "name": name, "about": about, "alerts": len(group),
            "telegram": bool(STRATEGY_NOTIFY.get(key, False)),
            "status": status, "best": best, "proof_n": PROOF_N,
            "checkpoints": checkpoint_stats(group, tracker.checkpoints),
            "plans": plan_list,
            "equity": equity(tracker, group, SELL_PLANS.get(key)),
            "hit_50": sum(p >= 50 for p in peaks), "hit_2x": sum(p >= 100 for p in peaks),
            "last_alert": max((r["time"] for r in group), default=None),
        })

    filters = []
    for kind, name in (("blocked_safety", "Rug check"), ("blocked_copycat", "Copycat filter")):
        group = [r for r in shadow if r.get("kind") == kind]
        filters.append({"kind": kind, "name": name, "blocked": len(group),
                        "checkpoints": checkpoint_stats(group, tracker.checkpoints)})

    launch_24 = next(c for c in checkpoint_stats(
        [r for r in alerts if r.get("strategy", "launch") == "launch"], [24]))

    updated = os.path.getmtime(history_file) if history_file and os.path.exists(history_file) else None

    return {
        "generated": now,
        "data_updated": updated,
        "cost_pct": TRADE_COST_PCT,
        "totals": {"alerts": len(alerts), "blocked": len(shadow),
                   "rugs_avoided": sum(1 for r in shadow
                                       if any(c.get("gone") or c["pct"] <= -90 for c in r["checks"].values())),
                   "launch_rug_rate_24h": (launch_24["rugged"] / launch_24["n"]) if launch_24["n"] else None},
        "strategies": strategies,
        "filters": filters,
        "wallets": wallet_summary(wallet_file),
        "alerts": [alert_row(r) for r in sorted(records, key=lambda r: -r["time"])[:limit]],
    }
