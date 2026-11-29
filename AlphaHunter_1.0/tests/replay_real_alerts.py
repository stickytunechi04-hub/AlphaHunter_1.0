"""Replay the 18 real alerts from 2026-11-29 through the current rules.
Run:  python -m tests.replay_real_alerts
(5m txns weren't in the alerts, so they're set neutral.)"""
import contextlib, io, json, os, time

from alerts.alert_manager import AlertManager
from core.scanner import Scanner

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "real_alerts_2026-11-29.json")


def main():
    rows = json.load(open(FIXTURE, encoding="utf-8"))
    now = int(time.time() * 1000)
    pairs = []
    for i, (sym, chain, price, mcap, liq, vol, age, m5, h1, b1, s1) in enumerate(rows):
        pairs.append({
            "chainId": chain, "baseToken": {"address": f"addr{i:02}", "symbol": sym, "name": sym},
            "priceUsd": price, "liquidity": {"usd": liq}, "volume": {"h24": vol},
            "fdv": mcap, "marketCap": mcap, "pairCreatedAt": now - int(age * 3600e3),
            "priceChange": {"m5": m5, "h1": h1},
            "txns": {"m5": {"buys": 10, "sells": 10}, "h1": {"buys": b1, "sells": s1}},
            "boosts": {"active": 1},
            "info": {"imageUrl": "x", "websites": [{"url": "x"}],
                     "socials": [{"type": "twitter", "url": "x"}, {"type": "telegram", "url": "x"}]},
        })
    with contextlib.redirect_stdout(io.StringIO()):
        coins = Scanner().analyze(pairs)
    coins.sort(key=lambda c: c["address"])
    for mode in ("aggressive", "balanced", "strict"):
        m = AlertManager(None, state_file=None, mode=mode)
        print(f"{mode:<10}: {sum(not m.blockers(c) for c in coins)}/{len(coins)} would alert")
    m = AlertManager(None, state_file=None)
    print()
    for c in coins:
        b = m.blockers(c)
        print(f"  {c['symbol']:<14} score {c['final_score']:>3} conf {c['confidence']:>3} "
              f"risk {c['risk_score']:>2} {c['grade']:<2} "
              f"{'ALERT' if not b else 'blocked: ' + ', '.join(b)}")


if __name__ == "__main__":
    main()
