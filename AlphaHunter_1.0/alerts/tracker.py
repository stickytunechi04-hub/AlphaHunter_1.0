"""
=========================================
AlphaHunter Result Tracker
=========================================

Remembers every alert and checks its price again at
1h / 6h / 24h (TRACK_CHECKPOINTS_HOURS), sends a Telegram
follow-up, and builds a scorecard:  did the alerts make money?

Stored in alert_history.json so it survives restarts.
If the PC was off when a checkpoint was due, earlier missed
checkpoints are skipped and only the latest due one is checked,
labelled with the real time elapsed.
"""

import html
import json
import os
import time

from config import (
    TRACK_CHECKPOINTS_HOURS,
    TRACK_FOLLOWUPS,
    TRACK_HISTORY_FILE,
    TRACK_PROFIT_MILESTONES,
    TRACK_POLL_MINUTES,
    TRACK_ACTIVE_HOURS,
)
from core.analysis import normalize_pair


FEATURES = [
    "liquidity", "volume", "fdv", "market_cap", "pair_created", "dex",
    "price_change_5m", "price_change_1h", "price_change_24h",
    "buys_5m", "sells_5m", "buys_1h", "sells_1h", "boosts",
    "website", "twitter", "telegram",
    "hunter_score", "momentum_score", "whale_score", "smart_money_score",
    "narrative_score", "risk_score", "conviction_score", "confidence",
]


def _pct(now_price, base_price):

    if not base_price:
        return None

    return (now_price / base_price - 1) * 100


class OutcomeTracker:

    def __init__(self, notifier=None, history_file=TRACK_HISTORY_FILE,
                 checkpoints=TRACK_CHECKPOINTS_HOURS, price_lookup=None,
                 milestones=TRACK_PROFIT_MILESTONES):

        self.notifier = notifier
        self.history_file = history_file
        self.checkpoints = sorted(checkpoints)
        self.price_lookup = price_lookup or dexscreener_prices
        self.records = self._load()
        self.milestones = sorted(milestones)
        self.last_poll = float("-inf")

    ####################################
    # Persistence
    ####################################

    def _load(self):

        if self.history_file and os.path.exists(self.history_file):
            try:
                with open(self.history_file, encoding="utf-8") as f:
                    return json.load(f)
            except (OSError, ValueError):
                pass

        return []

    def _save(self):

        if not self.history_file:
            return

        tmp = self.history_file + ".tmp"

        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.records, f, indent=1, ensure_ascii=False)

        os.replace(tmp, self.history_file)

    ####################################
    # 1. Record an alert
    ####################################

    def record(self, coin, now=None):

        now = time.time() if now is None else now

        self.records.append({
            "time": now,
            "symbol": coin["symbol"],
            "chain": coin.get("chain", ""),
            "address": coin["address"],
            "pair_address": coin.get("pair_address", ""),
            "url": coin.get("url", ""),
            "reason": coin.get("alert_reason", "NEW"),
            "grade": coin["grade"],
            "score": coin["final_score"],
            "price": coin["price"],
            "peak_price": coin["price"],
            "checks": {},          # "1": {"pct": .., "price": .., "hours": ..}
            "missed": [],
            "milestones": [],      # profit milestones already announced
            # snapshot of what the coin looked like at alert time (for learning)
            "features": {k: coin.get(k) for k in FEATURES},
        })

        self._save()

    ####################################
    # 2. Every new price: update peak, announce profit milestones
    ####################################

    def _observe(self, r, price, now):
        """Returns True if the record changed."""

        if not price or not r["price"]:
            return False

        changed = False

        if price > r["peak_price"]:
            r["peak_price"] = price
            changed = True

        gain = _pct(price, r["price"])
        done = r.setdefault("milestones", [])
        reached = [m for m in self.milestones if gain >= m and m not in done]

        if reached:
            done.extend(reached)
            changed = True
            if TRACK_FOLLOWUPS and self.notifier:
                self.notifier.send(format_milestone(r, max(reached), price, now))

        return changed

    def update_peaks(self, coins, now=None):
        """Prices from the regular scan (free, no extra API calls)."""

        now = time.time() if now is None else now
        latest = {(c.get("chain", ""), c["address"]): c["price"] for c in coins}

        changed = False

        for r in self.records:
            price = latest.get((r["chain"], r["address"]))
            if price and self._observe(r, price, now):
                changed = True

        if changed:
            self._save()

    def poll(self, now=None):
        """Price-check recent alerts every TRACK_POLL_MINUTES, even if they
        dropped out of the scan feeds. Raises on lookup errors."""

        now = time.time() if now is None else now

        if now - self.last_poll < TRACK_POLL_MINUTES * 60:
            return

        active = [r for r in self.records if now - r["time"] <= TRACK_ACTIVE_HOURS * 3600]

        self.last_poll = now

        if not active:
            return

        prices = self.price_lookup(active)

        changed = False

        for r in active:
            if self._observe(r, prices.get((r["chain"], r["address"])), now):
                changed = True

        if changed:
            self._save()

    ####################################
    # 3. Checkpoints
    ####################################

    def _due(self, record, now):
        """Return (checkpoint_to_check, [missed]) or (None, [])."""

        elapsed_h = (now - record["time"]) / 3600

        pending = [
            h for h in self.checkpoints
            if str(h) not in record["checks"] and h not in record["missed"]
        ]

        due = [h for h in pending if elapsed_h >= h]

        if not due:
            return None, []

        # PC was off: only the latest due checkpoint is meaningful
        return due[-1], due[:-1]

    def check_due(self, now=None):

        now = time.time() if now is None else now

        jobs = []

        for r in self.records:

            checkpoint, missed = self._due(r, now)

            if checkpoint is not None:
                jobs.append((r, checkpoint, missed))

        if not jobs:
            return []

        prices = self.price_lookup([r for r, _, _ in jobs])   # may raise: nothing changed yet

        done = []

        for r, checkpoint, missed in jobs:

            r["missed"].extend(missed)

            price = prices.get((r["chain"], r["address"]))

            hours = round((now - r["time"]) / 3600, 1)

            if price is None:
                # token vanished from DexScreener: pool pulled / rugged
                result = {"price": 0, "pct": -100.0, "hours": hours, "gone": True}
            else:
                self._observe(r, price, now)
                result = {"price": price, "pct": round(_pct(price, r["price"]), 1), "hours": hours}

            r["checks"][str(checkpoint)] = result
            done.append((r, checkpoint, result))

            if TRACK_FOLLOWUPS and self.notifier:
                self.notifier.send(format_followup(r, checkpoint, result))

        self._save()

        return done

    ####################################
    # 4. Scorecard
    ####################################

    def scorecard(self):

        lines = [f"📊 AlphaHunter scorecard — {len(self.records)} alerts tracked"]

        for h in self.checkpoints:

            results = [r["checks"][str(h)]["pct"] for r in self.records if str(h) in r["checks"]]

            if not results:
                lines.append(f"{h}h: no results yet")
                continue

            wins = sum(p > 0 for p in results)
            avg = sum(results) / len(results)
            best = max(results)
            worst = min(results)

            lines.append(
                f"{h}h: {len(results)} checked · {wins} up / {len(results) - wins} down "
                f"({wins / len(results):.0%} win) · avg {avg:+.1f}% · best {best:+.0f}% · worst {worst:+.0f}%"
            )

        peaks = [_pct(r["peak_price"], r["price"]) for r in self.records if r["price"]]

        if peaks:
            hit_2x = sum(p >= 100 for p in peaks)
            hit_50 = sum(p >= 50 for p in peaks)
            lines.append(
                f"Peak seen after alert: avg {sum(peaks) / len(peaks):+.0f}% · "
                f"{hit_50} hit +50% · {hit_2x} hit 2x"
            )

        by_grade = {}
        for r in self.records:
            if "24" in r["checks"]:
                by_grade.setdefault(r["grade"], []).append(r["checks"]["24"]["pct"])

        if by_grade:
            parts = [f"{g}: {sum(v) / len(v):+.0f}% (n={len(v)})" for g, v in sorted(by_grade.items())]
            lines.append("24h avg by grade: " + " · ".join(parts))

        return "\n".join(lines)


    ####################################
    # 5. Per-alert breakdown
    ####################################

    def details(self):

        def cell(record, h):
            c = record["checks"].get(str(h))
            if c is None:
                return "missed" if h in record["missed"] else "-"
            return "GONE" if c.get("gone") else f"{c['pct']:+.0f}%"

        head = f"{'time':<11} {'symbol':<12} {'chain':<8} {'why':<9} {'gr':<2} {'sc':>3} " \
               + " ".join(f"{str(h) + 'h':>7}" for h in self.checkpoints) + f" {'peak':>6}  address"
        lines = [head, "-" * len(head)]

        for r in self.records:
            peak = _pct(r["peak_price"], r["price"]) or 0
            stamp = time.strftime("%m-%d %H:%M", time.localtime(r["time"]))
            lines.append(
                f"{stamp:<11} {r['symbol'][:12]:<12} {r['chain'][:8]:<8} {r['reason'][:9]:<9} "
                f"{r['grade']:<2} {r['score']:>3} "
                + " ".join(f"{cell(r, h):>7}" for h in self.checkpoints)
                + f" {peak:>+5.0f}%  {r['address']}"
            )

        return "\n".join(lines)


####################################
# Follow-up message
####################################

def format_followup(record, checkpoint, result):

    e = html.escape

    if result.get("gone"):
        head = f"💀 <b>${e(record['symbol'])}</b> — no longer trading (pool removed?)"
    else:
        pct = result["pct"]
        icon = "🚀" if pct >= 50 else "📈" if pct > 0 else "📉"
        head = f"{icon} <b>${e(record['symbol'])} {pct:+.1f}%</b>"

    label = f"{checkpoint}h check"
    if abs(result["hours"] - checkpoint) > 0.5:
        label += f" (actually {result['hours']}h after alert)"

    peak = _pct(record["peak_price"], record["price"]) or 0

    lines = [
        head,
        f"{label} · alert was {record['reason']} grade {record['grade']} score {record['score']}",
        f"Alert price ${record['price']:.10g} → now ${result['price']:.10g}",
        f"Peak seen: {peak:+.0f}%",
    ]

    if record.get("url"):
        lines.append(f'<a href="{e(record["url"])}">DexScreener</a>')

    return "\n".join(lines)


def format_milestone(record, milestone, price, now):

    e = html.escape

    minutes = (now - record["time"]) / 60
    elapsed = f"{minutes:.0f} min" if minutes < 120 else f"{minutes / 60:.1f}h"
    multiple = price / record["price"] if record["price"] else 0

    lines = [
        f"🎯 <b>${e(record['symbol'])} +{milestone}% since alert</b> ({multiple:.1f}x)",
        f"Alert ${record['price']:.10g} → now ${price:.10g} · {elapsed} after alert",
        "Most new coins fall back later — consider taking some profit.",
    ]

    if record.get("url"):
        lines.append(f'<a href="{e(record["url"])}">DexScreener</a>')

    lines.append("⚠ Not financial advice.")

    return "\n".join(lines)


####################################
# Price lookup (DexScreener, batched)
####################################

def dexscreener_prices(records):
    """{(chain, address): price} — prefers the same pool the alert used."""

    from api.dexscreener import market_data
    from config import MAX_PAIRS

    addresses = sorted({r["address"] for r in records})
    wanted_pool = {(r["chain"], r["address"]): r.get("pair_address") for r in records}

    best = {}

    for i in range(0, len(addresses), MAX_PAIRS):

        try:
            pairs = market_data(addresses[i:i + MAX_PAIRS])
        except Exception as error:
            print(f"⚠ Tracker price lookup failed: {error}")
            # unknown != rugged: give up this round, retry next scan
            raise

        for pair in pairs:

            coin = normalize_pair(pair)
            key = (coin["chain"], coin["address"])

            if key not in wanted_pool or not coin["price"]:
                continue

            same_pool = coin["pair_address"] and coin["pair_address"] == wanted_pool[key]
            current = best.get(key)

            if same_pool or current is None or (
                not current[1] and coin["liquidity"] > current[2]
            ):
                best[key] = (coin["price"], same_pool, coin["liquidity"])

    return {k: v[0] for k, v in best.items()}
