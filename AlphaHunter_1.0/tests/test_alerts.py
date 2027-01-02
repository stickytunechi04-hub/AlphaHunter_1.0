import unittest

import alerts.alert_manager as am
from alerts.alert_manager import AlertManager, format_alert
from safety.checker import SafetyChecker, SafetyResult
from config import ALERT_COOLDOWN, ALERT_MAX_PER_SCAN, ALERT_MAX_PER_TOKEN


class FakeNotifier:
    configured = True

    def __init__(self):
        self.messages = []

    def send(self, text):
        self.messages.append(text)
        return True


def coin(addr="A1", score=90, conf=80, risk=0, symbol="GEM", grade="S", price=0.00123,
         liq=120000, buys=900, sells=200, h1=60.0):
    return dict(address=addr, symbol=symbol, name="Gem <x>", chain="solana",
                final_score=score, confidence=conf, risk_score=risk, conviction_score=70,
                grade=grade, verdict="🔥 ALPHA CANDIDATE", price=price, fdv=200000,
                market_cap=200000, liquidity=liq, volume=900000, pair_created=0,
                price_change_5m=12.0, price_change_1h=h1, buys_1h=buys, sells_1h=sells,
                url="https://dexscreener.com/solana/A1")


class TestAlertManager(unittest.TestCase):

    def setUp(self):
        self.n = FakeNotifier()
        self.m = AlertManager(self.n, state_file=None)

    def test_new_coin_alerts_once(self):
        self.assertEqual(len(self.m.process([coin()], now=1000)), 1)
        self.assertEqual(len(self.m.process([coin()], now=1060)), 0)

    def test_other_chains_tracked_but_not_pinged(self):
        bsc = dict(coin("B1"), chain="bsc")
        sent = self.m.process([bsc, coin("S1")], now=1000)
        self.assertEqual(len(sent), 2)                          # both tracked as alerts
        self.assertEqual([c["notified"] for c in sent], [False, True])
        self.assertEqual(len(self.n.messages), 1)               # only the Solana one pinged

    def test_thresholds(self):
        self.assertEqual(self.m.process([coin(score=50), coin("B", risk=25)], now=1), [])

    def test_one_alert_per_token_by_default(self):
        self.m.process([coin(score=80, grade="A", price=1.0)], now=1)
        self.assertEqual(self.m.process([coin(score=95, grade="S+", price=5.0)], now=10**6), [])

    def test_copycat_blocked(self):
        self.m.observe([coin("A1", symbol="WINSTON"), coin("B2", symbol="winston"),
                        coin("C3", symbol="OTHER")], now=1)
        self.assertIn("copycat", " ".join(self.m.blockers(coin("A1", symbol="WINSTON"))))
        self.assertFalse(any("copycat" in b for b in self.m.blockers(coin("C3", symbol="OTHER"))))

    def test_copycat_window_expires(self):
        self.m.observe([coin("A1", symbol="X")], now=0)
        self.m.observe([coin("B2", symbol="X")], now=25 * 3600)
        self.assertEqual(self.m.copies(coin("B2", symbol="X")), 1)

    def test_safety_blocks_and_notes(self):
        verdicts = {"A1": SafetyResult(False, ["RugCheck danger: Top 10 holders"]),
                    "B2": SafetyResult(True, [], "🛡 RugCheck OK (score 3)")}
        m = AlertManager(self.n, state_file=None, safety=lambda c: verdicts[c["address"]])
        sent = m.process([coin("A1"), coin("B2")], now=1)
        self.assertEqual([c["address"] for c in sent], ["B2"])
        self.assertIn("RugCheck OK", self.n.messages[-1])

    def test_shadow_candidates(self):
        verdicts = {"A1": SafetyResult(False, ["insiders 60%"]),
                    "B2": SafetyResult(False, ["rug check unavailable"], status="error")}
        m = AlertManager(self.n, state_file=None, safety=lambda c: verdicts[c["address"]])
        m.observe([coin("C3", symbol="DUP"), coin("D4", symbol="DUP")], now=1)
        m.process([coin("A1"), coin("B2"), coin("C3", symbol="DUP"),
                   coin("E5", symbol="LOW", score=10)], now=1)
        kinds = {c["address"]: k for c, k, _ in m.shadow}
        self.assertEqual(kinds, {"A1": "blocked_safety", "C3": "blocked_copycat"})
        self.assertEqual(self.n.messages, [])        # nothing alerted

    def test_safety_error_blocks_then_retries(self):
        calls = []

        def flaky(chain, address):
            calls.append(1)
            if len(calls) == 1:
                raise ConnectionError("down")
            return SafetyResult(True, [], "ok")

        checker = SafetyChecker(enabled=True, check=flaky, blocked_file=None)
        self.assertFalse(checker(coin(), now=0).safe)
        self.assertFalse(checker(coin(), now=30).safe)      # cached error, no new call
        self.assertTrue(checker(coin(), now=61).safe)       # retried after 60s
        self.assertEqual(len(calls), 2)


class TestStickyBlocks(unittest.TestCase):
    """Schrodinger / POINTLESS / TERMINUS: blocked, passed a later re-check, alerted, rugged."""

    def test_blocked_token_stays_blocked(self):
        import os, tempfile
        answers = [SafetyResult(False, ["RugCheck danger: Creator history of rugged tokens"]),
                   SafetyResult(True, [], "ok")]
        path = os.path.join(tempfile.mkdtemp(), "blocked.json")
        checker = SafetyChecker(enabled=True, check=lambda c, a: answers.pop(0), blocked_file=path)
        first = checker(coin(), now=0)
        self.assertFalse(first.safe)
        later = checker(coin(), now=10_000)                     # cache long expired
        self.assertFalse(later.safe)
        self.assertIs(checker(coin(), now=20_000), later)       # same object: printed once
        self.assertEqual(len(answers), 1)                       # never asked the API again
        # survives a restart
        again = SafetyChecker(enabled=True, check=lambda c, a: SafetyResult(True), blocked_file=path)
        self.assertFalse(again(coin(), now=0).safe)

    def test_api_errors_are_not_sticky(self):
        def down(chain, address):
            raise ConnectionError("down")
        checker = SafetyChecker(enabled=True, check=down, blocked_file=None)
        checker(coin(), now=0)
        self.assertEqual(checker.blocked, {})


class TestRepeatAlerts(unittest.TestCase):
    """Old UPGRADE / STILL HOT behaviour, only when ALERT_REPEATS = True."""

    def setUp(self):
        self._old = am.ALERT_REPEATS
        am.ALERT_REPEATS = True
        self.n = FakeNotifier()
        self.m = AlertManager(self.n, state_file=None)

    def tearDown(self):
        am.ALERT_REPEATS = self._old

    def test_upgrade_needs_better_grade(self):
        self.m.process([coin(score=80, grade="A")], now=1000)
        # score jump but same grade -> no alert (just noise)
        self.assertEqual(self.m.process([coin(score=89, grade="A")], now=1010), [])
        # better grade + jump -> upgrade
        self.assertEqual(len(self.m.process([coin(score=91, grade="S")], now=1020)), 1)
        self.assertIn("UPGRADE", self.n.messages[-1])

    def test_no_realert_when_price_fell(self):
        self.m.process([coin(score=80, grade="A", price=1.0)], now=1000)
        self.assertEqual(self.m.process([coin(score=95, grade="S+", price=0.9)], now=1010), [])

    def test_cooldown_needs_price_gain(self):
        self.m.process([coin(price=1.0)], now=1000)
        later = 1000 + ALERT_COOLDOWN
        self.assertEqual(self.m.process([coin(price=1.05)], now=later), [])
        self.assertEqual(len(self.m.process([coin(price=1.2)], now=later)), 1)

    def test_max_per_token(self):
        t = 0
        for i, g in enumerate(["B", "A", "S", "S+"]):
            t += ALERT_COOLDOWN
            self.m.process([coin(score=60 + i * 10, grade=g, price=1 + i)], now=t)
        self.assertEqual(len(self.n.messages), ALERT_MAX_PER_TOKEN)

    def test_quality_gates(self):
        self.assertIn("liq", " ".join(self.m.blockers(coin(liq=20000))))
        self.assertIn("selling", " ".join(self.m.blockers(coin(buys=100, sells=200))))
        self.assertIn("dumping", " ".join(self.m.blockers(coin(h1=-15))))
        self.assertIn("overextended", " ".join(self.m.blockers(coin(h1=220))))

    def test_max_per_scan(self):
        coins = [coin(addr=str(i)) for i in range(ALERT_MAX_PER_SCAN + 3)]
        self.assertEqual(len(self.m.process(coins, now=1)), ALERT_MAX_PER_SCAN)

    def test_modes(self):
        c = coin(score=60, conf=50, risk=15)
        self.assertTrue(AlertManager(self.n, state_file=None, mode="aggressive").qualifies(c))
        self.assertFalse(AlertManager(self.n, state_file=None, mode="strict").qualifies(c))
        self.assertTrue(AlertManager(self.n, state_file=None, mode="strict").blockers(c))

    def test_message_escapes_html(self):
        msg = format_alert(coin())
        self.assertIn("Gem &lt;x&gt;", msg)
        self.assertIn("$GEM", msg)


if __name__ == "__main__":
    unittest.main()


class TestSharedStateFile(unittest.TestCase):

    def test_strategies_do_not_erase_each_other(self):
        import json, os, tempfile
        from alerts.alert_manager import AlertManager
        path = os.path.join(tempfile.mkdtemp(), "state.json")
        a = AlertManager(None, state_file=path, strategy="survivor", notify=False)
        b = AlertManager(None, state_file=path, strategy="launch", notify=False)
        a.state["survivor|solana:X"] = {"count": 1}
        a._save()
        b.state["solana:Y"] = {"count": 1}
        b._save()                                   # used to overwrite survivor's coin
        with open(path) as f:
            self.assertEqual(set(json.load(f)), {"survivor|solana:X", "solana:Y"})
        self.assertIn("survivor|solana:X", AlertManager(None, state_file=path, strategy="survivor").state)
