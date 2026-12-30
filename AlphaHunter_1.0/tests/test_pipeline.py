import json
import os
import unittest

from core.analysis import normalize_pair, best_pairs
from core.scanner import Scanner
from modules.conviction import ConvictionEngine

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "sample_pairs.json")


def load_pairs():
    with open(FIXTURE) as f:
        return json.load(f)["pairs"]


class TestNormalize(unittest.TestCase):

    def test_null_fields_do_not_crash(self):
        coin = normalize_pair({"baseToken": {"address": "X"}, "liquidity": None,
                               "fdv": None, "txns": None, "info": None, "priceUsd": "bad"})
        self.assertEqual(coin["liquidity"], 0.0)
        self.assertEqual(coin["fdv"], 0.0)
        self.assertEqual(coin["price"], 0.0)
        self.assertEqual(coin["buys_5m"], 0)

    def test_best_pair_keeps_deepest_pool(self):
        coins = best_pairs(normalize_pair(p) for p in load_pairs())
        gem = [c for c in coins if c["symbol"] == "GEM"]
        self.assertEqual(len(gem), 1)
        self.assertEqual(gem[0]["liquidity"], 120000)


class TestConviction(unittest.TestCase):

    def test_agreement_beats_single_signal(self):
        aligned = dict(momentum_score=20, whale_score=15, smart_money_score=15,
                       narrative_score=15, risk_score=0,
                       buys_5m=10, sells_5m=2, buys_1h=100, sells_1h=20)
        lone = dict(momentum_score=25, whale_score=0, smart_money_score=0,
                    narrative_score=0, risk_score=0)
        self.assertGreater(ConvictionEngine.score(aligned), ConvictionEngine.score(lone))

    def test_risk_dampens(self):
        base = dict(momentum_score=20, whale_score=15, smart_money_score=15, narrative_score=15)
        self.assertGreater(ConvictionEngine.score({**base, "risk_score": 0}),
                           ConvictionEngine.score({**base, "risk_score": 25}))

    def test_bounds(self):
        self.assertEqual(ConvictionEngine.score({}), 0)
        maxed = dict(momentum_score=25, whale_score=20, smart_money_score=20,
                     narrative_score=20, buys_5m=2, buys_1h=2)
        self.assertLessEqual(ConvictionEngine.score(maxed), 100)


class TestScanner(unittest.TestCase):

    def test_offline_pipeline(self):
        coins = Scanner().analyze(load_pairs())
        symbols = [c["symbol"] for c in coins]

        self.assertNotIn("DUST", symbols)
        self.assertNotIn("NULLS", symbols)
        self.assertEqual(symbols[0], "GEM")

        scores = [c["final_score"] for c in coins]
        self.assertEqual(scores, sorted(scores, reverse=True))

        for c in coins:
            for key in ("final_score", "confidence", "conviction_score"):
                self.assertTrue(0 <= c[key] <= 100, (key, c[key]))


if __name__ == "__main__":
    unittest.main()


class TestSingleInstance(unittest.TestCase):

    def test_second_lock_fails_until_released(self):
        import os, subprocess, sys, tempfile
        from core import single_instance
        path = os.path.join(tempfile.mkdtemp(), "x.lock")
        self.assertTrue(single_instance.acquire(path))
        code = ("import sys; sys.path.insert(0, %r); from core import single_instance as s; "
                "sys.exit(0 if s.acquire(%r) else 3)") % (os.getcwd(), path)
        self.assertEqual(subprocess.call([sys.executable, "-c", code]), 3)   # other process: refused
        single_instance.release()
        self.assertEqual(subprocess.call([sys.executable, "-c", code]), 0)   # free again


class TestMainImports(unittest.TestCase):

    def test_main_module_compiles_and_has_all_commands(self):
        import main
        self.assertTrue(callable(main.watch))
        import inspect
        src = inspect.getsource(main.main)
        for flag in ("--dashboard", "--export-site", "--check-coin", "--check-wallets", "--scorecard"):
            self.assertIn(flag, src)
