import unittest

from alerts.alert_manager import AlertManager, format_alert
from config import ALERT_COOLDOWN, ALERT_RESCORE_JUMP, ALERT_MAX_PER_SCAN


class FakeNotifier:
    configured = True

    def __init__(self):
        self.messages = []

    def send(self, text):
        self.messages.append(text)
        return True


def coin(addr="A1", score=90, conf=80, risk=0, symbol="GEM"):
    return dict(address=addr, symbol=symbol, name="Gem <x>", chain="solana",
                final_score=score, confidence=conf, risk_score=risk, conviction_score=70,
                grade="S", verdict="🔥 ALPHA CANDIDATE", price=0.00123, fdv=200000,
                market_cap=200000, liquidity=120000, volume=900000, pair_created=0,
                price_change_5m=12.0, price_change_1h=60.0, buys_1h=900, sells_1h=200,
                url="https://dexscreener.com/solana/A1")


class TestAlertManager(unittest.TestCase):

    def setUp(self):
        self.n = FakeNotifier()
        self.m = AlertManager(self.n, state_file=None)

    def test_new_coin_alerts_once(self):
        self.assertEqual(len(self.m.process([coin()], now=1000)), 1)
        self.assertEqual(len(self.m.process([coin()], now=1060)), 0)

    def test_thresholds(self):
        self.assertEqual(self.m.process([coin(score=50), coin("B", risk=25)], now=1), [])

    def test_upgrade_realerts(self):
        self.m.process([coin(score=82)], now=1000)
        self.assertEqual(len(self.m.process([coin(score=82 + ALERT_RESCORE_JUMP)], now=1010)), 1)
        self.assertIn("UPGRADE", self.n.messages[-1])

    def test_cooldown(self):
        self.m.process([coin()], now=1000)
        self.assertEqual(len(self.m.process([coin()], now=1000 + ALERT_COOLDOWN)), 1)

    def test_max_per_scan(self):
        coins = [coin(addr=str(i)) for i in range(ALERT_MAX_PER_SCAN + 3)]
        self.assertEqual(len(self.m.process(coins, now=1)), ALERT_MAX_PER_SCAN)

    def test_modes(self):
        c = coin(score=65, conf=45, risk=22)
        self.assertTrue(AlertManager(self.n, state_file=None, mode="aggressive").qualifies(c))
        self.assertFalse(AlertManager(self.n, state_file=None, mode="strict").qualifies(c))
        self.assertTrue(AlertManager(self.n, state_file=None, mode="strict").blockers(c))

    def test_message_escapes_html(self):
        msg = format_alert(coin())
        self.assertIn("Gem &lt;x&gt;", msg)
        self.assertIn("$GEM", msg)


if __name__ == "__main__":
    unittest.main()
