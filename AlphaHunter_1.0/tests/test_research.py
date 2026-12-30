import json
import os
import tempfile
import unittest

from core import research


def rec(t, strategy, chain, rise1h, hit):
    return dict(kind="alert", note="", strategy=strategy, notified=True, time=t, symbol="X", chain=chain,
                address=f"A{t}", pair_address="P", url="", reason="NEW", grade="B", score=60, price=1.0,
                peak_price=1.3, checks={"6": {"pct": -10.0}}, missed=[], milestones=[], milestone_times={},
                timing=True, levels={"20": t + 600} if hit else {}, stops={},
                features={"price_change_1h": rise1h, "buys_1h": 300, "sells_1h": 200, "liquidity": 200e3,
                          "volume": 600e3, "market_cap": 2e6, "pair_created": (t - 10 * 86400) * 1000})


class TestResearch(unittest.TestCase):

    def test_report(self):
        recs = [rec(1.766e9 + i * 10000, "survivor" if i % 3 == 0 else "survivor_loose",
                    "solana" if i % 2 else "base", 4 if i % 2 else 15, hit=i % 2 == 1) for i in range(1, 30)]
        path = os.path.join(tempfile.mkdtemp(), "h.json")
        json.dump(recs, open(path, "w"))
        text = research.report(history_file=path)
        self.assertIn("Survivor rule research", text)
        self.assertIn("solana", text)
        self.assertIn("⬆ better", text)            # solana rows all hit +20%
        d = research.details(recs[0])
        self.assertAlmostEqual(d["age_days"], 10, places=3)
        self.assertEqual(research.label(12, research.BUCKETS[1][1]), "10–20%")

    def test_timed_entry(self):
        r = {"path": [[5, -3], [10, -11], [60, 0], [120, -5], [500, -20]]}
        # dip -10%: buy at 0.89, never +20% from there; sold at the last price within 6h (-5%)
        self.assertAlmostEqual(research.timed_entry(r, "dip", 10, cost=0), (0.95 / 0.89 - 1) * 100, places=3)
        r2 = {"path": [[5, -3], [10, -11], [40, 8], [400, 0]]}
        self.assertEqual(research.timed_entry(r2, "dip", 10, cost=0), 20)        # 0.89 -> 1.08 = +21%
        self.assertIsNone(research.timed_entry({"path": [[5, 1], [400, 2]]}, "dip", 10))
        self.assertEqual(research.timed_entry({"path": [[5, -15], [30, -16]]}, "dip", 10), "?")
        self.assertEqual(research.timed_entry({"path": []}, "dip", 10), "?")

    def test_empty(self):
        path = os.path.join(tempfile.mkdtemp(), "h.json")
        json.dump([], open(path, "w"))
        self.assertIn("No finished trades", research.report(history_file=path))


if __name__ == "__main__":
    unittest.main()
