import time
import unittest

from alerts.alert_manager import AlertManager
from alerts.tracker import OutcomeTracker
from api import geckoterminal
from strategies import survivor

NOW = time.time()


def coin(addr="S1", symbol="OLDIE", days=10, liq=300_000, mcap=3_000_000, vol=2_000_000,
         buys=400, sells=250, m5=1.0, h1=12.0, h24=35.0, chain="solana"):
    return dict(address=addr, symbol=symbol, name=symbol, chain=chain, url="u", pair_address="P",
                pair_created=int((NOW - days * 86400) * 1000), liquidity=liq, market_cap=mcap,
                fdv=mcap, volume=vol, buys_1h=buys, sells_1h=sells, buys_5m=10, sells_5m=5,
                price_change_5m=m5, price_change_1h=h1, price_change_24h=h24, price=1.0,
                final_score=40, confidence=40, risk_score=5, grade="D", conviction_score=10,
                verdict="x")


class FakeNotifier:
    def __init__(self):
        self.messages = []

    def send(self, text):
        self.messages.append(text)
        return True


class TestSurvivorRules(unittest.TestCase):

    def test_healthy_survivor_qualifies(self):
        self.assertEqual(survivor.blockers(coin(), now=NOW), [])
        self.assertGreater(survivor.score(coin(), now=NOW), 50)

    def test_v2_solana_and_week_old_only(self):
        v2 = survivor.RULES["survivor_v2"]
        self.assertEqual(survivor.blockers(coin(days=10), now=NOW, rules=v2), [])
        self.assertTrue(any("chain" in b for b in survivor.blockers(coin(chain="bsc"), now=NOW, rules=v2)))
        self.assertTrue(any("too new" in b for b in survivor.blockers(coin(days=5), now=NOW, rules=v2)))
        self.assertEqual(survivor.blockers(coin(chain="bsc"), now=NOW), [])        # old Survivor unchanged

    def test_each_rule(self):
        cases = {
            "too new": coin(days=1),
            "liq": coin(liq=50_000),
            "mcap": coin(mcap=150_000_000, liq=8_000_000),
            "thin pool": coin(liq=120_000, mcap=5_000_000),
            "trades/1h": coin(buys=40, sells=30),
            "selling": coin(buys=200, sells=300),
            "1h +80%": coin(h1=80),
            "24h": coin(h24=-20),
            "dropping now": coin(m5=-6),
        }
        for expected, c in cases.items():
            reasons = " ".join(survivor.blockers(c, now=NOW))
            self.assertIn(expected, reasons, f"{expected!r} not in {reasons!r}")

    def test_loose_variant_accepts_what_strict_rejects(self):
        c = coin(days=2.5, liq=70_000, mcap=1_000_000, buys=40, sells=30, h1=1.0)
        self.assertTrue(survivor.blockers(c, now=NOW))
        loose = AlertManager(FakeNotifier(), state_file=None, strategy="survivor_loose")
        self.assertEqual(loose.blockers(c), [])
        strict = AlertManager(FakeNotifier(), state_file=None, strategy="survivor")
        self.assertNotEqual(loose._key(c), strict._key(c))

    def test_launch_scores_dont_matter(self):
        # launch engine hates old coins (low final_score) — survivor ignores it
        m = AlertManager(FakeNotifier(), state_file=None, strategy="survivor")
        self.assertTrue(m.qualifies(coin()))


class TestStrategySeparation(unittest.TestCase):

    def test_survivor_alerts_and_launch_silent(self):
        n = FakeNotifier()
        surv = AlertManager(n, state_file=None, strategy="survivor", notify=True)
        launch = AlertManager(n, state_file=None, strategy="launch", notify=False)
        hot = dict(coin("HOT"), final_score=90, confidence=90, grade="S+", risk_score=0,
                   buys_1h=900, sells_1h=200, price_change_1h=20)
        s1 = surv.process([coin(), hot])
        s2 = launch.process([hot])
        self.assertEqual(len(s1), 2)
        self.assertEqual(len(s2), 1)
        self.assertEqual(len(n.messages), 2)                 # launch was silent
        self.assertTrue(all("SURVIVOR" in m for m in n.messages))
        self.assertEqual({c["strategy"] for c in s1}, {"survivor"})
        self.assertEqual(s2[0]["strategy"], "launch")
        # same token alerted by both strategies: separate memory
        self.assertNotEqual(surv._key(hot), launch._key(hot))

    def test_survivor_ranked_by_survivor_score(self):
        m = AlertManager(FakeNotifier(), state_file=None, strategy="survivor")
        weak = coin("W", h1=4, buys=260, sells=250)
        strong = coin("S", h1=15, buys=600, sells=200)
        sent = m.process([weak, strong])
        self.assertEqual([c["address"] for c in sent], ["S", "W"])


class TestScorecardByStrategy(unittest.TestCase):

    def test_sections_and_costs(self):
        t = OutcomeTracker(history_file=None, price_lookup=lambda r: {})
        t.record(dict(coin("A"), strategy="survivor", alert_reason="NEW"), now=0)
        t.record(dict(coin("B"), strategy="launch", alert_reason="NEW"), now=0)
        t.records[0]["checks"] = {"1": {"pct": 10.0}, "6": {"pct": 10.0}, "24": {"pct": 10.0}}
        card = t.scorecard()
        self.assertIn("SURVIVOR strategy (older coins) — Telegram — 1 alerts", card)
        self.assertIn("LAUNCH strategy (new coins) — silent — 1 alerts", card)
        self.assertIn("SURVIVOR-LOOSE (relaxed rules) — silent — 0 alerts", card)
        self.assertIn("after 3% fees+slippage", card)
        self.assertIn("avg   +7.0%", card)                   # 10% - 3% cost


class TestSilentFollowups(unittest.TestCase):

    def test_silent_alerts_get_no_telegram_followups(self):
        n = FakeNotifier()
        t = OutcomeTracker(n, history_file=None, price_lookup=lambda r: {("solana", "L"): 3.0, ("solana", "S"): 3.0})
        t.record(dict(coin("L", symbol="LAUNCHY"), strategy="launch", notified=False, alert_reason="NEW"), now=0)
        t.record(dict(coin("S"), strategy="survivor", notified=True, alert_reason="NEW"), now=0)
        t.check_due(now=3600)
        self.assertTrue(n.messages)
        self.assertTrue(any("OLDIE" in m for m in n.messages))
        self.assertFalse(any("LAUNCHY" in m for m in n.messages))
        self.assertEqual(len([r for r in t.records if r["checks"]]), 2)   # both still tracked


class TestGeckoTerminal(unittest.TestCase):

    def test_address_parsing(self):
        pool = {"relationships": {"base_token": {"data": {"id": "solana_Mint111"}}}}
        self.assertEqual(geckoterminal.token_address(pool), "Mint111")
        self.assertEqual(geckoterminal.token_address({"relationships": {}}), None)
        self.assertEqual(geckoterminal.token_address({"relationships": {"base_token": {"data": {"id": "eth_0xAbC_d"}}}}), "0xAbC_d")

    def test_spread_out_dedup_retry(self):
        from api import gecko_limit
        gecko_limit.limiter = gecko_limit.Limiter(per_minute=1000)
        geckoterminal._lists.clear()
        geckoterminal._errors.clear()
        calls = []

        class R:
            def __init__(self, data): self.data = data
            def raise_for_status(self): pass
            def json(self): return self.data

        def get(url, **kw):
            calls.append(url)
            if "/eth/" in url:
                raise ConnectionError("blocked")
            ids = ["solana_A", "solana_A", "base_B"]
            return R({"data": [{"relationships": {"base_token": {"data": {"id": i}}}} for i in ids]})

        urls = geckoterminal.source_urls()
        out = geckoterminal.trending_addresses(now=10_000, get=get, per_call=3)
        self.assertEqual(out, ["A", "B"])
        self.assertEqual(len(calls), 3)                       # no burst: 3 lists per call
        for i in range(1, 10):                                # later scans fetch the rest
            geckoterminal.trending_addresses(now=10_000 + i * 30, get=get, per_call=3)
        self.assertEqual(set(calls), set(urls))               # every list tried
        eth_calls = [c for c in calls if "/eth/" in c]
        self.assertGreater(len(eth_calls), 5)                 # failed lists are retried ...
        self.assertTrue(all(geckoterminal._lists[u]["addresses"] for u in urls if "/eth/" not in u))
        before = len(calls)
        geckoterminal.trending_addresses(now=10_000 + 10 * 30 + 1, get=lambda *a, **k: 1 / 0, per_call=0)
        self.assertEqual(len(calls), before)                  # per_call=0: cache only


if __name__ == "__main__":
    unittest.main()


class TestMovementFilters(unittest.TestCase):
    """Survivor picked tokenized stocks / wrapped coins that moved ~0% — they can't beat fees."""

    def test_not_memecoins_are_rejected(self):
        for sym in ("GOOGLc", "NVDAc", "ANTc", "TSLAx", "SOL", "WETH", "USDC", "crvUSD", "cirBTC", "wstETH"):
            reasons = " ".join(survivor.blockers(coin(symbol=sym), now=NOW))
            self.assertTrue("stock" in reasons or "wrapped" in reasons, sym)
        self.assertIsNone(survivor.not_a_meme(coin(symbol="Basecat")))
        self.assertIsNone(survivor.not_a_meme(coin(symbol="BANANAS31")))
        self.assertIsNone(survivor.not_a_meme(coin(symbol="KTA")))

    def test_flat_coin_is_rejected(self):
        c = coin(h1=3.5, h24=4.0)
        self.assertIn("flat", " ".join(survivor.blockers(c, now=NOW)))
        loose = survivor.RULES["survivor_loose"]
        self.assertIn("flat", " ".join(survivor.blockers(c, now=NOW, rules=loose)))     # 4% < 6%
        c = coin(h1=3.5, h24=8.0)                                                       # 8%: loose ok, strict no
        self.assertNotIn("flat", " ".join(survivor.blockers(c, now=NOW, rules=loose)))
        self.assertIn("flat", " ".join(survivor.blockers(c, now=NOW)))

    def test_sleepy_coin_is_rejected(self):
        c = coin(liq=1_000_000, mcap=10_000_000, vol=400_000)        # trades 0.4x its pool per day
        self.assertIn("sleepy", " ".join(survivor.blockers(c, now=NOW)))

    def test_rejection_summary(self):
        stats = survivor.RejectionStats()
        stats.add([coin(), coin(addr="S2", symbol="NEWBIE", days=1), coin(addr="S3", symbol="NVDAc")],
                  now=NOW)
        text = stats.summary("SURV")
        self.assertIn("1 passed", text)
        self.assertIn("too new", text)
        self.assertIn("NEWBIE", text)            # near miss: failed one rule only


class TestMoreDiscovery(unittest.TestCase):

    def test_reads_trending_pages_and_top_pools_per_network(self):
        urls = geckoterminal.source_urls(["solana"])
        self.assertEqual(len(urls), 5)
        self.assertTrue(urls[0].endswith("/solana/trending_pools"))
        self.assertIn("trending_pools?page=3", urls[2])
        self.assertIn("pools?sort=h24_volume_usd_desc", urls[3])
        self.assertTrue(urls[4].endswith("&page=2"))


class TestGeckoLimiter(unittest.TestCase):

    def test_budget_per_minute_and_cooldown(self):
        from api.gecko_limit import Limiter
        lim = Limiter(per_minute=3, cooldown_seconds=60)
        self.assertEqual([lim.take(0), lim.take(1), lim.take(2), lim.take(3)], [True, True, True, False])
        self.assertTrue(lim.take(61))                      # oldest call left the window
        lim.cooldown(70)
        self.assertFalse(lim.take(100))                    # paused after a 429
        self.assertTrue(lim.take(131))

    def test_429_pauses_discovery(self):
        from api import gecko_limit
        import requests
        gecko_limit.limiter = gecko_limit.Limiter(per_minute=100)
        geckoterminal._lists.clear()
        geckoterminal._errors.clear()
        calls = []

        def get(url, **kw):
            calls.append(url)
            response = requests.Response()
            response.status_code = 429
            raise requests.HTTPError(response=response)

        geckoterminal.trending_addresses(now=5_000, get=get, per_call=3)
        self.assertEqual(len(calls), 1)                    # stopped at the first 429
        geckoterminal.trending_addresses(now=5_030, get=get, per_call=3)
        self.assertEqual(len(calls), 1)                    # still cooling down
        self.assertIn("429", " ".join(geckoterminal._errors.values()))
