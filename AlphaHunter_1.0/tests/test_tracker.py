import unittest

from alerts.tracker import OutcomeTracker, format_followup

H = 3600


class FakeNotifier:
    def __init__(self):
        self.messages = []

    def send(self, text):
        self.messages.append(text)
        return True


def coin(addr="A1", price=1.0, grade="A", score=72):
    return dict(address=addr, symbol="GEM", chain="solana", pair_address="P1",
                url="https://dexscreener.com/x", alert_reason="NEW",
                grade=grade, final_score=score, price=price)


class TestTracker(unittest.TestCase):

    def make(self, prices):
        self.n = FakeNotifier()
        self.prices = prices
        return OutcomeTracker(self.n, history_file=None, checkpoints=[1, 6, 24],
                              price_lookup=lambda records: dict(self.prices))

    def test_checkpoints_fire_once_each(self):
        t = self.make({("solana", "A1"): 1.5})
        t.record(coin(), now=0)
        self.assertEqual(t.check_due(now=0.5 * H), [])
        done = t.check_due(now=1 * H)
        self.assertEqual([(h, res["pct"]) for _, h, res in done], [(1, 50.0)])
        self.assertEqual(t.check_due(now=1.1 * H), [])        # not twice
        self.assertIn("+50.0%", self.n.messages[-1])
        self.assertIn("+50% since alert", self.n.messages[0])

    def test_pc_off_skips_to_latest_checkpoint(self):
        t = self.make({("solana", "A1"): 0.8})
        t.record(coin(), now=0)
        done = t.check_due(now=10 * H)                     # 1h and 6h both due
        self.assertEqual([h for _, h, _ in done], [6])
        self.assertEqual(t.records[0]["missed"], [1])
        self.assertIn("actually 10.0h", self.n.messages[0])

    def test_vanished_token_counts_as_gone(self):
        t = self.make({})
        t.record(coin(), now=0)
        (_, _, res), = t.check_due(now=1 * H)
        self.assertTrue(res["gone"])
        self.assertEqual(res["pct"], -100.0)

    def test_lookup_failure_changes_nothing(self):
        t = self.make({})
        t.price_lookup = lambda r: (_ for _ in ()).throw(ConnectionError("down"))
        t.record(coin(), now=0)
        with self.assertRaises(ConnectionError):
            t.check_due(now=10 * H)
        self.assertEqual(t.records[0]["missed"], [])
        self.assertEqual(t.records[0]["checks"], {})

    def test_peaks_from_scans(self):
        t = self.make({})
        t.record(coin(), now=0)
        t.update_peaks([coin(price=2.5)])
        t.update_peaks([coin(price=1.2)])
        self.assertEqual(t.records[0]["peak_price"], 2.5)

    def test_scorecard(self):
        t = self.make({("solana", "A1"): 2.0, ("solana", "B2"): 0.5})
        t.record(coin("A1"), now=0)
        t.record(coin("B2", grade="B"), now=0)
        t.check_due(now=24 * H)
        card = t.scorecard()
        self.assertIn("2 alerts tracked", card)
        self.assertIn("24h: 2 checked · 1 up / 1 down (50% win) · avg +25.0%", card)
        self.assertIn("1h: no results yet", card)          # skipped while 'off'

    def test_profit_milestones_once_each(self):
        t = self.make({})
        t.record(coin(price=1.0), now=0)
        t.update_peaks([coin(price=1.6)], now=600)          # +60%
        t.update_peaks([coin(price=1.7)], now=900)          # still >50, no repeat
        t.update_peaks([coin(price=3.5)], now=1200)         # +250% -> 100 & 200 at once
        self.assertEqual(len(self.n.messages), 2)
        self.assertIn("+50% since alert", self.n.messages[0])
        self.assertIn("+200% since alert", self.n.messages[1])
        self.assertIn("3.5x", self.n.messages[1])
        self.assertEqual(t.records[0]["milestones"], [50, 100, 200])

    def test_poll_rate_limited_and_active_only(self):
        lookups = []
        t = self.make({("solana", "A1"): 2.0})
        inner = t.price_lookup
        t.price_lookup = lambda recs: lookups.append(len(recs)) or inner(recs)
        t.record(coin(), now=0)
        t.record(coin("OLD"), now=-48 * H)
        t.poll(now=10)
        t.poll(now=20)                                       # too soon
        self.assertEqual(lookups, [1])                       # only the recent alert
        self.assertIn("+100% since alert", self.n.messages[-1])

    def test_followup_escapes_html(self):
        r = dict(symbol="<x>", reason="NEW", grade="A", score=70, price=1.0,
                 peak_price=1.0, url="")
        self.assertIn("&lt;x&gt;", format_followup(r, 1, {"price": 1.1, "pct": 10.0, "hours": 1.0}))


if __name__ == "__main__":
    unittest.main()
