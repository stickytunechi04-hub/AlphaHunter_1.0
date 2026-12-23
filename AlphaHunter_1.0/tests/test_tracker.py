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


class TestFastSell(unittest.TestCase):

    def setUp(self):
        self.prices = {}
        self.t = OutcomeTracker(FakeNotifier(), history_file=None, checkpoints=[1, 6, 24],
                                price_lookup=lambda records: dict(self.prices))

    def run_coin(self, addr, path, end):
        """path: [(seconds after alert, price)], end: price at the 1h checkpoint."""
        self.t.record(coin(addr=addr), now=0)
        for when, price in path:
            self.t.update_peaks([coin(addr=addr, price=price)], now=when)
        self.prices[("solana", addr)] = end
        self.t.check_due(now=H)

    def test_take_profit_stop_loss_order(self):
        self.run_coin("TP", [(60, 1.25), (120, 1.35), (300, 0.5)], end=0.4)   # +30 before dump
        self.run_coin("SL", [(60, 0.75), (120, 1.6)], end=1.6)                # -25 first, then pump
        self.run_coin("NO", [(60, 1.05)], end=1.08)                           # nothing hit
        r = self.t.fastsell(self.t.records, take_profit=30, stop_loss=20, hours=1)
        self.assertEqual(r, [30.0, -25.0, 8.0])
        r = self.t.fastsell(self.t.records, take_profit=30, stop_loss=None, hours=1)
        self.assertEqual(r, [30.0, 30.0, 8.0])

    def test_hit_after_window_does_not_count(self):
        self.run_coin("LATE", [], end=1.0)
        self.t.update_peaks([coin(addr="LATE", price=2.0)], now=2 * H)
        self.assertEqual(self.t.fastsell(self.t.records, take_profit=30, hours=1), [0.0])

    def test_old_alerts_without_levels_are_skipped(self):
        self.run_coin("OLD", [(60, 2.0)], end=2.0)
        del self.t.records[0]["levels"]
        self.assertEqual(self.t.fastsell(self.t.records, take_profit=30), [])
        self.assertIn("0 of 1 trades", self.t.fastsell_report("launch"))

    def test_report_lines(self):
        self.run_coin("TP", [(60, 1.35)], end=0.5)
        text = self.t.fastsell_report("launch")
        self.assertIn("Sell at +30%, stop -20%, else 1h", text)
        self.assertIn("else 6h", text)
        self.assertIn("Trailing: from +20%", text)
        self.assertIn("Needs 30+ results", text)

    def test_trailing_stop(self):
        self.run_coin("TR", [(60, 1.10), (600, 1.35), (900, 1.10)], end=0.9)
        self.assertEqual(self.t.trailing(self.t.records, 20, 15, hours=1), [10.0])   # sold on the way down
        self.assertEqual(self.t.trailing(self.t.records, 50, 25, hours=1), [-10.0])  # never armed: 1h result

    def test_trailing_needs_path(self):
        self.run_coin("OLD", [(60, 1.5)], end=1.0)
        del self.t.records[0]["path"]
        self.assertEqual(self.t.trailing(self.t.records, 20, 15, hours=1), [])

    def test_repeat_signals_count_once(self):
        rs = [dict(time=0, address="A", chain="c", strategy="survivor", reason="NEW"),
              dict(time=2 * H, address="A", chain="c", strategy="survivor", reason="NEW"),     # repeat
              dict(time=30 * H, address="A", chain="c", strategy="survivor", reason="NEW"),    # new trade
              dict(time=1 * H, address="A", chain="c", strategy="survivor_loose", reason="NEW"),
              dict(time=3 * H, address="A", chain="c", strategy="survivor", reason="STILL HOT")]
        self.assertEqual([r["time"] for r in self.t.unique_trades(rs)], [0, 1 * H, 30 * H])


class TestSellPlan(unittest.TestCase):

    def setUp(self):
        self.n = FakeNotifier()
        self.prices = {}
        self.t = OutcomeTracker(self.n, history_file=None, checkpoints=[1, 6, 24],
                                price_lookup=lambda records: dict(self.prices))

    def survivor(self, addr="S1"):
        c = coin(addr=addr)
        c.update(strategy="survivor", notified=True)
        self.t.record(c, now=0)

    def test_target_hit_sends_sell_once(self):
        self.survivor()
        self.t.update_peaks([coin(price=1.35, addr="S1")], now=600)
        self.t.update_peaks([coin(price=1.40, addr="S1")], now=700)
        sells = [m for m in self.n.messages if "Sell plan: SELL now" in m]
        self.assertEqual(len(sells), 1)
        self.assertIn("hit +20%", sells[0])
        self.prices[("solana", "S1")] = 1.2
        self.t.check_due(now=3600)
        self.assertNotIn("SELL now", self.n.messages[-1])          # already told at the target

    def test_six_hour_reminder_when_target_missed(self):
        self.survivor()
        self.prices[("solana", "S1")] = 1.08
        self.t.check_due(now=3600)
        self.assertNotIn("SELL now", self.n.messages[-1])          # plan is "+20% or 6h": hold
        self.t.check_due(now=6 * 3600)
        self.assertIn("Sell plan: SELL now", self.n.messages[-1])
        self.prices[("solana", "S1")] = 1.5
        self.t.check_due(now=24 * 3600)
        self.assertNotIn("SELL now", self.n.messages[-1])          # only once

    def test_launch_gets_no_plan(self):
        self.t.record(coin(addr="L1"), now=0)                        # launch strategy, no plan
        self.prices[("solana", "L1")] = 1.08
        self.t.check_due(now=3600)
        self.assertNotIn("Sell plan", self.n.messages[-1])


class TestCleanWalletTests(unittest.TestCase):

    def test_drops_stablecoins_and_repeats_only_for_one_wallet_test(self):
        from alerts.tracker import _clean_wallet_tests
        recs = [
            dict(strategy="wallets_one", symbol="WETH", chain="ethereum", address="A", time=0),
            dict(strategy="wallets_one", symbol="EARTH", chain="solana", address="E", time=0),
            dict(strategy="wallets_one", symbol="EARTH", chain="solana", address="E", time=60),
            dict(strategy="wallets_one", symbol="EARTH", chain="solana", address="E", time=90000),
            dict(strategy="survivor", symbol="WETH", chain="ethereum", address="A", time=0),
            dict(strategy="survivor", symbol="X", chain="solana", address="X", time=0),
            dict(strategy="survivor", symbol="X", chain="solana", address="X", time=60),
        ]
        kept = _clean_wallet_tests(recs)
        self.assertEqual([(r["strategy"], r["symbol"], r["time"]) for r in kept], [
            ("wallets_one", "EARTH", 0), ("wallets_one", "EARTH", 90000),
            ("survivor", "WETH", 0), ("survivor", "X", 0), ("survivor", "X", 60)])


class TestBadCheckpoint(unittest.TestCase):

    def test_impossible_saved_checkpoint_becomes_missed(self):
        from alerts.tracker import _repair_peaks
        r = dict(price=1.0, peak_price=1.06, checks={"1": {"price": 1330.0, "pct": 132918.0},
                                                     "6": {"price": 0.5, "pct": -50.0}}, missed=[])
        _repair_peaks([r])
        self.assertEqual(list(r["checks"]), ["6"])
        self.assertEqual(r["missed"], [1])

    def test_real_big_winner_is_kept(self):
        from alerts.tracker import _repair_peaks
        r = dict(price=1.0, peak_price=56.0, checks={"6": {"price": 52.0, "pct": 5100.0}}, missed=[])
        _repair_peaks([r])
        self.assertIn("6", r["checks"])


class TestCheckpointGlitch(unittest.TestCase):

    def test_unconfirmed_huge_jump_at_checkpoint_is_missed_not_counted(self):
        prices = {("solana", "A1"): 1300.0}
        n = FakeNotifier()
        t = OutcomeTracker(n, history_file=None, checkpoints=[1, 6, 24],
                           price_lookup=lambda records: dict(prices))
        t.record(coin(), now=0)
        t.check_due(now=1 * H)
        r = t.records[0]
        self.assertNotIn("1", r["checks"])
        self.assertIn(1, r["missed"])
        prices[("solana", "A1")] = 1.1                  # the next real reading counts normally
        t.check_due(now=6 * H)
        self.assertAlmostEqual(r["checks"]["6"]["pct"], 10.0)
