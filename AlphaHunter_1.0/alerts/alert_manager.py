"""
=========================================
AlphaHunter Alert Manager
=========================================

Decides WHICH coins deserve an alert and remembers what was
already sent, so the same token never spams the chat.

A coin alerts when it passes the hard quality gates (liquidity,
net buying, not dumping, not overextended, not a copycat name),
the mode's score / confidence / risk thresholds, and the rug check
(RugCheck / GoPlus). By default each token alerts ONCE
(ALERT_REPEATS = False). With repeats on:
  - NEW:       never alerted before
  - UPGRADE:   grade improved AND score jumped, price not lower
  - STILL HOT: cooldown passed and price is 10%+ above last alert
Max ALERT_MAX_PER_TOKEN alerts per token.
"""

import html
import json

from strategies import graduation, survivor
import os
import time

from config import (
    ALERT_MODES,
    ALERT_MODE,
    ALERT_RESCORE_JUMP,
    ALERT_MAX_PER_TOKEN,
    ALERT_MIN_LIQUIDITY,
    ALERT_REQUIRE_NET_BUYING,
    ALERT_MAX_DROP_1H,
    ALERT_MAX_PUMP_1H,
    ALERT_REPEATS,
    COPYCAT_WINDOW_HOURS,
    COPYCAT_BLOCK,
    NOTIFY_CHAINS,
    ALERT_COOLDOWN,
    ALERT_MAX_PER_SCAN,
    ALERT_STATE_FILE,
)


GRADES = ["S+", "S", "A+", "A", "B+", "B", "C", "D", "F"]


class AlertManager:

    def __init__(self, notifier, state_file=ALERT_STATE_FILE, mode=ALERT_MODE, safety=None,
                 strategy="launch", notify=True):

        if mode not in ALERT_MODES:
            raise ValueError(f"Unknown alert mode {mode!r}: choose {', '.join(ALERT_MODES)}")

        self.mode = mode
        self.rules = ALERT_MODES[mode]
        self.strategy = strategy      # "launch" or "survivor"
        self.notify = notify          # False = track silently (paper only)
        self.notifier = notifier
        self.state_file = state_file
        self.state = self._load()
        self.safety = safety          # callable(coin) -> SafetyResult, or None
        self.shadow = []              # filled by process()
        self.safety_log = []          # filled by process()
        self.names = {}               # symbol -> {token_key: last_seen}

    ####################################
    # Copycat registry
    ####################################

    @staticmethod
    def _name(coin):

        return "".join(ch for ch in str(coin.get("symbol", "")).upper() if ch.isalnum())

    def observe(self, coins, now=None):
        """Remember every token seen (filtered or not) to spot same-name clones."""

        now = time.time() if now is None else now
        cutoff = now - COPYCAT_WINDOW_HOURS * 3600

        for coin in coins:
            name = self._name(coin)
            if name:
                self.names.setdefault(name, {})[self._name_key(coin)] = now

        for name in list(self.names):
            seen = {k: t for k, t in self.names[name].items() if t >= cutoff}
            if seen:
                self.names[name] = seen
            else:
                del self.names[name]

    def copies(self, coin):
        """How many different tokens share this coin's name (1 = unique)."""

        return max(len(self.names.get(self._name(coin), {})), 1)

    ####################################
    # State persistence
    ####################################

    def _load(self):

        if self.state_file and os.path.exists(self.state_file):
            try:
                with open(self.state_file) as f:
                    return json.load(f)
            except (OSError, ValueError):
                pass

        return {}

    def _save(self):

        if not self.state_file:
            return

        # several strategies share one file: merge, never overwrite the others' coins
        merged = {}
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file) as f:
                    merged = json.load(f)
            except (OSError, ValueError):
                merged = {}
        merged.update(self.state)

        tmp = self.state_file + ".tmp"

        with open(tmp, "w") as f:
            json.dump(merged, f, indent=1)

        os.replace(tmp, self.state_file)

    ####################################
    # Rules
    ####################################

    def blockers(self, coin):
        """Why a coin does NOT qualify (empty list = qualifies)."""

        if self.strategy.startswith("survivor"):
            out = survivor.blockers(coin, rules=survivor.RULES[self.strategy])
            if COPYCAT_BLOCK and self.copies(coin) > 1:
                out.append(f"copycat name ({self.copies(coin)} tokens called {coin['symbol']})")
            return out

        if self.strategy == "graduation":
            out = graduation.blockers(coin)
            if COPYCAT_BLOCK and self.copies(coin) > 1:
                out.append(f"copycat name ({self.copies(coin)} tokens called {coin['symbol']})")
            return out

        r = self.rules
        out = []

        # hard quality gates
        if coin["liquidity"] < ALERT_MIN_LIQUIDITY:
            out.append(f"liq ${coin['liquidity'] / 1000:.0f}K<${ALERT_MIN_LIQUIDITY // 1000}K")

        if ALERT_REQUIRE_NET_BUYING and coin["buys_1h"] <= coin["sells_1h"]:
            out.append(f"selling {coin['buys_1h']}/{coin['sells_1h']}")

        if coin["price_change_1h"] <= ALERT_MAX_DROP_1H:
            out.append(f"dumping {coin['price_change_1h']:+.0f}%")

        if coin["price_change_1h"] >= ALERT_MAX_PUMP_1H:
            out.append(f"overextended {coin['price_change_1h']:+.0f}%")

        if COPYCAT_BLOCK and self.copies(coin) > 1:
            out.append(f"copycat name ({self.copies(coin)} tokens called {coin['symbol']})")

        # mode thresholds
        if coin["final_score"] < r["score"]:
            out.append(f"score {coin['final_score']}<{r['score']}")

        if coin["confidence"] < r["confidence"]:
            out.append(f"conf {coin['confidence']}<{r['confidence']}")

        if coin["risk_score"] > r["risk"]:
            out.append(f"risk {coin['risk_score']}>{r['risk']}")

        return out

    def qualifies(self, coin):

        return not self.blockers(coin)

    def should_alert(self, coin, now=None):

        if not self.qualifies(coin):
            return False, ""

        now = time.time() if now is None else now

        last = self.state.get(self._key(coin))

        if last is None:
            return True, "NEW"

        if not ALERT_REPEATS:
            return False, ""

        if last.get("count", 1) >= ALERT_MAX_PER_TOKEN:
            return False, ""

        # never re-alert a coin whose price fell since the last alert
        if coin["price"] < last.get("price", 0) * 0.98:
            return False, ""

        better_grade = GRADES.index(coin["grade"]) < GRADES.index(last.get("grade", "F"))

        if better_grade and coin["final_score"] - last["score"] >= ALERT_RESCORE_JUMP:
            return True, "UPGRADE"

        if (
            now - last["time"] >= ALERT_COOLDOWN
            and coin["final_score"] >= last["score"]
            and coin["price"] > last.get("price", 0) * 1.10
        ):
            return True, "STILL HOT"

        return False, ""

    def _key(self, coin):

        key = f"{coin.get('chain', '')}:{coin['address']}"

        return key if self.strategy == "launch" else f"{self.strategy}|{key}"

    def _name_key(self, coin):

        return f"{coin.get('chain', '')}:{coin['address']}"

    ####################################
    # Main entry
    ####################################

    def process(self, coins, now=None):

        now = time.time() if now is None else now

        sent = []
        self.shadow = []       # (coin, kind, note): good coins stopped only by a filter
        self.safety_log = []   # (coin, SafetyResult) for every rug check this scan

        if self.strategy.startswith("survivor"):
            for coin in coins:
                coin["survivor_score"] = survivor.score(coin, now)
            coins = sorted(coins, key=lambda c: c["survivor_score"], reverse=True)

        for coin in coins:

            # copycat is the ONLY thing stopping this coin -> shadow-track it
            blockers = self.blockers(coin)
            if (
                blockers
                and all(b.startswith("copycat") for b in blockers)
                and self._key(coin) not in self.state
            ):
                self.shadow.append((dict(coin, strategy=self.strategy), "blocked_copycat", blockers[0]))

            if len(sent) >= ALERT_MAX_PER_SCAN:
                break

            ok, reason = self.should_alert(coin, now)

            if not ok:
                continue

            # rug / honeypot check last: it costs an API call
            if self.safety is not None:
                result = self.safety(coin)
                self.safety_log.append((coin, result))
                if not result.safe:
                    if result.status != "error":       # API down is not a verdict
                        self.shadow.append((dict(coin, strategy=self.strategy), "blocked_safety",
                                            "; ".join(result.reasons[:2])))
                    continue

            # phone pings only for chains you can trade (others are still tracked as paper alerts)
            ping = self.notify and (not NOTIFY_CHAINS or coin.get("chain") in NOTIFY_CHAINS)
            coin = dict(coin, alert_reason=reason, strategy=self.strategy, notified=ping,
                        safety_note=result.note if self.safety is not None else "")

            delivered = (
                self.notifier.send(format_alert(coin, reason))
                if ping and self.notifier is not None
                else True                     # silent paper alert
            )

            if delivered:

                previous = self.state.get(self._key(coin), {})

                self.state[self._key(coin)] = {
                    "symbol": coin["symbol"],
                    "score": coin["final_score"],
                    "grade": coin["grade"],
                    "price": coin["price"],
                    "time": now,
                    "count": previous.get("count", 0) + 1,
                }

                sent.append(coin)

        if sent:
            self._save()

        return sent


####################################
# Message format
####################################

def _money(value):

    if value >= 1_000_000:
        return f"${value / 1_000_000:.2f}M"

    if value >= 1_000:
        return f"${value / 1_000:.1f}K"

    return f"${value:.0f}"


def _age(pair_created, now=None):

    if not pair_created:
        return "?"

    hours = ((now or time.time()) * 1000 - pair_created) / 3_600_000

    if hours < 1:
        return f"{int(hours * 60)}m"

    if hours < 48:
        return f"{hours:.1f}h"

    return f"{hours / 24:.0f}d"


def format_alert(coin, reason="NEW"):

    e = html.escape

    if str(coin.get("strategy", "")).startswith("survivor"):
        from strategies.survivor import age_hours
        age = age_hours(coin)
        head = [
            f"🏛 <b>SURVIVOR</b>  score {coin.get('survivor_score', '?')}  [{reason}]",
            f"<b>${e(coin['symbol'])}</b> — {e(coin.get('name', ''))}  ({e(coin.get('chain', ''))})",
            f"Age: {age / 24:.1f} days" if age else "Age: ?",
            "",
            f"Price: ${coin['price']:.10g}",
            f"MCap: {_money(coin.get('market_cap') or coin['fdv'])}   Liq: {_money(coin['liquidity'])}",
            f"Vol 24h: {_money(coin['volume'])}",
            f"5m: {coin['price_change_5m']:+.1f}%   1h: {coin['price_change_1h']:+.1f}%   "
            f"24h: {coin['price_change_24h']:+.1f}%",
            f"Buys/Sells 1h: {coin['buys_1h']}/{coin['sells_1h']}",
            "",
            f"<code>{e(coin['address'])}</code>",
        ]
        if coin.get("url"):
            head.append(f'<a href="{e(coin["url"])}">DexScreener</a>')
        if coin.get("safety_note"):
            head.append(e(coin["safety_note"]))
        from config import SELL_PLANS
        plan = SELL_PLANS.get(coin.get("strategy"))
        if plan:
            head.append(f"\n🎯 Plan: sell at +{plan['take_profit']}% or after {plan['max_hours']}h "
                        "— reminders will follow.")
        head.append("\n🧪 Paper-trading phase: not proven yet. Not financial advice.")
        return "\n".join(head)

    lines = [
        f"<b>{e(coin['verdict'])}</b>  [{reason}]",
        f"<b>${e(coin['symbol'])}</b> — {e(coin.get('name', ''))}  ({e(coin.get('chain', ''))})",
        "",
        f"Grade: <b>{coin['grade']}</b>   Score: <b>{coin['final_score']}</b>   Conf: {coin['confidence']}%",
        f"Conviction: {coin['conviction_score']}   Risk: {coin['risk_score']}",
        "",
        f"Price: ${coin['price']:.10g}",
        f"MCap: {_money(coin.get('market_cap') or coin['fdv'])}   Liq: {_money(coin['liquidity'])}",
        f"Vol 24h: {_money(coin['volume'])}   Age: {_age(coin['pair_created'])}",
        f"5m: {coin['price_change_5m']:+.1f}%   1h: {coin['price_change_1h']:+.1f}%",
        f"Buys/Sells 1h: {coin['buys_1h']}/{coin['sells_1h']}",
        "",
        f"<code>{e(coin['address'])}</code>",
    ]

    if coin.get("url"):
        lines.append(f'<a href="{e(coin["url"])}">DexScreener</a>')

    if coin.get("safety_note"):
        lines.append(e(coin["safety_note"]))

    lines.append("\n⚠ Not financial advice. DYOR.")

    return "\n".join(lines)
