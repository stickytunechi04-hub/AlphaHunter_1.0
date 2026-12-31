import json
import os
import tempfile
import threading
import unittest
import urllib.request

from dashboard import data
from dashboard.server import make_server


def rec(strategy="survivor", kind="alert", t=0, checks=None, levels=None):
    return dict(kind=kind, note="", strategy=strategy, notified=True, time=t, symbol="GEM",
                chain="solana", address=f"A{t}", pair_address="P", url="", reason="NEW", grade="A",
                score=70, price=1.0, peak_price=1.3, checks=checks or {}, missed=[], milestones=[],
                milestone_times={}, timing=True, levels=levels if levels is not None else {}, stops={},
                features={})


class TestDashboardData(unittest.TestCase):

    def write(self, records):
        path = os.path.join(tempfile.mkdtemp(), "h.json")
        with open(path, "w") as f:
            json.dump(records, f)
        return path

    def test_empty_history(self):
        d = data.build(history_file=self.write([]), wallet_file=None)
        self.assertEqual(d["totals"]["alerts"], 0)
        self.assertEqual({s["status"] for s in d["strategies"]}, {"testing"})

    def test_verdicts(self):
        win = {"1": {"pct": 20.0}, "6": {"pct": 20.0}, "24": {"pct": 20.0}}
        lose = {"1": {"pct": -30.0}, "6": {"pct": -30.0}, "24": {"pct": -30.0}}
        records = ([rec("survivor", t=i, checks=win) for i in range(5)] +
                   [rec("launch", t=100 + i, checks=lose) for i in range(30)] +
                   [rec("launch", kind="blocked_safety", t=200, checks={"24": {"pct": -100.0, "gone": True}})])
        d = data.build(history_file=self.write(records), wallet_file=None)
        by = {s["key"]: s for s in d["strategies"]}
        self.assertEqual(by["survivor"]["status"], "promising")     # positive but n < 30
        self.assertEqual(by["launch"]["status"], "losing")          # 30 results, negative
        self.assertEqual(d["totals"]["rugs_avoided"], 1)
        self.assertEqual(d["alerts"][0]["h24"], "GONE")

    def test_small_edge_is_break_even_not_proven(self):
        self.assertEqual(data.verdict([{"name": "x", "n": 33, "avg": 0.7, "exact": True}])[0], "breakeven")
        self.assertEqual(data.verdict([{"name": "x", "n": 33, "avg": 3.5, "exact": True}])[0], "proven")
        self.assertEqual(data.verdict([{"name": "x", "n": 33, "avg": -0.5, "exact": True}])[0], "losing")

    def test_estimated_plans_never_prove(self):
        plans = [{"name": "x", "n": 50, "avg": 10.0, "exact": False}]
        self.assertEqual(data.verdict(plans)[0], "testing")


class TestEquity(unittest.TestCase):

    def test_curve_follows_sell_plan(self):
        from alerts.tracker import OutcomeTracker
        tracker = OutcomeTracker(history_file=None)
        hit = rec(t=0, checks={"1": {"pct": 5.0}}, levels={"30": 600})         # +30 hit -> sells at +30
        miss = rec(t=10, checks={"1": {"pct": -20.0}}, levels={})                # held 1h -> -20
        old = rec(t=20, checks={"1": {"pct": 10.0}})
        del old["levels"]                                                        # older signal: estimated
        pending = rec(t=30, checks={}, levels={})                                # not finished: skipped
        e = data.equity(tracker, [old, miss, hit, pending], cost=3)
        self.assertEqual([p["pct"] for p in e["points"]], [27.0, -23.0, 7.0])
        self.assertEqual([p["total"] for p in e["points"]], [27.0, 4.0, 11.0])
        self.assertEqual(e["max_drawdown"], 23.0)
        self.assertEqual(e["estimated"], 1)
        self.assertEqual(e["wins"], 2)

    def test_build_includes_equity(self):
        d = data.build(history_file=TestDashboardData().write([]), wallet_file=None)
        self.assertEqual(d["strategies"][0]["equity"]["trades"], 0)


class TestDashboardServer(unittest.TestCase):

    def test_serves_page_and_data(self):
        path = os.path.join(tempfile.mkdtemp(), "h.json")
        with open(path, "w") as f:
            json.dump([rec()], f)
        server = make_server(0, history_file=path, wallet_file="")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            page = opener.open(base + "/").read().decode()
            self.assertIn("AlphaHunter", page)
            payload = json.loads(opener.open(base + "/api/data").read())
            self.assertEqual(payload["totals"]["alerts"], 1)
            with self.assertRaises(urllib.error.HTTPError):
                opener.open(base + "/../config.py")
        finally:
            server.shutdown()
            server.server_close()
