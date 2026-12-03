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

    def test_shadow_is_silent_and_separate(self):
        t = self.make({("solana", "A1"): 3.0, ("solana", "S1"): 0.05})
        t.record(coin("A1"), now=0)
        t.record(coin("S1"), now=0, kind="blocked_safety", note="insiders 60%")
        self.assertTrue(t.tracked(coin("S1")))
        t.update_peaks([coin("S1", price=9.0)], now=60)    # shadow milestone: no message
        self.assertEqual(self.n.messages, [])
        t.check_due(now=1 * H)
        self.assertEqual(len(self.n.messages), 2)     # A1 only: one +200% milestone + 1h check
        self.assertTrue(all("since alert" in m or "1h check" in m for m in self.n.messages))
        card = t.scorecard()
        self.assertIn("1 alerts tracked", card)
        self.assertIn("Shadow — 1 coins BLOCKED", card)
        self.assertIn("Blocked by rug check (1)", card)
        self.assertIn("1 rugged", card)                       # -95% counts as rugged
        self.assertIn("👻RUGCHK", t.details())
        self.assertIn("[insiders 60%]", t.details())

    def test_old_records_without_kind_are_alerts(self):
        t = self.make({})
        t.records.append({"time": 0, "symbol": "OLD", "chain": "solana", "address": "Z",
                          "reason": "NEW", "grade": "B", "score": 60, "price": 1.0,
                          "peak_price": 1.0, "checks": {}, "missed": []})
        self.assertIn("1 alerts tracked", t.scorecard())

    def test_exit_simulator_exact_timing(self):
        t = self.make({})
        t.record(coin("A1"), now=0)                      # pumps to +60% at 30 min, ends -50%
        t.record(coin("B2"), now=0)                      # never pumps, ends +10%
        t.update_peaks([coin("A1", price=1.6)], now=1800)
        t.records[0]["checks"] = {"1": {"pct": -20.0}, "6": {"pct": -50.0}}
        t.records[1]["checks"] = {"1": {"pct": 5.0}, "6": {"pct": 10.0}}
        rules = {name: (ret, approx) for name, ret, approx in t.simulate_exits(t.records)}
        self.assertEqual(rules["Hold 6h, then sell"][0], [-50.0, 10.0])
        self.assertEqual(rules["Sell all at +50%, else sell at 6h"], ([50.0, 10.0], 0))
        self.assertEqual(rules["Sell half at +50%, rest at 6h"][0], [0.0, 10.0])
        self.assertEqual(rules["Sell all at 2x, else sell at 6h"][0], [-50.0, 10.0])
        self.assertIn("Exit simulator", t.scorecard())

    def test_exit_simulator_target_after_window_doesnt_count(self):
        t = self.make({})
        t.record(coin("A1"), now=0)
        t.update_peaks([coin("A1", price=2.5)], now=10 * H)   # 2x only after 10h
        t.records[0]["checks"] = {"6": {"pct": -30.0}}
        rules = {n: r for n, r, _ in t.simulate_exits(t.records)}
        self.assertEqual(rules["Sell all at 2x, else sell at 6h"], [-30.0])

    def test_exit_simulator_legacy_records_use_peak(self):
        t = self.make({})
        t.records.append({"time": 0, "symbol": "OLD", "chain": "s", "address": "Z", "reason": "NEW",
                          "grade": "B", "score": 60, "price": 1.0, "peak_price": 1.8,
                          "checks": {"6": {"pct": -99.0}}, "missed": []})
        (name, ret, approx), = [x for x in t.simulate_exits(t.records) if x[0].startswith("Sell all at +50%")]
        self.assertEqual((ret, approx), ([50.0], 1))

    def test_followup_escapes_html(self):
        r = dict(symbol="<x>", reason="NEW", grade="A", score=70, price=1.0,
                 peak_price=1.0, url="")
        self.assertIn("&lt;x&gt;", format_followup(r, 1, {"price": 1.1, "pct": 10.0, "hours": 1.0}))


if __name__ == "__main__":
    unittest.main()


class TestPriceGlitches(unittest.TestCase):
    """A bad pool price once showed a +863,519% 'peak' (CATE, CLAUDIA)."""

    def make(self):
        return OutcomeTracker(FakeNotifier(), history_file=None, checkpoints=[1, 6, 24],
                              price_lookup=lambda records: {})

    def test_single_spike_is_ignored(self):
        t = self.make()
        t.record(coin(), now=0)
        t.update_peaks([dict(coin(price=5000.0))], now=60)     # one bad reading
        t.update_peaks([dict(coin(price=1.1))], now=120)       # back to normal
        self.assertEqual(t.records[0]["peak_price"], 1.1)
        self.assertEqual(t.records[0]["milestones"], [])

    def test_confirmed_spike_counts(self):
        t = self.make()
        t.record(coin(), now=0)
        t.update_peaks([dict(coin(price=30.0))], now=60)
        t.update_peaks([dict(coin(price=28.0))], now=120)      # second reading confirms
        self.assertEqual(t.records[0]["peak_price"], 28.0)

    def test_other_pool_price_is_ignored_by_scan(self):
        t = self.make()
        t.record(coin(), now=0)
        other = dict(coin(price=3.0), pair_address="P2")
        t.update_peaks([other], now=60)
        self.assertEqual(t.records[0]["peak_price"], 1.0)

    def test_old_impossible_peaks_are_repaired(self):
        from alerts.tracker import _repair_peaks
        r = dict(price=1.0, peak_price=8635.0, milestones=[50, 100, 200, 400],
                 milestone_times={"50": 1, "100": 1, "200": 1, "400": 1},
                 checks={"1": {"price": 1.06}, "6": {"price": 1.01}, "24": {"price": 0.92}})
        real = dict(price=1.0, peak_price=8.0, milestones=[50, 100, 200, 400],
                    checks={"24": {"price": 8.3}})
        _repair_peaks([r, real])
        self.assertEqual(r["peak_price"], 1.06)
        self.assertEqual(r["milestones"], [])
        self.assertEqual(r["milestone_times"], {})
        self.assertEqual(real["peak_price"], 8.0)                # genuine run untouched
