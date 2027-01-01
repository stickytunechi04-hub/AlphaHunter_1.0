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
    TRADE_COST_PCT,
    TRACK_GAIN_LEVELS,
    TRACK_LOSS_LEVELS,
    FASTSELL_TAKE_PROFIT,
    FASTSELL_STOP_LOSS,
    FASTSELL_MAX_HOURS,
    FASTSELL_WINDOWS,
    TRAILING_PLANS,
    TRAILING_HOURS,
    PATH_SAMPLE_MINUTES,
    SAME_COIN_HOURS,
    SELL_PLANS,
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


SPIKE_FACTOR = 20   # a jump this big between two price readings is checked twice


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
                    return _clean_wallet_tests(_repair_peaks(json.load(f)))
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

    def record(self, coin, now=None, kind="alert", note=""):
        """kind: "alert" (sent to Telegram) or a shadow kind such as
        "blocked_safety" / "blocked_copycat" (tracked silently)."""

        now = time.time() if now is None else now

        self.records.append({
            "kind": kind,
            "note": note,
            "strategy": coin.get("strategy", "launch"),
            "notified": bool(coin.get("notified", True)) and kind == "alert",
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
            "milestone_times": {}, # milestone -> time first reached
            "timing": True,        # has exact milestone timing (for the exit simulator)
            "levels": {},          # gain level -> first time reached (fast-sell test)
            "stops": {},           # loss level -> [first time reached, actual % seen then]
            "path": [],            # [minutes since alert, % gain] (trailing-stop test)
            # snapshot of what the coin looked like at alert time (for learning)
            "features": {k: coin.get(k) for k in FEATURES},
        })

        self._save()

    def tracked(self, coin):
        """Is this token already tracked (alerted or shadowed)?"""

        key = (coin.get("chain", ""), coin["address"])

        return any((r["chain"], r["address"]) == key for r in self.records)

    @staticmethod
    def is_alert(record):

        return record.get("kind", "alert") == "alert"

    @staticmethod
    def wants_followups(record):
        """Only alerts that actually went to Telegram get follow-ups."""

        return record.get("kind", "alert") == "alert" and record.get("notified", True)

    ####################################
    # 2. Every new price: update peak, announce profit milestones
    ####################################

    def _observe(self, r, price, now):
        """Returns True if the record changed."""

        if not price or not r["price"]:
            return False

        # glitch guard: a sudden 20x+ jump (bad pool / bad quote) only
        # counts once a second reading confirms it
        last = r.get("last_price") or r["price"]
        if price >= last * SPIKE_FACTOR:
            spike = r.get("spike_price")
            if not spike or price < spike / 2:
                r["spike_price"] = price
                return False
        r.pop("spike_price", None)
        r["last_price"] = price

        changed = False

        if price > r["peak_price"]:
            r["peak_price"] = price
            r["peak_time"] = now
            changed = True

        if price < r.get("low_price", r["price"]):
            r["low_price"] = price
            r["low_time"] = now
            changed = True

        gain = _pct(price, r["price"])

        path = r.get("path")
        minutes = (now - r["time"]) / 60
        if path is not None and minutes <= TRACK_ACTIVE_HOURS * 60:
            last_pt = path[-1] if path else None
            if (last_pt is None or minutes - last_pt[0] >= PATH_SAMPLE_MINUTES
                    or abs(gain - last_pt[1]) >= 5):
                path.append([round(minutes, 1), round(gain, 1)])
                changed = True

        if "levels" in r:          # fast-sell test (alerts recorded after this feature)
            for level in TRACK_GAIN_LEVELS:
                if gain >= level and str(level) not in r["levels"]:
                    r["levels"][str(level)] = now
                    changed = True
            stops = r.setdefault("stops", {})
            for level in TRACK_LOSS_LEVELS:
                if gain <= -level and str(level) not in stops:
                    stops[str(level)] = [now, round(gain, 1)]
                    changed = True

        plan = SELL_PLANS.get(r.get("strategy"))
        if (plan and not r.get("plan_done") and gain >= plan["take_profit"]
                and now - r["time"] <= plan["max_hours"] * 3600):
            r["plan_done"] = True
            changed = True
            if TRACK_FOLLOWUPS and self.notifier and self.wants_followups(r):
                self.notifier.send(format_plan_target(r, plan, price, now))

        done = r.setdefault("milestones", [])
        reached = [m for m in self.milestones if gain >= m and m not in done]

        if reached:
            done.extend(reached)
            times = r.setdefault("milestone_times", {})
            for m in reached:
                times[str(m)] = now
            changed = True
            if TRACK_FOLLOWUPS and self.notifier and self.wants_followups(r):
                self.notifier.send(format_milestone(r, max(reached), price, now))

        return changed

    def update_peaks(self, coins, now=None):
        """Prices from the regular scan (free, no extra API calls)."""

        now = time.time() if now is None else now
        latest = {(c.get("chain", ""), c["address"]): c for c in coins}

        changed = False

        for r in self.records:
            coin = latest.get((r["chain"], r["address"]))
            if not coin:
                continue
            # only trust the same pool the alert used (other pools can be mispriced);
            # poll() covers the token if that pool is gone from the scan
            if r.get("pair_address") and coin.get("pair_address") != r["pair_address"]:
                continue
            price = coin["price"]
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
                if r.get("spike_price"):
                    # an unconfirmed 20x+ jump is a bad price reading, not a result
                    r["missed"].append(checkpoint)
                    continue
                result = {"price": price, "pct": round(_pct(price, r["price"]), 1), "hours": hours}

            r["checks"][str(checkpoint)] = result
            done.append((r, checkpoint, result))

            plan = SELL_PLANS.get(r.get("strategy"))
            sell_now = bool(plan and checkpoint == plan["max_hours"] and not r.get("plan_done"))
            if sell_now:
                r["plan_done"] = True

            if TRACK_FOLLOWUPS and self.notifier and self.wants_followups(r):
                self.notifier.send(format_followup(r, checkpoint, result, plan if sell_now else None))

        self._save()

        return done

    ####################################
    # 4. Scorecard
    ####################################

    def _stats(self, records, indent=""):

        lines = []

        for h in self.checkpoints:

            results = [r["checks"][str(h)]["pct"] for r in records if str(h) in r["checks"]]

            if not results:
                lines.append(f"{indent}{h}h: no results yet")
                continue

            wins = sum(p > 0 for p in results)
            avg = sum(results) / len(results)
            rugs = sum(p <= -90 for p in results)

            lines.append(
                f"{indent}{h}h: {len(results)} checked · {wins} up / {len(results) - wins} down "
                f"({wins / len(results):.0%} win) · avg {avg:+.1f}% · "
                f"best {max(results):+.0f}% · worst {min(results):+.0f}% · {rugs} rugged (≤-90%)"
            )

        peaks = [_pct(r["peak_price"], r["price"]) for r in records if r["price"]]

        if peaks:
            lines.append(
                f"{indent}Peak seen: avg {sum(peaks) / len(peaks):+.0f}% · "
                f"{sum(p >= 50 for p in peaks)} hit +50% · {sum(p >= 100 for p in peaks)} hit 2x"
            )

        return lines

    ####################################
    # 6. Exit simulator
    ####################################

    @staticmethod
    def _exit_result(r, hours):
        """% result if held until `hours`: that checkpoint, else the next later one."""

        for h in sorted(int(k) for k in r["checks"] if int(k) >= hours):
            return r["checks"][str(h)]["pct"]

        return None

    def _hit_target(self, r, target, within_hours):
        """Did price reach +target% within the window? -> (hit, exact_timing)"""

        times = r.get("milestone_times") or {}

        if r.get("timing"):
            hit = str(target) in times and times[str(target)] - r["time"] <= within_hours * 3600
            return hit, True

        # older alerts: no timing saved, use the peak (optimistic)
        peak = _pct(r["peak_price"], r["price"]) or 0

        return peak >= target, False

    def simulate_exits(self, records):
        """Returns [(rule name, [returns %], approximate count)]."""

        rules = []

        for hold in self.checkpoints:
            rows = [self._exit_result(r, hold) for r in records]
            rules.append((f"Hold {hold}h, then sell", [x for x in rows if x is not None], 0))

        fallback = 6 if 6 in self.checkpoints else self.checkpoints[-1]

        for target in (50, 100):
            if target not in self.milestones:
                continue
            returns, approx = [], 0
            half = []
            for r in records:
                end = self._exit_result(r, fallback)
                if end is None:
                    continue
                hit, exact = self._hit_target(r, target, fallback)
                approx += 0 if exact else 1
                returns.append(float(target) if hit else end)
                half.append((target / 2 + end / 2) if hit else end)
            label = "+50%" if target == 50 else "2x"
            rules.append((f"Sell all at {label}, else sell at {fallback}h", returns, approx))
            rules.append((f"Sell half at {label}, rest at {fallback}h", half, approx))

        return rules

    def exit_report(self, stake=100, strategy=None, cost=TRADE_COST_PCT):

        alerts = self.unique_trades([r for r in self.records if self.is_alert(r)
                                     and (strategy is None or r.get("strategy", "launch") == strategy)])

        lines = [f"💰 Exit simulator — ${stake} per NEW alert (repeats of one coin within {SAME_COIN_HOURS}h count once), after {cost:g}% fees+slippage per trade"]

        best = None

        for name, returns, approx in self.simulate_exits(alerts):

            returns = [x - cost for x in returns]

            if not returns:
                lines.append(f"   {name:<34} not enough results yet")
                continue

            total = sum(returns) / 100 * stake
            avg = sum(returns) / len(returns)
            wins = sum(x > 0 for x in returns)
            note = f"  (≈ {approx} older alerts estimated from peak)" if approx else ""

            lines.append(
                f"   {name:<34} n={len(returns):<3} win {wins / len(returns):>4.0%}  "
                f"avg {avg:>+6.1f}%  total {total:>+8.0f}${note}"
            )

            if len(returns) >= 10 and (best is None or avg > best[1]):
                best = (name, avg, len(returns))

        if best:
            lines.append(f"   Best so far (n≥10): {best[0]} ({best[1]:+.1f}% per alert, n={best[2]}). "
                         "Re-check as data grows.")
        else:
            lines.append("   No rule has 10+ results yet — too early to pick one.")

        return "\n".join(lines)

    def fastsell(self, records, take_profit, stop_loss=None, hours=FASTSELL_MAX_HOURS):
        """% results of: sell at +take_profit%, or at the stop-loss, whichever
        comes first within `hours`; otherwise sell at the `hours` checkpoint.
        Only alerts with exact level timing count."""

        out = []

        for r in records:

            if "levels" not in r:
                continue

            end = self._exit_result(r, hours)
            if end is None:
                continue

            limit = r["time"] + hours * 3600
            tp_time = r["levels"].get(str(take_profit))
            tp_time = tp_time if tp_time is not None and tp_time <= limit else None

            stop = (r.get("stops") or {}).get(str(stop_loss)) if stop_loss else None
            stop = stop if stop and stop[0] <= limit else None

            if tp_time is not None and (stop is None or tp_time <= stop[0]):
                out.append(float(take_profit))          # sold at the target
            elif stop is not None:
                out.append(min(stop[1], -float(stop_loss)))   # price actually seen (worse on fast dumps)
            else:
                out.append(end)

        return out

    @staticmethod
    def unique_trades(records, hours=SAME_COIN_HOURS):
        """NEW signals, minus repeats of the same coin (same strategy) within `hours`:
        you can't buy a coin you are already holding."""

        out, last = [], {}

        for r in sorted(records, key=lambda r: r["time"]):
            if r.get("reason", "NEW") != "NEW":
                continue
            key = (r.get("strategy", "launch"), r.get("chain", ""), r["address"])
            if key in last and r["time"] - last[key] < hours * 3600:
                continue
            last[key] = r["time"]
            out.append(r)

        return out

    def trailing(self, records, activate, trail, hours=TRAILING_HOURS):
        """% results of: once up +activate%, sell when the price falls trail% below
        its high; otherwise sell at `hours`. Only signals with a recorded price path."""

        out = []

        for r in records:

            path = r.get("path")
            if not path:
                continue
            end = self._exit_result(r, hours)
            if end is None:
                continue

            peak, armed, sold = 0.0, False, None
            for minutes, gain in path:
                if minutes > hours * 60:
                    break
                peak = max(peak, gain)
                armed = armed or peak >= activate
                stop_at = ((1 + peak / 100) * (1 - trail / 100) - 1) * 100
                if armed and gain <= stop_at:
                    sold = gain                    # price actually seen (worse on fast dumps)
                    break

            out.append(sold if sold is not None else end)

        return out

    def sell_plans(self, group):
        """[(name, [raw % returns], exact)] for every fast-sell / trailing plan."""

        plans = []
        for hours in FASTSELL_WINDOWS:
            for tp in FASTSELL_TAKE_PROFIT:
                for sl in FASTSELL_STOP_LOSS:
                    name = f"Sell at +{tp}%" + (f", stop -{sl}%" if sl else "") + f", else {hours}h"
                    plans.append((name, self.fastsell(group, tp, sl, hours)))
        for activate, trail in TRAILING_PLANS:
            plans.append((f"Trailing: from +{activate}%, sell {trail}% off high, else {TRAILING_HOURS}h",
                          self.trailing(group, activate, trail)))
        return plans

    def fastsell_report(self, strategy, stake=100, cost=TRADE_COST_PCT):

        group = self.unique_trades([r for r in self.records if self.is_alert(r)
                                    and r.get("strategy", "launch") == strategy])
        exact = [r for r in group if "levels" in r]

        lines = [f"⚡ Sell-plan test — exact timing only ({len(exact)} of {len(group)} trades), "
                 f"after {cost:g}% costs"]

        best = None

        for name, raw in self.sell_plans(group):
            returns = [x - cost for x in raw]
            if not returns:
                lines.append(f"   {name:<48} not enough results yet")
                continue
            avg = sum(returns) / len(returns)
            wins = sum(x > 0 for x in returns)
            lines.append(f"   {name:<48} n={len(returns):<3} win {wins / len(returns):>4.0%}  "
                         f"avg {avg:>+6.1f}%  total {sum(returns) / 100 * stake:>+8.0f}$")
            if len(returns) >= 30 and (best is None or avg > best[1]):
                best = (name, avg, len(returns))

        if best:
            from config import PROVEN_MIN_AVG
            verdict = ("✅ PROFITABLE so far" if best[1] >= PROVEN_MIN_AVG else
                       f"⚖ break-even — under +{PROVEN_MIN_AVG:g}%, too small to trust" if best[1] > 0 else
                       "❌ still losing")
            lines.append(f"   Best (n≥30): {best[0]} {best[1]:+.1f}% per trade — {verdict}")
        else:
            lines.append("   Needs 30+ results before judging.")

        return "\n".join(lines)

    def scorecard(self):

        alerts = [r for r in self.records if self.is_alert(r)]
        shadow = [r for r in self.records if not self.is_alert(r)]

        names = {"survivor": "🏛 SURVIVOR strategy (older coins) — Telegram",
                 "survivor_loose": "🏛~ SURVIVOR-LOOSE (relaxed rules) — silent",
                 "survivor_v2": "🏛2 SURVIVOR-V2 test (Solana, 7d+ old, sell +30%/6h) — silent",
                 "graduation": "🎓 GRADUATION test (pump.fun coins right after graduating) — silent",
                 "launch": "🚀 LAUNCH strategy (new coins) — silent",
                 "wallets": "👛 WALLETS strategy (2+ smart wallets buying) — silent",
                 "wallets_one": "👛1 ONE-WALLET test (1 smart wallet buying) — silent"}

        lines = [f"📊 AlphaHunter scorecard — {len(alerts)} alerts tracked"]

        for strategy in ("survivor", "survivor_v2", "graduation", "survivor_loose", "launch", "wallets", "wallets_one"):

            group = [r for r in alerts if r.get("strategy", "launch") == strategy]

            lines.append("")
            lines.append(f"{names[strategy]} — {len(group)} alerts")

            if not group:
                lines.append("   no alerts yet")
                continue

            lines += self._stats(group, indent="   ")

            by_grade = {}
            for r in group:
                if "24" in r["checks"]:
                    by_grade.setdefault(r["grade"], []).append(r["checks"]["24"]["pct"])

            if by_grade and strategy == "launch":
                parts = [f"{g}: {sum(v) / len(v):+.0f}% (n={len(v)})" for g, v in sorted(by_grade.items())]
                lines.append("   24h avg by grade: " + " · ".join(parts))

            lines += ["   " + l for l in self.exit_report(strategy=strategy).splitlines()]
            lines += ["   " + l for l in self.fastsell_report(strategy).splitlines()]

        try:
            from config import WALLET_ENABLED, WALLET_FILE
            if WALLET_ENABLED and self.history_file and os.path.exists(WALLET_FILE):
                from wallets.book import WalletBook
                lines.append("")
                lines.append(WalletBook(WALLET_FILE).summary())
        except Exception:
            pass

        lines.append("")
        if not shadow:
            lines.append("👻 Shadow — 0 coins blocked by rug check / copycat filter so far "
                         "(appears here once a coin passes every rule but fails the rug check)")
        else:
            lines.append(f"👻 Shadow — {len(shadow)} coins BLOCKED (not alerted), tracked silently")
        labels = {"blocked_safety": "🛡 Blocked by rug check", "blocked_copycat": "👯 Blocked as copycat"}
        if shadow:
            for kind in sorted({r["kind"] for r in shadow}):
                group = [r for r in shadow if r["kind"] == kind]
                lines.append(f"{labels.get(kind, kind)} ({len(group)}):")
                lines += self._stats(group, indent="   ")
            lines.append("If blocked coins do WORSE than alerts, the filters are working.")

        return "\n".join(lines)


    ####################################
    # 5. Per-alert breakdown
    ####################################

    @staticmethod
    def _what(r):

        kind = r.get("kind", "alert")

        if kind == "alert":
            prefix = {"survivor": "🏛", "survivor_loose": "🏛~", "survivor_v2": "🏛2", "graduation": "🎓", "wallets": "👛", "wallets_one": "👛1"}.get(r.get("strategy"), "")
            return (prefix + r["reason"])[:9]

        return {"blocked_safety": "👻RUGCHK", "blocked_copycat": "👻COPY"}.get(kind, "👻" + kind[:7])

    def details(self):

        def cell(record, h):
            c = record["checks"].get(str(h))
            if c is None:
                return "missed" if h in record["missed"] else "-"
            return "GONE" if c.get("gone") else f"{c['pct']:+.0f}%"

        head = f"{'time':<11} {'symbol':<12} {'chain':<8} {'what':<9} {'gr':<2} {'sc':>3} " \
               + " ".join(f"{str(h) + 'h':>7}" for h in self.checkpoints) + f" {'peak':>6}  address"
        lines = [head, "-" * len(head)]

        for r in self.records:
            peak = _pct(r["peak_price"], r["price"]) or 0
            stamp = time.strftime("%m-%d %H:%M", time.localtime(r["time"]))
            lines.append(
                f"{stamp:<11} {r['symbol'][:12]:<12} {r['chain'][:8]:<8} {self._what(r):<9} "
                f"{r['grade']:<2} {r['score']:>3} "
                + " ".join(f"{cell(r, h):>7}" for h in self.checkpoints)
                + f" {peak:>+5.0f}%  {r['address']}"
                + (f"  [{r['note']}]" if r.get("note") else "")
            )

        return "\n".join(lines)


####################################
# Follow-up message
####################################

def format_plan_target(record, plan, price, now):

    e = html.escape
    minutes = (now - record["time"]) / 60
    gain = _pct(price, record["price"]) or 0

    lines = [
        f"🎯 <b>${e(record['symbol'])} hit +{plan['take_profit']}%</b> ({gain:+.0f}% now, {minutes:.0f} min after alert)",
        f"<b>Sell plan: SELL now.</b> Taking profit at the target is what tested best so far.",
    ]
    if record.get("url"):
        lines.append(f'<a href="{e(record["url"])}">DexScreener</a>')
    lines.append("🧪 Paper-trading phase. Not financial advice.")
    return "\n".join(lines)


def format_followup(record, checkpoint, result, plan=None):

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

    if plan and not result.get("gone"):
        lines.append(f"⏰ <b>Sell plan: SELL now</b> — +{plan['take_profit']}% wasn't reached within "
                     f"{plan['max_hours']}h. In testing, holding longer lost money.")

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
        "📌 For people who bought at the alert — NOT a new buy signal (the rise already happened).",
    ]

    if record.get("url"):
        lines.append(f'<a href="{e(record["url"])}">DexScreener</a>')

    lines.append("⚠ Not financial advice.")

    return "\n".join(lines)


def _clean_wallet_tests(records, hours=SAME_COIN_HOURS):
    """Drop bad 1-wallet test records from before the Dec 2026 fix: wrapped/stable coins
    (WETH, USDS, ...) and the same coin recorded again on following scans."""

    from config import WALLET_IGNORE_SYMBOLS

    kept, last = [], {}
    for r in records:
        if r.get("strategy") == "wallets_one":
            if str(r.get("symbol", "")).strip().upper() in WALLET_IGNORE_SYMBOLS:
                continue
            key = (r.get("chain"), r.get("address"))
            t = r.get("time", 0)
            if key in last and t - last[key] < hours * 3600:
                continue
            last[key] = t
        kept.append(r)
    return kept


def _repair_peaks(records):
    """Undo impossible peaks saved before the glitch guard existed:
    a 20x+ 'peak' that no 1h/6h/24h checkpoint came anywhere near."""

    if not isinstance(records, list):
        return []

    for r in records:
        base = r.get("price")
        if not base or not r.get("peak_price"):
            continue
        # a checkpoint 20x+ above anything the price was ever seen at = bad reading
        for h, c in list((r.get("checks") or {}).items()):
            cp = c.get("price") or 0
            if cp >= base * SPIKE_FACTOR and r["peak_price"] < cp / 10:
                del r["checks"][h]
                r.setdefault("missed", []).append(float(h) if "." in h else int(h))
                r["check_repaired"] = True
        checks = [c.get("price") or 0 for c in (r.get("checks") or {}).values()]
        best_check = max(checks + [base])
        if r["peak_price"] >= base * SPIKE_FACTOR and best_check < r["peak_price"] / 10:
            r["peak_price"] = best_check
            real = _pct(best_check, base)
            r["milestones"] = [m for m in r.get("milestones", []) if m <= real]
            r["milestone_times"] = {k: v for k, v in (r.get("milestone_times") or {}).items()
                                    if float(k) <= real}
            r["peak_repaired"] = True

    return records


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
